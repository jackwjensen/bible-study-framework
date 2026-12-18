"""Cases for Next.js build output: `.next/` and a static export's `out/` (2026-12-18).

THE CASE THAT FORCED IT. A vendor's Next.js frontend versioned its `out/` static export, and the
scanner read it as source -- 2,775 `asset-unversioned` findings on `_next/static` chunks whose
names ARE content hashes -- while nothing said the folder should not be in git at all. The
negatives matter as much: `out/` alone is not build output, and excluding it everywhere would
blind every rule to whatever real code somebody keeps in a folder of that name.

Run: python test_standards_build_output.py   (or pytest)
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from standards_assets import check_unversioned_assets  # noqa: E402
from standards_build_output import (  # noqa: E402
    RULE,
    build_output_ancestor,
    check_build_output_tracked,
    is_static_export_directory,
    next_projects,
)
from standards_core import CheckConfig  # noqa: E402
from standards_gitignore import check_gitignore  # noqa: E402
from standards_scope import is_excluded, should_check  # noqa: E402
from standards_selftest import run_module_tests  # noqa: E402

CONFIG = CheckConfig()
EXPORT_CONFIG = "module.exports = { output: 'export' }\n"
PAGE = '<script src="/_next/static/chunks/main.js"></script>\n'


def _git_env(tree: Path) -> dict[str, str]:
    """Isolated from the developer's global ignore file -- see test_standards_secrets.py."""
    no_excludes = tree / "no-excludes"
    no_excludes.write_text("", encoding="utf-8")
    return {
        **os.environ,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(no_excludes),
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.excludesFile",
        "GIT_CONFIG_VALUE_0": str(no_excludes),
    }


def _next_export(root: Path, config: str = EXPORT_CONFIG) -> Path:
    """A Next project at `web/` with a built static export holding one page and one chunk."""
    project = root / "web"
    (project / "out" / "_next" / "static").mkdir(parents=True)
    (project / "next.config.js").write_text(config, encoding="utf-8")
    (project / "out" / "index.html").write_text(PAGE, encoding="utf-8")
    (project / "out" / "_next" / "static" / "main.js").write_text("x\n", encoding="utf-8")
    return project


def test_out_beside_an_exporting_next_config_is_build_output() -> None:
    with tempfile.TemporaryDirectory() as tree:
        project = _next_export(Path(tree))
        assert is_static_export_directory(project / "out")


def test_an_export_already_built_counts_even_if_the_config_no_longer_says_so() -> None:
    """The `_next/` tree IS what an export writes; its presence is the evidence."""
    with tempfile.TemporaryDirectory() as tree:
        project = _next_export(Path(tree), config="module.exports = {}\n")
        assert is_static_export_directory(project / "out")


def test_out_without_a_next_config_is_not_build_output() -> None:
    with tempfile.TemporaryDirectory() as tree:
        root = Path(tree)
        (root / "tools" / "out").mkdir(parents=True)
        (root / "tools" / "out" / "report.py").write_text("x = 1\n", encoding="utf-8")
        assert not is_static_export_directory(root / "tools" / "out")
        assert should_check(root / "tools" / "out" / "report.py", root, CONFIG)


def test_no_content_rule_reads_a_static_export() -> None:
    with tempfile.TemporaryDirectory() as tree:
        root = Path(tree)
        project = _next_export(root)
        chunk = project / "out" / "_next" / "static" / "main.js"
        assert build_output_ancestor(chunk, root) == project / "out"
        assert is_excluded(chunk, root, CONFIG)
        assert not should_check(chunk, root, CONFIG)


def test_the_asset_walk_prunes_a_static_export() -> None:
    """The 2,775 findings: one per hashed chunk reference in the exported pages."""
    with tempfile.TemporaryDirectory() as tree:
        root = Path(tree)
        _next_export(root)
        assert not list(check_unversioned_assets(root, CONFIG))


def test_gitignore_must_cover_next_build_output() -> None:
    with tempfile.TemporaryDirectory() as tree:
        root = Path(tree)
        _next_export(root)
        (root / ".gitignore").write_text(".env*\nnode_modules/\n", encoding="utf-8")
        missing = [v.message for v in check_gitignore(root, CONFIG)]
        assert any("'web/.next/'" in message for message in missing), missing
        assert any("'web/out/'" in message for message in missing), missing
        (root / ".gitignore").write_text(".env*\nnode_modules/\n.next/\nout/\n", encoding="utf-8")
        assert not [v for v in check_gitignore(root, CONFIG) if "web/" in v.message]


def test_a_tracked_static_export_is_reported_once() -> None:
    with tempfile.TemporaryDirectory() as tree:
        repo = Path(tree) / "repo"
        repo.mkdir()
        env = _git_env(Path(tree))
        project = _next_export(repo)
        subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
        subprocess.run(["git", "add", "."], cwd=repo, env=env, check=True)
        assert next_projects(repo) == [project]
        findings = list(check_build_output_tracked(repo))
        assert [v.rule for v in findings] == [RULE]
        assert "git rm -r --cached web/out" in findings[0].message


def test_an_untracked_export_is_not_this_rules_finding() -> None:
    """Ignored or merely built, it is gitignore's business -- this rule is about history."""
    with tempfile.TemporaryDirectory() as tree:
        repo = Path(tree) / "repo"
        repo.mkdir()
        _next_export(repo)
        subprocess.run(["git", "init", "-q"], cwd=repo, env=_git_env(Path(tree)), check=True)
        assert not list(check_build_output_tracked(repo))


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "build output cases"))
