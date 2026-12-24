---
name: knowledge-base
description: "Keep a self-contained checkpoint.md and a graphify-indexed kb/ so a new session resumes from written notes, never by rereading the chat. Use at session start, after compaction or /clear, when closing a work turn, and when the user asks about a knowledge base, graphify, handoff, or saving tokens."
---

# Knowledge base: a handover that survives the chat

A new session starts **from the written base alone** and spends no tokens rereading the chat.

| Layer | What it is | Role |
|---|---|---|
| Chat | The conversation | Ephemeral. **Never a source.** |
| `checkpoint.md` | Self-contained handover, in the project root | Written source of truth |
| `kb/` | The checkpoint sliced into atomic notes, plus `kb/00-brief.md` | What a new session starts from |
| `graphify-out/` | Index of `kb/` | You ask it, you do not read it |

If they disagree: **the real repository > `checkpoint.md` > `kb/`**.

**Nothing forces you to follow this.** A **work turn** is any response in which you modify files, run commands or investigate in several steps; do it on every one that leaves something the next session needs. Pure conversation, or a small change that is finished and committed, does not need it.

Open these only when the step you are on needs them:

| File | When |
|---|---|
| `references/formats.md` | creating `checkpoint.md` or `kb/`, or rewriting the brief |
| `references/sync.md` | closing a work turn, if `kb/` exists |
| `references/setup.md` | there is no `kb/` yet; switching to another task; the user asks about limits |

## Golden rule: never the chat

Unless the user explicitly asks, do **not** reread or summarise the history to "catch up", open transcripts (`~/.claude/projects/**/*.jsonl`, chat exports), or ask the user to paste the context again.

If you lack information, climb this escalation ladder and **stop as soon as you have it**:

1. `kb/00-brief.md`
2. `graphify query`
3. the specific note
4. a specific section of `checkpoint.md`
5. `bash "${CLAUDE_PLUGIN_ROOT}/scripts/recall" --session ${CLAUDE_SESSION_ID} "<what you need>"`: prints only the matching passages of what was said, and of files and commands used, before a compaction (`--project` instead of `--session <id>`: of earlier sessions here)
6. **one** precise question to the user. Never the chat.

There are exactly **two exceptions**, both one-shot:

1. **Ingestion.** If the user supplies a chat or transcript in order to resume, read it once, distil it into `checkpoint.md` and `kb/`, record "Ingested: <source>, <date>" in `kb/history.md`, and do not open it again.
2. **Bootstrap, when there is no checkpoint yet.** The first `checkpoint.md` is synthesised from the conversation up to that point (start-of-turn step 3 below), because there is nowhere else for it to come from. Do it once. This is not licence to reread the chat on later turns.

## Resuming: new session, after compaction, /clear or --resume

1. Read `kb/00-brief.md`, unless its text is already in your context: then do not read it again. No brief but a `checkpoint.md`: read that in full, and offer to build `kb/`. Neither: work normally and offer to create them.
2. Check that it is current: `head -6 checkpoint.md; git status --short`. If it says `Status: IN PROGRESS`, or the repository contradicts the brief, the last turn was not closed: check the real state, correct the files, and only then continue.
3. **Do the next step from the brief.** It is meant to be enough. For something it does not say, use the ladder above:
   - `graphify query "<specific question>" --budget 800 --graph <graph_json>`, if there is a graph, and open only the notes it returns; otherwise `ls kb/*/` or `grep -rn "<term>" kb/`.
   - `checkpoint.md` by section (`grep -n '^## ' checkpoint.md`, then Read with `offset`/`limit`), never whole.
4. Tell the user in 2-4 lines what you understood. Do not ask again what the files already answer.

## Start of a work turn (before touching anything)

1. If you have just resumed, do **Resuming** first. If the base is already in your context, do not read it again.
2. If there is a `checkpoint.md` and no `kb/`, read it.
3. If neither exists, create `checkpoint.md` now, synthesising all relevant context from the conversation up to this point, not just the current turn. This is the bootstrap exception to the golden rule, and it applies only while there is no checkpoint.
4. In **a single edit** write `Status: IN PROGRESS`, `Turn started` and `Last checkpoint` with the current time (`date +%s`), and this turn's plan in *In progress* / *Pending*. If you are interrupted, the file already says what you meant to do.

## During the turn

**Write when something would be lost, never by the clock.** Every extra call makes the model process the whole context again. Update `checkpoint.md` when:

- the user decides, changes or rules out something;
- you find out something that cost work, or that must not be tried again;
- a piece of the plan is finished and the next one is long.

It is one short edit of the lines that changed, and of `Last checkpoint`, sent **in the same message as the next tool call you were going to make anyway**. It does not sync `kb/`. Do not comment on it in the chat.

## End of the turn: BEFORE writing the final answer

1. **Bring `checkpoint.md` up to date by editing the lines that changed**, not by writing the file again: integrate what was learned or decided, update *Done / In progress / Pending / Next step*, condense what no longer matters. Never store secrets: say where they live.
2. Pass the **cold-start test** below.
3. In the same edit set `Status: CLOSED`, `Last checkpoint`, and the branch/commit.
4. If `kb/` exists, sync it: follow `references/sync.md`. It is the last thing before answering.
5. Then answer, with at most one line about it: "✓ checkpoint updated" (or "✓ checkpoint and base updated").

## The cold-start test

Imagine the whole chat is deleted and another session has only these files and the repository. Can it answer "yes" to all of these?

1. Does it know what is being asked and when the work is done?
2. Does it know what is done, what is half-done, and what is missing?
3. Does it know why decisions were made and what must not be repeated?
4. Does it know the user's preferences and constraints?
5. Can it find the files and run or check things without guessing?
6. Could it do the next step correctly **from `kb/00-brief.md` alone**?

If any answer is "no", fill the gap before moving on.
