"""Decisions: who tested a claim, when, and with what result.

A decision is its own file kind (`decisions/<id>.md`), because a later ruling must be able to
name an earlier one (`appealed_to`, `overturned_by`) and the outcome belongs to the pair of
decision and finding, so an appeal reverses a ruling without editing it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import study_corpus
from build_index import validate, validate_decisions
from study_sections import section_decisions
from study_words import words_for

RULING = """---
id: hr-2026-1
title: Højesterets dom om ligeløn
decided_by: Højesteret
level: 3
date: 2026-03-14
reference: U.2026.1234H
outcomes:
  - finding: equal-pay-covers-bonus
    outcome: upheld
  - finding: bonus-is-pay
    outcome: partly-upheld
---

The reader's own notes on the ruling.
"""


@pytest.fixture()
def decisions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    folder = tmp_path / "decisions"
    folder.mkdir()
    (folder / "hr-2026-1.md").write_text(RULING, encoding="utf-8")
    monkeypatch.setattr(study_corpus, "DECISIONS_DIR", folder)
    return study_corpus.load_decisions()


FINDINGS = {"equal-pay-covers-bonus", "bonus-is-pay"}


def test_a_decision_is_read_with_its_outcomes_in_order(decisions: dict) -> None:
    ruling = decisions["hr-2026-1"]
    assert (ruling["decided_by"], ruling["date"], ruling["reference"]) == ("Højesteret", "2026-03-14", "U.2026.1234H")
    assert ruling["outcomes"] == [("equal-pay-covers-bonus", "upheld"), ("bonus-is-pay", "partly-upheld")]


def test_a_well_formed_decision_validates(decisions: dict) -> None:
    assert validate_decisions(decisions, FINDINGS) == []


def test_an_outcome_naming_an_unknown_finding_is_an_error(decisions: dict) -> None:
    errors = validate_decisions(decisions, {"bonus-is-pay"})
    assert any("unknown finding id 'equal-pay-covers-bonus'" in error for error in errors)


def test_an_outcome_outside_the_vocabulary_is_an_error(decisions: dict) -> None:
    decisions["hr-2026-1"]["outcomes"] = [("bonus-is-pay", "won")]
    assert any("invalid outcome 'won'" in error for error in validate_decisions(decisions, FINDINGS))


def test_a_date_not_in_iso_form_is_an_error(decisions: dict) -> None:
    decisions["hr-2026-1"]["date"] = "14/03/2026"
    assert any("is not YYYY-MM-DD" in error for error in validate_decisions(decisions, FINDINGS))


def test_a_missing_reference_is_an_error(decisions: dict) -> None:
    decisions["hr-2026-1"]["reference"] = ""
    assert any("'reference'" in error for error in validate_decisions(decisions, FINDINGS))


def test_an_appeal_to_an_unknown_decision_is_an_error(decisions: dict) -> None:
    decisions["hr-2026-1"]["appealed_to"] = ["echr-2027-9"]
    assert any("unknown decision id 'echr-2027-9'" in error for error in validate_decisions(decisions, FINDINGS))


def test_a_corpus_without_decisions_validates_as_before() -> None:
    assert validate({}, {}, {}) == ([], [])


def test_the_index_lists_each_ruling_with_its_outcomes_in_the_corpus_s_words(decisions: dict) -> None:
    lines = section_decisions(decisions, {}, words_for("law", "da"))
    assert lines[0] == "## Afgørelser"
    assert "  - equal-pay-covers-bonus: _Medhold_" in lines
    assert "  - bonus-is-pay: _Delvis medhold_" in lines


def test_no_decisions_adds_no_heading() -> None:
    assert section_decisions({}, {}, words_for("default", "en")) == []
