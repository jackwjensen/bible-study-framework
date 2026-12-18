#!/usr/bin/env python3
"""Pinned versions a published advisory names as exploitable.

Rule here: dependency-advisory.

THE GAP THIS CLOSES, and the day it was measured. On 2026-11-18 F5 disclosed two HTTP/2
defects in nginx -- CVE-2026-123007, a flow-control integer underflow giving an
unauthenticated remote attacker read and write access to worker memory (CVSS 4.0 9.2, public
proof of concept), and CVE-2026-123633, a use-after-free -- fixed in 1.30.7 (stable) and
1.31.9 (mainline). A sweep of the estate on 2026-11-21 found four repositories running an
affected nginx, in ten places, and nothing in the pack could say a word about any of them:

  allegro-it-services   nginx:1.30.6-alpine  x2 (the production and preview overlays)
  sourcetext.ai         nginx:1.27.5-alpine  x6 (four in docker-compose.override.yml, two Dockerfiles)
  prototypes            nginx:1.27-alpine    x1 (does not carry the pack at all)
  wappit.net            nginx:1.27-alpine    x1 (the same)

THE FIRST ROW IS THE ONE THAT MATTERS, and the others are each a different lesson. Nothing was
broken. `dependency-unpinned` asks whether a version names one release, and 1.30.6-alpine
does; the dependency gate (deps.py) asks whether a pin is BEHIND the newest release, and
1.30.6 WAS the newest stable there was -- so an exact, current, exploitable pin was correctly
silent everywhere. sourcetext.ai's 1.27.5-alpine shows why "behind" is not a substitute: that
verdict can be deferred with a dated reason, and nothing in it says the release is
exploitable. The last two are not a failure of this pack at all -- they do not carry it -- and
when they adopt it, `dependency-unpinned` refuses the floating tag, which is a true finding
about a different problem. "Behind" and "unsafe" are different questions, and the pack could
only ever ask the first.

WHY THIS IS NOT PART OF THE DEPENDENCY GATE. deps.py answers its question from the registry,
over the network, at the CI stage. This question is answered from a table the pack carries, so
it is decidable OFFLINE and belongs where `dependency-unpinned` already sits: at the commit
stage, refusing the pin as it is typed rather than reporting it after a push. It is the same
argument that module makes, for the same files, through the same reader.

ONE READER, SHARED WITH THE PIN RULE AND THE GATE. `declarations_in_file` is what decides
which files declare a version and what version each line declares, so this rule cannot
disagree with `dependency-unpinned` about what a compose file says. That is also where the
coverage comes from for free: `Dockerfile*` FROM lines, `docker-compose*.yml` and its
`.override.`/`.production.`/`.preview.` variants, `compose.yml`, workflow and `action.yml`
`image:` lines -- and, because the reader is ecosystem-agnostic, every NuGet, PyPI, npm and
Composer declaration too, should the next advisory be a package rather than an image.

WHY A VERSION FLOOR IS NOT ENOUGH, which is the whole reason this is a table of RANGES. Every
other floor in this pack is a single number: a release is below it or above it. That shape is
wrong here, because software with maintained branches patches backwards. nginx 1.30.7 carries
the fix and 1.31.0 does not, so "1.30.7 or newer" would pass eight exploitable mainline
releases, and "1.31.9 or newer" would fail the patched stable release the fix was published
in. Affected ranges are the only shape that can say both, and the upper bound of each range is
EXCLUSIVE and equal to the release that fixed it -- so the data says "everything from here up
to the fix", and the fix cannot be written down twice.

WHY THE TABLE IS KEYED ON THE IMAGE AND NOT ON THE NGINX CORE VERSION. Three images carry the
same nginx and need three different answers, which no version string can distinguish:

  nginx                        1.30.7 / 1.31.9 carry the fix; anything earlier in range does not.
  openresty/openresty          its newest release, 1.31.8.1, BUNDLES the vulnerable 1.31.8 core.
                               Upstream has published nothing patched, so a version comparison
                               alone would hand a repo a finding it cannot clear.
  jc21/nginx-proxy-manager     2.17.1 ships that same OpenResty 1.31.8.1 with the fixes
                               BACKPORTED -- the identical version string, not vulnerable.

So the product is the key and the version is the value, never the other way round, and the
OpenResty entry carries a `note` saying what a repo running it may actually do. See
docs/advisories.md for that decision in full.

`core_parts` is the other half of the OpenResty answer. An OpenResty version is its bundled
nginx core plus a build number (1.31.8.1 = core 1.31.8, build 1), so its entry declares that
the first three parts are the component the advisory is about and the ranges stay in nginx's
own numbering. That is not a convenience: it means the day OpenResty publishes 1.31.9.1 the
entry stops firing with no edit here, which is the only version of "maintained" that survives
contact with a table nobody is re-reading.

WHAT THIS RULE CANNOT SEE, said out loud because a security rule that looks total and is not
is worse than one whose limits are written down:

  a digest pin      `nginx@sha256:...` names exactly one image and nothing readable about its
                    version. It passes, with nothing proving it clears the advisory. There is
                    no offline answer, and failing every digest pin would be unactionable.
  a derived build   An entry covers the product it NAMES, plus mirrors of it. A vendor's own
                    build of the same source -- `nginxinc/nginx-unprivileged`, an ingress
                    image -- is a different product under a different name and is NOT judged
                    until it has its own entry, even though its tags follow nginx's numbers.
                    That is deliberate: the entry asserts which releases of a product carry
                    the fix, and the pack cannot assert that for a build whose patched tags
                    nobody here has verified. Nothing in the estate runs one today.
  an interpolation  `FROM ${REGISTRY}nginx:1.30.6` is skipped: the shared reader returns
                    nothing for a reference holding `$`, so the pin rule and the dependency
                    gate are blind to it too. One answer for three rules is worth more than a
                    fourth parser here; widening it belongs in that reader, for all three.
  a floating tag    `nginx:alpine`, `nginx:latest` resolve to whatever is current at build
                    time, which TODAY is patched -- so an advisory finding on one would be
                    false. `dependency-unpinned` already refuses them, estate-wide and never
                    baselined, which is the correct and sufficient finding. A partial tag whose
                    whole line is inside an affected range (`nginx:1.27-alpine`: every 1.27.x
                    is vulnerable) is judged here as well, because that one IS decidable.

NEVER BASELINED, and this is the sharpest case in the pack for it. A baseline entry defers
debt; a deferred remote-code-execution path with a public proof of concept is not debt, it is
a live vulnerability filed as accepted. It stays line-exemptable, which is the difference that
matters: an exemption states a reason a human can read and disagree with, the exemption report
names it on every run, and a baseline entry states nothing.

The prose half is claude/rules/infrastructure.md; the maintenance procedure is
docs/advisories.md.

Source of truth: engineering-standards/engineering_standards/standards_advisories.py
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from standards_advisory_ranges import (
    Version,
    constraint_window,
    contains,
    lowest_fix,
    overlaps,
    parse_version,
    prefix_window,
    spell,
)
from standards_core import Violation
from standards_deps_apk import apk_packages
from standards_deps_declared import DOCKER, Dependency, declarations_in_file
from standards_exemptions import line_exemption_reason
from standards_scope import DOCKERFILE_FILENAME

ADVISORY_RULE = "dependency-advisory"

# Alpine packages. NOT one of standards_deps_declared's ecosystems, and the module docstring
# of standards_deps_apk says why: only this rule judges them, and the shared reader's three
# consumers would all have had to be told not to.
APK = "apk"


@dataclass(frozen=True)
class Advisory:
    """One published advisory against one product: what it affects, and what fixed it."""

    identifier: str
    # `ecosystem:name`, exactly as `Dependency.key` spells it, so the table is matched against
    # the reader's own answer rather than against a second normalisation of an image reference.
    key: str
    # Half-open [first, before) ranges, inclusive of `first` and EXCLUSIVE of `before`, where
    # `before` IS the release that fixed that branch. One range per maintained branch.
    affected: tuple[tuple[Version, Version], ...]
    summary: str
    reference: str
    # How many leading parts are the affected COMPONENT's own version, when the product's
    # version embeds it (OpenResty 1.31.8.1 = nginx core 1.31.8 plus build 1). None: the
    # product's version is the one the ranges are written in.
    #
    # AN ENTRY WITH core_parts MUST CARRY A `note`, and the suite asserts it. The ranges are
    # then in the COMPONENT's numbering, so the default remedy -- "move the pin to 1.31.9" --
    # would name a release of nginx at a repo that runs OpenResty, and no such OpenResty tag
    # exists. Only the entry's own words can say what to move to.
    core_parts: Optional[int] = None
    # Per-advisory guidance the finding quotes, for a product whose own upstream has shipped
    # no patched release. Empty for the ordinary case, where "move to the fix" is the answer.
    note: str = ""


# The nginx core releases that carry the HTTP/2 fixes, as `before` bounds below: 1.30.7 on the
# 1.30.x stable branch and 1.31.9 on mainline. Named once, used by every entry that tracks this
# core, so a third image carrying nginx cannot be added with a different idea of the fix.
NGINX_STABLE_FIX: Version = (1, 30, 7)
NGINX_MAINLINE_FIX: Version = (1, 31, 9)


# standards: const-environment-literal exempt -- an advisory's citation, not an endpoint this
# software calls: it is quoted into the finding so a repo owner can check the claim, and it is
# the same address in every environment. Reading it from configuration would let a deployment
# change where its own security evidence points.
NGINX_ADVISORIES = "https://nginx.org/en/security_advisories.html"

# ---- the floor ------------------------------------------------------------------------------
#
# ADD THE NEXT ADVISORY HERE, AND NOWHERE ELSE. One entry per (advisory, product) pair: the two
# CVEs below are separate entries because their affected ranges differ, and a declaration that
# matches both reports once naming both. docs/advisories.md is the procedure.
ADVISORIES: tuple[Advisory, ...] = (
    Advisory(
        identifier="CVE-2026-123007",
        key=f"{DOCKER}:nginx",
        # Disclosed as 1.9.5-1.30.6 and 1.31.0-1.31.8. Written as the two branch ranges
        # because 1.30.7 sits numerically BETWEEN them and carries the fix.
        affected=(((1, 9, 5), NGINX_STABLE_FIX), ((1, 31, 0), NGINX_MAINLINE_FIX)),
        summary=(
            "an HTTP/2 flow-control integer underflow gives an unauthenticated remote attacker "
            "read and write access to worker process memory (CVSS 4.0 9.2, public proof of "
            "concept)"
        ),
        reference=NGINX_ADVISORIES,
    ),
    Advisory(
        identifier="CVE-2026-123633",
        key=f"{DOCKER}:nginx",
        # Disclosed as 1.19.7-1.31.8, split at the stable fix for the reason above.
        affected=(((1, 19, 7), NGINX_STABLE_FIX), ((1, 31, 0), NGINX_MAINLINE_FIX)),
        summary="an HTTP/2 use-after-free in the same request path",
        reference=NGINX_ADVISORIES,
    ),
    Advisory(
        identifier="CVE-2026-123007 / CVE-2026-123633 (nginx core)",
        key=f"{DOCKER}:openresty/openresty",
        # Judged on the bundled nginx core, so the ranges are nginx's. The lower bound is the
        # earlier of the two CVEs' bounds: any core at or above 1.9.5 and below its branch fix
        # is affected whoever bundles it.
        affected=(((1, 9, 5), NGINX_STABLE_FIX), ((1, 31, 0), NGINX_MAINLINE_FIX)),
        core_parts=3,
        summary="it bundles an nginx core with the HTTP/2 flow-control and use-after-free defects",
        reference=NGINX_ADVISORIES,
        note=(
            "OpenResty had published no patched release as of 2026-11-21 -- its newest, "
            "1.31.8.1, bundles the vulnerable 1.31.8 core -- so there may be no upstream "
            "version to move to. Either run an image that backports the fix "
            "(jc21/nginx-proxy-manager:2.17.1 ships this same 1.31.8.1 patched), or exempt "
            "this line with a reason naming the backporting image or mitigation and the date "
            "to revisit it. Do not baseline it: this rule is never grandfathered."
        ),
    ),
    Advisory(
        identifier="CVE-2026-123007 / CVE-2026-123633",
        key=f"{APK}:nginx",
        # The same nginx, installed as an Alpine package instead of run as an image, so the
        # same ranges in the same upstream numbering: `nginx=1.30.6-r0` is upstream 1.30.6 and
        # `-r0` is Alpine's rebuild counter, which the version reader already drops as a
        # suffix. No `core_parts` needed -- the leading parts ARE the upstream release.
        affected=(((1, 9, 5), NGINX_STABLE_FIX), ((1, 31, 0), NGINX_MAINLINE_FIX)),
        summary="it installs an nginx with the HTTP/2 flow-control and use-after-free defects",
        reference=NGINX_ADVISORIES,
        # A note, because the apk remedy is a FORM and not only a number. Verified with
        # `apk add --simulate` on Alpine 3.24.4: a branch repository keeps only the newest
        # build of each package, so an exact `-rN` pin fails with "unable to select packages"
        # on the first rebuild -- the form that looks strictest is the one that rots. Built
        # from NGINX_STABLE_FIX rather than written out, so lifting the floor lifts this too.
        note=(
            f"On Alpine, pin the upstream release and let the branch supply the rebuild: "
            f"`apk add nginx=~{spell(NGINX_STABLE_FIX)}`. Do NOT pin `=1.30.7-r0` -- a branch "
            f"keeps only the newest build of a package, so an exact `-rN` pin fails the build "
            f"with 'unable to select packages' as soon as Alpine rebuilds it. Do NOT use "
            f">= either: it accepts {spell((1, 31, 0))}-{spell((1, 31, 8))}, every one of them "
            f"vulnerable. If this branch carries no patched nginx, the base image is what has "
            f"to move."
        ),
    ),
    Advisory(
        identifier="CVE-2026-123007 / CVE-2026-123633 (nginx core)",
        key=f"{DOCKER}:jc21/nginx-proxy-manager",
        # Every release before 2.17.1 bundles an unpatched OpenResty, so the range opens at the
        # first release there is; 2.17.1 ships OpenResty 1.31.8.1 with the fixes backported,
        # which is why this product cannot be judged by its nginx core at all.
        affected=(((0,), (2, 17, 1)),),
        summary="it bundles an OpenResty whose nginx core has the HTTP/2 defects, unpatched",
        reference=NGINX_ADVISORIES,
    ),
)


def advisory_key(dependency: Dependency) -> str:
    """The product this declaration names, spelled the way the table above spells it.

    DOCKER ONLY, and deliberately not `standards_deps_declared.official_image`. That helper
    answers a different question -- how many numeric parts name one release of this product --
    and for it a mirror genuinely is not the vendor's image. Here a mirror of nginx IS nginx,
    and the version it serves is exploitable either way, so the registry host is dropped:
    `mirror.gcr.io/nginx` and `docker.io/library/nginx` both match `docker:nginx`.

    The first segment is a registry host only if it looks like one -- a dot, a port, or
    `localhost`, which is Docker's own resolution rule. So `myorg/nginx` stays `myorg/nginx`
    and does NOT inherit nginx's advisories: it is somebody else's build whose tag means
    whatever they chose, and inventing a finding for it is how a security rule gets exempted
    wholesale.
    """
    if dependency.ecosystem != DOCKER:
        return dependency.key
    name = dependency.name.lower()
    head, separator, tail = name.partition("/")
    if separator and ("." in head or ":" in head or head == "localhost"):
        name = tail
    return f"{DOCKER}:{name.removeprefix('library/')}"


def is_affected(version: Version, advisory: Advisory) -> bool:
    """Whether EVERY release `version` can name falls inside one of the advisory's ranges.

    Conservative in the direction that matters for a partial tag: `nginx:1.30` is not reported
    AS VULNERABLE, because 1.30.9 would be patched, while `nginx:1.27` is, because every 1.27.x
    is not. For an image tag that is the whole answer, because `dependency-unpinned` refuses the
    partial tag itself. For an apk constraint there is no such sibling rule, so `overlaps` asks
    the weaker question there -- see `_apk_findings`.

    `core_parts` is applied to the VERSION here, before the window is built. The reason it
    cannot be applied to the window afterwards is in `contains`.
    """
    if advisory.core_parts is not None:
        version = version[: advisory.core_parts]
    return contains(prefix_window(version), advisory.affected)


def fix_for(version: Version, advisories: list[Advisory]) -> Version | None:
    """The lowest fix at or above this version, across every advisory that matched."""
    return lowest_fix(version, tuple(window for advisory in advisories for window in advisory.affected))


def _remedy(version: Version, matched: list[Advisory]) -> str:
    """What to do about it: a product's own note where it has one, otherwise the fix to move to.

    The note WINS over naming a release, and that is the OpenResty decision in one line: for a
    product whose upstream has published nothing patched, "move to 1.31.9" names a version that
    does not exist, and a finding whose instruction cannot be followed is a finding that gets
    switched off. The note says what the repo may actually do instead.
    """
    notes = " ".join(dict.fromkeys(advisory.note for advisory in matched if advisory.note))
    if notes:
        return notes
    fix = fix_for(version, matched)
    if fix is None:
        return "Move the pin to a patched release and rebuild."
    # NEVER "or newer on this branch". `fix_for` deliberately crosses branches -- a 1.27.5 pin
    # is sent to 1.30.7 -- and reading that as a patch-level bump is the one way to follow this
    # instruction and still be vulnerable. When the fix is on another line, the finding says so.
    if fix[:2] != version[: len(fix[:2])]:
        return (
            f"Move the pin to {spell(fix)} or newer and rebuild. That is a move to the "
            f"{spell(fix[:2])} line, not a patch bump: nothing in {spell(version[:2])} carries "
            f"the fix."
        )
    return f"Move the pin to {spell(fix)} or newer and rebuild."


def _message(key: str, written: str, version: Version, matched: list[Advisory]) -> str:
    """One finding naming every advisory this pin matches, and the one thing to do about it.

    Takes the key and the constraint AS WRITTEN rather than a `Dependency`, because the apk
    reader yields its own record type -- see standards_deps_apk for why that is deliberate.
    """
    named = ", ".join(dict.fromkeys(advisory.identifier for advisory in matched))
    reasons = "; ".join(dict.fromkeys(advisory.summary for advisory in matched))
    return (
        f"{key} is pinned at `{written}`, named vulnerable by {named}: {reasons}. "
        f"{_remedy(version, matched)} Being CURRENT is not the same as being safe -- the "
        f"dependency gate passes whatever is the newest release there is, so it cannot refuse "
        f"this. See {matched[0].reference} and .claude/rules/infrastructure.md."
    )


def _unproven_message(key: str, written: str, matched: list[Advisory]) -> str:
    """The weaker finding: this install ADMITS a release the advisory names, without naming one.

    A separate sentence from `_message` rather than a softened version of it, because the two
    claims differ and overstating this one is how a rule gets exempted: `apk add nginx` is not
    vulnerable, it is UNDECIDED, and the repo is the only party that can decide it. The remedy
    is identical, which is what makes the finding fair -- one constraint clears both shapes.
    """
    named = ", ".join(dict.fromkeys(advisory.identifier for advisory in matched))
    lowest = min((before for advisory in matched for _, before in advisory.affected), default=None)
    return (
        f"{key} installs `{written}`, which is not shown to clear {named}. The constraint "
        f"admits releases inside the affected range"
        + (f" (anything below {spell(lowest)})" if lowest else "")
        + f", so what gets built depends on the branch rather than on this file -- and nothing "
        f"here records a decision. {_remedy((0,), matched)} A version this rule cannot compare "
        f"is not a pass: it is the question nobody answered. See {matched[0].reference} and "
        f".claude/rules/infrastructure.md."
    )


def matching_advisories(key: str, written: str) -> tuple[Version | None, list[Advisory]]:
    """The version a declaration names and every advisory that covers it.

    Separate from the check so the table can be interrogated without a file: the suite asks it
    directly for the branch cases, where building a compose fixture per version would hide
    which part was being proved.
    """
    version = parse_version(written)
    if version is None:
        return None, []
    return version, [advisory for advisory in ADVISORIES if advisory.key == key and is_affected(version, advisory)]


def _finding(path: Path, lines: list[str], line: int, key: str, written: str, number: str) -> Violation | None:
    """One declaration judged, or None when it is clean, unreadable or exempted.

    `written` is what the finding quotes back (`nginx=1.30.6-r0`); `number` is the part that
    holds a version (`1.30.6-r0`). They differ only for apk, where the constraint carries the
    package name and the operator, and quoting back only the digits would hide which form the
    repo used -- the form is half the remedy there.
    """
    version, matched = matching_advisories(key, number)
    if version is None or not matched:
        return None
    if line_exemption_reason(lines, line - 1, ADVISORY_RULE):
        return None
    return Violation(path=path, line=line, rule=ADVISORY_RULE, message=_message(key, written, version, matched))


def _apk_findings(path: Path, lines: list[str]) -> Iterable[Violation]:
    """The Alpine packages a Dockerfile installs into the image it ships.

    THE OBLIGATION IS TO SHOW THE INSTALL CLEARS THE ADVISORY, not merely to avoid naming a
    vulnerable release. An apk constraint has no sibling rule to catch what this one cannot
    decide -- `dependency-unpinned` deliberately does not read apk (docs/advisories.md) -- so
    silence here is the only answer a repo gets, and silence reads as approval. `node-support`
    sets the precedent: it reports `node:latest` because "cannot be shown to clear the floor"
    IS the finding.

    So three outcomes, from one window per constraint:

      wholly inside an affected range   `nginx=1.30.6-r0`   named vulnerable
      straddling a fix                  `nginx`, `nginx>=1.27.5`, `nginx=~1.30`   not shown to clear
      wholly outside every range        `nginx=~1.30.7`     clean

    THIS REPLACES AN EARLIER, NARROWER ANSWER, and the change is a different question rather
    than a reversal. Judged on "is it affected?", a floor had to be left alone: `>=1.27.5`
    reads as 1.27.5 and reporting it AS VULNERABLE would be false, since it installs whatever
    the branch carries. Judged on "does it clear?", the same floor fails -- it admits
    1.31.0-1.31.8 -- and the weaker message says exactly that instead of overstating it.

    ONLY PACKAGES THE TABLE HAS AN ENTRY FOR. This is not a rule about versionless installs:
    `apk add curl ca-certificates tzdata` is untouched, and that scope is enforced by the table
    rather than by a filter, so it widens only as the table does. Refusing every versionless
    apk line is `dependency-unpinned`'s subject, and the three reasons it does not take it are
    unchanged -- docs/advisories.md, "The three apk decisions".
    """
    if not DOCKERFILE_FILENAME.match(path.name):
        return
    for package in apk_packages("\n".join(lines)):
        key = f"{APK}:{package.name}"
        entries = [advisory for advisory in ADVISORIES if advisory.key == key]
        if not entries:
            continue
        window = constraint_window(package.operator, package.version)
        if window is None or line_exemption_reason(lines, package.line - 1, ADVISORY_RULE):
            continue
        inside = [advisory for advisory in entries if contains(window, advisory.affected)]
        straddling = [advisory for advisory in entries if overlaps(window, advisory.affected)]
        if inside:
            message = _message(key, package.constraint, window[0], inside)
        elif straddling:
            message = _unproven_message(key, package.constraint, straddling)
        else:
            continue
        yield Violation(path=path, line=package.line, rule=ADVISORY_RULE, message=message)


def check_advisories(path: Path, lines: list[str], repo_root: Path) -> Iterable[Violation]:
    """A finding for every declaration in this file pinned inside a published advisory's range.

    One finding per declaration, not per advisory: two CVEs disclosed together have one remedy,
    and reporting them twice is how a rule becomes something people exempt wholesale.
    """
    # The consequence is spelled out rather than named: a file this rule could not parse has
    # had NO version in it checked against any advisory, and the run still exits 0. That line
    # of stderr is the only thing separating a skip from a pass.
    skipped = f"its pinned versions were NOT checked against any advisory by {ADVISORY_RULE}"
    for dependency in declarations_in_file(path, lines, repo_root, skipped) or ():
        key = advisory_key(dependency)
        found = _finding(path, lines, dependency.line, key, dependency.version, dependency.version)
        if found is not None:
            yield found
    yield from _apk_findings(path, lines)
