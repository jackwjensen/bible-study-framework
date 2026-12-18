#!/usr/bin/env python3
"""A path that names a developer's machine is a bug. The enforceable half of
claude/rules/self-contained-repo.md.

Rule here: absolute-machine-path.

THE DEFECT. A repository is checked out on several PCs, in CI and in containers, and it must
not know where. A drive-letter path, an MSYS or WSL mount of one, or a user's home folder names
ONE machine's layout: the code or the instruction works there and fails everywhere else --
usually without saying why, because the failure is a folder that is not there. On 2026-12-17
the estate moved from the user profile's `source` folder to a Dev Drive, and seventeen files in
seven repositories had to be edited because they knew the old location. Jack's ruling that day:
"an absolute path is equal to a bug" -- treated like a hardcoded credential, never baselined.

WHAT IT FLAGS, in four shapes. Each example below is written so it does not match: a detector
that fires on its own source teaches people to exempt it on sight.

  drive      a drive letter, a colon and a separator -- `<letter>:\\…` or `<letter>:/…`, any
             drive and any folder under it, `Program Files` and `Windows` included: where the
             OS was installed is as machine-specific as where a user keeps code.
  msys       the same drive through Git Bash or WSL -- `/mnt/<letter>/…`, and
             `/<letter>/Users`, `/<letter>/DevDrive`, `/<letter>/Program Files`, ….
  home       a named user's home: macOS `/Users/<name>/…`, Linux `/home/<name>/…`. Not
             the service accounts a container or the server runs as (`SERVICE_HOMES`) -- those
             are paths inside an image or on the deploy host, which the repo DOES define.
  layout     a home-relative folder a developer chose -- `~`, `$HOME`, `%USERPROFILE%` or
             `$env:USERPROFILE` followed by `source`, `repos`, `projects`, `Documents`,
             `OneDrive…` and the like. A home-relative DOT-folder (`.ssh`, `.claude`, `.nuget`)
             is not flagged: that is a tool's own config location, which the tool defines on
             every machine, and reading a location from there is exactly what the rules page
             tells people to do instead.

WHAT IT LEAVES ALONE. A container or server path (`/var/www/html`, `/opt/apps/…`, `/app`) --
the repo's own Dockerfile and compose files define those. A URL -- `https:` has a letter before
its colon, so the drive shape cannot start there. An environment variable on its own
(`%LOCALAPPDATA%`, `$HOME`) -- that is the portable spelling.

WHERE IT RUNS, and why in two halves. The per-file half sits above every early return in the
dispatcher, beside committed-credential, so every in-scope file -- source, compose, workflows,
config -- is judged at the COMMIT stage, where the path is being written. But most of these
paths live where no per-file rule looks: a README, a `docs/` page, a PowerShell script, a
`.claude/` settings file. `.md` and `.ps1` are not in the per-file scope and must not be
(the length and naming rules would start judging prose), so the second half walks the
repository on the whole-tree scan -- push and CI -- and reads every other tracked TEXT file.
The two halves partition the tree by `should_check`, so no line is reported twice.

NEVER BASELINED, and line- or file-exemptable. A baselined machine path is the bug filed as
accepted; the next PC to clone the repo meets it regardless. A test fixture or a quoted error
message that must hold one says so: `standards: absolute-machine-path exempt -- <why>`.

Source of truth: engineering-standards/engineering_standards/standards_machine_paths.py
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, NamedTuple

from standards_core import CheckConfig, Violation
from standards_exemptions import exemption_reason, line_exemption_reason
from standards_text_files import is_text_residue, read_text
from standards_tree import walk_repository

RULE = "absolute-machine-path"

# Home folders that belong to a SERVICE ACCOUNT rather than a person: the user a container image
# runs as (`app` in the .NET images, `node`, `www-data`), the account the server deploys as, and
# the GitHub runner's and dev container's users. A path under one is defined by the repo's own
# Dockerfile, compose file or workflow, so it is the same on every machine that runs it.
SERVICE_HOMES = ("app", "appuser", "deploy", "node", "runner", "www-data", "vscode", "codespace")

# Folders a developer lays out under their home for code and documents. Lower-case; matched
# case-insensitively, because Windows is.
LAYOUT_FOLDERS = (
    "source",
    "repos",
    "src",
    "projects",
    "code",
    "dev",
    "git",
    "github",
    "documents",
    "desktop",
    "downloads",
)

# What may follow a path separator for the path to be a path: a name character, not a space,
# quote or end of line. `[A-Za-z]:` followed by a bare separator and nothing else is a drive
# mentioned in prose, not a path anybody could have typed into code.
_NAME = r"[\w.$%~-]"

# THE PATTERNS DO NOT MATCH THIS FILE, by construction: each requires a letter, a word boundary
# or a separator in a position where this source has a bracket or a backslash.
SHAPES: tuple[tuple[str, re.Pattern[str]], ...] = (
    # Lookbehind: no letter, digit, `_`, backslash, `$`, `%` or `?` before the drive letter. That
    # keeps out `https:`, a regex `\d:\s`, a format `%d:%s`, an inline regex flag `(?i:\w` and an
    # identifier ending in a letter -- each has something in front of a one-letter "drive".
    # The lookahead wants TWO name characters after the separator, which is what keeps out an
    # escape sequence: `"a:\n"` in a YAML fixture, `(?i:\b\w` -- a folder is never one letter.
    ("a Windows drive path", re.compile(r"(?<![\w\\$%?])[A-Za-z]:(?:\\|/)+(?=" + _NAME + "{2})")),
    (
        "a Windows drive seen through Git Bash or WSL",
        re.compile(
            r"(?<![\w.~/-])/(?:mnt/[a-z]/|[A-Za-z]/(?:Users|DevDrive|Program Files|ProgramData|Windows)(?![\w-]))"
        ),
    ),
    ("a macOS user's home folder", re.compile(r"(?<![\w.~/:-])/Users/[A-Za-z][\w.-]*/")),
    (
        "a Linux user's home folder",
        re.compile(r"(?<![\w.~/:-])/home/(?!(?:" + "|".join(SERVICE_HOMES) + r")/)[A-Za-z][\w.-]*/"),
    ),
    (
        "a folder in a developer's home directory",
        re.compile(
            r"(?:(?<![\w.~/$%-])~|\$HOME\b|\$\{HOME\}|%USERPROFILE%|%HOMEPATH%|\$env:(?:USERPROFILE|HOME)\b)"
            # OneDrive alone carries a tail -- "OneDrive - <organisation>" is a business account's
            # folder name. Every other folder must END there, or `~/sourcetext` reads as `source`.
            r"[\\/]+(?:onedrive\b|(?:" + "|".join(LAYOUT_FOLDERS) + r")(?![\w.-]))",
            re.IGNORECASE,
        ),
    ),
)

# Display cap for the path quoted back in a finding.
MAX_QUOTED_PATH = 80

_PATH_TOKEN_END = re.compile(r"[\s\"'`<>|*?,;)\]}]")


class MachinePath(NamedTuple):
    """One machine path found on one line."""

    index: int
    what: str
    path: str


def machine_path_in(line: str) -> tuple[str, str] | None:
    """(what it is, the path as written) for the first machine path on this line, or None."""
    for what, pattern in SHAPES:
        match = pattern.search(line)
        if match is None:
            continue
        rest = line[match.start() :]
        end = _PATH_TOKEN_END.search(rest)
        token = rest[: end.start()] if end else rest
        return what, token[:MAX_QUOTED_PATH]
    return None


def machine_paths_in(lines: list[str]) -> Iterable[MachinePath]:
    """Every line naming a machine path. One finding per line: the first shape that matches."""
    for index, line in enumerate(lines):
        found = machine_path_in(line)
        if found is not None:
            yield MachinePath(index, *found)


def check_machine_paths(path: Path, lines: list[str]) -> Iterable[Violation]:
    """Flag every line that names a folder on a developer's machine.

    The file-scoped marker is for a file whose subject IS such paths -- this module's tests, a
    page documenting a tool's Windows install. Every other exception is one line, marked there.
    """
    if exemption_reason(lines, RULE):
        return
    for found in machine_paths_in(lines):
        if line_exemption_reason(lines, found.index, RULE):
            continue
        yield Violation(path=path, line=found.index + 1, rule=RULE, message=_message(found))


def _message(found: MachinePath) -> str:
    return (
        f"`{found.path}` is {found.what}. A repository must not know where it is checked out or "
        f"how a machine is laid out: this works on one PC and fails on every other one, in CI "
        f"and in a container. Find a sibling relative to this file (in Python "
        f'`Path(__file__).resolve().parents[n] / "<name>"`), read a machine location from an '
        f"environment variable or the tool's own configuration, and name another repository by "
        f"its name or URL. See .claude/rules/self-contained-repo.md. If this line must hold such "
        f"a path -- a test fixture, a quoted error -- say why beside it: "
        f"`standards: {RULE} exempt -- <why>`."
    )


def check_machine_paths_in_text(repo_root: Path, config: CheckConfig) -> Iterable[Violation]:
    """The whole-tree half: every tracked text file the per-file walk does not read.

    `walk_repository` already leaves out what git ignores and any nested repository, so a
    developer's own untracked notes are never judged -- only what a clone would carry.
    """
    for directory, _, names in walk_repository(repo_root):
        for name in names:
            path = Path(directory) / name
            if not is_text_residue(path, repo_root, config):
                continue
            lines = read_text(path, RULE)
            if lines is not None:
                yield from check_machine_paths(path, lines)
