---
description: A fresh clone builds and tests with nothing but what the repo itself declares
paths: ["**/README*", "**/.env.example", "**/docker-compose*.yml", "**/Dockerfile*", "**/pyproject.toml", "**/requirements*.txt", "**/package.json", "**/composer.json", "**/global.json", "**/.config/dotnet-tools.json", "**/Directory.Build.props", "**/.nvmrc", "**/.python-version", "**/.gitignore", ".github/workflows/*"]
---

# A repo is self-contained

**A fresh clone on a clean machine builds and passes its tests straight away**, with nothing
but the toolchain the repo itself declares (Jack, 2026-10-02). Running it may take **one
documented step** — creating `.env` from `.env.example` — because credentials are never
committed (`secrets.md`). Nothing else: no step from somebody's memory, nothing borrowed from
the developer's machine.

**Whatever the machine provides is an extra layer, never a dependency.** A global gitignore,
user-level git config, a globally installed tool, a PATH entry, an IDE setting: none of it
travels with the clone, so a repo that leans on it works for exactly one person and fails for
the next — usually without saying why, because the failure is in what is *absent*.

## What the repo carries

| Need | Where it lives in the repo |
|---|---|
| Toolchain version | `global.json`, `.python-version`, `.nvmrc`, `packageManager`, `require.php` |
| Repo-local tools and dev dependencies | `.config/dotnet-tools.json`, `requirements*.txt` or a `pyproject.toml` dev group, `devDependencies`, `require-dev` |
| The pack's own prerequisites | `engineering_standards/requirements.txt`, shipped with the pack |
| Ignore rules | the repo's own `.gitignore`, every `.env*` copy included and `!.env.example` re-admitted on purpose (`gitignore-missing` reads only that file) |
| Commit gate | `engineering_standards/hooks/` plus the bootstrap that points git at them |
| Configuration keys | `.env.example`: every key, empty values |
| The one documented step | the README: clone → `.env` → build → test → run, every command spelled out |

## A repo does not know where it is checked out

**A path that names a developer's machine is a bug** — treated like a committed credential,
never baselined (Jack, 2026-12-17: *"an absolute path is equal to a bug"*). A drive letter, a
Git Bash or WSL mount of one, `/Users/<name>`, `/home/<name>`, or a code folder under the home
directory (`source`, `repos`, `projects` under `~` or `%USERPROFILE%`) describes one PC's layout: it works there and fails in CI,
in a container and on the next machine. The day the estate moved its checkouts to a Dev Drive,
seventeen files in seven repos broke for exactly this reason. `absolute-machine-path` enforces
it — per file at commit, every other tracked text file (docs, scripts, `.claude/` settings) at
push and in CI.

| Instead of a machine path | Write |
|---|---|
| A sibling repo, from code | Relative to the file: `REPOSITORY_ROOT.parent / "<sibling>"`, with `REPOSITORY_ROOT = Path(__file__).resolve().parents[n]` |
| A location only the machine knows (an export folder, an SDK) | An environment variable, documented empty in `.env.example`, or the tool's own config; fail with a named reason when it is unset |
| Another repo, in docs | Its name or GitHub URL — never where it happens to be cloned |
| Where a scheduled task or agent runs | The task's own prompt or configuration, outside the repo |
| A tool's per-user folder | The tool's own variable or dot-folder (`%LOCALAPPDATA%`, `~/.claude`), which every machine defines |

Not flagged: container and server paths the repo itself defines (`/app`, `/var/www/html`,
`/opt/apps/…`, a service account's `/home/app`), URLs, and home-relative dot-folders. A test
fixture or a quoted error that must hold one says why on the line:
`standards: absolute-machine-path exempt -- <why>`.

## CI is the proof — if it is honest

A CI runner *is* a fresh clone on a clean machine, so a green run is this rule's test —
**provided its setup installs only what the repo declares.** A version typed into a workflow
(`pip install "ruff==0.16.5"`, `npm i -g x`) is a dependency the repo does not carry: CI
passes, the next developer's machine does not, and the version now lives in more than one
place.
Install from the declaration instead — `pip install -r …`, `dotnet tool restore`,
`pnpm install --frozen-lockfile`. Not yet mechanical; a review question.

The incident (2026-10-02): the pack's CI installed ruff inline, so the pack looked
self-contained. InvoTrack's workflow, merged before that line existed, installed only pytest,
and three scanner tests asserted as if ruff were present — red for four days, deploy blocked.

## Tests are part of the build

They answer to the repo, not the machine — `testing.md` § "A test answers to the repo, not the
machine" has the specifics (declared tools, isolated git, loud fixtures).

## Check it with the machine's layer switched off

That layer hides exactly the failures this rule is about, so verifying with it on proves
nothing:

- `git -c core.excludesFile= check-ignore -v .env` must name the repo's own `.gitignore`. git
  reads `~/.config/git/ignore` even when nothing sets `core.excludesFile`, so the plain command
  can answer from the global file.
- Run the suite from an environment built only from the repo's declarations — a fresh venv,
  a container — not from the one you have been developing in.
- The real check, before calling a repo onboarded: clone into an empty directory, follow the
  README and nothing else, build, test.

Source of truth: engineering-standards/claude/rules/self-contained-repo.md
