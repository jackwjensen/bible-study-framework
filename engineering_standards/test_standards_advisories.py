"""Cases for the advisory floor in standards_advisories.py.

BOTH HALVES, as docs/changing-a-rule.md requires. The positives are synthetic, because the
estate's four vulnerable pins are the thing this rule exists to have caught and a fixture is
the only way to keep them provable after they are fixed. The negative half runs the rule over
every file in this package directory, which is real source carrying real pinned dependencies
-- a regex that has never stayed quiet is as untrustworthy as one that has never fired.

THE BRANCH CASES ARE THE POINT. A single-number floor would pass eight exploitable mainline
releases (1.31.0-1.31.8 are all above the 1.30.7 stable fix) or fail the patched stable
release itself. Every test below that names two versions is pinning one half of that split.

Run: pytest test_standards_advisories.py
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from standards_advisories import (
    ADVISORIES,
    ADVISORY_RULE,
    check_advisories,
    is_affected,
    matching_advisories,
    parse_version,
)
from standards_config import CheckConfig
from standards_deps_declared import DOCKER
from standards_dispatch_files import non_source_rules
from standards_exemption_scope import LINE_SCOPED_TAGS
from standards_exemptions import MIN_EXEMPTION_REASON_LENGTH
from standards_selftest import run_module_tests
from standards_versions import RUNTIME_BASELINE

PACKAGE_DIRECTORY = Path(__file__).resolve().parent
SCANNER = PACKAGE_DIRECTORY / "check-source-limits.py"

REASON = "proxy terminates HTTP/2 upstream only; revisit when OpenResty ships a patched core"
assert len(REASON) >= MIN_EXEMPTION_REASON_LENGTH, "fixture must clear the reason floor"

SHRUG = "known, it is ok"
assert len(SHRUG) < MIN_EXEMPTION_REASON_LENGTH, "fixture must sit under the reason floor"


@contextmanager
def file_named(name: str, *lines: str) -> Iterator[tuple[Path, Path, list[str]]]:
    """A throwaway repo root holding one file with the given body."""
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        body = list(lines)
        path.write_text("\n".join(body), encoding="utf-8")
        yield root, path, body


def findings(name: str, *lines: str) -> list[str]:
    with file_named(name, *lines) as (root, path, body):
        return [violation.message for violation in check_advisories(path, body, root)]


def compose_findings(*lines: str) -> list[str]:
    return findings("docker-compose.yml", "services:", *lines)


def service(name: str, image: str) -> tuple[str, ...]:
    return (f"  {name}:", f"    container_name: app-{name}", f"    image: {image}")


# ---- positives: a pinned release inside an affected range -----------------------------------


def test_the_current_stable_release_that_was_still_vulnerable_is_reported() -> None:
    """allegro-it-services' pin. 1.30.6 was the NEWEST stable when the advisory landed, so the
    dependency gate was green and correct -- which is the entire gap this rule closes."""
    found = compose_findings(*service("web", "nginx:1.30.6-alpine"))
    assert len(found) == 1
    assert "1.30.6-alpine" in found[0]
    assert "1.30.7" in found[0], "the finding must name the release that carries the fix"


def test_an_older_stable_pin_is_sent_to_the_stable_fix() -> None:
    """sourcetext.ai's pin, in all six of its sites. 1.27.5 is below both branch fixes, so the
    remedy is the lower one -- naming 1.31.9 would push a stable deployment onto mainline."""
    found = compose_findings(*service("site", "nginx:1.27.5-alpine"))
    assert len(found) == 1
    assert "1.30.7" in found[0] and "1.31.9" not in found[0]


def test_a_cross_branch_fix_says_it_is_not_a_patch_bump() -> None:
    """Found in review. `fix_for` deliberately crosses branches -- 1.27.5 is sent to 1.30.7 --
    and the message used to say "or newer on this branch", which reads as a patch-level bump.
    Following that instruction and staying vulnerable is the one failure a remedy must not
    allow, so the finding now names the line it is moving to."""
    found = compose_findings(*service("site", "nginx:1.27.5-alpine"))
    assert len(found) == 1
    assert "1.30 line" in found[0] and "not a patch bump" in found[0]
    assert "nothing in 1.27 carries the fix" in found[0]


def test_a_same_branch_fix_does_not_claim_a_line_change() -> None:
    """The other half: 1.30.6 to 1.30.7 IS a patch bump, and saying otherwise would be noise."""
    found = compose_findings(*service("web", "nginx:1.30.6-alpine"))
    assert len(found) == 1
    assert "not a patch bump" not in found[0]


def test_the_finding_does_not_claim_the_gate_would_have_caught_this_pin() -> None:
    """Also from review: the message once said this pin "clears the dependency gate whenever
    nothing newer has shipped", which is untrue of `nginx:1.27-alpine` -- the gate does refuse
    that one, as unpinned. The sentence now describes the gate, not the pin."""
    found = compose_findings(*service("web", "nginx:1.27-alpine"))
    assert len(found) == 1
    assert "the dependency gate passes whatever is the newest release there is" in found[0]


def test_a_mainline_release_above_the_stable_fix_is_still_reported() -> None:
    """The case a single-number floor gets wrong: 1.31.8 is NEWER than the 1.30.7 stable fix
    and is one of the eight exploitable mainline releases."""
    found = compose_findings(*service("web", "nginx:1.31.8"))
    assert len(found) == 1
    assert "1.31.9" in found[0], "a mainline pin is sent to the mainline fix, not the stable one"


def test_a_partial_tag_whose_whole_line_is_affected_is_reported() -> None:
    """prototypes and wappit.net both pinned this. Every 1.27.x is vulnerable, so the tag is
    decidable even though it names no release -- and the running container turned out not to be
    the version the tag implied, which is why reporting it matters."""
    found = compose_findings(*service("web", "nginx:1.27-alpine"))
    assert len(found) == 1


def test_two_advisories_matching_one_pin_report_once() -> None:
    """Both CVEs cover 1.30.6 and both are fixed by the same release. Reporting twice is how a
    rule becomes something people exempt wholesale."""
    found = compose_findings(*service("web", "nginx:1.30.6"))
    assert len(found) == 1
    assert "CVE-2026-123007" in found[0] and "CVE-2026-123633" in found[0]


def test_a_mirrored_official_image_is_judged() -> None:
    """A mirror of nginx IS nginx, and serves the same exploitable binary."""
    for reference in ("docker.io/library/nginx:1.30.6", "mirror.gcr.io/nginx:1.30.6-alpine"):
        assert compose_findings(*service("web", reference)), reference


# ---- positives: the other declaration sites -------------------------------------------------


def test_a_dockerfile_from_line_is_read() -> None:
    found = findings("Dockerfile", "FROM nginx:1.30.6-alpine AS web", "RUN true")
    assert len(found) == 1


def test_a_compose_override_file_is_read() -> None:
    """Four of sourcetext.ai's six sites were in docker-compose.override.yml -- a filename
    nothing would reach if the rule were wired to `docker-compose.yml` alone."""
    found = findings(
        "docker-compose.override.yml",
        "services:",
        *service("one", "nginx:1.27.5-alpine"),
        *service("two", "nginx:1.27.5-alpine"),
        *service("three", "nginx:1.27.5-alpine"),
        *service("four", "nginx:1.27.5-alpine"),
    )
    assert len(found) == 4


def test_a_production_overlay_is_read() -> None:
    assert findings("docker-compose.production.yml", "services:", *service("web", "nginx:1.30.6-alpine"))


def test_a_workflow_image_is_read() -> None:
    found = findings(
        ".github/workflows/deploy.yml",
        "jobs:",
        "  check:",
        "    runs-on: ubuntu-26.04",
        "    container:",
        "      image: nginx:1.30.6-alpine",
    )
    assert len(found) == 1


# ---- negatives: a patched release, and a version the rule must not judge --------------------


def test_the_patched_stable_release_is_silent() -> None:
    assert not compose_findings(*service("web", "nginx:1.30.7-alpine"))


def test_the_patched_mainline_release_is_silent() -> None:
    assert not compose_findings(*service("web", "nginx:1.31.9"))


def test_a_release_below_the_affected_range_is_silent() -> None:
    """1.9.4 predates the defect. A floor that fired on "old" would be a different rule."""
    assert not compose_findings(*service("web", "nginx:1.9.4"))


def test_a_partial_tag_that_could_resolve_to_a_fix_is_left_alone() -> None:
    """`nginx:1.30` can resolve to 1.30.9, which is patched, so this rule has nothing certain
    to say. `dependency-unpinned` refuses the tag itself -- see the dispatcher case below."""
    assert not compose_findings(*service("web", "nginx:1.30-alpine"))


def test_a_floating_tag_is_not_this_rules_finding() -> None:
    """`nginx:alpine` resolves to whatever is current, which TODAY is patched, so an advisory
    finding on it would be false."""
    for tag in ("nginx:alpine", "nginx:latest"):
        assert not compose_findings(*service("web", tag)), tag


def test_a_digest_pin_is_not_judged() -> None:
    """A digest names one image and nothing readable about its version. Documented as a limit
    in the module rather than guessed at here."""
    assert not compose_findings(*service("web", "nginx@sha256:" + "a" * 64))


def test_a_third_party_image_merely_named_nginx_is_not_judged() -> None:
    """`myorg/nginx` is somebody else's build whose tag means whatever they chose. Inventing a
    finding for it is how a security rule gets switched off."""
    assert not compose_findings(*service("web", "myorg/nginx:1.20.1"))


def test_an_unrelated_image_is_silent() -> None:
    assert not compose_findings(*service("cache", "redis:7.4.1-alpine"), *service("db", "mysql:8.4.3"))


# ---- OpenResty: a version string alone cannot decide it -------------------------------------


def test_openresty_is_judged_on_its_bundled_nginx_core() -> None:
    """1.31.8.1 is core 1.31.8 plus a build number, and that core is exploitable."""
    found = compose_findings(*service("proxy", "openresty/openresty:1.31.8.1-alpine"))
    assert len(found) == 1
    assert "openresty" in found[0]


def test_openresty_names_a_remedy_it_can_actually_follow() -> None:
    """Upstream published nothing patched, so "move to 1.31.9" would name a release that does
    not exist -- and a finding whose instruction cannot be followed gets switched off. The
    entry's note replaces it with the two things a repo may really do."""
    found = compose_findings(*service("proxy", "openresty/openresty:1.31.8.1"))
    assert len(found) == 1
    assert "Move the pin to" not in found[0]
    assert "jc21/nginx-proxy-manager:2.17.1" in found[0], "the backporting image must be named"
    assert "exempt this line" in found[0], "the hatch must be named, with its reason requirement"


def test_a_patched_openresty_core_will_pass_with_no_table_edit() -> None:
    """The whole value of judging the core: the day OpenResty ships 1.31.9.1 this entry stops
    firing by itself. A table that needed editing for that would not be maintained."""
    assert not compose_findings(*service("proxy", "openresty/openresty:1.31.9.1-alpine"))


def test_the_same_version_string_decides_differently_per_image() -> None:
    """jc21/nginx-proxy-manager:2.17.1 ships that same OpenResty 1.31.8.1 with the fixes
    backported. Keyed on the core version, this pair is indistinguishable; keyed on the
    product, each gets the right answer."""
    assert compose_findings(*service("npm", "jc21/nginx-proxy-manager:2.12.6"))
    assert not compose_findings(*service("npm", "jc21/nginx-proxy-manager:2.17.1"))
    assert not compose_findings(*service("npm", "jc21/nginx-proxy-manager:2.18.0"))


# ---- the exemption, and its reason floor ----------------------------------------------------


def test_a_line_exemption_with_a_reason_silences_it() -> None:
    assert not compose_findings(
        "  proxy:",
        "    container_name: app-proxy",
        f"    # standards: {ADVISORY_RULE} exempt -- {REASON}",
        "    image: openresty/openresty:1.31.8.1-alpine",
    )


def test_a_reason_under_the_floor_does_not() -> None:
    """The reason floor is the only thing separating a decision from a suppression."""
    assert compose_findings(
        "  proxy:",
        "    container_name: app-proxy",
        f"    # standards: {ADVISORY_RULE} exempt -- {SHRUG}",
        "    image: openresty/openresty:1.31.8.1-alpine",
    )


def test_an_exemption_does_not_carry_to_the_service_beside_it() -> None:
    """Line-scoped on purpose: one compose file holds the legitimate exception AND the pins
    that must still be judged. A header marker would excuse the whole stack."""
    found = compose_findings(
        "  proxy:",
        "    container_name: app-proxy",
        f"    # standards: {ADVISORY_RULE} exempt -- {REASON}",
        "    image: openresty/openresty:1.31.8.1-alpine",
        *service("web", "nginx:1.30.6-alpine"),
    )
    assert len(found) == 1
    assert "nginx" in found[0] and "openresty" not in found[0]


def test_the_exemption_tag_is_registered_at_line_scope() -> None:
    """Without this the pack reports the rule's own working markers as dead -- see
    standards_exemption_scope.py."""
    assert ADVISORY_RULE in LINE_SCOPED_TAGS


# ---- the dispatcher, and the ratchet --------------------------------------------------------


def test_the_rule_is_reached_through_the_dispatcher() -> None:
    """Asked through `non_source_rules`, not by calling the rule: a correct rule that is never
    reached is indistinguishable from one that passes, and this pack has shipped that."""
    for name, lines in (
        ("docker-compose.yml", ("services:", *service("web", "nginx:1.30.6-alpine"))),
        ("Dockerfile", ("FROM nginx:1.30.6-alpine", "USER app")),
        (".github/workflows/ci.yml", ("jobs:", "  a:", "    container:", "      image: nginx:1.30.6")),
    ):
        with file_named(name, *lines) as (root, path, body):
            rules = {violation.rule for violation in non_source_rules(path, body, CheckConfig(), root) or ()}
        assert ADVISORY_RULE in rules, name


def test_a_floating_tag_still_fails_the_dispatcher_on_the_pin_rule() -> None:
    """The "or at minimum be reported" half of the requirement: `nginx:alpine` is refused, by
    the rule whose question it actually answers."""
    with file_named("docker-compose.yml", "services:", *service("web", "nginx:alpine")) as (root, path, body):
        rules = {violation.rule for violation in non_source_rules(path, body, CheckConfig(), root) or ()}
    assert "dependency-unpinned" in rules
    assert ADVISORY_RULE not in rules


def test_the_advisory_rule_is_never_baselineable() -> None:
    driver_specification = importlib.util.spec_from_file_location("driver", SCANNER)
    driver = importlib.util.module_from_spec(driver_specification)
    driver_specification.loader.exec_module(driver)
    assert ADVISORY_RULE in driver.NEVER_BASELINED


def _adopting_repo(root: Path) -> None:
    """A repo in the state /apply-standards meets: a vulnerable pin and no baseline yet."""
    (root / ".gitignore").write_text(".env*\n", encoding="utf-8")
    (root / "docker-compose.yml").write_text(
        "\n".join(("services:", *service("web", "nginx:1.30.6-alpine"))) + "\n",
        encoding="utf-8",
    )


def _scan(root: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCANNER), "--root", str(root), *extra],
        capture_output=True,
        text=True,
        check=False,
    )


def test_adoption_does_not_grandfather_a_vulnerable_pin(tmp_path: Path) -> None:
    """Both halves of the ratchet, because excluding a rule from the WRITER is pointless if the
    CHECKER then passes. A repo adopting the pack grandfathers its unrelated debt and is still
    told about this one -- which is the only outcome that makes the rule worth having."""
    _adopting_repo(tmp_path)

    written = _scan(tmp_path, "--write-baseline", "--baseline-consent")
    assert written.returncode == 0, written.stdout + written.stderr
    recorded = json.loads((tmp_path / ".standards-baseline.json").read_text(encoding="utf-8"))
    assert ADVISORY_RULE not in json.dumps(recorded)

    check = _scan(tmp_path)
    assert check.returncode != 0, "a baselined repo must still fail on a published advisory"
    assert ADVISORY_RULE in check.stdout


# ---- the half synthetic cases cannot do -----------------------------------------------------


def test_the_rule_is_quiet_on_this_packs_own_sources() -> None:
    """Real files, real pinned dependencies (`requirements.txt` among them). A rule that has
    only ever been shown to fire is indistinguishable from one that fires on everything.

    PACKAGE_DIRECTORY, never `parents[1]`: every file here ships to every consumer, whose CI
    runs `pytest engineering_standards/`, where a walk from the parent is the CONSUMER's tree.
    """
    noisy: list[str] = []
    for path in sorted(PACKAGE_DIRECTORY.iterdir()):
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        noisy += [f"{path.name}:{found.line}" for found in check_advisories(path, lines, PACKAGE_DIRECTORY)]
    assert not noisy, f"the advisory rule fired on the pack's own files: {noisy}"


def test_every_table_entry_is_reachable_and_well_formed() -> None:
    """A range whose bounds are the wrong way round, or a fix that is itself inside the range,
    would make an entry silently unmatchable -- the shape nothing else here could notice."""
    for advisory in ADVISORIES:
        assert advisory.affected, f"{advisory.key} declares no affected range"
        for first, before in advisory.affected:
            assert first < before, f"{advisory.key}: {first} is not below {before}"
            assert is_affected(first, advisory), f"{advisory.key}: its own lower bound {first} does not match"
            assert not is_affected(before, advisory), f"{advisory.key}: the fix {before} is inside the range"
        assert advisory.key.count(":") == 1, f"{advisory.key} is not an ecosystem:name key"
        assert advisory.identifier and advisory.summary and advisory.reference
        # An entry judged on an embedded component's version cannot use the default remedy:
        # it would name a release of the component at a repo that runs the product.
        assert not advisory.core_parts or advisory.note, f"{advisory.key}: core_parts needs a note"


def test_no_runtime_baseline_is_a_release_this_table_refuses() -> None:
    """The pack must not record, as the estate's normal, a release it refuses on sight.

    MEASURED, NOT HYPOTHETICAL. `RUNTIME_BASELINE["nginx"]` read `1.27-alpine` until
    2026-11-21, by which date every 1.27.x was inside CVE-2026-123007's range -- so the pack
    simultaneously refused that pin in a consumer's Dockerfile and named it as what production
    runs. Nothing caught it because no rule reads the dict: tier 3 is a record, enforced by
    nothing, deliberately (see standards_versions.py's tier docstring). That is exactly why it
    needs an assertion instead of a reader -- an unenforced number is still read by people, and
    `/apply-standards` quotes it at whoever is upgrading a repo.

    The check runs over the WHOLE dict, not just nginx, so the day an advisory names `node` or
    `python` the baseline is held to it with no edit here. A tier entry that is not a container
    image parses to no version, which `matching_advisories` answers with no advisories -- so
    `net10.0` and `8.5` pass by being unreadable rather than by being special-cased.
    """
    for product, written in RUNTIME_BASELINE.items():
        _, matched = matching_advisories(f"{DOCKER}:{product}", written)
        assert not matched, (
            f"RUNTIME_BASELINE['{product}'] is {written}, which "
            f"{', '.join(advisory.identifier for advisory in matched)} names as affected"
        )


def test_a_version_naming_no_number_is_read_as_none() -> None:
    assert parse_version("alpine") is None
    assert parse_version("latest") is None
    assert parse_version("1.30.6-alpine") == (1, 30, 6)
    assert parse_version("v2.17.1") == (2, 17, 1)
    assert parse_version("1.31.8.1-alpine-fat") == (1, 31, 8, 1)


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "advisory floor cases"))
