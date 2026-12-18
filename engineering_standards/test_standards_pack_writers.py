#!/usr/bin/env python3
"""Cases for `pack-writer-newline`: does the signal fire, and does it stay quiet?

Both halves, per `docs/changing-a-rule.md`. The second half is not ceremony here: the first
version of this rule reported ZERO findings against the whole pack while
`standards_deps_cache` was opening its cache with `os.fdopen(handle, "w")` -- a result
indistinguishable from a dead check, and found only by asking why zero was plausible. That is
the same failure the docs record for `paged-without-order`, and it is why the opener list is
asserted here one spelling at a time.

Run: python test_standards_pack_writers.py   (or pytest)
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from standards_pack_identity import PACK_DIRECTORY  # noqa: E402
from standards_pack_writers import check_pack_writers  # noqa: E402
from standards_selftest import run_module_tests  # noqa: E402

# EVERY CASE HERE IS SYNTHETIC, in a temporary directory. This file ships to every consumer,
# whose CI runs `pytest engineering_standards/`, so it must never walk a real tree from the
# repo root: `parents[1]` there is the CONSUMER's root, which is how
# `seeded-credential-config`'s self-test came to walk allegro-it-services' node_modules and
# fail that repo's deploy (2026-10-14). The one case that reads the pack's real source lives
# in `dev/test_pack_self.py`, which never ships -- see docs/changing-a-rule.md.
MARKER = Path("dev") / "pack_manifest.py"


def module_source(*lines: str) -> str:
    """A module body from one line per argument, so a case reads as the code it tests."""
    return chr(10).join(lines) + chr(10)


def pack_like(root: Path, source: str, name: str = "standards_writer.py") -> Path:
    """A directory shaped enough like the pack for `is_the_pack_itself` to say yes."""
    package = root / PACK_DIRECTORY
    (package / MARKER.parent).mkdir(parents=True)
    (package / MARKER).write_text("# the self marker" + chr(10), encoding="utf-8", newline="\n")
    (package / name).write_text(source, encoding="utf-8", newline="\n")
    return root


def findings(source: str, name: str = "standards_writer.py") -> list[str]:
    with tempfile.TemporaryDirectory() as tmp:
        root = pack_like(Path(tmp), source, name)
        return [f"{violation.path.name}:{violation.line}" for violation in check_pack_writers(root)]


def test_every_opener_spelling_is_caught() -> None:
    """One case per spelling, because the missed one is invisible in an aggregate count."""
    writers = {
        "write_text": module_source("from pathlib import Path", "Path('out').write_text('hi', encoding='utf-8')"),
        "builtin open": module_source("open('out', 'w').write('hi')"),
        "builtin open with mode=": module_source("open('out', mode='w').write('hi')"),
        "Path.open": module_source("from pathlib import Path", "Path('out').open('w').write('hi')"),
        # The spelling that made version one of this rule report zero findings pack-wide.
        "os.fdopen": module_source("import os", "os.fdopen(3, 'w').write('hi')"),
        "io.open": module_source("import io", "io.open('out', 'w').write('hi')"),
        "append mode": module_source("open('out', 'a').write('hi')"),
        "exclusive create": module_source("open('out', 'x').write('hi')"),
    }
    for description, source in writers.items():
        assert findings(source), f"{description} writes text and was not reported"


def test_a_write_that_states_its_newline_is_not_a_finding() -> None:
    stated = {
        "write_text": module_source(
            "from pathlib import Path",
            "Path('out').write_text('hi', encoding='utf-8', newline=chr(10))",
        ),
        "open": module_source("open('out', 'w', newline=chr(10)).write('hi')"),
        "os.fdopen": module_source("import os", "os.fdopen(3, 'w', newline=chr(10)).write('hi')"),
        # Positionally: open(file, mode, buffering, encoding, errors, newline). Already said.
        "newline passed positionally": module_source("open('out', 'w', -1, 'utf-8', None, chr(10)).write('hi')"),
    }
    for description, source in stated.items():
        assert not findings(source), f"{description} says what it wants and must not be reported"


def test_bytes_and_reads_are_never_findings() -> None:
    """Binary translates nothing, and a read writes nothing -- neither has a newline to state."""
    quiet = {
        "write_bytes": module_source("from pathlib import Path", "Path('out').write_bytes(b'hi')"),
        # The filename here is "x", which is ALSO a valid mode (exclusive create). The first
        # version of this rule searched the arguments for anything mode-shaped and duly
        # reported this binary write as text. Keep the adversarial name: it is the regression
        # case for reading the mode's position rather than guessing at its shape.
        "binary open, filename shaped like a mode": module_source("open('x', 'wb').write(b'hi')"),
        "binary append": module_source("open('out', 'ab').write(b'hi')"),
        "read": module_source("open('out').read()"),
        "explicit read": module_source("open('out', 'r').read()"),
        "read_text": module_source("from pathlib import Path", "Path('out').read_text(encoding='utf-8')"),
        "binary Path.open": module_source("from pathlib import Path", "Path('out').open('wb').write(b'hi')"),
    }
    for description, source in quiet.items():
        assert not findings(source), f"{description} must not be reported"


def test_a_line_exemption_with_a_reason_silences_one_write() -> None:
    """The judgment half: the call cannot say whether its file is committed, so prose does."""
    source = module_source(
        "from pathlib import Path",
        "# standards: pack-writer-newline exempt -- written to the platform cache home,",
        "# never inside a repository, so no git ever sees these bytes",
        "Path('x').write_text('hi', encoding='utf-8')",
    )
    assert not findings(source), "a line exemption with a real reason must silence the write"


def test_a_line_exemption_without_a_reason_silences_nothing() -> None:
    """The reason floor is the rule -- a bare marker is a switch, and this pack has none."""
    source = module_source(
        "from pathlib import Path",
        "# standards: pack-writer-newline exempt -- cache",
        "Path('x').write_text('hi', encoding='utf-8')",
    )
    assert findings(source), "a marker under the reason floor must not excuse anything"


def test_tests_are_not_scanned_and_consumers_are_not_scanned() -> None:
    """Two scopes in one case, because both are about where this rule does NOT apply.

    A test writes fixtures into a temp directory no git will ever see -- there are over two
    hundred such writes in this pack, and reporting them would bury the three that matter.
    And a consuming repo's writes are its own business: firing there would put a wall of
    findings in front of every adopted repo, which is how a rule gets baselined away.
    """
    writer = "from pathlib import Path" + chr(10) + "Path('x').write_text('hi', encoding='utf-8')" + chr(10)
    assert not findings(writer, name="test_standards_writer.py"), "a test file is not the subject"

    with tempfile.TemporaryDirectory() as tmp:
        consumer = Path(tmp)
        package = consumer / PACK_DIRECTORY
        package.mkdir(parents=True)
        # The pack's modules, WITHOUT the self marker: exactly how an adopted repo looks.
        (package / "standards_writer.py").write_text(writer, encoding="utf-8", newline="\n")
        assert not list(check_pack_writers(consumer)), "only the pack itself is in scope"


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "pack writer newlines"))
