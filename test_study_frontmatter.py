#!/usr/bin/env python3
"""Tests for study_frontmatter.py: each case pins one of the data-loss bugs its docstrings name.

Runs two ways, like test_packs.py: `python test_study_frontmatter.py` with nothing but the
standard library, and `pytest` where a runner exists. It imports no other test module: the
parser is the one piece every corpus layout carries.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from study_frontmatter import (
    load_content,
    normalize_list,
    parse_frontmatter,
    split_scalar,
    unquote_scalar,
)


def test_a_quoted_block_item_with_a_colon_is_kept() -> None:
    meta = parse_frontmatter('citations:\n  - "Numbers 22:38"\n  - "John 3:16"\n')
    assert meta["citations"] == ["Numbers 22:38", "John 3:16"]


def test_a_block_list_of_maps_keeps_every_key() -> None:
    meta = parse_frontmatter("edges:\n  - to: f-1\n    kind: supports\n  - to: f-2\n")
    assert meta["edges"] == [{"to": "f-1", "kind": "supports"}, {"to": "f-2"}]


def test_double_quoted_escapes_are_undone() -> None:
    assert unquote_scalar('"\\"False prophet\\" collapses"') == '"False prophet" collapses'


def test_single_quoted_doubled_quote_is_one_quote() -> None:
    assert unquote_scalar("'God''s word'") == "God's word"


def test_a_comma_inside_quotes_does_not_split() -> None:
    assert split_scalar('["Wenham, Genesis 1-15", Kidner]') == ["Wenham, Genesis 1-15", "Kidner"]


def test_an_apostrophe_inside_a_word_is_not_a_quote() -> None:
    assert split_scalar("God's word, grace") == ["God's word", "grace"]


def test_block_list_entries_are_taken_whole_and_deduplicated() -> None:
    assert normalize_list(["Wenham, Genesis 1-15", "Kidner", "Kidner"]) == [
        "Wenham, Genesis 1-15",
        "Kidner",
    ]


def test_a_byte_order_mark_does_not_hide_the_frontmatter() -> None:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "f.md"
        path.write_bytes("\ufeff---\nid: f-1\n---\n\nBody.\n".encode())
        assert load_content(path) == {"meta": {"id": "f-1"}, "body": "Body.\n"}


def test_a_missing_file_loads_as_none() -> None:
    with tempfile.TemporaryDirectory() as directory:
        assert load_content(Path(directory) / "absent.md") is None


def run_all(namespace: dict) -> int:
    """The no-runner path: every test_* in this module, every failure reported."""
    tests = [value for name, value in sorted(namespace.items())
             if name.startswith("test_") and callable(value)]
    failed = 0
    for test in tests:
        try:
            test()
            print(f"ok    {test.__name__}")
        except Exception as error:  # noqa: BLE001 (report every failure, not the first)
            failed += 1
            print(f"FAIL  {test.__name__}: {error!r}")
    print(f"\n{len(tests) - failed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run_all(globals()))
