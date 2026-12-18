#!/usr/bin/env python3
"""The image a workflow's `docker run` starts -- a dependency like any `image:` line.

Read-only, like the rest of the declared-dependency family: standards_deps_declared calls
`docker_run_images` from its workflow reader, so `dependency-unpinned`, `dependency-advisory`
and the dependency gate all see these images through the one parse they already share.

WHY IT EXISTS (security scan, 2026-12-18): the pack's own ci/check-php.yml linted every PHP file
with `docker run ... php:8.5-cli`, a tag that moves onto every patch release -- and so does any
other image a CI step starts this way. A floating image in CI is the same unreproducible,
unreviewed dependency as a floating `image:` in compose; it was simply in a place no reader
looked.

WHY ONLY THE IMAGE, AND ONLY THE PIN. `standards_php_support` deliberately does NOT read these:
asking "is this PHP release supported?" of every image a job starts would judge `mysql:8` as if
it were the app's runtime. Asking "is this one release?" is right for every image alike, which
is the question this reader serves.

ARGUMENT PARSING, NOT A REGEX. `docker run` options come before the image, and many take a
value (`-v "$PWD:/repo"`, `-w /repo`, `-e KEY=v`), so the first bare word is not necessarily
the image. Options known to take a separate value skip it; any other option is treated as a
flag. A line shlex cannot split, or whose image is built from a variable, declares nothing we
can read -- the same answer `split_image` gives a `$` reference.

Source of truth: engineering-standards/engineering_standards/standards_deps_docker_run.py
"""

from __future__ import annotations

import re
import shlex
from typing import Iterable

DOCKER_RUN = re.compile(r"\bdocker\s+(?:container\s+)?run\b(?P<rest>.*)$")

# Options whose value is the NEXT word when written without `=`. Short forms included.
VALUE_OPTIONS = frozenset(
    {
        "-v", "--volume", "-w", "--workdir", "-e", "--env", "--env-file", "-p", "--publish",
        "--name", "--network", "--net", "-u", "--user", "--entrypoint", "--mount", "-l",
        "--label", "--platform", "--add-host", "--cpus", "-m", "--memory", "-h", "--hostname",
        "--pull", "--restart", "--log-driver", "--log-opt", "--cap-add", "--cap-drop",
        "--device", "--dns", "--expose", "--group-add", "--ipc", "--pid", "--security-opt",
        "--shm-size", "--tmpfs", "--ulimit", "--volumes-from", "--cidfile", "--gpus",
    }
)  # fmt: skip


def _command_text(lines: list[str], index: int, rest: str) -> str:
    """The `docker run` arguments, joined across trailing-backslash continuations."""
    parts = [rest]
    while parts[-1].rstrip().endswith("\\") and index + 1 < len(lines):
        parts[-1] = parts[-1].rstrip()[:-1]
        index += 1
        parts.append(lines[index])
    return " ".join(parts)


def image_argument(arguments: str) -> str | None:
    """The image a `docker run` names, or None when it cannot be read."""
    try:
        words = shlex.split(arguments, comments=True)
    except ValueError:
        return None
    skip_next = False
    for word in words:
        if skip_next:
            skip_next = False
            continue
        if word.startswith("-"):
            skip_next = "=" not in word and word in VALUE_OPTIONS
            continue
        return word
    return None


def docker_run_images(lines: list[str]) -> Iterable[tuple[int, str]]:
    """Each `docker run` image reference in a workflow, with its 1-based line."""
    for index, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            continue
        found = DOCKER_RUN.search(line)
        if found is None:
            continue
        image = image_argument(_command_text(lines, index, found["rest"]))
        if image is not None:
            yield index + 1, image
