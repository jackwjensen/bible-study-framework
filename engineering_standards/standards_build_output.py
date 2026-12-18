#!/usr/bin/env python3
"""Which directories are a framework's BUILD OUTPUT, and the rule that they are never versioned.

Rule here: build-output-tracked.

THE CASE (external audit of a vendor's Next.js frontend, 2026-12-18). The repository versioned
its `out/` folder -- the static export `next build` writes with `output: 'export'` -- and two
things followed. The deployable bundle, with every environment value inlined at build time,
was in git history. And the scanner read it as source: 2,775 `asset-unversioned` findings on
`_next/static` chunks whose filenames ARE content hashes, burying everything real under noise.
`gitignore-build-output` knew `dist/` and not `out/` or `.next/`, so nothing said why.

THREE HALVES, ONE PREDICATE. `build_output_ancestor` is asked by:
  * standards_scope, so no content rule reads a file under one (`is_excluded`, `should_check`);
  * standards_assets, whose page walk prunes one;
  * standards_gitignore, which requires each to be ignored, by the same presence logic as
    `dist/`;
and this module's own rule reports a directory that git already TRACKS -- which no .gitignore
line undoes, since ignoring applies only to untracked files.

WHAT COUNTS:
  `.next/`  always: it is Next's build and cache directory, and it has no other meaning.
  `out/`    only beside a `next.config.*`, and only when that config exports statically or the
            folder already holds the `_next/` tree an export writes. `out/` alone means nothing
            -- an IntelliJ project, a script's results -- and excluding it everywhere would
            blind every rule to a directory somebody's real code may live in.

Source of truth: engineering-standards/engineering_standards/standards_build_output.py
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from standards_core import Violation, warn_unreadable
from standards_git import tracked_under
from standards_tree import repository_holds

RULE = "build-output-tracked"

NEXT_CONFIG = re.compile(r"^next\.config\.(?:js|mjs|cjs|ts|mts)$", re.IGNORECASE)
STATIC_EXPORT = re.compile(r"""\boutput\s*:\s*["']export["']""")
NEXT_BUILD_DIRECTORY = ".next"
NEXT_EXPORT_DIRECTORY = "out"

# How deep below the root a Next project is looked for. A monorepo's `apps/web/` is two.
MAX_PROJECT_DEPTH = 3


@lru_cache(maxsize=1024)
def next_config_in(directory: Path) -> Path | None:
    """The `next.config.*` in this directory, if it holds one.

    Cached, so an unreadable directory warns once rather than once per file beneath it. Its
    files are then judged as source -- the loud direction -- not silently skipped.
    """
    try:
        return next((entry for entry in directory.iterdir() if NEXT_CONFIG.match(entry.name)), None)
    except OSError as error:
        warn_unreadable(directory, error, "it cannot be told whether this is Next.js build output")
        return None


@lru_cache(maxsize=256)
def exports_statically(config: Path) -> bool:
    """Whether a Next config sets `output: 'export'`."""
    try:
        return bool(STATIC_EXPORT.search(config.read_text(encoding="utf-8", errors="replace")))
    except OSError as error:
        warn_unreadable(config, error, "a static export is recognised only by its `out/_next/` folder")
        return False


def is_static_export_directory(directory: Path) -> bool:
    """`out/` beside a Next config that exports, or that already holds an export's `_next/`."""
    if directory.name != NEXT_EXPORT_DIRECTORY:
        return False
    config = next_config_in(directory.parent)
    if config is None:
        return False
    return exports_statically(config) or (directory / "_next").is_dir()


def is_build_output_directory(directory: Path) -> bool:
    """`.next/`, or a Next static export's `out/`."""
    return directory.name == NEXT_BUILD_DIRECTORY or is_static_export_directory(directory)


def build_output_ancestor(path: Path, repo_root: Path) -> Path | None:
    """The build-output directory this path sits under, if any -- checked from the root down."""
    directory = repo_root
    for part in path.relative_to(repo_root).parts[:-1]:
        directory = directory / part
        if is_build_output_directory(directory):
            return directory
    return None


def next_projects(repo_root: Path) -> list[Path]:
    """Every directory holding a `next.config.*`, root included, outside node_modules."""
    configs: list[Path] = []
    for depth in range(MAX_PROJECT_DEPTH + 1):
        for config in repo_root.glob("*/" * depth + "next.config.*"):
            if NEXT_CONFIG.match(config.name) and "node_modules" not in config.parts:
                configs.append(config)
    # Only what the repository holds: a nested worktree under `.claude/worktrees/` is another
    # checkout's project, and an ignored scratch copy is nobody's.
    return sorted({config.parent for config in repository_holds(repo_root, configs)})


def build_output_directories(project: Path) -> list[Path]:
    """The build output a Next project produces: always `.next/`, and `out/` when it exports."""
    directories = [project / NEXT_BUILD_DIRECTORY]
    config = next_config_in(project)
    export = project / NEXT_EXPORT_DIRECTORY
    if (config is not None and exports_statically(config)) or (export / "_next").is_dir():
        directories.append(export)
    return directories


def check_build_output_tracked(repo_root: Path) -> Iterable[Violation]:
    """Flag a Next build-output directory that git tracks.

    Repo-level, whole-tree only, for the gitignore reason: it is a property of the tree, and at
    commit it would block the commit that removes the directory. Not config-gated: committed
    build output is a second copy of the deployable bundle in history, not a convention.
    """
    for project in next_projects(repo_root):
        for directory in build_output_directories(project):
            relative = directory.relative_to(repo_root).as_posix()
            tracked = tracked_under(repo_root, relative)
            if not tracked:
                continue
            yield Violation(
                path=directory,
                line=1,
                rule=RULE,
                message=(
                    f"`{relative}/` is Next.js build output and git tracks {len(tracked)} file(s) "
                    f"in it. A built bundle is regenerated on every build, churns a diff nobody "
                    f"reviews, and carries every value inlined at build time into history. "
                    f"Untrack it with `git rm -r --cached {relative}` and add `{relative}/` to "
                    f".gitignore -- ignoring alone does nothing to a file already tracked. The "
                    f"deploy builds it; it is never committed."
                ),
            )
