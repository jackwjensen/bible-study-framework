#!/usr/bin/env python3
"""Tests for the names a sync server lists, against the in-memory server.

A listed slug becomes a file name here (sync_state.item_path). These are what a
server that is broken or not to be trusted could list; none may reach a file
outside the corpus. Shares Env from test_sync.py, and runs the same two ways:
`python test_sync_names.py`, or `pytest`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import sync_state
from sync_plan import split_listing
from test_sync import Env, finding, run_all, synced, with_env


@with_env
def test_a_listed_slug_that_climbs_out_of_the_corpus_is_refused(env: Env) -> None:
    env.server.edit("finding/../../escaped", finding("escaped"))
    code, outcome, text = env.run()
    assert code == 1, text
    assert not list(env.temp.rglob("escaped.md"))
    assert any("../../escaped" in error for error in outcome.errors), outcome.errors
    assert "Not done" in text


@with_env
def test_a_listed_absolute_slug_is_refused(env: Env) -> None:
    target = (env.temp / "elsewhere" / "planted").as_posix()
    env.server.edit(f"finding/{target}", finding("planted"))
    code, outcome, _ = env.run()
    assert code == 1 and outcome.errors
    assert not Path(target + ".md").exists()
    assert not list(env.temp.rglob("planted.md"))


@with_env
def test_a_listed_kind_with_no_folder_is_refused_and_the_rest_still_syncs(env: Env) -> None:
    env.server.edit("secret/x", finding("x"))
    env.server.edit("finding/fine", finding("fine"))
    code, outcome, _ = env.run()
    assert code == 1
    assert env.path("fine").read_bytes() == finding("fine")
    assert outcome.counts == {"pulled": 1}
    assert any("'secret'" in error for error in outcome.errors), outcome.errors


@with_env
def test_a_base_record_with_an_unsafe_key_is_ignored(env: Env) -> None:
    synced(env, "a")
    outside = env.temp / "keep.md"
    outside.write_bytes(b"not the corpus's\n")
    state = env.root / ".sync" / "st.state.jsonl"
    record = json.dumps({"key": "finding/../../keep", "version": "1", "remote_sha": "x",
                         "local_sha": "y"})
    state.write_text(state.read_text(encoding="utf-8") + record + "\n", encoding="utf-8")
    code, _, text = env.run()
    assert code == 0, text
    assert "name no file this corpus can hold" in text
    assert outside.read_bytes() == b"not the corpus's\n"
    assert "../../keep" not in state.read_text(encoding="utf-8")


def test_item_path_refuses_a_name_outside_the_corpus() -> None:
    root = Path("corpus")
    for kind, slug in (("finding", "../x"), ("finding", "/abs"), ("finding", "C:/x"),
                       ("finding", "a\n"), ("secret", "x"), ("finding", "")):
        try:
            sync_state.item_path(root, kind, slug)
        except ValueError:
            continue
        raise AssertionError(f"item_path accepted {kind!r}/{slug!r}")
    assert sync_state.item_path(root, "finding", "a-b") == root / "findings" / "a-b.md"


def test_split_listing_keeps_good_items_and_names_the_rest() -> None:
    good = {"kind": "theme", "slug": "grace"}
    safe, refused = split_listing([good, {"kind": "finding", "slug": "../x"}, "not an item",
                                   {"kind": "finding"}])
    assert safe == [good]
    assert refused == ["'finding'/'../x'", "'None'/'None'", "'finding'/'None'"]
    assert split_listing(None) == ([], [])


if __name__ == "__main__":
    sys.exit(run_all(globals()))
