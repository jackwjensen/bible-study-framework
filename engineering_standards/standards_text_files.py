#!/usr/bin/env python3
"""The tracked text files no per-file rule reads, and how to read one safely.

THE RESIDUE. `standards_scope.should_check` decides which files the per-file rules see, and it
is deliberately narrow: `.md`, `.ps1`, a `Makefile`, an extensionless `doc` file and a `.http`
request file are all outside it, because the length and naming rules would start judging prose
and scripts they have no opinion about. Two rules must still read them, because what they look
for does not care what kind of file it is in:

  absolute-machine-path   a drive-letter or home-folder path in a README or a script
                          (standards_machine_paths, whole-tree scans).
  committed-credential    a live key pasted into a note, a token in a Makefile comment
                          (standards_secrets, at the COMMIT stage as well -- the commit is the
                          boundary for a credential, see that module).

Split out of standards_machine_paths on 2026-12-18, when the credential rule became the second
reader. It cannot live in standards_secrets, which standards_scope imports: this module needs
`should_check`, so putting it there would be an import cycle. And it must not be a second copy:
"which files are text" decided twice is the drift a shared predicate exists to prevent.

FOUND THE HARD WAY (external audit of a vendor's Go/Next.js system, 2026-12-18). A live Stripe
secret key sat in a tracked extensionless file named `doc`, and an admin JWT plus passwords in
`Makefile` comments. The whole-tree scan called the repository clean, because the credential
rule only ever read files in the per-file scope.

Source of truth: engineering-standards/engineering_standards/standards_text_files.py
"""

from __future__ import annotations

from pathlib import Path

from standards_core import CheckConfig, warn_unreadable
from standards_scope import is_excluded, should_check
from standards_secrets import is_never_read

# A file this large is data -- a corpus, a dataset, a bundle -- not text somebody typed into.
# Reading it would cost the push more than any rule could ever find in it.
MAX_TEXT_BYTES = 5 * 1024 * 1024

# A NUL byte anywhere is how git itself decides a file is binary -- but not every binary format
# has one. Two PDFs in jacks_corner hold none in half a megabyte, and their compressed streams
# read as a drive path five times each on the first calibration run of absolute-machine-path.
# So the formats the estate commits are also named. A miss here costs a false finding a marker
# can answer; the NUL test still catches whatever this list forgets.
BINARY_SUFFIXES = frozenset(
    {
        ".pdf",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".avif",
        ".ico",
        ".bmp",
        ".tif",
        ".tiff",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".eot",
        ".zip",
        ".gz",
        ".7z",
        ".tar",
        ".docx",
        ".dotx",
        ".xlsx",
        ".pptx",
        ".mp3",
        ".mp4",
        ".wav",
        ".webm",
        ".exe",
        ".dll",
        ".pyc",
    }
)


def read_text(path: Path, purpose: str) -> list[str] | None:
    """The file's lines if it is text worth reading, None for binary, oversized or unreadable.

    `purpose` names the rule in the warning an unreadable file prints: a skip that says nothing
    reads exactly like a clean file.
    """
    if path.suffix.casefold() in BINARY_SUFFIXES:
        return None
    try:
        if path.stat().st_size > MAX_TEXT_BYTES:
            return None
        data = path.read_bytes()
    except OSError as error:
        warn_unreadable(path, error, f"{purpose} could not examine this file")
        return None
    if b"\0" in data:
        return None
    return data.decode("utf-8-sig", errors="replace").splitlines()


def is_text_residue(path: Path, repo_root: Path, config: CheckConfig) -> bool:
    """Whether this file is read only by the residue readers: in the repository, outside the
    per-file scope, and not excluded -- not vendored, generated, build output, the pack's own
    copy, or a file decided by its name and never opened (`.env`, key material).

    The partition against `should_check` is what keeps any line from being reported twice.
    """
    if should_check(path, repo_root, config) or is_never_read(path):
        return False
    return not is_excluded(path, repo_root, config)
