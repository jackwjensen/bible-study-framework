"""Cases for the text residue: the tracked files outside the per-file scope, and the credential
rule's reach into them (2026-12-18).

THE CASE THAT FORCED IT. An external audit of a vendor's Go/Next.js system found a live Stripe
secret key in a tracked extensionless file named `doc`, and an admin JWT plus passwords in
`Makefile` comments -- in a repository the whole-tree scan called clean, because the credential
rule only read the per-file scope. Every case below is one of those shapes, or the boundary that
keeps the widened rule quiet on the prose and lockfiles it now also reads.

EVERY CREDENTIAL FIXTURE IS ASSEMBLED AT RUNTIME, never written as a literal -- see
test_standards_secrets.py for why a detector's own suite must not trip it.

Run: python test_standards_text_files.py   (or pytest)
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from standards_core import CheckConfig  # noqa: E402
from standards_scan import candidate_files, collect_violations  # noqa: E402
from standards_secrets import (  # noqa: E402
    SECRET_RULE,
    check_committed_credentials,
    check_credentials_in_text,
    is_recipe_or_note,
    known_format,
)
from standards_selftest import run_module_tests  # noqa: E402
from standards_text_files import is_text_residue, read_text  # noqa: E402

PAYLOAD = "A" * 24
STRIPE = "sk_" + "live_" + PAYLOAD
# Three base64url segments; header and payload are JSON objects, so both open with `eyJ`.
JWT = "eyJ" + "hbGciOiJIUzI1NiJ9" + "." + "eyJ" + "zdWIiOiJhZG1pbiJ9xx" + "." + "S" * 43
PASSWORD = "Hunter" + "2" * 8
CONFIG = CheckConfig()


def text_findings(name: str, *lines: str) -> list[str]:
    return [v.message for v in check_credentials_in_text(Path(name), list(lines))]


def source_findings(name: str, *lines: str) -> list[str]:
    return [v.message for v in check_committed_credentials(Path(name), list(lines))]


# ---- the residue reader ----------------------------------------------------------------------


def test_the_audit_files_are_residue_and_get_read() -> None:
    """`doc`, `Makefile` and a `.http` file are outside the per-file scope -- which is exactly
    why no rule read them -- and inside the residue, which is what reads them now."""
    with tempfile.TemporaryDirectory() as tree:
        root = Path(tree)
        for name in ("doc", "Makefile", "api.http", "README.md"):
            (root / name).write_text("x\n", encoding="utf-8")
            assert is_text_residue(root / name, root, CONFIG), name
        (root / "app.py").write_text("x = 1\n", encoding="utf-8")
        assert not is_text_residue(root / "app.py", root, CONFIG), "per-file scope, not residue"


def test_a_dotenv_is_never_residue() -> None:
    """Decided by its name in the per-file scope and never opened -- the residue must not be a
    second door into it."""
    with tempfile.TemporaryDirectory() as tree:
        root = Path(tree)
        (root / ".env.staging").write_text("x\n", encoding="utf-8")
        assert not is_text_residue(root / ".env.staging", root, CONFIG)


def test_a_binary_is_not_read() -> None:
    with tempfile.TemporaryDirectory() as tree:
        blob = Path(tree) / "doc"
        blob.write_bytes(b"\x00\x01" + STRIPE.encode())
        assert read_text(blob, SECRET_RULE) is None


# ---- the credential rule over the residue ---------------------------------------------------


def test_a_live_key_in_an_extensionless_note_is_caught() -> None:
    """The audit's headline: a live Stripe key in a file called `doc`."""
    assert text_findings("doc", "stripe secret", STRIPE)


def test_a_jwt_is_a_known_format() -> None:
    assert known_format(f"curl -H 'Authorization: Bearer {JWT}'") == "a signed JSON Web Token"
    assert known_format("eyJ.eyJ.") is None, "the bare prefix is documentation, not a token"


def test_a_token_and_a_password_in_makefile_comments_are_caught() -> None:
    """The audit's second case: an admin JWT and a login pasted into Makefile comments."""
    assert text_findings("Makefile", f"# admin token: {JWT}")
    assert text_findings("Makefile", f"""# curl -d '{{"email":"a@b.dk","password":"{PASSWORD}"}}'""")


def test_a_password_in_an_http_request_file_is_caught() -> None:
    assert text_findings("login.http", "{", f'  "password": "{PASSWORD}"', "}")


def test_prose_and_lockfiles_get_the_format_tier_only() -> None:
    """The boundary that keeps the widened rule alive: a translation file's `"password":
    "Adgangskode"` and a README's `password: <yours>` are not credentials."""
    assert not is_recipe_or_note(Path("da.json"))
    assert not text_findings("da.json", '"password": "Adgangskode"')
    assert not text_findings("README.md", "password: SomethingLong")
    assert text_findings("README.md", f"key: {STRIPE}"), "a known format is caught anywhere"


def test_a_line_exemption_still_works_in_the_residue() -> None:
    reason = "a documented sample token from the vendor's public docs that works nowhere"
    assert not text_findings("Makefile", f"# standards: {SECRET_RULE} exempt -- {reason}", f"# {JWT}")


# ---- a language the pack does not support --------------------------------------------------


def test_an_unsupported_language_still_gets_the_format_tier() -> None:
    """The pack supports no Go (Jack, 2026-12-18), so a `.go` file is residue, not source: no
    language rule reads it, but a live key in it is still a live key."""
    with tempfile.TemporaryDirectory() as tree:
        root = Path(tree)
        go = root / "config.go"
        go.write_text(f'var key = "{STRIPE}"\nvar Password = "{PASSWORD}"\n', encoding="utf-8")
        scope = candidate_files(root, CONFIG)
        assert go in scope.residue and go not in scope.paths
        assert [v.line for v in collect_violations(root, CONFIG, {}, scope)] == [1]


# ---- end to end: a staged Makefile blocks the COMMIT ----------------------------------------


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


def test_a_staged_makefile_with_a_token_fails_the_commit_scan() -> None:
    """The commit is the boundary for a credential: the residue must be read at --staged, not
    only on the whole-tree scan, or the token is in history before anything says so."""
    with tempfile.TemporaryDirectory() as tree:
        repo = Path(tree) / "repo"
        repo.mkdir()
        env = _git_env(Path(tree))
        subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
        (repo / "Makefile").write_text(f"login:\n\t# {JWT}\n", encoding="utf-8")
        subprocess.run(["git", "add", "Makefile"], cwd=repo, env=env, check=True)
        limits = Path(__file__).resolve().parent / "check-source-limits.py"
        done = subprocess.run(
            [sys.executable, str(limits), "--root", str(repo), "--staged"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        output = done.stdout + done.stderr
        assert f"Makefile:2: [{SECRET_RULE}]" in output, output
        assert JWT not in output, "the finding echoed the token"


def test_collect_violations_reads_the_residue() -> None:
    with tempfile.TemporaryDirectory() as tree:
        root = Path(tree)
        (root / "doc").write_text(f"{STRIPE}\n", encoding="utf-8")
        scope = candidate_files(root, CONFIG)
        assert root / "doc" in scope.residue
        assert [v.rule for v in collect_violations(root, CONFIG, {}, scope)] == [SECRET_RULE]


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "text residue cases"))
