# Sync — keeping this corpus and a server in step

**Optional. Nothing in the framework needs it.** A corpus that never syncs is exactly the corpus it
was before this file existed: `build_index.py`, the findings, packs and everything else work with no
server, no account and no network. `sync.py` is one more command, for people who also keep their
findings in a tool that speaks the protocol below — [SourceText](https://sourcetext.ai) is one; any
server may implement it.

Sync is for **your own work on your own computers**. Reading someone else's findings — a public feed,
or a private one they gave you a link to — is [`packs.py`](PACKS.md#subscriptions), one way into
`imported/`; the table there says which tool is for what. Never follow your own feed to reach your
own work on another computer: that is what sync is for.

Sync is **two-way** and **never last-write-wins**. Every item is compared three ways: the file here,
the item on the server, and how both looked the last time they agreed (the *base*).

| Here | Server | What happens |
|---|---|---|
| unchanged | unchanged | nothing |
| changed | unchanged | your file is pushed (or the item deleted on the server) |
| unchanged | changed | the server's copy is pulled (or your file deleted) |
| changed | changed, to the same thing | recorded; nothing moves |
| changed | changed, differently | **a conflict** — see below |

"The same thing" means the framework's own parser reads the same frontmatter and the same body out of
both — a server is allowed to re-quote a title, reorder keys or stamp `updated:`. One changed word or
one changed `status` is a difference.

## Setting it up

```bash
python sync.py add sourcetext https://sourcetext.ai
python sync.py login            # once on each computer — approve in the browser
python sync.py run --dry-run    # see what would move
python sync.py run
python build_index.py           # if anything was pulled
```

`add` writes `.sync/remotes.json` — commit it, it holds no secret. `login` opens your browser on the
server's own sign-in page; you approve there, and the browser hands a one-time code back to this
script on `127.0.0.1`. Your password never passes through the script. The browser tab then says
whether the sign-in completed, was not approved, or failed and why — it is answered only after the
code has been exchanged and stored, so "signed in" there is true. The sign-in is stored in **your
user profile**, never in the corpus: `~/.config/bible-study-framework/sync/` (on Windows
`%USERPROFILE%\.config\bible-study-framework\sync\`, encrypted for your Windows user; elsewhere
readable by you only). So a corpus can be pushed, zipped or shared without carrying it, and each
computer signs in once — whichever program you sign in from, every other program on that computer
finds the sign-in.
`python sync.py logout` revokes this computer's sign-in. `python sync.py login --no-browser` prints
the sign-in address instead of opening a browser, and waits — for approving it in a browser elsewhere.

The server lists each signed-in computer by name, `bible-study-framework sync (<host name>)`, and
`login` prints that name before the browser opens. `python sync.py login --name "study laptop"` uses
your own label instead of the host name. Signing in under a different name than before registers this
computer afresh, and once the new sign-in is stored, revokes the one it replaces. Until then the old
sign-in keeps working, and a sign-in you abandon in the browser is retried under the same
registration rather than registering the computer again.

### Why the sign-in is not kept in `%APPDATA%` on Windows

Until 2026-11-16 it was, and on one computer a finished sign-in then looked lost: the server listed
the computer as signed in, a sync had run, and yet the next run said "not signed in". The cause,
reproduced: an app installed as an MSIX package — one from the Microsoft Store, or the Claude desktop
app — gives every program it starts a *merged* view of `%APPDATA%`. What such a program writes there
goes into the app's own `%LOCALAPPDATA%\Packages\<app>\LocalCache\Roaming\`, and once a copy exists
there, it hides the real file from that program. A sign-in started from a program the app launched
(it wrote its half-finished registration into the app's copy and timed out) and then finished from a
plain terminal (which wrote the real file) left two different files at one path: the terminal saw the
sign-in, the app's programs saw only the unfinished start. `%LOCALAPPDATA%` is redirected the same
way; the profile root is not, so the sign-in now lives there and every program sees one file.

A sign-in from the old location is moved to the new one the first time any sync command runs — but
only a finished one. If a program started by such an app runs first, it may see only the app's stale
copy; it leaves that alone and says so, naming the app, so that the real sign-in is not hidden a second
time. Running `python sync.py run --dry-run` once from a plain terminal moves it; signing in again
anywhere also works.

When no finished sign-in is stored but one was started, the refusal says so — which name, when it
was started, that the server is not at fault — instead of a bare "not signed in".

### What to commit

- `.sync/remotes.json` and `.sync/<remote>.state.jsonl` — **commit both.** The state file is the
  base. Committed, a second computer that clones or pulls the corpus has the same base as the first,
  so its first sync moves only what really changed.
- `.gitattributes` with `.sync/*.state.jsonl merge=union`. Two computers that both synced will both
  have changed the base; `union` lets `git pull` keep both versions' lines instead of stopping. The
  base is one sorted line per item for this reason, and `sync.py` reads a merged one safely: an item
  the two recorded differently is compared with the server afresh, and a merged cursor is not trusted
  (that run compares everything). A base that cannot be read at all is kept as `.broken` and the run
  compares everything — safe, except that an item deleted on one side since the last sync comes back.
- `<file>.md.remote` conflict files — commit them if you commit mid-conflict, so every clone knows the
  conflict is open. `build_index.py --check` fails while one exists, which is deliberate.
- `.sync/*.report.md` and `.sync/*.broken` — not committed (ignored).

**With two computers, `git pull` before you sync.** Syncing on a clone that is behind is safe — it can
never lose an edit — but the files it pulls will then meet the same edits arriving through git.

## Conflicts

When both sides changed and they disagree, nothing is overwritten. The server's copy is written beside
yours as **`<file>.md.remote`** (or a short note, if the server deleted it), the report lists it, and
`sync.py run` exits non-zero until it is resolved. To resolve:

1. Make the `.md` say what it should — yours, theirs, or both combined. To take the server's copy,
   copy the `.remote` file over the `.md`.
2. Delete the `.remote` file.
3. `python sync.py run` — the `.md` is pushed, replacing the server's copy.

A deletion against an edit is a conflict too. To keep the edited copy, delete the `.remote` file. To
accept the deletion, delete both the `.remote` file and the `.md`.

For an assistant resolving one: a conflict is two edits to the same claim, and choosing between them
is the reader's judgment, like any other change to a finding. Show both, propose, and wait.

## What moves, and what does not

- **Moves:** `findings/`, `themes/`, `threads/`, `decisions/` — files whose id is lowercase letters and digits,
  with single dashes between words (anything else is skipped and named).
- **Never moves:** `imported/` (other people's work is not yours to publish), `INDEX.md` (generated),
  anything else.
- **Pushed byte for byte.** Your file is sent exactly as it is on disk and is *not* rewritten after a
  push, even when the server stores it re-serialised; frontmatter keys the server does not know about
  survive the round trip.
- **Pulled verbatim.** A pulled item is written exactly as the server sends it.
- **Only into the corpus.** A listed item becomes a file name, so the client checks each one the
  server lists before it plans anything: a `kind` with no folder here, or a `slug` that is not an id
  (`../../x`, an absolute path, a line break) is never pulled or deleted. It is named in the run's
  report and the run exits non-zero; the other items still sync. A record of such a name in the
  sync base, which travels with the corpus, is ignored the same way.
- Line endings and a byte-order mark are not edits: a computer whose git turns LF into CRLF does not
  see every file as changed.

An interrupted run is safe to repeat. Every file is written atomically and the base is saved after
each item; an item that moved but was not yet recorded is found identical on both sides next time.
A refused final rename is retried for about two seconds, because on Windows a virus scanner or the
search indexer briefly holds a file right after it changes; a file still locked after that stops the run.

## The protocol

Written for anyone implementing a server. `{root}` is the server's root address, e.g.
`https://sourcetext.ai`. HTTPS is required except for a server on this computer (`localhost`).

### Signing in — OAuth 2.1, public client

1. `GET {root}/.well-known/oauth-authorization-server` (RFC 8414) — needs `authorization_endpoint`,
   `token_endpoint`, `registration_endpoint`; `revocation_endpoint` is used when present.
2. Register once (RFC 7591): `redirect_uris: ["http://127.0.0.1/callback"]` (no port),
   `grant_types: ["authorization_code", "refresh_token"]`, `token_endpoint_auth_method: "none"`,
   `scope: "study"`, and `client_name: "bible-study-framework sync (<label>)"` — the name the server
   should list the computer under. The server must accept any port on that loopback URI (RFC 8252 §7.3).
3. Authorise with PKCE S256, `scope=study` and `resource={root}/api/sync/v1` (RFC 8707); exchange
   the code with the same `resource`. Refresh tokens may rotate; the client stores each new one at
   once. The client's loopback listener takes only the request carrying this sign-in's `state`:
   any other request (another program on the computer that found the port) gets a `400` page and
   the listener goes on waiting, so it cannot end the sign-in.

### The API — `{root}/api/sync/v1/{corpus}/…`, `Authorization: Bearer <token>`

`{kind}` is `finding` | `theme` | `thread`; `{slug}` is the file's id, `[a-z0-9]+(-[a-z0-9]+)*`, at
most 160 characters. A client refuses any listed item outside these (see "Only into the corpus"
above), so a server must never list one.

| Call | Answer |
|---|---|
| `GET changes?since=<cursor>` | `{cursor, items: [{kind, slug, version, deleted, sha256, updated_at}]}`. No `since`: everything that exists now. With `since`: every item changed after it, once, in its current state. `410` if the cursor is unknown — the client compares everything again |
| `GET {kind}/{slug}` | the item as a framework Markdown file; `ETag: "<version>"`, `X-Content-SHA256`; `404` when absent |
| `PUT {kind}/{slug}` | body = the Markdown file. `If-None-Match: *` creates, `If-Match: "<version>"` updates → `{version, sha256, markdown}` |
| `DELETE {kind}/{slug}` | `If-Match: "<version>"` → `204` |

`version` and `cursor` are opaque strings. `sha256` is over the exact bytes `GET` returns.

A stale precondition is **`409 {"error": "edit_conflict", "current": {version, sha256, markdown}}`**
(`current: null` when the item no longer exists) — never an overwrite. A delete refused because other
findings build on the item is `409 {"error": "has_dependents", "dependents": [...]}`. `401` means
refresh, then sign in again; `429` carries `Retry-After`. `403 consent_required` (the account has not
agreed to the server storing study content), `404 unknown_corpus` and `503 sync_unavailable` (sync is
not configured on that server) concern the account or the server, not an item: the client stops the run at the first one instead of repeating it for every file, and shows
the `consent_url` a `403` may carry (where the reader gives that consent). A file the
server finds invalid (`422`) or too large (`413`) is reported and the rest of the run continues. Every error body has a `message` sentence,
which the client shows as it is.
