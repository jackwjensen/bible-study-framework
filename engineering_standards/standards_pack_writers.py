#!/usr/bin/env python3
"""`pack-writer-newline`: a pack writer that lets the platform choose its line endings.

WHAT WENT WRONG. `Path.write_text` opens in TEXT mode, so on Windows every `\\n` it writes
becomes `\\r\\n`. Two modules here write files INTO a consuming repository, which then commits
them -- `standards_deps_record` (`.standards-dependencies.json`) and `standards_baseline`
(`.standards-baseline.json`) -- and both wrote CRLF for months. A CRLF blob in a repository
whose `core.autocrlf` is `input` shows as modified with byte-identical content and cannot be
made clean, so it aborts a merge over a file nobody edited. Measured in allegro-it-services on
2026-11-23, where it cost a real merge attempt; both writers were fixed the same day.

WHY A REPAIRED DEFECT STILL EARNS A RULE, which is the whole argument for this module. The
bug was invisible from both sides at once. On the machine writing the wrong bytes,
`core.autocrlf=input` normalises them on check-in, so the committed blob is right and
`git status` is clean -- the only machine that could notice is the one that cannot. And every
reader in the pack's own suites went through `read_text` or `json.loads`, which translate or
ignore newlines, so a file written entirely in CRLF read back identical: no amount of further
testing in that style could have found it. Something that leaves no trace in the repository
that writes it and no trace in the tests that read it will come back the moment a third
writer is added, and nothing would object.

WHAT THIS DECIDES, AND WHAT IT DELIBERATELY DOES NOT. "Does this write land in a file that a
repository commits?" is NOT decidable from the call. All three writes in this pack's non-test
modules are `<expr>.write_text(...)`, syntactically identical, and the third
(`standards_deps_cache`) writes to the platform's cache home -- outside any repository, where
the newline genuinely does not matter. So this rule asks the question that IS decidable:
whether a write states its newline at all. The residue -- "this particular file is not
committed" -- is carried by a line exemption with a written reason, which is this pack's own
ladder applied to itself: promote the decidable half, and leave what is left to prose a human
can read and disagree with.

LINE-SCOPED, not file-scoped, for the reason `changing-a-rule.md` gives: one module can hold
both a committed-file write and a cache write, and a header marker would silently excuse both.

SCOPED TO THE PACK, like `pack-no-debt`, via `is_the_pack_itself`. A consuming repo's
`write_text` calls are overwhelmingly legitimate -- logs, caches, build output, files no git
ever sees -- so firing there would put a wall of findings in front of every adopted repo and
invite exactly the baselining this pack argues against. The defect this guards is the
SUPPLIER's: these are the files the pack writes into other people's repositories.

Not in `NEVER_BASELINED`, and it needs no entry: the pack cannot hold a baseline at all --
`pack-no-debt` reports `.standards-baseline.json` in this repo as a violation in its own
right -- so there is nothing here for a baseline to grandfather.

Source of truth: engineering-standards/engineering_standards/standards_pack_writers.py
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

from standards_core import Violation, warn_unreadable
from standards_exemptions import line_exemption_reason
from standards_pack_identity import PACK_DIRECTORY, is_the_pack_itself
from standards_tree import walk_repository

RULE = "pack-writer-newline"

# There is no binary form of `write_text`: reaching it at all means text mode.
TEXT_WRITE_METHOD = "write_text"

# Modes that WRITE. A read translates nothing anyone commits, and a binary mode translates
# nothing at all -- `write_bytes` and `open(..., "wb")` are the correct way to control the
# bytes exactly, and are deliberately not findings.
WRITING_MODES = ("w", "a", "x")
BINARY_FLAG = "b"

# The openers that return a TEXT stream. `os.fdopen` is here because leaving it out made this
# rule report zero findings on its first run while `standards_deps_cache` was opening its
# cache with exactly that call -- a result indistinguishable from a dead check. Any opener
# whose stream is later written to translates newlines the same way; the spelling is not the
# property that matters, so this is a list of spellings rather than a guess about intent.
OPENER_NAMES = frozenset({"open", "fdopen"})

# Receivers whose `open` takes the FILE first, like the builtin. `Path.open(mode)` names no
# file at all, so its mode is the first argument instead -- the position is what differs, and
# the receiver is what tells them apart.
#
# The mode's POSITION is read, never its shape. Searching the arguments for something that
# looks like a mode was tried first and was wrong: `open("x", "wb")` reported a binary write,
# because the FILENAME "x" is itself a valid mode (exclusive create), so it matched before
# the real mode was reached. Caught by this rule's own binary case. A false positive is the
# expensive failure for a scanner rule -- it is what gets the rule switched off -- so a fifth
# opener gets a line here rather than a heuristic that cannot be wrong about four.
FILE_FIRST_RECEIVERS = frozenset({"io", "os", "codecs"})

# `newline` is the sixth parameter of the builtin and the fifth of `Path.open`, so a call
# passing that many positionally has already said what it wants. Nobody in this pack writes
# one, and the guard costs a line against a whole class of false positive.
MOST_POSITIONAL_ARGUMENTS_BEFORE_NEWLINE = 4


def _states_newline(call: ast.Call) -> bool:
    if any(keyword.arg == "newline" for keyword in call.keywords):
        return True
    return len(call.args) > MOST_POSITIONAL_ARGUMENTS_BEFORE_NEWLINE


def _is_opener(call: ast.Call) -> bool:
    """`open(...)`, `<path>.open(...)`, `os.fdopen(...)` -- whatever hands back a stream."""
    if isinstance(call.func, ast.Name):
        return call.func.id in OPENER_NAMES
    return isinstance(call.func, ast.Attribute) and call.func.attr in OPENER_NAMES


def _mode_index(call: ast.Call) -> int:
    """Which positional argument holds this opener's mode."""
    if isinstance(call.func, ast.Name):
        return 1  # the builtin: open(file, mode)
    if call.func.attr == "fdopen":
        return 1  # os.fdopen(fd, mode)
    receiver = call.func.value
    if isinstance(receiver, ast.Name) and receiver.id in FILE_FIRST_RECEIVERS:
        return 1  # io.open(file, mode), codecs.open(file, mode)
    return 0  # <path>.open(mode)


def _written_text_mode(call: ast.Call) -> str | None:
    """The text mode an opener writes in, or None when it is not a text-mode write.

    A `mode=` keyword is read first because it is unambiguous; otherwise exactly the one
    positional slot that holds the mode is read. A call with no mode at all is reading, which
    writes nothing, and a mode this cannot read as a literal yields None rather than a guess
    -- a computed mode is nobody's bug yet, and inventing a finding for one is how a rule
    earns the reputation that gets it switched off.
    """
    mode_node = next(
        (keyword.value for keyword in call.keywords if keyword.arg == "mode"),
        None,
    )
    if mode_node is None:
        index = _mode_index(call)
        mode_node = call.args[index] if len(call.args) > index else None

    if not isinstance(mode_node, ast.Constant) or not isinstance(mode_node.value, str):
        return None

    mode = mode_node.value
    if BINARY_FLAG in mode or not any(flag in mode for flag in WRITING_MODES):
        return None
    return mode


def _unstated_newline_writes(source: str, path: Path) -> list[tuple[int, str]]:
    """Every text-mode write in one module that does not say what newline it wants."""
    found: list[tuple[int, str]] = []
    for node in ast.walk(ast.parse(source, filename=str(path))):
        if not isinstance(node, ast.Call) or _states_newline(node):
            continue
        # `**options` could be carrying `newline`, and nothing textual can tell. Reporting it
        # would be a finding nobody can act on without rewriting the call, so it is skipped --
        # and no writer in this pack uses the shape, which is why that is not a hole worth prose.
        if any(keyword.arg is None for keyword in node.keywords):
            continue

        if isinstance(node.func, ast.Attribute) and node.func.attr == TEXT_WRITE_METHOD:
            found.append((node.lineno, "write_text(...)"))
        elif _is_opener(node):
            mode = _written_text_mode(node)
            if mode:
                found.append((node.lineno, f'open(..., "{mode}")'))
    return found


def pack_modules(repo_root: Path) -> Iterator[Path]:
    """The pack's own non-test Python, `dev/` included.

    Tests are excluded because a test writes its fixtures into a temporary directory that no
    git will ever see, so the newline there is nobody's business -- and there are over two
    hundred such writes, which would bury the three that matter.

    Walked through `walk_repository` rather than `rglob`, because a shipped module gets no
    walker of its own: `test_standards_tree` fails the push on a second one, on the grounds
    that a dozen walkers each deciding for itself what to prune is the incident that rule was
    written after. Walking from the ROOT and filtering to the package costs one pruned pass
    and keeps that single entry point, which `rglob` would have bypassed along with every
    exclusion it applies.
    """
    package = repo_root / PACK_DIRECTORY
    found: list[Path] = []
    for directory, _subdirectories, names in walk_repository(repo_root):
        here = Path(directory)
        if package != here and package not in here.parents:
            continue
        found.extend(here / name for name in names if name.endswith(".py") and not name.startswith("test_"))
    yield from sorted(found)


def check_pack_writers(repo_root: Path) -> Iterator[Violation]:
    """Text-mode writes in the pack's own modules that leave the newline to the platform."""
    if not is_the_pack_itself(repo_root):
        return

    for path in pack_modules(repo_root):
        try:
            source = path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError as error:
            warn_unreadable(path, error, f"'{RULE}' did not check it for text-mode writes")
            continue

        try:
            writes = _unstated_newline_writes(source, path)
        except SyntaxError:
            # A module CPython could not import either. The suite fails on it far louder than
            # this rule would, and reporting it here would blame the wrong thing.
            continue

        lines = source.splitlines()
        for line_number, shape in writes:
            if line_exemption_reason(lines, line_number - 1, RULE):
                continue
            yield Violation(
                path=path,
                line=line_number,
                rule=RULE,
                message=(
                    f"{shape} writes in text mode without stating `newline`, so on Windows "
                    "every '\\n' becomes '\\r\\n'. The files this pack writes into a consuming "
                    "repository are committed there, and a CRLF blob shows as modified with "
                    "byte-identical content, which aborts a merge over a file nobody edited "
                    '(measured 2026-11-23). Pass newline="\\n". If this file is NOT committed '
                    "-- a cache or a temp file outside any repository -- say so in a line "
                    "exemption, because the call alone cannot tell."
                ),
            )
