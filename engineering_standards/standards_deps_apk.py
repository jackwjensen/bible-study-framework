#!/usr/bin/env python3
"""The Alpine packages a Dockerfile installs, and which of them reach the shipped image.

Read-only: no rule lives here. `dependency-advisory` (standards_advisories.py) is the one
consumer, and that is a decision rather than an accident -- see WHY THIS IS NOT IN THE SHARED
READER below.

THE GAP THIS CLOSES, measured in jacks_corner on 2026-11-21. That repository runs no `nginx`
image at all: it installs nginx as an Alpine package into `php:8.5.13-fpm-alpine` with
`RUN apk add --no-cache nginx`. `declarations_in_file` dispatches a Dockerfile to
`_from_dockerfile`, which yields `FROM` lines and nothing else, so every pinned form of an
apk-installed package was invisible:

  FROM nginx:1.30.6-alpine       -> dependency-advisory fires
  RUN apk add nginx=1.30.6-r0    -> SILENT, and that is a deliberately vulnerable exact pin

A rule that cannot see a declaration is the same as a rule that passes it, and this one passed
the worst shape there is: not "unjudged" but "judged clean". The nginx in an apk package is the
same nginx with the same HTTP/2 defects as the nginx in the official image.

WHY THIS IS NOT IN THE SHARED READER, which is the obvious place and the wrong one.
`standards_deps_declared.declarations_in_file` is shared BECAUSE three consumers ask the same
question of it -- `dependency-unpinned`, `dependency-advisory` and the dependency gate -- and
two rules disagreeing about what a file says is the drift it prevents. For apk, only ONE of
those three judges anything (the reasoning for the other two is in docs/advisories.md), so
putting apk there would mean adding the ecosystem and then suppressing two consumers of it.
That is worse than it sounds:

* `check_unpinned_dependencies` iterates EVERYTHING the reader yields and asks `is_pinned`, so
  every `apk add curl ca-certificates tzdata` in the estate would go red at once, under a rule
  in NEVER_BASELINED -- no baseline, line exemptions only.
* `standards_deps_registry.LOOKUPS[dependency.ecosystem]` is an unguarded dict subscript. An
  ecosystem with no registry raises KeyError, which `lookup` does not catch, so `deps.py check`
  would CRASH rather than skip.

Both are fixable with guards. The point is that a guard is a thing somebody can forget: add a
fourth consumer of the shared reader and apk silently joins it. Keeping the reader here makes
"only the advisory rule judges apk" true by construction instead of by three remembered skips.
If `dependency-unpinned` ever should refuse a bare `apk add`, it wants its own rule id so the
estate can adopt it deliberately -- and then this module is what it reads.

ONLY THE STAGES THAT SHIP ARE READ. A package installed in a discarded build stage is not in
the image, so judging it would be a finding about software nobody runs -- the reasoning
`container-root-user` already applies when it judges the final stage alone. This goes one step
further than that rule, because the final stage may BE an earlier one: `FROM builder` as the
last stage ships everything builder installed. `shipping_lines` follows the FROM chain back
from the last stage and returns only those stages' lines.

Source of truth: engineering-standards/engineering_standards/standards_deps_apk.py
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# `apk add`, with flags in either position: `apk add --no-cache`, `apk --no-cache add`.
# Bounded to the current shell command by excluding the operators that end one, so
# `apk del foo && apk add bar` cannot read `del` as the start of an add.
APK_ADD = re.compile(r"\bapk\b[^&;|]*?\badd\b", re.IGNORECASE)

# What ends an argument list: the next command in the chain.
COMMAND_BREAK = re.compile(r"&&|\|\||;|\|")

# One argument: a package name, optionally with a constraint. The operator alternation puts
# `=~` before `=` so the fuzzy form is not read as an exact one with a `~` version.
ARGUMENT = re.compile(r"^(?P<name>[A-Za-z0-9][A-Za-z0-9._+-]*)(?:(?P<operator>>=|<=|=~|>|<|=)(?P<version>\S+))?$")

# `FROM <base> [AS <alias>]`, the same shape standards_deps_declared reads.
DOCKERFILE_FROM = re.compile(r"^\s*FROM\s+(?:--\S+\s+)*(?P<base>\S+)(?:\s+AS\s+(?P<alias>\S+))?", re.IGNORECASE)

# Operators that name exactly one installable build. See `is_exact`.
EXACT_OPERATORS = frozenset({"="})


@dataclass(frozen=True)
class Package:
    """One `apk add` argument at one site, with its constraint as written."""

    name: str
    operator: str  # "" when the argument carries no constraint
    version: str  # "" when the argument carries no constraint
    line: int  # 1-based

    @property
    def constraint(self) -> str:
        """The argument as written, which is what a finding quotes back."""
        return f"{self.name}{self.operator}{self.version}"


def is_exact(package: Package) -> bool:
    """Whether the constraint names exactly one installable build.

    NOTHING CONSUMES THIS TODAY, deliberately, and it is here rather than inferred later
    because the answer is not obvious and belongs beside the facts it rests on (verified with
    `apk add --simulate` on Alpine 3.24.4, apk-tools 3.0.9):

      `nginx=1.30.7-r0`   exact -- one upstream release, one Alpine rebuild. True.
      `nginx=~1.30.7`     one upstream release across rebuilds, which is the form a repo
                          SHOULD use, but more than one installable build. False.
      `nginx>=1.30.7`     a floor. False, and unsound for the advisory floor besides: it
                          accepts 1.31.0-1.31.8, every one of them vulnerable.
      `nginx`             whatever the branch carries. False.

    The twist that makes the "right" form the inexact one: a branch repository keeps only the
    NEWEST build of each package, so an exact `-rN` pin fails with "unable to select packages"
    on the first rebuild. `=~1.30.7` is the only form that is both exact about the upstream
    release and immune to that. A pinning rule for apk would therefore have to prefer a form
    this function calls inexact, which is exactly why `dependency-unpinned` was not pointed at
    it -- see the module docstring.
    """
    return package.operator in EXACT_OPERATORS


def shipping_lines(text: str) -> set[int]:
    """The 0-based line indices belonging to stages whose packages reach the final image.

    Follows the FROM chain back from the last stage, so `FROM builder` as the final stage
    carries builder's packages with it. A file with no FROM at all yields every line rather
    than none: going silent on an unreadable shape is the failure mode this pack treats as
    worse than a false finding.
    """
    stages: list[tuple[int, str, str]] = []
    for index, line in enumerate(text.splitlines()):
        found = DOCKERFILE_FROM.match(line)
        if found:
            stages.append((index, found.group("base").lower(), (found.group("alias") or "").lower()))
    if not stages:
        return set(range(len(text.splitlines())))

    bounds = [stage[0] for stage in stages] + [len(text.splitlines())]
    by_alias = {alias: position for position, (_, _, alias) in enumerate(stages) if alias}

    reached = {len(stages) - 1}
    pending = [len(stages) - 1]
    while pending:
        position = pending.pop()
        parent = by_alias.get(stages[position][1])
        if parent is not None and parent not in reached:
            reached.add(parent)
            pending.append(parent)

    return {index for position in reached for index in range(bounds[position], bounds[position + 1])}


def _arguments_in(chunk: str) -> list[str]:
    """The tokens of one argument list, with flags, flag values and interpolations dropped.

    `--virtual .build-deps` loses both halves: the flag by its dash, the value by starting with
    a dot, which a package name may not. A `$`-bearing argument (`nginx=${NGINX_VERSION}`) is
    dropped for the reason `split_image` drops the same shape -- the value is decided somewhere
    this module is not looking, and guessing is how a floor invents findings.
    """
    return [
        token.strip("\"'")
        for token in chunk.split()
        if not token.startswith("-") and "$" not in token and not token.startswith(".")
    ]


def _packages_in_line(body: str, index: int, collecting: bool) -> tuple[list[Package], bool]:
    """Every package named on one physical line, and whether an argument list is still open."""
    found: list[Package] = []
    while body:
        if not collecting:
            start = APK_ADD.search(body)
            if start is None:
                break
            collecting, body = True, body[start.end() :]
            continue
        broken = COMMAND_BREAK.search(body)
        chunk, body = (body[: broken.start()], body[broken.end() :]) if broken else (body, "")
        collecting = broken is None
        for token in _arguments_in(chunk):
            argument = ARGUMENT.match(token)
            if argument:
                found.append(
                    Package(
                        name=argument.group("name").lower(),
                        operator=argument.group("operator") or "",
                        version=argument.group("version") or "",
                        line=index + 1,
                    )
                )
    return found, collecting


def apk_packages(text: str) -> list[Package]:
    """Every Alpine package the shipped stages of this Dockerfile install.

    Line-based with a carried `collecting` flag rather than a joined logical line, so each
    package keeps the number of the PHYSICAL line it is written on -- a continued `apk add`
    spanning six lines is six different places to go and fix.
    """
    ships = shipping_lines(text)
    found: list[Package] = []
    collecting = False
    for index, raw in enumerate(text.splitlines()):
        # A full-line comment is not shell; a trailing ` # why` inside a RUN is, and its words
        # match a package name perfectly well if they are left in.
        line = raw.strip()
        if line.startswith("#"):
            continue
        body = line.split(" #", 1)[0]
        continued = body.endswith("\\")
        body = body[:-1] if continued else body

        packages, collecting = _packages_in_line(body, index, collecting)
        if index in ships:
            found.extend(packages)
        if not continued:
            collecting = False
    return found
