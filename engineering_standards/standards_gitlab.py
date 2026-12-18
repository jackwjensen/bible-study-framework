#!/usr/bin/env python3
"""CI that exists, on the host the code actually lives on -- and on GitLab, a deploy that waits.

Rules here: ci-missing, and deploy-gate's GitLab dialect (`check_gitlab_deploy_gate`).

THE CASE (external audit of a vendor's system, 2026-12-18). The repository's remote was a
GitLab project that had run ZERO pipelines. It carried no `.gitlab-ci.yml` (the .gitignore hid
it -- see gitignore-build-recipe), so nothing built, tested or gated anything; deploys happened
from a developer's disk. `deploy-gate` read only `.github/workflows/`, so a GitLab repository
was invisible to it, and a repository with no CI file at all gave it nothing to read: a rule
driven by files cannot report a file that is not there. The pack's founding thesis -- only the
standards with a CI job gating deploy never rotted -- was silently out of reach.

ci-missing, REPO-LEVEL. The remote names the host, and the host names where CI lives:
`.gitlab-ci.yml` for GitLab, `.github/workflows/` for GitHub. A repository with no remote, or a
host this module does not know, says nothing -- silence where the question cannot be decided.
Gated on `checkComposeConventions` with the rest of the deployment-contract family: a repo that
has declared it ships no stack (a library, a notes repository) has declared this too.

deploy-gate on GitLab, PER FILE. GitLab gates differently from GitHub, and the rule follows
GitLab's semantics rather than pretending they are GitHub's:
  * STAGES ARE A GATE. A job runs only after every job of every earlier stage has passed, so a
    deploy job in a stage after `test` is gated without writing `needs:` at all.
  * `needs:` REPLACES the stage gate. A non-empty list waits for exactly those jobs; an EMPTY
    one -- `needs: []` -- starts the job at once, before anything has passed. That is the
    ungated deploy in GitLab's spelling, and the sharpest finding here.
  * A deploy job is one whose name or stage starts with `deploy`, as in the GitHub dialect.
  * `extends:` is followed through templates in the same file. A file that `include:`s others
    can hide stages and jobs this reader cannot see, so there only `needs: []` is reported.

Source of truth: engineering-standards/engineering_standards/standards_gitlab.py
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from standards_compose import DEPLOY_GATE_RULE
from standards_config import CheckConfig
from standards_core import Violation
from standards_git import remote_urls
from standards_scope import GITLAB_CI_FILENAME

CI_MISSING_RULE = "ci-missing"

# GitLab's defaults when a file declares no `stages:`, and a job's stage when it names none.
DEFAULT_STAGES = (".pre", "build", "test", "deploy", ".post")
DEFAULT_JOB_STAGE = "test"

# Top-level keys that are configuration, never a job.
RESERVED_KEYS = frozenset(
    {"default", "include", "stages", "variables", "workflow", "image", "services", "cache", "before_script"}
    | {"after_script", "spec", "types"}
)

# A job name may be quoted, and a quoted one may hold a colon (`"deploy:prod":`).
_TOP_LEVEL_KEY = re.compile(r"""^(?:["'](?P<quoted>[^"']+)["']|(?P<bare>[^\s#"'\-][^:]*?))\s*:(?P<rest>.*)$""")
_NESTED_KEY = re.compile(r"^(?P<indent>\s+)(?P<name>[\w-]+):(?P<rest>.*)$")
_LIST_ITEM = re.compile(r"^\s+-\s*(?P<item>.*)$")


@dataclass
class Job:
    """One top-level job: where it starts, and the three keys the gate depends on."""

    name: str
    line: int
    stage: str | None = None
    needs: list[str] | None = None  # None = not declared; [] = declared empty
    extends: list[str] = field(default_factory=list)


def _inline_list(text: str) -> list[str]:
    """`[a, "b"]` or a bare `a` as a list of names."""
    text = text.strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    return [item.strip().strip("\"'") for item in text.split(",") if item.strip()]


def _block(lines: list[str], start: int) -> list[str]:
    """The lines nested under the top-level key at `start`."""
    block: list[str] = []
    for line in lines[start + 1 :]:
        if line.strip() and not line[0].isspace() and not line.startswith(("#", "-")):
            break
        block.append(line)
    return block


def _read_list(rest: str, following: list[str], indent: int) -> list[str]:
    """A key's list value: inline on its own line, or as `- item` lines indented beneath it."""
    if rest.strip():
        return _inline_list(rest)
    items: list[str] = []
    for line in following:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        # YAML lets a sequence sit at its key's OWN indent (`stages:` then `- build` at column
        # 0), so only a non-item line at that indent, or anything shallower, ends the list.
        depth = len(line) - len(line.lstrip())
        if depth < indent or (depth == indent and not line.lstrip().startswith("-")):
            break
        item = _LIST_ITEM.match(" " + line)
        if item and item.group("item").strip():
            items.append(item.group("item").strip())
    return items


def _parse_job(name: str, line_number: int, block: list[str]) -> Job:
    job = Job(name, line_number)
    key_indent: int | None = None
    for index, line in enumerate(block):
        key = _NESTED_KEY.match(line)
        if key is None:
            continue
        indent = len(key.group("indent").expandtabs(2))
        key_indent = indent if key_indent is None else key_indent
        if indent != key_indent:
            continue
        rest, following = key.group("rest"), block[index + 1 :]
        if key.group("name") == "stage":
            job.stage = rest.strip().strip("\"'")
        elif key.group("name") == "needs":
            job.needs = _read_list(rest, following, indent)
        elif key.group("name") == "extends":
            job.extends = _read_list(rest, following, indent)
    return job


def parse_pipeline(lines: list[str]) -> tuple[list[str], dict[str, Job], bool]:
    """(the stage order, every job and template by name, whether the file includes others)."""
    stages: list[str] = list(DEFAULT_STAGES)
    jobs: dict[str, Job] = {}
    includes = False
    for index, line in enumerate(lines):
        top = _TOP_LEVEL_KEY.match(line)
        if top is None:
            continue
        name = (top.group("quoted") or top.group("bare")).strip()
        if name == "stages":
            stages = _read_list(top.group("rest"), lines[index + 1 :], 0)
        elif name == "include":
            includes = True
        elif name not in RESERVED_KEYS:
            jobs[name] = _parse_job(name, index + 1, _block(lines, index))
    return stages, jobs, includes


def _resolved(job: Job, jobs: dict[str, Job]) -> Job:
    """The job with `stage` and `needs` inherited through `extends:` where it sets neither."""
    seen: set[str] = {job.name}
    pending = list(job.extends)
    while pending and (job.stage is None or job.needs is None):
        template = jobs.get(pending.pop(0))
        if template is None or template.name in seen:
            continue
        seen.add(template.name)
        job = Job(
            job.name, job.line, job.stage or template.stage, job.needs if job.needs is not None else template.needs
        )
        pending.extend(template.extends)
    return job


def _is_deploy(job: Job) -> bool:
    return job.name.casefold().startswith("deploy") or (job.stage or "").casefold().startswith("deploy")


def _gate_problem(job: Job, stage_index: dict[str, int], runnable: list[Job], includes: bool) -> str | None:
    """Why this deploy job is ungated, or None when something has to pass first (or it cannot tell)."""
    if job.needs is not None:
        return None if job.needs else "declares `needs: []`, which starts it at once, before any job has passed"
    if includes:
        return None  # stages and jobs may live in an included file this reader cannot see
    position = stage_index.get(job.stage or DEFAULT_JOB_STAGE)
    if position is None:
        return None
    earlier = [other for other in runnable if stage_index.get(other.stage or DEFAULT_JOB_STAGE, position) < position]
    if earlier:
        return None
    return f"runs in stage `{job.stage or DEFAULT_JOB_STAGE}` and no job runs in an earlier stage"


def check_gitlab_deploy_gate(path: Path, lines: list[str]) -> Iterable[Violation]:
    """Flag a GitLab deploy job that nothing has to pass before. See the module docstring."""
    stages, jobs, includes = parse_pipeline(lines)
    stage_index = {stage: index for index, stage in enumerate(stages)}
    runnable = [_resolved(job, jobs) for job in jobs.values() if not job.name.startswith(".")]
    for job in runnable:
        if not _is_deploy(job):
            continue
        problem = _gate_problem(job, stage_index, [other for other in runnable if other is not job], includes)
        if problem is None:
            continue
        yield Violation(
            path=path,
            line=job.line,
            rule=DEPLOY_GATE_RULE,
            message=(
                f"job '{job.name}' {problem}, so nothing has to pass before it ships. Put a check "
                f"job that runs the repo's gates in an earlier stage, or list it in this job's "
                f"`needs:`. Until CI gated deploy, code was first compiled on the production "
                f"server after merge."
            ),
        )


# (host, where its CI lives, what in a remote URL names it). A self-hosted GitLab is matched on
# "gitlab" anywhere in the URL, which is how such hosts are named in practice.
KNOWN_CI = (("GitLab", ".gitlab-ci.yml"), ("GitHub", ".github/workflows/"))
_HOST_MARKERS = {"GitLab": "gitlab", "GitHub": "github.com"}


def _ci_location(url: str) -> tuple[str, str] | None:
    """(host name, where its CI lives) for a remote URL on a host this rule knows."""
    lowered = url.casefold()
    return next(((host, location) for host, location in KNOWN_CI if _HOST_MARKERS[host] in lowered), None)


def _has_ci(repo_root: Path, location: str) -> bool:
    if location == ".gitlab-ci.yml":
        return any(GITLAB_CI_FILENAME.match(entry.name) for entry in repo_root.iterdir())
    workflows = repo_root / ".github" / "workflows"
    return workflows.is_dir() and any(entry.suffix in (".yml", ".yaml") for entry in workflows.iterdir())


def check_ci_present(repo_root: Path, config: CheckConfig) -> Iterable[Violation]:
    """Flag a repository whose remote's host would run CI from a file that does not exist."""
    if not config.check_compose_conventions:
        return
    urls = remote_urls(repo_root) or []
    hosts = {found for found in (_ci_location(url) for url in urls) if found is not None}
    for host, location in sorted(hosts):
        if _has_ci(repo_root, location):
            continue
        elsewhere = [other for other_host, other in KNOWN_CI if other_host != host and _has_ci(repo_root, other)]
        note = f" There is CI in `{elsewhere[0]}`, which {host} never runs." if elsewhere else ""
        yield Violation(
            path=repo_root / location,
            line=1,
            rule=CI_MISSING_RULE,
            message=(
                f"this repository's remote is on {host}, and there is no `{location}`: nothing "
                f"builds, tests or gates a push, and whatever is deployed was built on somebody's "
                f"disk.{note} Add a {host} pipeline with a check job that runs the repo's gates, "
                f"and make any deploy wait for it. If this repository genuinely ships nothing, set "
                f"checkComposeConventions false in .standards.json and say why."
            ),
        )
