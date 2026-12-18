"""Cases for the Alpine package reader and the advisory findings it feeds.

THE SHAPE THAT MATTERS MOST IS A NEGATIVE. `apk add nginx>=1.27.5` reads as version 1.27.5,
which IS inside an affected range, and reporting it would be a false finding on the one form a
careful repo might reasonably write -- the constraint resolves to whatever the branch carries,
which today is patched. A security rule earns its exemptions by being wrong; the floor case
below is what stops this one earning any.

The apk facts the judgements rest on were verified with `apk add --simulate` in
`php:8.5.13-fpm-alpine` (Alpine 3.24.4, apk-tools 3.0.9), whose branch offers exactly one
nginx, 1.30.7-r0. They are recorded in standards_deps_apk's `is_exact`.

Run: pytest test_standards_deps_apk.py
"""

from __future__ import annotations

import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from standards_advisories import ADVISORY_RULE, check_advisories
from standards_deps_apk import Package, apk_packages, is_exact, shipping_lines
from standards_deps_pinning import check_unpinned_dependencies
from standards_exemptions import MIN_EXEMPTION_REASON_LENGTH
from standards_selftest import run_module_tests

REASON = "nginx here serves a static site over HTTP/1.1 only; revisit when the branch rebuilds"
assert len(REASON) >= MIN_EXEMPTION_REASON_LENGTH, "fixture must clear the reason floor"

ALPINE = "FROM php:8.5.13-fpm-alpine"


@contextmanager
def dockerfile(*lines: str) -> Iterator[tuple[Path, Path, list[str]]]:
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        path = root / "Dockerfile"
        body = list(lines)
        path.write_text("\n".join(body), encoding="utf-8")
        yield root, path, body


def findings(*lines: str) -> list[str]:
    with dockerfile(*lines) as (root, path, body):
        return [violation.message for violation in check_advisories(path, body, root)]


def read(*lines: str) -> list[str]:
    return [package.constraint for package in apk_packages("\n".join(lines))]


# ---- the gap: a vulnerable exact pin that used to pass in silence ---------------------------


def test_a_vulnerable_exact_pin_is_reported() -> None:
    """The measured gap. Before the reader existed this was silent -- not merely unjudged but
    judged clean, which is the worst answer a security rule can give."""
    found = findings(ALPINE, "RUN apk add --no-cache nginx=1.30.6-r0")
    assert len(found) == 1
    assert "nginx=1.30.6-r0" in found[0]


def test_the_finding_names_the_form_and_not_only_the_version() -> None:
    """On Alpine the remedy is a FORM: an exact `-rN` pin fails the build on the first rebuild,
    so naming 1.30.7 without naming `=~` would send a repo straight into that."""
    found = findings(ALPINE, "RUN apk add nginx=1.30.6-r0")
    assert "`apk add nginx=~1.30.7`" in found[0]
    assert "unable to select packages" in found[0], "the reason not to pin -rN must be stated"


def test_an_older_vulnerable_pin_is_reported() -> None:
    found = findings(ALPINE, "RUN apk add nginx=1.27.5-r0")
    assert len(found) == 1


# ---- the constraint forms -------------------------------------------------------------------


def test_the_fuzzy_pin_on_a_patched_release_is_silent() -> None:
    """`=~1.30.7` is the form a repo SHOULD use: one upstream release, immune to rebuilds."""
    assert not findings(ALPINE, 'RUN apk add --no-cache "nginx=~1.30.7" supervisor')


def test_a_fuzzy_pin_on_a_vulnerable_release_is_reported() -> None:
    assert len(findings(ALPINE, 'RUN apk add "nginx=~1.30.6"')) == 1


def test_a_versionless_install_is_not_shown_to_clear_the_advisory() -> None:
    """The other half of the gap. `apk add nginx` is not vulnerable -- it is UNDECIDED, and the
    repo is the only party that can decide it. Silence here would be the floor's own answer
    read as approval, and `allegroit-dk` and `jacks_corner` could regress to this shape
    tomorrow with everything green."""
    found = findings(ALPINE, "RUN apk add --no-cache nginx supervisor")
    assert len(found) == 1
    assert "not shown to clear" in found[0]
    assert "named vulnerable" not in found[0], "an undecided install must not be called vulnerable"


def test_the_unproven_finding_names_a_remedy_that_clears_both_shapes() -> None:
    """What makes the weaker finding fair: one constraint answers it and the pinned case alike,
    and where the branch has no patched nginx it says the base image is what moves."""
    found = findings(ALPINE, "RUN apk add nginx")
    assert "`apk add nginx=~1.30.7`" in found[0]
    assert "the base image is what has to move" in found[0]


def test_a_floor_is_not_shown_to_clear_either() -> None:
    """Judged on "is it affected?" a floor had to be left alone: reporting `>=1.27.5` AS
    VULNERABLE would be false. Judged on "does it clear?" it fails, because it admits
    1.31.0-1.31.8 -- a different question, not a reversal, and the weaker wording is what
    keeps that honest."""
    for constraint in ("nginx>=1.27.5", "nginx>1.27.5", "nginx>=1.30.7"):
        found = findings(ALPINE, f"RUN apk add {constraint}")
        assert len(found) == 1, constraint
        assert "not shown to clear" in found[0], constraint


def test_a_fuzzy_pin_on_a_whole_line_is_not_shown_to_clear() -> None:
    """`=~1.30` straddles the 1.30.7 fix: it admits 1.30.6 as readily as 1.30.9. The image-tag
    sibling `nginx:1.30` stays silent because `dependency-unpinned` refuses the tag itself;
    apk has no such sibling, which is the whole reason this rule asks the weaker question."""
    found = findings(ALPINE, 'RUN apk add "nginx=~1.30"')
    assert len(found) == 1 and "not shown to clear" in found[0]


def test_only_a_package_the_table_knows_is_judged() -> None:
    """The scope, enforced by the table rather than by a filter. This is NOT a rule about
    versionless installs -- that is `dependency-unpinned`'s subject, and the three reasons it
    does not take it are unchanged."""
    assert not findings(ALPINE, "RUN apk add --no-cache curl ca-certificates tzdata supervisor")


def test_is_exact_answers_per_form() -> None:
    """The twist worth pinning: the form a repo SHOULD use is the one that is not exact."""
    assert is_exact(Package("nginx", "=", "1.30.7-r0", 1))
    assert not is_exact(Package("nginx", "=~", "1.30.7", 1))
    assert not is_exact(Package("nginx", ">=", "1.30.7", 1))
    assert not is_exact(Package("nginx", "", "", 1))


# ---- the shell shapes -----------------------------------------------------------------------


def test_several_packages_on_one_line_are_read_separately() -> None:
    assert read(ALPINE, "RUN apk add --no-cache curl nginx=1.30.6-r0 supervisor") == [
        "curl",
        "nginx=1.30.6-r0",
        "supervisor",
    ]


def test_a_continuation_keeps_each_packages_own_physical_line() -> None:
    """Six continued lines are six different places to go and fix, so the finding may not
    collapse them onto the RUN."""
    lines = (ALPINE, "RUN apk add --no-cache \\", "      curl \\", "      nginx=1.30.6-r0 \\", "      supervisor")
    packages = {package.constraint: package.line for package in apk_packages("\n".join(lines))}
    assert packages == {"curl": 3, "nginx=1.30.6-r0": 4, "supervisor": 5}
    assert len(findings(*lines)) == 1


def test_a_chained_command_does_not_leak_its_words_as_packages() -> None:
    """`&& echo done` must not read `echo` and `done` as two Alpine packages."""
    assert read(ALPINE, "RUN apk add nginx=1.30.6-r0 && echo done") == ["nginx=1.30.6-r0"]


def test_apk_del_before_an_add_is_not_read_as_an_add() -> None:
    assert read(ALPINE, "RUN apk del nginx=1.30.6-r0 && apk add curl") == ["curl"]


def test_a_virtual_build_group_is_not_a_package() -> None:
    """`--virtual .build-deps` loses the flag by its dash and the group by its leading dot."""
    assert read(ALPINE, "RUN apk add --no-cache --virtual .build-deps gcc musl-dev") == ["gcc", "musl-dev"]


def test_an_interpolated_version_is_skipped() -> None:
    """The value is decided somewhere this module is not looking, and guessing is how a floor
    invents findings. The same shape `split_image` already declines."""
    assert not read(ALPINE, "ARG V=1.30.6-r0", "RUN apk add nginx=${V}")
    assert not findings(ALPINE, "ARG V=1.30.6-r0", "RUN apk add nginx=${V}")


def test_a_trailing_shell_comment_is_not_a_package() -> None:
    assert read(ALPINE, "RUN apk add nginx=1.30.6-r0  # pinned deliberately") == ["nginx=1.30.6-r0"]


def test_a_full_line_comment_is_ignored() -> None:
    assert not read(ALPINE, "# RUN apk add nginx=1.30.6-r0")


# ---- which stages ship ----------------------------------------------------------------------


def test_a_discarded_build_stage_is_not_judged() -> None:
    """A package installed in a stage nothing copies from is not in the image, so a finding
    there would be about software nobody runs -- container-root-user's reasoning."""
    assert not findings(
        "FROM alpine:3.24.4 AS builder",
        "RUN apk add --no-cache nginx=1.30.6-r0",
        "FROM alpine:3.24.4",
        "RUN apk add --no-cache ca-certificates",
    )


def test_a_final_stage_that_derives_from_a_build_stage_is_judged() -> None:
    """One step further than container-root-user goes: the final stage may BE an earlier one,
    and `FROM builder` ships everything builder installed."""
    found = findings(
        "FROM alpine:3.24.4 AS builder",
        "RUN apk add --no-cache nginx=1.30.6-r0",
        "FROM builder",
        "RUN apk add --no-cache ca-certificates",
    )
    assert len(found) == 1


def test_a_dockerfile_with_no_from_reads_every_line() -> None:
    """Going silent on a shape it cannot parse is the failure this pack treats as worse than a
    false finding, so a fragment is read rather than skipped."""
    assert shipping_lines("RUN apk add nginx=1.30.6-r0") == {0}


# ---- the exemption, and the boundaries of the decision ---------------------------------------


def test_a_line_exemption_with_a_reason_silences_it() -> None:
    assert not findings(
        ALPINE,
        f"# standards: {ADVISORY_RULE} exempt -- {REASON}",
        "RUN apk add --no-cache nginx=1.30.6-r0",
    )


def test_the_pin_rule_does_not_judge_apk_packages() -> None:
    """Decision 2, asserted rather than left to a comment. `dependency-unpinned` is in
    NEVER_BASELINED, so pointing it at apk would turn every `apk add curl` in the estate red
    at once with no baseline available. It stays out by CONSTRUCTION -- the apk reader is not
    in the shared `declarations_in_file` -- and this is the test that notices if that changes.
    """
    with dockerfile(ALPINE, "RUN apk add --no-cache nginx curl supervisor") as (root, path, body):
        rules = {violation.rule for violation in check_unpinned_dependencies(path, body, root)}
    assert rules == set(), f"apk must reach no pinning rule, got {rules}"


def test_only_a_dockerfile_is_read_for_apk() -> None:
    """A compose file quoting a `RUN apk add` in a comment or a build arg is not a Dockerfile,
    and reading one would judge a string that installs nothing."""
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        path = root / "docker-compose.yml"
        body = ["services:", "  web:", "    command: apk add nginx=1.30.6-r0"]
        path.write_text("\n".join(body), encoding="utf-8")
        assert not [v for v in check_advisories(path, body, root) if v.rule == ADVISORY_RULE]


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "apk reader and advisory cases"))
