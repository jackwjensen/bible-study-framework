#!/usr/bin/env python3
"""How a declared version and a published advisory's ranges are compared.

Read-only arithmetic: no rule, no table, no knowledge of what an advisory IS. It takes
version tuples and (first, before) pairs, which is exactly why it can be tested without
building an `Advisory` and why `standards_advisories` can import it without a cycle.

SPLIT OUT OF standards_advisories.py on 2026-11-23, when adding the three-outcome apk
judgement took that module to 559 of the pack's own 500 lines. The pack's instruction for
that moment is explicit -- give the new concern its own module, never trim a comment -- and
the seam was already there: the table says WHICH releases are affected and the rule says what
to do about one, while this says what "affected" means for a version that may be a prefix, a
constraint or nothing at all. Those three change for different reasons.

THE ONE IDEA. Every declaration is a WINDOW of releases it could install, half-open
[low, high), and every advisory range is a window too. Two questions then cover every case:

  contains   every release the declaration can install is inside a range -- it IS vulnerable
  overlaps   some release it can install is inside a range -- it is NOT SHOWN to be safe

A tag, an apk constraint and a bare package name all reduce to a window, which is what lets
one comparison serve them instead of three. The difference between the two questions is the
difference between the two findings the rule can make, and keeping them distinct is what stops
`apk add nginx` being reported as though somebody had pinned a vulnerable release.

HALF-OPEN, AND `before` IS THE FIX. An advisory range is written [first, before) where
`before` is the release that fixed that branch, so the fix is recorded once and read back as
the remedy. That shape is what lets nginx 1.30.7 sit numerically BETWEEN two affected ranges:
branch-patched software patches backwards, and a single floor cannot say that.

Source of truth: engineering-standards/engineering_standards/standards_advisory_ranges.py
"""

from __future__ import annotations

import re

Version = tuple[int, ...]

# What a declaration can install, as a half-open [low, high).
Window = tuple[Version, Version]

# One or more affected ranges, each [first, before).
Ranges = tuple[tuple[Version, Version], ...]

# A leading release number, then any variant suffixes: `1.30.6`, `1.30.6-alpine`,
# `1.31.8.1-alpine-fat`, `v2.17.1`, `1.30.6-r0`. Read for its NUMBER rather than for whether it
# is exact -- a partial tag (`1.27-alpine`) is read here too, because a whole line can sit
# inside an affected range.
TAG_VERSION = re.compile(r"^v?(\d+(?:\.\d+)*)(?:[-+][\w.]*)*$")

# A ceiling no release reaches, so an open-ended constraint (`>=1.30.7`, or no version at all)
# still has an upper bound to compare. Not `math.inf`: every bound here is a version TUPLE, and
# one float among them would make the comparisons raise rather than answer.
UNBOUNDED: Version = (1 << 30,)


def parse_version(text: str) -> Version | None:
    """The release number a tag or version string opens with, or None when it names none."""
    found = TAG_VERSION.match(text.strip().strip("'\""))
    return tuple(int(part) for part in found.group(1).split(".")) if found else None


def spell(version: Version) -> str:
    return ".".join(str(part) for part in version)


def next_line(version: Version) -> Version:
    """The first release AFTER everything `version` can name, treating it as a prefix.

    `1.27` can resolve to any 1.27.x, so the releases it covers stop short of `1.28`. A full
    release number is a prefix of itself: `1.30.6` covers only 1.30.6, and stops at 1.30.7.
    One code path for both is what lets a partial tag be judged with certainty wherever its
    whole line is affected, and left alone wherever it is not.
    """
    return version[:-1] + (version[-1] + 1,)


def prefix_window(version: Version) -> Window:
    """The releases a version PREFIX covers: `1.27` -> [1.27, 1.28), `1.30.6` -> itself."""
    return (version, next_line(version))


def contains(window: Window, ranges: Ranges) -> bool:
    """Whether every release in `window` is inside one range -- the strong finding.

    The window must already be in the numbering the ranges are written in. Where a product's
    version embeds a component's (OpenResty 1.31.8.1 carries nginx 1.31.8), the VERSION is
    truncated before the window is built, never the window afterwards: truncating a computed
    window collapses its bounds -- (1.31.9.1, 1.31.9.2) cut to three parts becomes
    (1.31.9, 1.31.9), an empty range that every test reports as contained -- which is how the
    PATCHED OpenResty release briefly read as vulnerable. Its own case caught it.
    """
    low, high = window
    return any(first <= low and high <= before for first, before in ranges)


def overlaps(window: Window, ranges: Ranges) -> bool:
    """Whether ANY release in `window` is inside a range -- the weak finding.

    A constraint that straddles a fix admits a vulnerable release without naming one, which is
    a different claim from "this is vulnerable" and has to stay a different sentence.
    """
    low, high = window
    return any(low < before and first < high for first, before in ranges)


def constraint_window(operator: str, text: str) -> Window | None:
    """The releases an apk constraint can install, or None when the version is unreadable.

    Verified with `apk add --simulate` on Alpine 3.24.4 (apk-tools 3.0.9):

      ``            no version: whatever the branch carries, which is every release there is.
      `=1.30.6-r0`  one build -- the prefix's own line, `-r0` being a suffix the reader drops.
      `=~1.30.7`    one upstream release across rebuilds; `=~1.30` is the whole 1.30 line.
      `>=1.30.7`    a floor, so open at the top.
      `<=`/`<`      a ceiling, open at the bottom. No repo here writes one; expressing it
                    costs a line and leaving it out would make it silently unreadable.

    `>` and `<` are treated as inclusive, which WIDENS the window by one release. That is the
    safe direction: a wider window can only make the rule less certain, never more.
    """
    if not operator:
        return ((0,), UNBOUNDED)
    version = parse_version(text)
    if version is None:
        return None
    if operator in ("=", "=~"):
        return prefix_window(version)
    if operator in (">=", ">"):
        return (version, UNBOUNDED)
    if operator in ("<=", "<"):
        return ((0,), next_line(version))
    return None


def lowest_fix(version: Version, ranges: Ranges) -> Version | None:
    """The lowest fix at or above this version, across every range given.

    "At or above" is what picks the right branch without the caller having to name branches: a
    1.27.5 pin is sent to 1.30.7 (the stable fix, the next release carrying it), and a 1.31.8
    pin to 1.31.9 (its own branch's). Falls back to the lowest fix there is, for a version
    below every one of them.
    """
    fixes = sorted({before for _, before in ranges})
    return next((fix for fix in fixes if fix >= version), fixes[0] if fixes else None)
