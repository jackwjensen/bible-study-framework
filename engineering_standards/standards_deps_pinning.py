#!/usr/bin/env python3
"""Every declared dependency is pinned to exactly one release.

Rule here: dependency-unpinned.

THE POLICY (Jack, 2026-10-02): pin everything, and make every new release be looked at. The
second half is the dependency gate (`deps.py check`, in CI, needing the network); this is the
first half, at COMMIT and offline, so an unpinned declaration is refused the moment it is
staged rather than discovered in CI.

ONE DEFINITION OF "PINNED", shared with the gate: the readers and `is_exact` in
standards_deps_declared. The gate and this rule ask the same question of the same parse, so they
cannot disagree about what a pin is -- a second regex here would be a second answer. Which FILES
are read, and which lines they declare, comes from `declarations_in_file` in that same module,
shared with `dependency-advisory` (standards_advisories.py) for the same reason: the two rules
ask different questions -- "is this one release?" and "is that release exploitable?" -- of one
parse, so neither can go quiet on a file type the other can see.

ESTATE-WIDE, NOT ONLY WHERE THE GATE IS ADOPTED. Jack, 2026-10-02: "blocking is the pack doing
its job." A repo with floating versions goes red at its next sync, and the fix is to pin them.

NEVER BASELINED, like package-wildcard: a floating version is not reproducible today, and a
baseline entry would only record that. Line-exemptable for the declaration that genuinely cannot
name one release (a vendor that publishes only a floating tag), with the reason beside it.

PACK-OWNED COPIES ARE THE PACK'S. A root file carrying the pack's source-of-truth footer is
judged in the pack, which pins it; the scanner's scope already keeps `engineering_standards/`
out of a consumer's run.

Source of truth: engineering-standards/engineering_standards/standards_deps_pinning.py
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from standards_core import Violation
from standards_deps_declared import declarations_in_file
from standards_exemptions import line_exemption_reason
from standards_scope import looks_like_workflow

UNPINNED_RULE = "dependency-unpinned"
COMMAND = "python engineering_standards/deps.py"


# A setup action's toolchain input: `dotnet-version: 9.0.x`, `node-version: 20.x`. Only the
# WILDCARD form is judged here -- an `x` or `*` component says "any release" in so many words.
# A bare `'24'` or `'3.14'` also floats onto every patch, but it is what setup-node and
# setup-python document and the ci-toolchain/runtime-support rules already compare; refusing it
# would be a second, wider policy than the 2026-12-18 scan asked for. For .NET the pinned form
# is `global-json-file: global.json`, which installs exactly the SDK the repo builds with.
TOOLCHAIN_INPUT = re.compile(r"^(?P<indent>\s*)(?:-\s+)?(?P<key>[a-z]+-version)\s*:\s*(?P<value>[^#]*)")
WILDCARD_COMPONENT = re.compile(r"(?:^|[.\s])[xX*](?:$|[.\s])")
BLOCK_SCALAR = ("|", ">", "|-", ">-", "|+", ">+")


def _toolchain_values(lines: list[str]) -> Iterable[tuple[int, str, str]]:
    """(zero-based line, key, value) for every toolchain input, block-scalar lists included."""
    for index, line in enumerate(lines):
        found = TOOLCHAIN_INPUT.match(line)
        if found is None:
            continue
        value = found["value"].strip().strip("'\"")
        if value and value not in BLOCK_SCALAR:
            yield index, found["key"], value
            continue
        for offset, following in enumerate(lines[index + 1 :], index + 1):
            if not following.strip():
                continue
            if len(following) - len(following.lstrip()) <= len(found["indent"]):
                break
            listed = following.split("#", 1)[0].strip().strip("-'\" ")
            if listed:
                yield offset, found["key"], listed


def check_wildcard_toolchains(path: Path, lines: list[str]) -> Iterable[Violation]:
    """A finding for a workflow toolchain input written as a wildcard (`9.0.x`, `20.*`)."""
    if not looks_like_workflow(path):
        return
    for index, key, value in _toolchain_values(lines):
        if not WILDCARD_COMPONENT.search(value) or line_exemption_reason(lines, index, UNPINNED_RULE):
            continue
        fix = (
            "Use `global-json-file: global.json` so CI installs exactly the SDK the repo builds with"
            if key == "dotnet-version"
            else "Name the release"
        )
        yield Violation(
            path=path,
            line=index + 1,
            rule=UNPINNED_RULE,
            message=(
                f"`{key}: {value}` installs whichever release is newest on the day the job runs, so "
                f"two runs of one commit can build with different toolchains. {fix}; a second SDK "
                f"the build also needs is listed by its exact version."
            ),
        )


def check_unpinned_dependencies(path: Path, lines: list[str], repo_root: Path) -> Iterable[Violation]:
    """A finding for every declaration in this file that names a range, a floating tag or a branch."""
    yield from check_wildcard_toolchains(path, lines)
    declared = declarations_in_file(path, lines, repo_root, f"{UNPINNED_RULE} could not check its declarations")
    for dependency in declared or ():
        if dependency.is_pinned or line_exemption_reason(lines, dependency.line - 1, UNPINNED_RULE):
            continue
        yield Violation(
            path=path,
            line=dependency.line,
            rule=UNPINNED_RULE,
            message=(
                f"{dependency.key} `{dependency.version}` is not a pin. Every dependency is pinned to "
                f"exactly one release and moved deliberately through the dependency gate; "
                f"`{COMMAND} investigate {dependency.key}` names the newest pin in its line."
            ),
        )
