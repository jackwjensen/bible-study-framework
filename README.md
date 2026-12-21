# Bible Study Framework

[![check](https://github.com/jackwjensen/bible-study-framework/actions/workflows/check.yml/badge.svg)](https://github.com/jackwjensen/bible-study-framework/actions/workflows/check.yml)
[![code: MIT](https://img.shields.io/badge/code-MIT-blue.svg)](LICENSE)
[![docs: CC BY 4.0](https://img.shields.io/badge/docs-CC%20BY%204.0-lightgrey.svg)](LICENSE-DOCS)

A method and a small toolchain for doing biblical study **with an AI assistant** without ending up
trusting it.

Works with any assistant that can read and write files on your computer — Claude Code, GitHub Copilot,
Cursor, Codex. Instructions live in the cross-tool [`AGENTS.md`](AGENTS.md) format.

## Start here

You need an AI assistant that can **read and write files on your own computer** — Claude Code, GitHub
Copilot in VS Code, Cursor, Codex, or similar. Open it and paste this:

> Clone https://github.com/jackwjensen/bible-study-framework into a folder on my computer, and set up
> anything I'm missing as you go — git, Python. This copy is mine: my findings go into it, and nothing
> goes back to the original repo.
>
> Read `AGENTS.md`, `README.md`, `MODES.md` and `LIMITATIONS.md`, then confirm the tooling runs.
>
> Before we begin: tell me in plain language the ways you are likely to mislead me in biblical study,
> and what pushback you need from me. Then ask me which operating mode I want to work in.

That's the whole setup. You don't need to know git, you don't need a GitHub account, and you don't need
to read the rest of this page — your assistant will walk you through it, including installing whatever
your machine is missing.

> **A chatbot in a browser tab will not work.** It can discuss this framework, but it cannot clone the
> repository, create your finding files, or run the validator — so there is nothing to build your corpus
> *in*. The test is simple: if it cannot create a file on your computer, it is the wrong tool for this.
> The assistants named above all can; the same company's website chat generally cannot.

The rest is for whoever wants to understand what they just started.

---

## What this is

Not a chatbot, not a commentary, not a set of answers. It is a way of working: you study, and every
claim you settle gets written down as one atomic, cited, firmness-marked file that a validator can check
and git can track. Over time the files become a corpus — your readings, distinguishable from everyone
else's, with the reasoning still attached.

**Read [`LIMITATIONS.md`](LIMITATIONS.md).** It describes the specific, repeatable ways an AI assistant
will mislead you in this work. The whole design follows from those failures, and the framework is not
safe to use without knowing them.

## Why it exists

An AI assistant is genuinely good at some parts of biblical study — finding every occurrence of a word,
holding a dozen passages in view at once, laying out how a term is used across a corpus, noticing a
parallel you'd have missed. It is unreliable at exactly the part that matters most: **judgment**.

Left to itself it produces answers that are fluent, coherent, and quietly selective. It reaches for the
texts that support the shape of the answer it is already building, and does not reach for the ones that
complicate it. Nothing is concealed on purpose; the awkward verse simply never comes up.

So the framework does two things:

1. **Constrains the conversation** so omissions and leanings become visible while you work
   ([`MODES.md`](MODES.md)).
2. **Persists what survives** as files, so a claim you settled in March is still there in November,
   still cited, still arguable — instead of being re-derived from scratch, slightly differently, every
   session.

The second point is the one people underestimate. Without a corpus, every conversation starts cold and
the assistant re-invents your conclusions with fresh drift each time. With one, sessions build.

## What's in the box

| File | What it is |
|---|---|
| [`LIMITATIONS.md`](LIMITATIONS.md) | How this will mislead you. Read first, and re-read |
| [`MODES.md`](MODES.md) | The operating modes (Bible Only / Research / Debate) and the output discipline |
| [`AGENTS.md`](AGENTS.md) | Instructions your assistant reads. `CLAUDE.md`, `GEMINI.md` and `.github/copilot-instructions.md` point here |
| [`PACKS.md`](PACKS.md) | Sharing findings with other people, and subscribing to theirs |
| [`build_index.py`](build_index.py) | Regenerates `INDEX.md`; `--check` validates the corpus. The only entry point |
| [`study_corpus.py`](study_corpus.py) | Vocabularies, paths, and the loaders. Import from here |
| [`study_frontmatter.py`](study_frontmatter.py) | Reads a Markdown file's YAML frontmatter; knows nothing about findings |
| [`study.md`](study.md) | Which corpus the study cites, its word set and its language. See [study.md and word sets](#studymd-and-word-sets) |
| [`word_sets.json`](word_sets.json) | The display words each word set uses, per language. Data, not code |
| [`migrate_citations.py`](migrate_citations.py) | One-off: rewrites an older study's `scripture:` into corpus-qualified `citations:` |
| [`study_sections.py`](study_sections.py) | Renders loaded records into `INDEX.md`'s Markdown sections |
| [`packs.py`](packs.py) | Export findings for someone else; import and subscribe to theirs (`packs_archive`, `packs_follow`, `packs_feed` beside it) |
| [`SYNC.md`](SYNC.md) | *Optional.* Keeping the corpus in step with a server, both ways |
| [`sync.py`](sync.py) | *Optional.* The sync command (`sync_http`, `sync_plan`, `sync_state` beside it) |
| [`user_secrets.py`](user_secrets.py) | Keeps sync sign-ins and private-feed keys in your user profile, never in the corpus |
| `findings/` | One atomic claim per file. Yours. Starts empty |
| `threads/` | Open questions that aren't settled claims yet |
| `decisions/` | Optional: who tested a claim, when, and with what result (see Decisions) |
| `themes/` | Optional hub pages grouping findings by topic |
| `imported/` | Findings received from other people — read-only, quarantined |

No database. No dependencies. No build step. The Markdown files are the source of truth; `INDEX.md` is
generated and should never be hand-edited.

**Why files and not a database:** the consumer is an AI assistant that reads and greps text, and git
gives you the history of *how a finding firmed up* — often more valuable than the finding itself.

## You do not need a GitHub account

Git works perfectly well with no remote and no account. Your corpus is a folder on your computer with
version history — you get diffs, you can see how a finding changed over two years, you can undo. None
of that requires github.com. Your assistant can handle the git commands; you never have to learn them.

**But a local-only corpus dies with the laptop.** This is the one piece of housekeeping worth caring
about, because losing years of study is the failure that actually hurts. Either keep the folder inside
OneDrive / Dropbox / iCloud, or push it to a private remote once you're comfortable. Ask your assistant
to set one up when you're ready.

## Requirements

Python 3.9+. Nothing else — the validator is standard library only.

```bash
python build_index.py          # regenerate INDEX.md
python build_index.py --check  # validate only; exits non-zero on errors
```

Already installed on macOS and Linux. On Windows: `winget install Python.Python.3.12`, or let your
assistant do it.

`build_index.py` is the only entry point, but the work is split across four modules so each has one
job: **`study_frontmatter.py`** reads a Markdown file's frontmatter; **`study_corpus.py`** owns the
vocabularies, the paths and the loaders; **`study_sections.py`** renders records into Markdown;
**`build_index.py`** is validation plus the CLI. Anything that needs to *read* the corpus imports from
`study_corpus` and `study_frontmatter` — that is what `packs.py` does. Nothing should import from
`build_index`.

`--check` fails on broken `[[wikilinks]]`, unknown edge ids, duplicate ids, missing required fields, and
invalid `status` / `claim_type` / `origin` values. Run it before every commit — it's what stops the
corpus rotting quietly.

## The core idea: one atomic claim per file

A finding is **one claim**. If a note makes three claims, it's three files, linked to each other. This
feels fussy for about a week and then becomes the whole point — because claims can then carry
*relationships*, and the relationships are where the thinking actually lives.

```markdown
---
id: gift-is-for-the-recipient-not-deliverer
title: "A spiritual gift is given to the person receiving it; the deliverer is only the courier"
status: established
claim_type: synthesized
origin: own
themes: [spiritual-gifts]
keywords: [prophecy, directionality, courier]
citations: ["bible:1 Corinthians 12:7", "bible:1 Corinthians 14:3-4", "bible:John 11:51", "bible:Numbers 22:28"]
related: [office-of-prophet-differs-from-gift-of-prophecy]
builds_on: [some-lexical-tool-finding]
tension_with: [a-finding-that-pulls-the-other-way]
sources: ["Any external scholarship leaned on"]
created: 2026-07-18
updated: 2026-07-18
---

# The gift is addressed to the recipient

**The claim.** Stated plainly, in one paragraph, with the verses.

**Texts that cut against this.** Required. What pulls the other way, and how far it gets.

**Why it matters.** What it unlocks, what it constrains, what it connects to via [[wikilinks]].

**Caveat / open.** What this does *not* settle.
```

Only `id`, `title`, and `status` are required. `citations` entries name their corpus, as
`corpus:reference` (`bible:John 3:16`); a study that cites one corpus still writes the prefix, so a
citation means the same thing wherever the file travels. The filename (without `.md`) **is** the `id` and the
`[[wikilink]]` target.

### `study.md` and word sets

`study.md`, at the root of the study, says three things once, in its frontmatter, and all three are
required:

```
---
corpus: bible
word_set: default
language: en
---
```

- `corpus` is the code every citation starts with (`bible:John 3:16`), and the code a sync server
  files the study under.
- `word_set` and `language` choose the display words `INDEX.md` is written in, from
  [`word_sets.json`](word_sets.json): status names, claim-type names, the nouns the counts use ("finding"
  or "argument"). A key the chosen set and language do not say falls back to the `default` set in the same
  language, then to `default` in English. Only display words change; the stored codes
  (`hypothesis`, `asserted`, ...) never do.

A study that still uses `scripture:` is migrated with `python migrate_citations.py <study-root>`
(`--check` first lists what it would change and writes nothing).

### The three axes

Independent of each other, and keeping them apart is most of the value:

**`status` — how mature the finding is**

| | |
|---|---|
| `hypothesis` | a hunch, just noticed |
| `developing` | actively gathering evidence |
| `established` | well-supported by multiple lines |
| `firm` | settled; safe to build on |
| `contested` | evidence pulls both ways |
| `retired` | superseded — keep the file, don't delete it |

The first four are a **ladder** — a claim climbs them as the evidence comes in. The last two are
not rungs but states a claim can be *in*, reachable from anywhere and leading nowhere in
particular. `STATUS_LADDER` in `study_corpus.py` is that distinction written down, for tools that
need to compare two findings' maturity; `STATUS_ORDER` beside it is for display and covers all
six.

**`claim_type` — what kind of claim it is**

| | |
|---|---|
| `asserted` | the text explicitly says it |
| `synthesized` | inferred across texts |
| `open` | underdetermined by the evidence |

**`origin` — whose finding it is**

| | |
|---|---|
| `own` | your own reading, worked out through the sessions |
| `mixed` | your distinctive route over non-original material |
| `reused` | standard scholarship, brought in for context |

`origin` is the axis that makes the corpus *yours* rather than a pile of borrowed opinions. It's
interpretive and it is **yours to set** — an assistant may seed `reused` for clearly external material,
but should never stamp `own` or `mixed` on your behalf. Unset is fine, especially on young findings.

### Typed edges

`related` (untyped association), `builds_on` (this depends on X), `tension_with` (this pulls against X —
reconcile it). `tension_with` is the most valuable of the three: it makes an unresolved conflict a
visible, permanent part of the corpus instead of something you quietly forget.

### Threads

Open questions that aren't claims yet live in `threads/<id>.md` with `status: open | deferred |
resolved`. Use one when a question is live but a verdict would be premature. Forcing a verdict early is
the failure a thread exists to prevent.

### Decisions

Where a claim has been **tested by someone with the power to decide** — a court on a legal argument,
a council on a doctrinal one — record the decision in `decisions/<id>.md`:

```yaml
---
id: hr-2026-1
title: Højesterets dom om ligeløn
decided_by: Højesteret
level: 3                 # optional: the instance, so an appeal is told from a first ruling
date: 2026-03-14         # YYYY-MM-DD
reference: U.2026.1234H  # what it is cited by: a case number, an U-reference, an ECLI
outcomes:
  - finding: equal-pay-covers-bonus
    outcome: upheld      # upheld | partly-upheld | rejected | not-ruled-on
appealed_to: []          # later decisions, by id
overturned_by: []
---
```

The outcome belongs to the **pair** of decision and finding, never to the finding: a later appeal is a
new decision that `overturned_by` names, not an edit of the first. A finding's `status:` stays yours
— a ruling is a fact about the world, your confidence is a fact about you. The body may hold your own
copy of the ruling's text; a decision is never a source this corpus answers from. Optional: a corpus
that never records one has no `decisions/` folder and nothing changes.

## Reading discipline — sense and tone

Two failures the **reader** introduces, alongside the assistant-side guardrails in
[`MODES.md`](MODES.md) and [`LIMITATIONS.md`](LIMITATIONS.md):

- **Reader-supplied sense.** Disambiguating a multi-sense word is legitimate and often correct — and it
  can dissolve *any* contradiction if applied without limit. **Corrective: does the text mark the split,
  or does the reader?** (Romans 9:6; John 11:11-14; 1 Samuel 15:29; Proverbs 26:4-5.) Unmarked splits
  get `claim_type: open`.
- **Reader-supplied tone.** Writing carries *sense*, not *force*. Tone rests on convention rather than
  grammar and does not survive into a text — it is available only where the **narrator** supplies it
  (Luke 18:9; John 6:6; John 12:6). **Corrective: prefer distribution to tone**; where an argument needs
  a tone, mark it `open` and name whose ear supplied it.

Full text: [`MODES.md` → *Reading discipline*](MODES.md#reading-discipline--two-things-the-reader-supplies-without-noticing).

## What earns a place

**Record your findings, not someone else's.** Reused material earns a file only when it is *load-bearing*
for one of yours — a tool a finding `builds_on`, or a counter it sits `tension_with`. If no such edge
exists, don't write it. Free-floating standard scholarship dilutes the corpus into a commentary.

When a claim is *your use of* standard material, frame the finding around **your claim** and let the
scholarship sit inside it as scaffolding. Don't title it as the lexicon entry.

## A companion tool: SourceText

**Nothing here requires it.** The framework is assistant-agnostic by design — Claude Code, Copilot,
Cursor, Codex, or a person with a text editor and no assistant at all. Read this section as "one tool
fits unusually well", never as a dependency.

[SourceText](https://sourcetext.ai) ([`bible.sourcetext.ai`](https://bible.sourcetext.ai)) is an AI
scripture-study tool built on the same discipline this framework encodes: answers grounded only in
retrieved text from a vetted corpus, every verse cited, sources carrying an explicit authority tier, and
**every claim labelled text-asserted / inferred / open** — which is this framework's `claim_type`
(`asserted` / `synthesized` / `open`) under a different spelling. The two were not designed against each
other; they inherited the same three-way distinction from the same place.

**The two halves are split by time.** SourceText is good at the moment a claim is made — retrieval
instead of recall, so the assistant cannot quietly invent the verse it needs. This framework is good at
everything after — whether the claim survived, what it came to rest on, what pulled against it. Neither
half substitutes for the other. A grounded answer you never wrote down is gone by November; a corpus
built on unchecked recall is a filing cabinet full of plausible mistakes.

**How a SourceText answer becomes a finding — and the one rule that matters:** it exports as Markdown
with frontmatter, so it lands in `findings/` as a file like any other. It arrives as
`status: hypothesis`, `origin: mixed`.

That default is not modesty, and you should not raise it in bulk. **`claim_type` and `status` measure
different things, and only one of them is the machine's to set.** `claim_type` is what *kind* of claim
it is, which is visible at the moment of writing. `status` is how far it has *held up*, which is only
visible over time and is your judgment, never the assistant's. A confident-sounding answer arriving as
`established` would corrupt the maturity axis invisibly — you would end up with a corpus of established
claims nobody ever established. Promote it yourself, later, once it has survived something.

The transfer is a file on your disk. No git credentials are handed to anything. If you also keep your
findings in your SourceText account, `sync.py` can keep the two in step both ways — optional, signed in
through your browser, and never last-write-wins; see [`SYNC.md`](SYNC.md). If you never use SourceText,
the framework is unchanged.

## Sharing with other people

Findings travel as **packs** — a zip anyone can send any way they like — and imported findings are
quarantined in `imported/<author>/` so your own work stays distinguishable. You can also subscribe to
someone's feed and be told when they update. This framework keeps no central registry, and nobody
approves anything. See [`PACKS.md`](PACKS.md).

Three purposes, three different things — which tool is for what:

| Purpose | Tool | Direction | Who can read |
|---|---|---|---|
| A public feed | `packs.py` | one way, read-only into `imported/` | anyone; findable in a public list |
| A private feed | `packs.py` | one way, read-only into `imported/` | whoever the publisher gave a link |
| Your own devices | `sync.py` | two-way, your own `findings/`, `themes/`, `threads/`, `decisions/` | you, signed in |

A reader never follows their **own** feed: the same findings would land in `imported/` beside the
originals. Their own work moves by sync. A private feed's link carries a key; it is kept in your user
profile, never in the corpus — see [`PACKS.md`](PACKS.md#private-feeds).

## The workflow

1. Study, in one of the modes ([`MODES.md`](MODES.md)).
2. When something settles, write it: one file, one claim, cited, marked.
3. `python build_index.py && python build_index.py --check`
4. Commit the finding and the regenerated `INDEX.md` together.

The assistant proposes findings; **you** confirm them before anything is written. That ordering is not
politeness — it is the safety model. See [`LIMITATIONS.md`](LIMITATIONS.md).

## Contributing and licence

Bug reports and framework improvements are welcome; theological content is out of scope. See
[`CONTRIBUTING.md`](CONTRIBUTING.md).

The framework was extracted from a working personal corpus and ships **empty** — those findings are the
author's and stay with them. Yours should be yours.

### Licence

Dual-licensed, because the repo is two different kinds of work:

- **Code** (`build_index.py`, `packs.py`, the workflow) — [MIT](LICENSE). Use it, change it, ship it.
- **Documentation** (this file, `LIMITATIONS.md`, `MODES.md`, `PACKS.md`, `AGENTS.md`,
  `CONTRIBUTING.md`) — [CC BY 4.0](LICENSE-DOCS). Adapt it freely; credit the source.

The prose is the substance here, and CC BY means that if you build on `LIMITATIONS.md` in your own
project, the attribution travels with it.
