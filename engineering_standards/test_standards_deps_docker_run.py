"""Cases for the `docker run` image reader in standards_deps_docker_run.py.

The reader feeds dependency-unpinned, dependency-advisory and the gate, so its whole job is
to name the right word: option VALUES look exactly like images (`-w /repo`, `-v a:b`), and a
reader that took the first bare word would report `/repo` as an unpinned image.
"""

from __future__ import annotations

import sys

from standards_deps_docker_run import docker_run_images, image_argument
from standards_selftest import run_module_tests


def test_option_values_are_skipped() -> None:
    assert image_argument(' --rm -v "$PWD:/repo" -w /repo php:8.5.13-cli php -l') == "php:8.5.13-cli"


def test_an_inline_option_value_is_one_word() -> None:
    assert image_argument(" --network=host --rm mysql:8.4.11") == "mysql:8.4.11"


def test_no_image_and_an_unsplittable_line_read_nothing() -> None:
    assert image_argument(" --rm") is None
    assert image_argument(' --rm "unclosed') is None


def test_continuation_lines_are_joined() -> None:
    lines = ["  docker run --rm \\", "    -w /repo \\", "    php:8.5.13-cli php -v"]
    assert list(docker_run_images(lines)) == [(1, "php:8.5.13-cli")]


def test_container_run_counts_and_compose_run_does_not() -> None:
    lines = ["docker container run redis:7.4.2", "docker compose run web", "# docker run mysql:8"]
    assert list(docker_run_images(lines)) == [(1, "redis:7.4.2")]


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "docker run reader cases"))
