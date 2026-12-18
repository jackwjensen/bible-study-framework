"""Cases for GitLab CI: deploy-gate in GitLab's semantics, and ci-missing (2026-12-18).

THE CASE THAT FORCED IT. A vendor's GitLab project had run zero pipelines: no `.gitlab-ci.yml`
in the clone, and `deploy-gate` read only `.github/workflows/`, so neither the missing pipeline
nor an ungated one could ever be reported. The deploy-gate cases follow GitLab's own rules --
stages ARE a gate, `needs:` replaces the stage gate, and `needs: []` removes it.

Run: python test_standards_gitlab.py   (or pytest)
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from standards_core import CheckConfig  # noqa: E402
from standards_dispatch import check_source_file  # noqa: E402
from standards_gitlab import (  # noqa: E402
    CI_MISSING_RULE,
    DEPLOY_GATE_RULE,
    check_ci_present,
    check_gitlab_deploy_gate,
    parse_pipeline,
)
from standards_selftest import run_module_tests  # noqa: E402

CI = Path(".gitlab-ci.yml")
CONFIG = CheckConfig()


def gate(*lines: str) -> list[tuple[int, str]]:
    return [(v.line, v.message) for v in check_gitlab_deploy_gate(CI, list(lines))]


# ---- deploy-gate, GitLab dialect ---------------------------------------------------------------


def test_a_deploy_after_a_test_stage_is_gated_by_the_stage_order() -> None:
    assert not gate(
        "stages: [test, deploy]",
        "check:",
        "  stage: test",
        "  script: [make test]",
        "deploy:",
        "  stage: deploy",
        "  script: [make deploy]",
    )


def test_needs_empty_is_an_ungated_deploy() -> None:
    found = gate("check:", "  stage: test", "deploy:", "  stage: deploy", "  needs: []")
    assert found and found[0][0] == 3 and "needs: []" in found[0][1]


def test_a_lone_deploy_job_is_ungated() -> None:
    assert gate("deploy-production:", "  stage: deploy", "  script:", "    - ./deploy.sh")


def test_a_deploy_needing_a_check_is_gated_even_in_the_first_stage() -> None:
    """`needs:` replaces the stage gate. (The `check` job sits in a deploy stage itself, so it
    is reported on its own line 3 -- the assertion is about the deploy job at line 5.)"""
    found = gate(
        "stages:", "- deploy", "check:", "  stage: deploy", "deploy:", "  stage: deploy", "  needs:", "  - check"
    )
    assert [line for line, _ in found] == [3]


def test_a_deploy_stage_job_with_another_name_is_still_a_deploy() -> None:
    assert gate("stages: [deploy]", "ship:", "  stage: deploy")


def test_extends_carries_needs_from_a_template() -> None:
    assert gate(
        ".deploy:", "  needs: []", "check:", "  stage: test", "deploy:", "  extends: .deploy", "  stage: deploy"
    )


def test_an_include_hides_stages_so_only_needs_empty_is_reported() -> None:
    assert not gate("include:", "  - local: ci/checks.yml", "deploy:", "  stage: deploy")
    assert gate("include:", "  - local: ci/checks.yml", "deploy:", "  stage: deploy", "  needs: []")


def test_quoted_job_names_and_column_zero_sequences_parse() -> None:
    stages, jobs, _ = parse_pipeline(["stages:", "- build", "- deploy", '"deploy:prod":', "  stage: deploy"])
    assert stages == ["build", "deploy"]
    assert jobs["deploy:prod"].stage == "deploy"


def test_the_dispatcher_reaches_the_gitlab_dialect() -> None:
    with tempfile.TemporaryDirectory() as tree:
        root = Path(tree)
        path = root / ".gitlab-ci.yml"
        lines = ["deploy:", "  stage: deploy", "  needs: []"]
        assert DEPLOY_GATE_RULE in {v.rule for v in check_source_file(path, lines, CONFIG, {}, root)}


# ---- ci-missing --------------------------------------------------------------------------------


def _repo(tree: str, remote: str, *files: str) -> Path:
    repo = Path(tree) / "repo"
    repo.mkdir()
    env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
    if remote:
        subprocess.run(["git", "remote", "add", "origin", remote], cwd=repo, env=env, check=True)
    for name in files:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text("x\n", encoding="utf-8")
    return repo


def test_a_gitlab_remote_without_a_pipeline_is_reported() -> None:
    with tempfile.TemporaryDirectory() as tree:
        found = list(check_ci_present(_repo(tree, "git@gitlab.com:vendor/app.git"), CONFIG))
        assert [v.rule for v in found] == [CI_MISSING_RULE]


def test_github_workflows_on_a_gitlab_remote_are_named_as_never_running() -> None:
    with tempfile.TemporaryDirectory() as tree:
        repo = _repo(tree, "https://gitlab.example.com/a/b.git", ".github/workflows/ci.yml")
        found = list(check_ci_present(repo, CONFIG))
        assert found and "never runs" in found[0].message


def test_a_pipeline_on_the_right_host_passes() -> None:
    with tempfile.TemporaryDirectory() as tree:
        assert not list(check_ci_present(_repo(tree, "git@gitlab.com:a/b.git", ".gitlab-ci.yml"), CONFIG))
    with tempfile.TemporaryDirectory() as tree:
        assert not list(check_ci_present(_repo(tree, "https://github.com/a/b.git", ".github/workflows/ci.yml"), CONFIG))


def test_no_remote_or_an_unknown_host_says_nothing() -> None:
    with tempfile.TemporaryDirectory() as tree:
        assert not list(check_ci_present(_repo(tree, ""), CONFIG))
    with tempfile.TemporaryDirectory() as tree:
        assert not list(check_ci_present(_repo(tree, "ssh://git.internal.example/a.git"), CONFIG))


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "GitLab CI cases"))
