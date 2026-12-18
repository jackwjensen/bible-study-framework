#!/usr/bin/env python3
"""What one scan reads, and the per-file findings it collects from it.

Split out of check-source-limits.py on 2026-12-18, when the credential rule's residue half --
every tracked text file outside the per-file scope -- needed a third list in the scan scope and
put the driver past the pack's own 500-line limit. The pack's instruction for that moment is
explicit: give the new concern its own module, never trim a comment to fit. The seam is the one
the driver already had: walking, baselining, reporting and the CLI stay there; "which files does
this run read, and what do the per-file rules say about them" is this module.

THREE LISTS, ONE WALK. The in-scope files, the migrations only a few rules may see, and the
text residue only the credential rule reads per file. They come out of the SAME walk rather
than three: in a consumer with a `node_modules/` the walk is the expensive half of a scan, and
three resolvers would also be three answers to "what was examined".

Source of truth: engineering-standards/engineering_standards/standards_scan.py
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from standards_checks import CheckConfig, Violation
from standards_dispatch import check_migration_file, check_source_file
from standards_exemption_report import read_source_lines
from standards_scope import should_check, should_check_migration
from standards_secrets import SECRET_RULE, check_credentials_in_text
from standards_text_files import is_text_residue, read_text
from standards_tree import repository_holds, walk_repository


class ScanScope(NamedTuple):
    """What one run reads: the in-scope files, the migrations only a few rules may see, and the
    tracked text files outside both that the credential rule still reads."""

    paths: list[Path]
    migrations: list[Path]
    residue: list[Path]


def candidate_files(root: Path, config: CheckConfig, only: list[Path] | None = None) -> ScanScope:
    """Every in-scope file, or the in-scope subset of `only` -- plus the migrations and the text
    residue among them.

    One resolver for every collector, so a scoped run cannot accidentally walk the tree for
    exemptions while checking a subset for violations -- the two would then disagree about what
    was examined, and the summary would describe a run that never happened.

    `only` is filtered through the same predicates rather than trusted: a staged path may be a
    deleted file, a submodule, or something the scanner is not supposed to read (vendored
    code), and naming it explicitly does not make it in scope. A staged migration is filtered
    the same way, into the migration route and nothing more -- and a staged Makefile into the
    residue, which is what makes the credential rule block it at the COMMIT.

    ONLY WHAT THE REPOSITORY HOLDS IS SCANNED -- `standards_tree` decides, for both branches.
    Every rule here is about what a repository CONTAINS, so an ignored, untracked path, or a
    nested worktree or clone, is not this scanner's business. The git question is asked once
    per resolution, never inside `should_check`, which runs per path.
    """
    if only is None:
        paths = sorted(Path(directory) / name for directory, _, names in walk_repository(root) for name in names)
    else:
        # Resolved because `--files` is written by a human relative to their cwd, and
        # filtered to the tree because should_check computes a repo-relative path and
        # raises on anything outside it.
        paths = sorted({path.resolve() for path in only})
        paths = repository_holds(root, [path for path in paths if path.is_relative_to(root)])

    files = [path for path in paths if path.is_file()]

    return ScanScope(
        [path for path in files if should_check(path, root, config)],
        [path for path in files if should_check_migration(path, root, config)],
        [path for path in files if is_text_residue(path, root, config)],
    )


def collect_violations(root: Path, config: CheckConfig, baseline: dict[str, int], scope: ScanScope) -> list[Violation]:
    """Every per-file finding for this scope: the in-scope files, the migration route, and the
    credential rule over the text residue."""
    violations: list[Violation] = []

    for path in scope.paths:
        lines = read_source_lines(path)
        if lines is None:
            continue

        violations.extend(check_source_file(path, lines, config, baseline, root))

    for path in scope.migrations:
        lines = read_source_lines(path)
        if lines is not None:
            violations.extend(check_migration_file(path, lines))

    for path in scope.residue:
        lines = read_text(path, SECRET_RULE)
        if lines is not None:
            violations.extend(check_credentials_in_text(path, lines))

    return violations
