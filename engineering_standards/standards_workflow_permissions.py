#!/usr/bin/env python3
"""`workflow-permissions`: every GitHub Actions job runs with a token it was given on purpose.

Rule here: workflow-permissions. Three shapes, one question -- what may the job token do?

  NO DECLARATION.  A workflow with no top-level `permissions:`, and a job with none of its own,
                   gets the repository's or organisation's DEFAULT token -- read/write on
                   contents, packages, pull requests and more in every repo created before
                   GitHub flipped that default in 2023. The check job runs the pull request's own
                   code (its tests, its build, the gate commands `.standards.json` declares), so a
                   branch that changes a test can push to master, tag a release or rewrite a
                   workflow with that token. Found in the security scan of 2026-12-18: not one
                   workflow or CI template in the pack declared permissions.
  `write-all`.     The same token, asked for explicitly.
  pull_request_target.  Runs in the context of the BASE repository -- with its secrets and a
                   write token -- while a job that checks out the pull request's head then runs a
                   stranger's code with both. The estate has no use for it; `pull_request` is
                   the trigger the ci/ templates prescribe.

WHY PER JOB AS WELL AS TOP LEVEL. The ci/ templates are FRAGMENTS merged into a repo's existing
deploy workflow, so they declare `permissions:` on the `check` job itself -- the one place a
fragment can carry it. A workflow therefore passes when it declares top-level permissions, or
when every one of its jobs declares its own. A deploy job that genuinely needs more (packages:
write to push an image) says so in its own block, where a reviewer sees it beside the steps
that use it.

LINE-SCOPED. One workflow routinely holds a check job and a deploy job; exempting the deploy
job's missing block must not excuse the check job's. The marker goes on or above the job's
header line, or the trigger line for pull_request_target, naming why.

Text, not YAML: the pack is stdlib-only (no PyYAML), and every workflow rule beside this one
reads the file the same way.

Source of truth: engineering-standards/engineering_standards/standards_workflow_permissions.py
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, NamedTuple

from standards_core import Violation
from standards_exemptions import line_exemption_reason

WORKFLOW_PERMISSIONS_RULE = "workflow-permissions"

TOP_LEVEL_KEY = re.compile(r"^(?P<key>[\w-]+)\s*:")
PERMISSIONS_KEY = re.compile(r"^\s*permissions\s*:\s*(?P<value>[^#]*)")
WRITE_ALL = re.compile(r"^['\"]?write-all['\"]?\s*$")
JOB_HEADER = re.compile(r"^(?P<indent>\s+)(?P<name>[\w-]+)\s*:\s*(?:#.*)?$")
TARGET_TRIGGER = re.compile(r"\bpull_request_target\b")


class Job(NamedTuple):
    name: str
    line: int  # zero-based index of the job's header line
    declares: bool  # a `permissions:` key directly in the job's body
    write_all_at: int | None  # zero-based index of a `permissions: write-all` in the job


def _is_content(line: str) -> bool:
    stripped = line.strip()
    return bool(stripped) and not stripped.startswith("#")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _top_level(lines: list[str]) -> dict[str, int]:
    """Each top-level key and its zero-based line, the first occurrence winning."""
    keys: dict[str, int] = {}
    for index, line in enumerate(lines):
        if line[:1] not in (" ", "\t") and _is_content(line):
            found = TOP_LEVEL_KEY.match(line)
            if found:
                keys.setdefault(found.group("key"), index)
    return keys


def _block_end(lines: list[str], start: int, indent: int) -> int:
    """The first line after `start` whose content sits at `indent` or shallower."""
    for index in range(start + 1, len(lines)):
        if _is_content(lines[index]) and _indent(lines[index]) <= indent:
            return index
    return len(lines)


def _jobs(lines: list[str], jobs_line: int) -> list[Job]:
    end = _block_end(lines, jobs_line, 0)
    body = [index for index in range(jobs_line + 1, end) if _is_content(lines[index])]
    if not body:
        return []
    job_indent = _indent(lines[body[0]])
    jobs: list[Job] = []
    for index in body:
        if _indent(lines[index]) != job_indent:
            continue
        header = JOB_HEADER.match(lines[index])
        if header is None:
            continue
        job_end = _block_end(lines, index, job_indent)
        children = [i for i in range(index + 1, job_end) if _is_content(lines[i])]
        child_indent = min((_indent(lines[i]) for i in children), default=job_indent + 2)
        declares, write_all_at = False, None
        for child in children:
            if _indent(lines[child]) != child_indent:
                continue
            found = PERMISSIONS_KEY.match(lines[child])
            if found:
                declares = True
                if WRITE_ALL.match(found.group("value").strip()):
                    write_all_at = child
        jobs.append(Job(header.group("name"), index, declares, write_all_at))
    return jobs


def _violation(path: Path, index: int, message: str) -> Violation:
    return Violation(path=path, line=index + 1, rule=WORKFLOW_PERMISSIONS_RULE, message=message)


def _trigger_findings(path: Path, lines: list[str], before: int) -> Iterable[Violation]:
    for index in range(before):
        if _is_content(lines[index]) and TARGET_TRIGGER.search(lines[index].split("#", 1)[0]):
            if line_exemption_reason(lines, index, WORKFLOW_PERMISSIONS_RULE):
                continue
            yield _violation(
                path,
                index,
                "`pull_request_target` runs with the BASE repository's secrets and a write token "
                "while the pull request supplies the code -- a checkout of its head then runs a "
                "stranger's code with both. Use `pull_request`, which the ci/ templates "
                "prescribe. If this workflow truly needs it and never checks out the head, "
                "exempt the line and say so.",
            )


def check_workflow_permissions(path: Path, lines: list[str]) -> Iterable[Violation]:
    """Flag a job whose token nobody chose, a `write-all` token, and `pull_request_target`."""
    keys = _top_level(lines)
    jobs_line = keys.get("jobs")
    yield from _trigger_findings(path, lines, jobs_line if jobs_line is not None else len(lines))

    top = keys.get("permissions")
    if top is not None:
        value = PERMISSIONS_KEY.match(lines[top]).group("value").strip()
        if WRITE_ALL.match(value) and not line_exemption_reason(lines, top, WORKFLOW_PERMISSIONS_RULE):
            yield _violation(
                path,
                top,
                "`permissions: write-all` gives every job a token that can push, tag and edit "
                "workflows, and every job here runs code a pull request can change. Declare "
                "`permissions: contents: read` and grant each job only the scope it uses.",
            )
    if jobs_line is None:
        return

    for job in _jobs(lines, jobs_line):
        if job.write_all_at is not None and not line_exemption_reason(
            lines, job.write_all_at, WORKFLOW_PERMISSIONS_RULE
        ):
            yield _violation(
                path,
                job.write_all_at,
                f"job `{job.name}` asks for `permissions: write-all`. Grant the scopes it uses by "
                f"name -- `contents: read`, plus e.g. `packages: write` for an image push.",
            )
        if top is not None or job.declares:
            continue
        if line_exemption_reason(lines, job.line, WORKFLOW_PERMISSIONS_RULE):
            continue
        yield _violation(
            path,
            job.line,
            f"job `{job.name}` declares no `permissions:` and the workflow sets none at the top, "
            f"so it runs with the repository's default token -- read/write in every repo created "
            f"before 2023 -- while executing code a branch can change. Add `permissions:` with "
            f"`contents: read` at the top of the workflow (or on this job), and grant a deploy "
            f"job any wider scope in its own block. See ci/check-dotnet.yml.",
        )
