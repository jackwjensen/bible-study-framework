#!/usr/bin/env python3
"""Cases for project discovery: found at any depth, never inside somebody else's tree.

WHY THIS FILE EXISTS. `PROJECT_SEARCH_DEPTH = 3` clamped every one of these walks, and no
case anywhere pinned the depth it reached -- so the number was free to be wrong for years
without a single test going red. It was wrong: a project below it is not reported as a
finding, it is a gate that never runs, so the repo's ruff, pytest and `ef model sync` are
silently absent and the push passes having checked nothing.

The depth cases below are therefore the point of the file, and each says what the old limit
did with it. The vendor cases are the other half: a walk bounded by what it skips has to
actually skip, since nothing else stops it now.

Run: python test_standards_projects.py   (or pytest)
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from standards_projects import (
    directories_holding,
    entity_framework_projects,
    python_projects,
    source_directories,
)
from standards_selftest import run_module_tests


def make_python_project(root: Path, relative: str) -> Path:
    """A directory holding a pyproject.toml, which is all discovery keys on."""
    project = root / relative if relative else root
    project.mkdir(parents=True, exist_ok=True)
    (project / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    return project


def make_ef_project(root: Path, relative: str, migrations: str = "Migrations") -> Path:
    """A .csproj with generated migration code under `migrations`, relative to the project."""
    project = root / relative
    (project / migrations).mkdir(parents=True)
    (project / f"{project.name}.csproj").write_text("<Project />", encoding="utf-8")
    (project / migrations / "20260101000000_Init.cs").write_text("// x", encoding="utf-8")
    return project


def test_a_pyproject_is_found_at_every_depth() -> None:
    """The four deepest cases all returned [] before 2026-11-23, and a repo laid out that way
    had no Python gates at all. The depth is spelled out in each label because "two levels
    down" was itself mis-stated once while this was being fixed."""
    layouts = {
        "depth 0, the rooted case": "",
        "depth 1, a backend beside the root": "backend",
        "depth 2, the allegro-it-services layout": "packages/backend",
        "depth 3, the old limit's last reachable directory": "services/api/src",
        "depth 4, past the old limit": "backend/apps/users/service",
        "depth 5, past it by two": "packages/backend/apps/users/service",
        "depth 6, deeper still": "services/api/src/apps/billing/worker",
    }
    for label, relative in layouts.items():
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = make_python_project(root, relative)
            assert python_projects(root) == [project], label


def test_every_project_in_a_monorepo_is_found_not_just_the_first() -> None:
    """Each one gets its own interpreter, ruff and pytest, so a missed sibling is a missed
    gate rather than a duplicate of one that ran."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        expected = sorted(
            [
                make_python_project(root, ""),
                make_python_project(root, "packages/backend"),
                make_python_project(root, "packages/backend/apps/users/service"),
            ]
        )
        assert python_projects(root) == expected


def test_a_dependencys_pyproject_is_never_this_repos_project() -> None:
    """Gating on a third-party package's test suite would be absurd. `vendor`,
    `__pypackages__` and `.tox` were out of reach by accident while the walk stopped at
    depth 3; with the clamp gone they are only excluded because they are named."""
    homes = (
        "node_modules/some-package",
        ".venv/Lib/site-packages/django_thing",
        "venv/lib/python3.13/site-packages/other_thing",
        "vendor/acme/orm",
        "__pypackages__/3.13/lib/some_package",
        ".tox/py313/lib/some_package",
        "build/lib/staged_package",
        "dist/wheel_contents",
        "obj/Debug/generated",
        "bin/Release/published",
    )
    for home in homes:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            own = make_python_project(root, "")
            make_python_project(root, home)
            assert python_projects(root) == [own], home


def test_packages_is_not_treated_as_a_vendor_directory() -> None:
    """Pinned on its own because pruning the name would re-create the original bug one level
    up: allegro-it-services keeps its own source in packages/backend."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        project = make_python_project(root, "packages/backend")
        assert python_projects(root) == [project]


def test_the_walk_never_enters_a_pruned_tree_rather_than_filtering_it_after() -> None:
    """The cost half of the same decision. Pruning in place is what keeps an unbounded walk
    affordable -- 684 directories against 15,207 in the repo this was measured in -- and a
    filter applied to the results would have descended anyway."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "node_modules" / "some-package" / "deep" / "deeper").mkdir(parents=True)
        (root / "src" / "app").mkdir(parents=True)
        visited = [here.relative_to(root).as_posix() for here, _, _ in source_directories(root)]
        assert "src/app" in visited
        assert not [path for path in visited if "node_modules" in path]


def test_ef_migrations_are_found_below_the_old_depth_limit() -> None:
    """A service-per-folder solution keeps its data project well past three levels; the
    `ef model sync` gate was simply absent for one. The project is still the nearest folder
    upward holding a .csproj, not the parent of Migrations/."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        project = make_ef_project(root, "src/Services/Billing", migrations="Data/Migrations")
        assert entity_framework_projects(root) == [project]


def test_directories_holding_answers_for_any_marker_at_any_depth() -> None:
    """The one definition migrate.py's Django and Alembic discovery now shares with the
    gates, in place of its own copy of the walk, the clamp and the prune."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        shallow = root / "backend"
        deep = root / "packages" / "backend" / "apps" / "users"
        for project in (shallow, deep):
            project.mkdir(parents=True)
            (project / "manage.py").write_text("# x", encoding="utf-8")
        (root / "node_modules" / "pkg").mkdir(parents=True)
        (root / "node_modules" / "pkg" / "manage.py").write_text("# x", encoding="utf-8")
        assert directories_holding(root, "manage.py") == sorted([shallow, deep])
        assert directories_holding(root, "nothing-here.ini") == []


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "project discovery cases"))
