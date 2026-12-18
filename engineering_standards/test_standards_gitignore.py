"""Cases for gitignore-build-recipe: a .gitignore that hides how the repository is built.

THE CASE THAT FORCED IT (2026-12-18). A vendor repository's .gitignore hid its Dockerfile and
`.gitlab-ci.yml`; the build existed on one disk, and the GitLab project had run zero pipelines.
Git does the matching (standards_git.ignore_matches), so these cases drive a real repository:
negation, a wildcard that hides a recipe by accident, and the override file that is SUPPOSED to
be ignored.

Run: python test_standards_gitignore.py   (or pytest)
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from standards_core import CheckConfig  # noqa: E402
from standards_gitignore import RECIPE_RULE, check_hidden_build_recipe  # noqa: E402
from standards_selftest import run_module_tests  # noqa: E402

CONFIG = CheckConfig()
EXEMPT = "the image is built by the platform team from their own repository, see docs/deploy.md"


def _findings(gitignore: str, *present: str) -> list[tuple[str, int, str]]:
    """(source, line, message) for a repo with this .gitignore and these files on disk."""
    with tempfile.TemporaryDirectory() as tree:
        repo = Path(tree) / "repo"
        repo.mkdir()
        no_excludes = Path(tree) / "no-excludes"
        no_excludes.write_text("", encoding="utf-8")
        env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(no_excludes)}
        subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
        (repo / ".gitignore").write_text(gitignore, encoding="utf-8")
        for name in present:
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text("x\n", encoding="utf-8")
        return [
            (v.path.name, v.line, v.message) for v in check_hidden_build_recipe(repo, CONFIG) if v.rule == RECIPE_RULE
        ]


def test_the_audit_shape_is_flagged() -> None:
    found = _findings("node_modules/\nDockerfile\n.gitlab-ci.yml\n")
    assert {(source, line) for source, line, _ in found} == {(".gitignore", 2), (".gitignore", 3)}


def test_a_wildcard_that_hides_a_compose_file_is_flagged() -> None:
    found = _findings("*.yml\n")
    assert any("`docker-compose.yml`" in message for _, _, message in found), found


def test_a_negation_readmits_the_recipe() -> None:
    assert not _findings(
        "*.yml\n!docker-compose.yml\n!compose.yml\n!.gitlab-ci.yml\n!docker-compose.yaml\n"
        "!docker-compose.production.yml\n!compose.yaml\n!azure-pipelines.yml\n"
        "!bitbucket-pipelines.yml\n!.github/workflows/ci.yml\n"
    )


def test_the_developer_override_file_is_meant_to_be_ignored() -> None:
    assert not _findings("docker-compose.override.yml\n.env*\n")


def test_an_ignored_nested_dockerfile_on_disk_is_flagged() -> None:
    found = _findings("api/Dockerfile\n", "api/Dockerfile")
    assert any("`api/Dockerfile`" in message for _, _, message in found), found


def test_a_line_exemption_on_the_gitignore_line_silences_it() -> None:
    assert not _findings(f"# standards: {RECIPE_RULE} exempt -- {EXEMPT}\nDockerfile\n")


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "gitignore-build-recipe cases"))
