"""Cases for `workflow-permissions` in standards_workflow_permissions.py.

Both halves: the shapes the 2026-12-18 security scan found (no declaration anywhere, which was
every workflow in the pack), and the corrected forms the ci/ templates now ship -- top-level
`permissions:`, or a fragment's job-level block -- which must stay quiet.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from standards_core import CheckConfig
from standards_dispatch import check_source_file
from standards_selftest import run_module_tests
from standards_workflow_permissions import WORKFLOW_PERMISSIONS_RULE, check_workflow_permissions

WORKFLOW = Path(".github/workflows/check.yml")

UNDECLARED = """\
name: Checks
on:
  push:
    branches: [master]
  pull_request:
jobs:
  check:
    runs-on: ubuntu-26.04
    steps:
      - run: echo hi
  deploy:
    needs: check
    runs-on: ubuntu-26.04
    steps:
      - run: echo deploy
"""


def findings(text: str) -> list[int]:
    return [violation.line for violation in check_workflow_permissions(WORKFLOW, text.splitlines())]


def test_every_undeclared_job_is_flagged() -> None:
    assert findings(UNDECLARED) == [7, 11]


def test_top_level_permissions_pass() -> None:
    text = UNDECLARED.replace("jobs:\n", "permissions:\n  contents: read\njobs:\n")
    assert findings(text) == []


def test_top_level_permissions_after_jobs_pass() -> None:
    assert findings(UNDECLARED + "permissions:\n  contents: read\n") == []


def test_job_level_permissions_pass_only_for_that_job() -> None:
    text = UNDECLARED.replace("  check:\n", "  check:\n    permissions:\n      contents: read\n")
    assert findings(text) == [13]


def test_a_fragment_with_job_level_permissions_passes() -> None:
    text = "jobs:\n  check:\n    runs-on: ubuntu-26.04\n    permissions:\n      contents: read\n    steps:\n      - run: x\n"
    assert findings(text) == []


def test_four_space_job_indent_is_read() -> None:
    text = "on: push\njobs:\n    build:\n        runs-on: ubuntu-26.04\n        permissions: read-all\n"
    assert findings(text) == []


def test_permissions_in_a_step_input_is_not_the_job_block() -> None:
    """A `permissions:` key nested deeper (an action input) declares nothing for the job."""
    text = (
        "on: push\njobs:\n  check:\n    runs-on: ubuntu-26.04\n    steps:\n"
        "      - uses: some/action@abc\n        with:\n          permissions: read\n"
    )
    assert findings(text) == [3]


def test_write_all_at_top_is_flagged() -> None:
    text = "on: push\npermissions: write-all\njobs:\n  check:\n    runs-on: x\n"
    assert findings(text) == [2]


def test_write_all_on_a_job_is_flagged() -> None:
    text = "on: push\njobs:\n  check:\n    permissions: write-all\n    runs-on: x\n"
    assert findings(text) == [4]


def test_pull_request_target_is_flagged() -> None:
    text = "on:\n  pull_request_target:\npermissions:\n  contents: read\njobs:\n  a:\n    runs-on: x\n"
    assert findings(text) == [2]


def test_pull_request_target_in_flow_form_is_flagged() -> None:
    text = "on: [push, pull_request_target]\npermissions: {}\njobs:\n  a:\n    runs-on: x\n"
    assert findings(text) == [1]


def test_pull_request_target_in_a_comment_is_ignored() -> None:
    text = "# never pull_request_target here\non: pull_request\npermissions: {}\njobs:\n  a:\n    runs-on: x\n"
    assert findings(text) == []


def test_a_line_marker_exempts_one_job_only() -> None:
    text = UNDECLARED.replace(
        "  deploy:\n",
        f"  # standards: {WORKFLOW_PERMISSIONS_RULE} exempt -- legacy deploy job, token scoped at org level\n  deploy:\n",
    )
    assert findings(text) == [7]


def test_dispatcher_reaches_the_rule() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        target = root / ".github" / "workflows" / "check.yml"
        target.parent.mkdir(parents=True)
        target.write_text(UNDECLARED, encoding="utf-8")
        found = [v.rule for v in check_source_file(target, UNDECLARED.splitlines(), CheckConfig(), {}, root)]
    assert found.count(WORKFLOW_PERMISSIONS_RULE) == 2


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "workflow-permissions cases"))
