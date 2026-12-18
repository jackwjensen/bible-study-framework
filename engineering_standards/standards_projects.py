#!/usr/bin/env python3
"""Finding the PROJECTS in a repository, and what tooling each one declares.

Split out of standards_gates.py on 2026-08-27, when wiring the pay-down gate put that file
at 508 of its own 500 lines. The seam is the question each half answers: this module asks
"what is in this repository and what does it say it uses", while standards_gates asks "what
therefore runs, and when". They change for different reasons -- a new project layout moves
this file, a new stage or gate moves that one.

Re-exported by standards_gates, because migrate.py and test_standards_gate.py both reach
for these names there and moving a function is not a reason to break their imports.

Source of truth: engineering-standards/engineering_standards/standards_projects.py
"""

from __future__ import annotations

import os
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path

from standards_tree import walk_repository

# What never to look inside, in three kinds: dependency homes (`node_modules`, `.venv`,
# `venv`, `site-packages`, `__pypackages__`, `vendor`, `.tox`), build output (`build`, `dist`,
# `obj`, `bin`, `__pycache__`) and git's own database. A project marker inside any of them
# belongs to somebody else: gating on a dependency's test suite would be absurd, and a
# vendored package's `Migrations/` is not this repository's schema.
#
# `vendor`, `__pypackages__` and `.tox` arrived with the removal of the depth limit
# (2026-11-23). While the walk stopped three levels down those trees were out of its reach by
# accident -- right for the wrong reason, which stops being right the moment the reach grows.
# A walk that goes all the way has to name them. They are the three the dev-only installer's
# list already carried; dev/pack_manifest.py argues there why the two lists stay separate.
#
# NOT `packages`, deliberately: allegro-it-services keeps its own source in `packages/backend`,
# so pruning that name would re-create the very bug this replaces, one level further up.
VENDOR_DIRECTORIES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        ".tox",
        "node_modules",
        "site-packages",
        "__pypackages__",
        "vendor",
        "__pycache__",
        "build",
        "dist",
        "obj",
        "bin",
    }
)


def source_directories(repo_root: Path) -> Iterator[tuple[Path, list[str], list[str]]]:
    """`walk_repository`, pruned of dependency and build trees: the repo's OWN directories.

    THE ONE WALKER the discovery functions share, and the reason none of them has a depth
    limit any more. They had `PROJECT_SEARCH_DEPTH = 3`, so a nested `pyproject.toml`,
    `manage.py`, `alembic.ini` or EF `Migrations/` was found three levels down and no
    further. That number was picked for the flat layouts this estate happened to have, and
    nothing announced it when they stopped being flat.

    WHAT A MISS COSTS HERE IS NOT A FINDING -- it is a GATE THAT NEVER RUNS. An undiscovered
    project means its ruff, its pytest and its `ef model sync` do not execute, and the push
    passes clean having checked nothing. `declared_tools` prints to stderr over a malformed
    pyproject.toml precisely because the consequence is silently fewer gates; a pyproject.toml
    nobody looked for deserves no less.

    The same limit in its `*/*/migrations` form had already cost allegro-it-services its
    migrations rule: 86 migrations across 11 Django apps at `packages/backend/apps/<app>/
    migrations`, depth 5, measured 2026-11-23. Raising 3 to 5 would only move the cliff to the
    next repo that nests one package deeper, so these walks are bounded by what they SKIP
    instead -- the half that does not need revisiting per layout.

    Pruning is also what keeps the unbounded walk cheap, and is why none of these uses
    `rglob`: that descends into `node_modules` and `.venv`, tens of thousands of directories,
    several holding a dependency's own `pyproject.toml`. The same shape measured 684
    directories against 15,207 unpruned. `walk_repository` has already dropped `.git`, nested
    repositories and everything git ignores, so `VENDOR_DIRECTORIES` is what remains for the
    cases git cannot answer: an unreadable repository, or one that commits its dependencies.
    """
    for directory, subdirectories, filenames in walk_repository(repo_root):
        # Prune IN PLACE. walk_repository yields os.walk's own list, which os.walk reads back
        # to decide where it descends, so rebinding it would walk node_modules anyway.
        subdirectories[:] = [name for name in subdirectories if name not in VENDOR_DIRECTORIES]
        yield Path(directory), subdirectories, filenames


def directories_holding(repo_root: Path, filename: str) -> list[Path]:
    """Every directory at or under the root holding `filename`, at any depth.

    The one definition, shared by `python_projects` here and by migrate.py's Django and
    Alembic discovery -- which had its own copy of the walk, its own depth clamp and its own
    prune, and so could drift from the gates that run against what it finds.
    """
    return sorted(here for here, _, filenames in source_directories(repo_root) if filename in filenames)


def declared_tools(project: Path) -> dict:
    """The `[tool.*]` table names a pyproject.toml actually declares.

    PARSED, not substring-matched. The previous version asked `"[tool.ruff" in <raw text>`,
    which is true of a COMMENT mentioning the section -- and that is not a hypothetical: this
    repo's own pyproject.toml says "Deliberately NO [tool.ruff] section", and the substring
    check duly enabled the ruff gate and failed the build on findings the repo had never
    opted into. A comment turning a gate on is the same class of bug as a comment turning one
    off, and the fix is to stop reading config with a regex.
    """
    try:
        with (project / "pyproject.toml").open("rb") as handle:
            return tomllib.load(handle).get("tool", {})
    except (OSError, tomllib.TOMLDecodeError) as parse_error:
        # Loud, because the consequence is silently fewer gates. A malformed pyproject.toml
        # would break ruff and pytest themselves anyway, so this is a real defect either way.
        print(
            f"standards: could not read {project / 'pyproject.toml'} ({parse_error}); "
            f"its ruff/pytest gates will NOT run",
            file=sys.stderr,
        )
        return {}


def python_projects(repo_root: Path) -> list[Path]:
    """Every directory holding a `pyproject.toml`, root or nested, at any depth.

    Each one gets its own ruff and pytest gates, from its own virtualenv -- see
    `python_interpreter`. A monorepo's backend therefore has to be FOUND for its gates to
    exist at all, which is the reason `source_directories` no longer stops three levels down.
    """
    return directories_holding(repo_root, "pyproject.toml")


def entity_framework_projects(repo_root: Path) -> list[Path]:
    """Every project directory holding a Migrations/ with generated migration code.

    The single definition, shared by the `ef model sync` gate here and by migrate.py --
    keyed on a Migrations/ directory rather than on the .sln, because a solution with no
    DbContext has nothing to migrate and `dotnet ef` would just error.

    The result is the PROJECT directory, not the repo root: `dotnet ef` resolves its
    project from the working directory, and every .NET repo in this estate keeps the
    .csproj one level down (InvoTrack/InvoTrack.csproj), so running at the root fails with
    "No project was found". Measured in InvoTrack on 2026-08-14 -- the first version of
    migrate.py did exactly that and reported a failure in a repo whose migrations were fine.

    Nor is it always the parent of Migrations/: WAPPIT keeps them at
    WAPPIT.Server/Data/Migrations, and `dotnet ef` run in Data/ failed the same way
    (2026-11-17). So the project is the nearest folder upward, within the repo, that holds a
    .csproj -- and the parent itself when none does, so a genuinely project-less tree still
    fails loudly instead of being skipped.

    At any depth, for `source_directories`' reason: a solution keeping its data project at
    `src/Services/<service>/Data/Migrations` was past the old limit, and a repo whose
    migrations are invisible to this gets no `ef model sync` check at all.
    """
    projects: set[Path] = set()
    for here, subdirectories, _ in source_directories(repo_root):
        if "Migrations" in subdirectories and any((here / "Migrations").glob("*.cs")):
            projects.add(_owning_project(here, repo_root))
    return sorted(projects)


def _owning_project(folder: Path, repo_root: Path) -> Path:
    """The nearest folder from `folder` up to the repo root that holds a .csproj, else `folder`."""
    for candidate in (folder, *folder.parents):
        if any(candidate.glob("*.csproj")):
            return candidate
        if candidate == repo_root:
            break
    return folder


def python_interpreter(project: Path, repo_root: Path) -> str:
    """The project's own virtualenv where it has one, else the repo's, else this one.

    A project's ruff and pytest live in its venv, and `sys.executable` here is whatever
    interpreter started the hook -- on Windows usually a system Python that has neither.
    Running that one would report "No module named ruff" against a perfectly healthy repo,
    so a venv is preferred wherever one exists. The project is checked before the repo root
    because a monorepo's backend owns its own environment.
    """
    candidates = [
        base / name / executable
        for base in dict.fromkeys((project, repo_root))
        for name in (".venv", "venv")
        for executable in (Path("Scripts") / "python.exe", Path("bin") / "python")
    ]
    found = next((path for path in candidates if path.is_file()), None)
    return str(found) if found else sys.executable


def js_runner(repo_root: Path) -> str:
    """The package manager this repo actually uses, decided by its lockfile.

    Hardcoding `pnpm` was wrong twice over. On a machine without pnpm it raises
    FileNotFoundError, which run_gate treats as "toolchain absent" and skips -- so an npm
    repo's lint and type-check gates vanish silently, which is the failure mode this whole
    pack exists to prevent. And where pnpm *is* installed it runs anyway, against a
    node_modules another manager laid out.

    `run` is always passed explicitly: `npm type-check` is not a command, and relying on
    pnpm's bare-script shorthand is what made the two look interchangeable.
    """
    lockfiles = (
        ("pnpm-lock.yaml", "pnpm"),
        ("yarn.lock", "yarn"),
        ("package-lock.json", "npm"),
    )
    name = next(
        (runner for lockfile, runner in lockfiles if (repo_root / lockfile).is_file()),
        "npm",
    )
    # These ship as .cmd shims on Windows; the bare name is not executable without a shell,
    # so subprocess would raise FileNotFoundError and skip the gate silently.
    return f"{name}.cmd" if os.name == "nt" else name
