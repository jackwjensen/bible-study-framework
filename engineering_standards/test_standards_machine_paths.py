"""Cases for the absolute-machine-path rule.

THE CASE THAT MOTIVATED IT: on 2026-12-17 the estate's repositories moved from the user
profile's `source` folder to a Dev Drive, and seventeen files in seven repositories had to be
edited because they knew where they used to be checked out -- tests, generator scripts, docs,
two skills. Jack: "an absolute path is equal to a bug".

THE DRIVE-LETTER FIXTURES ARE ASSEMBLED AT RUNTIME, for the reason test_standards_secrets.py
gives. The home-folder fixtures cannot be: any fragment long enough to be a home path already
IS one. So this file, whose whole subject is machine paths, says so once, here:

standards: absolute-machine-path exempt -- the fixtures of this rule's own suite; every path
in this file is an input to the detector, and none is read by any program.

The negatives carry the weight. A container path, a URL, a service account's home, a tool's
dot-folder under `~` and the escape sequences that look like a drive (`"a:\\n"`, `(?i:\\w`) are
all things real repos hold for good reasons, and calibration over the estate found each one.

Run: python test_standards_machine_paths.py   (or pytest)
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from standards_core import CheckConfig  # noqa: E402
from standards_dispatch import check_source_file  # noqa: E402
from standards_exemptions import MIN_EXEMPTION_REASON_LENGTH  # noqa: E402
from standards_machine_paths import (  # noqa: E402
    RULE,
    check_machine_paths,
    check_machine_paths_in_text,
    machine_path_in,
)
from standards_registry import NEVER_BASELINED  # noqa: E402
from standards_selftest import run_module_tests  # noqa: E402

# Assembled, never written. See the module docstring.
BACK = "\\"
DRIVE_C = "C" + ":"
DRIVE_D = "D" + ":"
USERS_BACKSLASH = DRIVE_C + BACK + "Users" + BACK + "someone" + BACK + "source" + BACK + "repo"
USERS_FORWARD = DRIVE_C + "/Users/someone/source/repo"
DEV_DRIVE = DRIVE_C + BACK + "DevDrive" + BACK + "AllegroIt" + BACK + "sourcetext.ai"
OTHER_DRIVE = DRIVE_D + BACK + "AllegroIt" + BACK + "engineering-standards"
PROGRAM_FILES = DRIVE_C + BACK + "Program Files" + BACK + "dotnet" + BACK + "dotnet.exe"
JSON_ESCAPED = DRIVE_C + BACK * 2 + "Users" + BACK * 2 + "someone"
FILE_URL = "file:///" + DRIVE_C + "/Users/someone/report.html"
MSYS = "/" + "c/Users/someone/source"
WSL = "/mnt" + "/c/DevDrive/AllegroIt"
MAC_HOME = "/Users" + "/someone/Projects/app"
LINUX_HOME = "/home" + "/someone/repos/app"
TILDE_SOURCE = "~" + "/source/AllegroIt"
TILDE_SOURCE_WINDOWS = "~" + BACK + "source" + BACK + "AllegroIt"
USERPROFILE = "%USER" + "PROFILE%" + BACK + "source" + BACK + "repos"
DOLLAR_HOME = "$" + "HOME/repos/app"
ONEDRIVE = "~" + BACK + "OneDrive - Allegro IT ApS" + BACK + "Kunder"

EXEMPT = "a fixture for the path parser, which must accept a Windows drive path as input"
assert len(EXEMPT) >= MIN_EXEMPTION_REASON_LENGTH, "fixture must clear the reason floor"


def flagged_lines(*lines: str, name: str = "notes.md") -> list[int]:
    return [v.line for v in check_machine_paths(Path(name), list(lines))]


# ---- it fires --------------------------------------------------------------------------------


def test_every_machine_shape_is_caught() -> None:
    for label, path in (
        ("drive, backslash", USERS_BACKSLASH),
        ("drive, forward slash", USERS_FORWARD),
        ("the Dev Drive the estate moved to", DEV_DRIVE),
        ("another drive letter", OTHER_DRIVE),
        ("Program Files", PROGRAM_FILES),
        ("JSON-escaped", JSON_ESCAPED),
        ("a file URL naming a drive", FILE_URL),
        ("Git Bash", MSYS),
        ("WSL", WSL),
        ("macOS home", MAC_HOME),
        ("Linux home", LINUX_HOME),
        ("~/source", TILDE_SOURCE),
        ("~\\source", TILDE_SOURCE_WINDOWS),
        ("%USERPROFILE%", USERPROFILE),
        ("$HOME", DOLLAR_HOME),
        ("OneDrive business folder", ONEDRIVE),
    ):
        assert machine_path_in(f'    sibling = Path("{path}")') is not None, f"{label} was not caught"


def test_the_finding_quotes_the_path_and_names_the_fix() -> None:
    violations = list(check_machine_paths(Path("README.md"), [f"cd {DEV_DRIVE}"]))
    assert [v.rule for v in violations] == [RULE]
    message = violations[0].message
    assert DEV_DRIVE in message
    assert "self-contained-repo.md" in message
    assert f"standards: {RULE} exempt" in message


def test_one_line_is_one_finding_however_many_shapes_it_holds() -> None:
    assert flagged_lines(f"{USERS_BACKSLASH} and {MAC_HOME}") == [1]


# ---- it stays quiet --------------------------------------------------------------------------


def test_container_and_server_paths_pass() -> None:
    for line in (
        "WORKDIR /app",
        "COPY . /var/www/html",
        "cd /opt/apps/invotrack && ./dev.sh",
        "      - ./data:/var/lib/mysql",
        "/home" + "/app/.aspnet/DataProtection-Keys",
        "sudo -u deploy cp x " + "/home" + "/deploy/backups/",
        "/home" + "/runner/work/repo/repo",
        "/home" + "/node/app",
    ):
        assert machine_path_in(line) is None, line


def test_urls_pass() -> None:
    for line in (
        "https://github.com/jackwjensen/engineering-standards",
        "see https://example.com/Users/someone/profile",
        "http://localhost:8080/home/archive/",
    ):
        assert machine_path_in(line) is None, line


def test_escape_sequences_that_look_like_a_drive_pass() -> None:
    """Calibration on the pack itself: a YAML fixture `"a:\\n"` and an inline regex flag
    `(?i:\\w` both read as a one-letter drive until a folder had to be two characters long."""
    for line in (
        '        "a:' + BACK + 'n"',
        "re.compile(r'(?i:" + BACK + "b" + BACK + "w+)')",
        "re.compile(r'(?i:" + BACK + "$" + BACK + "w)')",
        "pattern = r'" + BACK + "d:" + BACK + "s'",
        'printf("%d:%s", a, b)',
        "the C: drive is full",
    ):
        assert machine_path_in(line) is None, line


def test_a_tools_own_dot_folder_under_home_passes() -> None:
    """`~/.claude` is where Claude Code keeps its config on every machine -- reading a location
    from there is the portable answer the rules page recommends, not the defect."""
    for line in (
        "~" + "/.claude/skills/apply-standards",
        "~" + BACK + ".ssh" + BACK + "config",
        "%USER" + "PROFILE%" + BACK + ".nuget" + BACK + "packages",
        "%LOCAL" + "APPDATA%" + BACK + "Programs",
    ):
        assert machine_path_in(line) is None, line


def test_a_folder_name_that_only_starts_like_a_layout_folder_passes() -> None:
    assert machine_path_in("~" + "/sourcetext.ai") is None
    assert machine_path_in("~" + "/developer-notes") is None


# ---- exemptions ------------------------------------------------------------------------------


def test_a_line_marker_answers_the_rule() -> None:
    lines = ("LIMIT = 1", f"# standards: {RULE} exempt -- {EXEMPT}", f'path = "{USERS_BACKSLASH}"')
    assert flagged_lines(*lines, name="t.py") == []


def test_a_line_marker_covers_its_line_only() -> None:
    # Code first: a marker on line 1 would sit in the file HEADER, where it excuses the file --
    # and an `import` would not do, because the header walk steps over imports as preamble.
    lines = (
        "LIMIT = 1",
        f"# standards: {RULE} exempt -- {EXEMPT}",
        f'fixture = "{USERS_BACKSLASH}"',
        "other = 1",
        f'real = "{DEV_DRIVE}"',
    )
    assert flagged_lines(*lines, name="t.py") == [5]


def test_a_header_marker_answers_the_whole_file() -> None:
    lines = (
        '"""Fixtures for a Windows path parser.',
        "",
        f"standards: {RULE} exempt -- {EXEMPT}",
        '"""',
        f'A = "{USERS_BACKSLASH}"',
        f'B = "{DEV_DRIVE}"',
    )
    assert flagged_lines(*lines, name="fixtures.py") == []


def test_the_rule_is_never_baselined() -> None:
    assert RULE in NEVER_BASELINED


# ---- the per-file half is reached through the dispatcher ------------------------------------


def test_the_dispatcher_reaches_files_past_its_early_returns() -> None:
    """Above every early return, like committed-credential: compose files and appsettings
    reach none of the language branches, and a machine path is as likely there as in source."""
    root = Path(tempfile.mkdtemp())
    for name, line in (
        ("docker-compose.yml", f"      - {USERS_FORWARD}:/data"),
        ("appsettings.Development.json", f'  "Export": "{JSON_ESCAPED}"'),
        ("settings.json", f'{{"allow": ["Read({USERS_FORWARD})"]}}'),
        ("tool.py", f'ROOT = Path(r"{DEV_DRIVE}")'),
    ):
        rules = [v.rule for v in check_source_file(root / name, [line], CheckConfig(), {}, root)]
        assert RULE in rules, f"the rule never reached {name}"


# ---- the whole-tree half reads every other tracked text file ---------------------------------


def _git_tree(files: dict[str, bytes | str]) -> Path:
    root = Path(tempfile.mkdtemp())
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for relative, body in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(body, bytes):
            target.write_bytes(body)
        else:
            target.write_text(body, encoding="utf-8")
    return root


def walked(files: dict[str, bytes | str]) -> list[str]:
    root = _git_tree(files)
    return sorted(v.path.relative_to(root).as_posix() for v in check_machine_paths_in_text(root, CheckConfig()))


def test_the_walk_reads_docs_scripts_and_settings() -> None:
    """The real shapes from the move: a README, a docs page, a PowerShell generator, an editor
    launch file -- none of them in the per-file scope."""
    assert walked(
        {
            "README.md": f"Clone next to the pack, in {DEV_DRIVE}.",
            "docs/setup.md": f"cd {TILDE_SOURCE}",
            "scripts/generate.ps1": f'$root = "{OTHER_DRIVE}"',
            ".vscode/launch.json": f'{{"cwd": "{JSON_ESCAPED}"}}',
        }
    ) == [".vscode/launch.json", "README.md", "docs/setup.md", "scripts/generate.ps1"]


def test_the_walk_leaves_per_file_scope_to_the_dispatcher() -> None:
    """The two halves partition the tree, so an in-scope file is reported once, at commit."""
    assert walked({"tool.py": f'ROOT = "{DEV_DRIVE}"'}) == []


def test_the_walk_skips_ignored_vendored_and_binary_files() -> None:
    assert (
        walked(
            {
                ".gitignore": "notes/\n",
                "notes/local.md": f"my checkout: {DEV_DRIVE}",
                "node_modules/pkg/README.md": f"built on {USERS_BACKSLASH}",
                "assets/logo.png": b"\x89PNG\r\n\x1a\n\0\0" + DEV_DRIVE.encode(),
            }
        )
        == []
    )


def test_a_binary_format_without_a_nul_byte_is_not_read() -> None:
    """jacks_corner's PDFs hold no NUL in half a megabyte; their streams read as drive paths."""
    assert walked({"public/docs/report.pdf": "%PDF-1.7\nstream\n" + DEV_DRIVE + "\nendstream\n"}) == []


def test_the_walk_never_opens_a_dotenv() -> None:
    """A committed `.env` is committed-credential's finding, by name; nothing else reads it."""
    assert walked({".env": f"EXPORT_DIR={DEV_DRIVE}"}) == []


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "absolute-machine-path cases"))
