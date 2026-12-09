---
name: knowledge-base
description: "Keep a self-contained checkpoint.md and a graphify-indexed kb/ so a new session resumes from written notes, never by rereading the chat. Use at session start, after compaction or /clear, when closing a work turn, and when the user asks about a knowledge base, graphify, handoff, or saving tokens."
---

# Knowledge base: a handover that survives the chat

Goal: a new session starts **from the written base alone** and spends no tokens rereading the chat. Keep a `checkpoint.md` in the project root as the handover, slice it into atomic notes in `kb/`, and index those with graphify so they can be queried instead of read.

| Layer | What it is | Role |
|---|---|---|
| Chat | The conversation | Ephemeral. **Never a source.** |
| `checkpoint.md` | Self-contained handover | Written source of truth (derived from the real state of the repo). |
| `kb/` | The checkpoint sliced into atomic notes | What graphify indexes. |
| `graphify-out/` | `graph.json`, `GRAPH_REPORT.md`, `cache/` | Queryable index: you ask it, you do not read it. |

If they disagree: **the real repository > `checkpoint.md` > `kb/`**. The base is derived; when in doubt, correct it from the checkpoint.

**Nothing forces you to follow this.** There are no scripts to run it for you. Treat it as part of every work turn, not an option. If you notice you skipped a step, do it as soon as you notice.

A **work turn** is any response in which you will modify files, run commands, or investigate in several steps. Pure conversation (a quick question that touches nothing) does not need it.

## Golden rule: never the chat

Unless the user explicitly asks, it is **forbidden** to reread or summarise the history to "catch up", to open transcripts (`~/.claude/projects/**/*.jsonl`, chat exports), or to ask the user to paste the context again.

If you lack information, climb this escalation ladder and stop as soon as you have it:

1. `kb/00-brief.md`
2. `graphify query`
3. the specific note
4. a specific section of `checkpoint.md`
5. **one** precise question to the user. Never the chat.

The only exception is **ingestion**: if the user supplies a chat or transcript in order to resume, read it once (in chunks if it is huge), distil it into `checkpoint.md` and `kb/`, record "Ingested: <source>, <date>" in `kb/history.md`, and do not open it again.

## The cold-start test

Every time you update the checkpoint, imagine the whole chat is deleted and another session has only `checkpoint.md` and the repository. Can it answer "yes" to all of these?

1. Does it know what is being asked and when the work is done?
2. Does it know what is done, what is half-done, and what is missing?
3. Does it know why decisions were made and what must not be repeated?
4. Does it know the user's preferences and constraints?
5. Can it find the files and run or check things without guessing?
6. Does it know the exact first step?

If any answer is "no", fill the gap before moving on. Run the same test on `kb/00-brief.md`.

## Format of `checkpoint.md`

A single file, in the user's language. If it does not exist, create it with this structure:

```markdown
# Checkpoint — <short task title>

- Status: IN PROGRESS            <!-- IN PROGRESS | CLOSED -->
- Turn started: <epoch> (<readable date and time>)
- Last checkpoint: <epoch> (<readable date and time>)
- Branch/commit when saved: <branch @ short hash, or "not a git repo">

## How to resume (read this first)
<3-6 lines: what this task is in one sentence, where it stands, what to do first
(a command to check the real state and what to read), and how to maintain this
file: follow the `knowledge-base` skill if available; otherwise update it in this same format.>

## Goal
- Original request: <in the user's words, or very faithful to them>
- Expected result and definition of "done": <...>
- Out of scope / do not do: <what the user explicitly ruled out or forbade>

## Synthesised context
### Project and environment
<what the project is, relevant stack and versions, the structure that matters, EXACT commands to
run/test/deploy, dependencies, access needed (no secrets)>

### Condensed history
<compressed chronology of the conversation and the work: what was done or tried and in what order,
where the course changed and why>

### User requirements and preferences
- <functional requirements, style, language, tone, conventions, limits, what they value and what annoys them>

### Decisions made
- <decision> — because <reason>. Rejected: <alternative> (because <reason>).

### Findings and traps
- <problem or finding → cause → fix>. Failed attempts not worth repeating: <...>

### File map
- `exact/path` — <its role; status: new / modified / pending / do not touch>

### Glossary and assumptions
- <task-specific term> → <meaning>
- Unconfirmed assumption: <...> (confirm with the user if it blocks)

## Done
- [x] <finished and verified item, with relevant files>

## In progress
- <what exactly is being done, where (file/function) and what is left to close it>

## Pending
- [ ] <remaining steps, in execution order>

## Next step
<a concrete action to resume with, specific enough for someone with no context to execute>
```

### Synthesising the context well

- **Self-contained.** No "as we said", "the above", "the earlier file", and no references to the chat or to your memory. Every item must be understandable alone. Define task-specific terms.
- **Concrete and copyable.** Exact paths, function names, full commands, versions, URLs, IDs, values. Absolute dates (never "yesterday" or "tomorrow").
- **Synthesis, not transcription.** Keep what would change what the next session does: requirements, the why behind decisions, what was rejected, the traps. Omit how the conversation unfolded, the noise, and trivial attempts.
- **Quote verbatim only when the exact wording matters** (ambiguous requirements, constraints, names, text the user dictated).
- **Integrate, do not pile up.** When updating, merge the new material into the right section. If something changed (a requirement, a decision), replace the old and leave a short note of what changed and why when it affects the work.
- **Bounded.** Aim for 100-250 lines. If it grows, condense the old (shorter history, finished work that no longer constrains the future in one line), but **never lose** requirements, decisions with their reason, traps, or the next step. You may point by path to documentation that already exists in the project for detail.
- **Check against reality.** Anything listed as done must be verified in the repository or by running it (`git status`, `git diff`, tests), not just remembered.
- **Never store secrets** (tokens, passwords, keys): say where they live, not their value.
- **If the user switches to another task**, replace the content; if it is the same task, update it.

## Structure of `kb/`

```
kb/
  00-brief.md                ≤ 60 lines. Read in full at startup.
  requirements/R-001-slug.md one note per requirement/preference
  decisions/D-001-slug.md    one per decision (with reason and what was rejected)
  findings/F-001-slug.md     one per trap/finding (cause → fix, failed attempts)
  files.md                   file map (one line per path)
  glossary.md                terms and unconfirmed assumptions
  history.md                 condensed chronology (≤ 40 lines)
  .graphifyignore            contains: 00-brief.md
```

**Atomic note** (2-8 body lines, self-contained, no "as we said"):

```markdown
---
id: D-003
type: decision            # requirement | decision | finding
status: current           # current | superseded | discarded | resolved
updated: 2026-11-03
replaces: D-001           # optional
---
# Use SQLite instead of Postgres
Because <reason>. Rejected: Postgres (because <reason>). Affects `src/storage`.
Related: [[R-002]], [[F-001]]
```

- Link related notes with `[[ID]]` (cause ↔ decision ↔ file): those are the edges graphify uses.
- **Never delete** a note. If it changes, the old one becomes `superseded` (with `superseded_by`) and a new one is created. What was rejected is the memory of "what not to repeat".
- No secrets: say where they are, not their value.

**`00-brief.md`** (rewritten in full on every sync):

```markdown
---
checkpoint_sha: <sha256>     # of checkpoint.md from "## How to resume" onward
synced: <epoch> (<readable date>)
graph_json: <path to graph.json>
graph: up_to_date            # up_to_date | stale
---
# Brief — <task>
How to resume: <3-5 lines>
Goal and definition of done: <...>
Do not do / limits: <...>
Status: done <1-3 lines> · in progress <...> · pending <next ≤5; the rest in checkpoint.md#Pending>
Next step: <exact action>
Current index: R-001 <title>; D-001 <title>; F-001 <title> ...
```

## Setup (once)

1. `command -v graphify`. If missing, ask permission to install it: `uv tool install graphifyy` or `pip install graphifyy`, then `graphify install` (the package has two "y"s; the command is `graphify`). Run `graphify --help` and `graphify query --help` and **adapt the commands in this skill to what your version supports**.
2. Create `kb/` with the structure above and `kb/.graphifyignore`. If the project already uses graphify for its code, leave that alone: the base lives in its own graph (`kb/`) and notes link to code by path.
3. **Initial bootstrap**: if `checkpoint.md` exists, generate `kb/` from it (not from the chat). If it does not, create it first (the one time you read the chat) and derive `kb/` from it.
4. Build the graph: invoke the `graphify` skill on `./kb` (`/graphify ./kb`). Locate the result with `find . -path '*graphify-out*' -name graph.json` and record the path in `graph_json` in the brief. Check: `graphify query "next step" --budget 300 --graph <path>` must return something.
5. **Offer** (edit nothing without permission):
   - Adding to `CLAUDE.md`:
     ```markdown
     ## Checkpoint and knowledge base
     In every work turn follow the `knowledge-base` skill. At the start, read `checkpoint.md` (if it says Status: IN PROGRESS, reconcile first). Before the final answer, update it with the synthesised context and state and set Status: CLOSED. In long tasks, update it every 2 min once 5 min have passed in the turn, and every 1 min once 10 min have passed.
     If `kb/` exists: at session start, after compaction or /clear, do NOT reread the chat or transcripts. Read `kb/00-brief.md`, run `graphify query`, and open only the notes it returns. When closing each work turn, also sync `kb/` with `checkpoint.md` and update the graph.
     ```
   - Blocking transcript reads in `.claude/settings.json`: `{"permissions": {"deny": ["Read(~/.claude/projects/**)"]}}` (it does not cover reads through the shell).
   - If the project has no graphify configured, `graphify claude install` (adds a reminder to `CLAUDE.md` and a pre-Glob/Grep hook that nudges toward the graph; remove with `graphify claude uninstall`). If your version supports `--strict`, it blocks the first raw file read.
   - Whether to version `kb/` and `graphify-out/` (they are the handover, so usually yes) or add them to `.gitignore`. The same goes for `checkpoint.md`; to continue in a new chat the user only needs to say "Read checkpoint.md and continue".

## Protocol

### 1. Start of a work turn (before touching anything)

1. If `kb/00-brief.md` exists, follow **Resuming** below instead of reading the whole checkpoint: read the brief and query the graph, never the chat. Read `checkpoint.md` by section only, or in full if the base is stale.
2. Otherwise, if `checkpoint.md` exists, read it **in full**.
3. If neither exists, create `checkpoint.md` now, **synthesising all relevant context from the conversation up to this point**, not just the current turn: the task may have hours of chat behind it before this skill is activated.
4. If it says `Status: IN PROGRESS`, the previous turn **was not closed** (interruption or abrupt end). Reconcile first: check the real state and correct *Done / In progress / Pending* and any context that has gone stale. Mark as unverified whatever you cannot check.
5. Read the clock: `date +%s` (PowerShell: `[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()`).
6. In **a single edit** write `Status: IN PROGRESS`, `Turn started` and `Last checkpoint` with the current time, and this turn's plan in *In progress* / *Pending*. That way, even if you are interrupted ten seconds in, the file already knows what you meant to do.

### 2. During the turn: clock and cadence

You have no clock; you have to look at one.

- To avoid extra calls, append `; echo "t=$(date +%s)"` to shell commands you were going to run anyway.
- If you have made 3-4 tool calls without seeing the time, read it with `date +%s`. Also check it before starting each subtask.
- Compute `elapsed = now − Turn started` and `since_last = now − Last checkpoint`:

| Elapsed in the turn | Update when `since_last` is |
|---|---|
| under 5 min | not needed (only at start and end) |
| 5 min or more | 120 s or more |
| 10 min or more | 60 s or more |

- **Quick update** (the periodic one): a short edit of *Done / In progress / Pending / Next step* and of any decision, finding, or file that has appeared, plus `Last checkpoint` with the current time. No need to review all the context every minute. Do not comment on it in the chat; keep working.
- If nothing real has changed since the last checkpoint, only refresh `Last checkpoint`.
- Quick updates do **not** sync `kb/`.

### 3. End of the turn: BEFORE writing the final answer

Order matters: the final answer closes your turn and afterwards you can no longer edit anything.

1. **Full update**: integrate into *Synthesised context* everything learned or decided in the turn (new requirements, decisions with their reason, findings, files), update *Done / In progress / Pending / Next step*, and condense if the file has grown too large.
2. Pass the **cold-start test**.
3. In the same edit set `Status: CLOSED`, `Last checkpoint` with the current time, and the branch/commit.
4. If `kb/` exists, sync it (see **Sync** below). It is the last thing you do before answering.
5. Only then write the answer, with at most one line: "✓ checkpoint updated" (or "✓ checkpoint and base updated" if there is a `kb/`).

Before considering any work turn finished, ask yourself: **"Have I updated checkpoint.md, passed the cold-start test, set CLOSED, and synced the base if there is one?"** If not, do it now.

## Sync: when closing each work turn

Order: **(1)** full update of `checkpoint.md` → **(2)** `Status: CLOSED` → **(3) this sync, the last thing before answering**. If something interrupts between (2) and (3), the drift is detected at the next start.

1. **Is there anything to sync?**
   ```bash
   H=$(sed -n '/^## How to resume/,$p' checkpoint.md | sha256sum | cut -d' ' -f1)
   grep -q "^checkpoint_sha: $H" kb/00-brief.md && echo SYNCED || echo STALE
   ```
   If it prints SYNCED, stop here.
2. **Create or update only what changed this turn** (you know because you just integrated it; do not reread the whole checkpoint). New ID = last + 1:
   ```bash
   next(){ l=$(ls kb/$1 2>/dev/null | grep -oE "^$2-[0-9]+" | sort | tail -1); l=${l:-$2-000}; printf '%s-%03d\n' $2 $((10#${l#$2-}+1)); }
   next decisions D     # → D-004 (D-001 if the folder is empty)
   ```
   If the sync comes after an interruption, or you do not know what changed, do a **full reconciliation**: read `checkpoint.md` once and compare it with the brief's index and with `grep -rl` by ID.
3. **Rewrite `00-brief.md`**, add 1-3 lines to `history.md` (condense if it passes 40), and touch `files.md` / `glossary.md` only if there are new entries.
4. **Checks** (before updating the graph):
   ```bash
   wc -l < kb/00-brief.md                                               # ≤ 60
   ls kb/*/ | grep -oE '^[RDF]-[0-9]+' | sort | uniq -d                  # duplicate IDs: nothing
   grep -rhoE '\[\[[RDF]-[0-9]+\]\]' kb | tr -d '[]' | sort -u | while read id; do
     ls kb/*/"$id"-*.md >/dev/null 2>&1 || echo "broken link: $id"; done  # broken: nothing
   grep -rnEi '(api[_-]?key|secret|token|passw(or)?d)[[:space:]]*[:=][[:space:]]*[^[:space:]]{8,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}' kb   # secret scan: nothing
   ```
5. **Update the graph only if an atomic note changed** (`R-`, `D-`, `F-`, `files`, `glossary`, `history`): invoke the `graphify` skill with `./kb --update`, which re-extracts only the changed files (SHA256 cache). If the turn only moved Done / In progress / Pending, rewriting the brief is enough: it is read directly, not through the graph. Do not paste graphify's output into the chat.
   - If graphify fails or is missing, do not block the close. Set `graph: stale` in the brief and retry at the start of the next session.
   - Notes changed since the last graph: `find kb -name '*.md' ! -name 00-brief.md -newer "<graph_json>"`.
6. **Close**: write `checkpoint_sha: $H`, `synced` (`date +%s`) and `graph: up_to_date` in the brief. Answer with at most one line: "✓ checkpoint and base updated".

## Resuming: new session, after compaction, /clear or --resume

Replaces reading `checkpoint.md` in full while the base is synced. Strict order; stop as soon as you have what you need:

1. **Do not read the chat or transcripts.**
2. If `kb/00-brief.md` does not exist there is no base. If `checkpoint.md` exists, run Setup (step 3); if not, work normally and offer to create one. With a checkpoint but no base, read the checkpoint in full.
3. Read `kb/00-brief.md` in full. It is the only mandatory read.
4. Check for drift: `head -6 checkpoint.md` (if it says `Status: IN PROGRESS`, the previous turn was not closed) and the sync command from step 1 above. If STALE or IN PROGRESS, reconcile (check against `git status`/`git diff`) and sync the base before continuing.
5. For anything you need to know, **ask the graph** instead of reading files:
   `graphify query "<specific question>" --budget 800 --graph <graph_json>`
   For causal chains ("why was X decided?") add `--dfs`; if your version supports them, `graphify explain "<note>"` and `graphify path "<A>" "<B>"`. Open with Read **only** the notes the query returns.
6. If the graph is unavailable: `grep -rn "<term>" kb/` (local and cheap) before touching `checkpoint.md`.
7. Open `checkpoint.md` only if the base is stale or you need an exact section; read by section (`grep -n '^## ' checkpoint.md`, then Read with `offset`/`limit`), not whole.
8. Whatever you read, check against the repository (`git status`/`git diff`, quick tests) that it reflects reality. If they disagree, reality wins and the file is corrected.
9. Summarise to the user in 2-4 lines what you understood from the brief, ask only about blocking assumptions, and continue from *Next step*. Do not re-ask what the files already answer.

Budget for a normal start: the brief plus at most 3 queries.

## Switching tasks

If the checkpoint is replaced by a different task, **do not delete** the old base: move `kb/` and its graph to `.kb-archive/<slug>-<date>/`, add it to `.graphifyignore`, and create a new base.

## Limits (be clear with the user if asked)

- **Nothing forces compliance.** This is a protocol, not a mechanism: you can forget it, especially in very long tasks, and the optional graphify hook only nudges toward the graph before Glob/Grep. The `deny` rule does not cover shell reads. Once compaction dilutes this skill, the `CLAUDE.md` block in Setup step 5 is what brings back both the checkpoint discipline and the knowledge-base clause, so offer it even when you keep only `checkpoint.md` and no `kb/` (without editing anything unasked).
- **Synthesis quality depends on you.** The cold-start test and checking against the repository are the defence against vague or outdated summaries.
- **Interruptions**: when the user presses Esc you get no chance to write. This is mitigated by the plan saved at the start and detected at the next turn through `Status: IN PROGRESS`.
- **The cadence is approximate**: you can only look at the clock between tool calls, and a long tool call delays the next check.
- **The document graph costs tokens to build** (graphify extracts the markdown with the model). It pays off because only changed notes are re-extracted and every start stops rereading the chat. Atomic notes and few edits per turn keep that cost low.
- **graphify's commands** (flags, location of `graphify-out/`) come from its public documentation and may change between versions: when in doubt, `graphify --help` wins.
- **Quality depends on the notes.** A vague note makes a vague query result.
