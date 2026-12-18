"""Cases for the range arithmetic every advisory finding rests on.

DIRECT, not through a rule, which is the point of the module having been split out: these
assert on tuples, so a boundary that is wrong fails here with the two numbers in the message
rather than as a surprising finding three layers up.

The boundary cases are not decoration. `contains` on an EMPTY window returns True for every
range -- low == high satisfies both halves -- and that is not a hypothetical: truncating a
computed window to `core_parts` produced exactly that and made the PATCHED OpenResty release
read as vulnerable. The rule applies `core_parts` to the version instead, and the case below
pins the arithmetic that made the difference.

Run: pytest test_standards_advisory_ranges.py
"""

from __future__ import annotations

import sys

from standards_advisory_ranges import (
    UNBOUNDED,
    constraint_window,
    contains,
    lowest_fix,
    next_line,
    overlaps,
    parse_version,
    prefix_window,
    spell,
)
from standards_selftest import run_module_tests

# nginx's two branch ranges, half-open, `before` being the release that fixed that branch.
NGINX = (((1, 9, 5), (1, 30, 7)), ((1, 31, 0), (1, 31, 9)))


# ---- reading a version ----------------------------------------------------------------------


def test_a_version_is_read_through_its_suffix() -> None:
    assert parse_version("1.30.6") == (1, 30, 6)
    assert parse_version("1.30.6-alpine") == (1, 30, 6)
    assert parse_version("1.30.6-r0") == (1, 30, 6), "Alpine's rebuild counter is a suffix"
    assert parse_version("1.31.8.1-alpine-fat") == (1, 31, 8, 1)
    assert parse_version("v2.17.1") == (2, 17, 1)


def test_a_tag_naming_no_number_is_unreadable() -> None:
    for text in ("alpine", "latest", "lts", ""):
        assert parse_version(text) is None, text


# ---- the prefix idea ------------------------------------------------------------------------


def test_a_prefix_covers_its_whole_line_and_a_full_version_covers_itself() -> None:
    assert prefix_window((1, 27)) == ((1, 27), (1, 28))
    assert prefix_window((1, 30, 6)) == ((1, 30, 6), (1, 30, 7))
    assert next_line((1, 30, 6)) == (1, 30, 7)


# ---- contains: the strong finding -------------------------------------------------------------


def test_the_release_before_a_fix_is_contained_and_the_fix_is_not() -> None:
    """The pair that makes a half-open range mean what it says."""
    assert contains(prefix_window((1, 30, 6)), NGINX)
    assert not contains(prefix_window((1, 30, 7)), NGINX)


def test_a_higher_release_on_an_unpatched_branch_is_still_contained() -> None:
    """1.31.8 is NUMERICALLY above the 1.30.7 stable fix and still vulnerable -- the case a
    single floor cannot express, and the whole reason this is a range table."""
    assert contains(prefix_window((1, 31, 8)), NGINX)
    assert not contains(prefix_window((1, 31, 9)), NGINX)


def test_a_release_below_every_range_is_not_contained() -> None:
    assert not contains(prefix_window((1, 9, 4)), NGINX)


def test_a_whole_affected_line_is_contained_but_a_straddling_one_is_not() -> None:
    """`1.27` is wholly inside; `1.30` is not, because 1.30.9 would be patched."""
    assert contains(prefix_window((1, 27)), NGINX)
    assert not contains(prefix_window((1, 30)), NGINX)


def test_an_empty_window_is_contained_by_anything() -> None:
    """Not a feature -- a trap, recorded so the next reader does not build one by accident.
    low == high satisfies both halves of every range, so a window whose bounds have collapsed
    reports as vulnerable whatever it holds. `contains`' docstring has the bug this caused."""
    assert contains(((1, 31, 9), (1, 31, 9)), NGINX)


# ---- overlaps: the weak finding ---------------------------------------------------------------


def test_a_straddling_line_overlaps_without_being_contained() -> None:
    """The gap between the two questions, and the two findings the rule makes from it."""
    window = prefix_window((1, 30))
    assert overlaps(window, NGINX) and not contains(window, NGINX)


def test_a_patched_release_overlaps_nothing() -> None:
    for version in ((1, 30, 7), (1, 31, 9), (2, 0, 0)):
        assert not overlaps(prefix_window(version), NGINX), version


def test_an_unbounded_window_overlaps() -> None:
    """A bare `apk add nginx` admits every release there is, including the affected ones."""
    assert overlaps(((0,), UNBOUNDED), NGINX)


# ---- apk constraints ------------------------------------------------------------------------


def test_each_constraint_form_becomes_the_window_it_means() -> None:
    assert constraint_window("", "") == ((0,), UNBOUNDED)
    assert constraint_window("=", "1.30.6-r0") == ((1, 30, 6), (1, 30, 7))
    assert constraint_window("=~", "1.30.7") == ((1, 30, 7), (1, 30, 8))
    assert constraint_window("=~", "1.30") == ((1, 30), (1, 31))
    assert constraint_window(">=", "1.27.5") == ((1, 27, 5), UNBOUNDED)
    assert constraint_window("<=", "1.30.6") == ((0,), (1, 30, 7))


def test_an_unreadable_constraint_has_no_window() -> None:
    """Rather than a window that guesses. The rule skips what it cannot read."""
    assert constraint_window("=", "${NGINX_VERSION}") is None
    assert constraint_window("~", "1.30.7") is None, "an operator apk does not use"


def test_the_forms_that_decide_a_release_clear_the_advisory() -> None:
    """End to end on the arithmetic alone: the form a repo should use comes out clean, and
    every form that admits a vulnerable release does not."""
    assert not overlaps(constraint_window("=~", "1.30.7"), NGINX)
    for operator, text in (("", ""), (">=", "1.27.5"), ("=~", "1.30"), ("=", "1.30.6-r0")):
        assert overlaps(constraint_window(operator, text), NGINX), (operator, text)


# ---- the remedy -------------------------------------------------------------------------------


def test_the_fix_offered_is_the_lowest_one_at_or_above_the_pin() -> None:
    """A 1.27.5 pin is sent to the stable fix, not onto mainline; a 1.31.8 pin to its own."""
    assert lowest_fix((1, 27, 5), NGINX) == (1, 30, 7)
    assert lowest_fix((1, 30, 6), NGINX) == (1, 30, 7)
    assert lowest_fix((1, 31, 8), NGINX) == (1, 31, 9)


def test_a_version_below_every_fix_gets_the_lowest() -> None:
    assert lowest_fix((0,), NGINX) == (1, 30, 7)


def test_no_ranges_means_no_fix_to_name() -> None:
    assert lowest_fix((1, 0, 0), ()) is None


def test_a_version_is_spelled_the_way_it_is_written() -> None:
    assert spell((1, 30, 7)) == "1.30.7"
    assert spell((1, 30)) == "1.30"


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "advisory range arithmetic"))
