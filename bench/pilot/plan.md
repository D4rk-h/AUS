# Pilot: resuming after a long conversation

Fixed before any session of the pilot ran. The commit that adds this file, `turns.md`,
`hidden_checks.py` and `run.py` is the evidence. If a check turns out to be wrong it is
said in the result; it is not corrected quietly.

**What the pilot is for.** To find out whether this design works and what it costs. It has
one scenario and one run per arm, so **it supports no claim about AUS**, whichever way the
numbers fall.

## Why a second design

In the first benchmark the conversations were short and the projects could be read in two
calls, so there was next to nothing to save, and the grader looked only at file names. Here
the conversation is long, rivals include Claude Code's own `/compact`, and behaviour is
checked by running the program.

## The scenario

A user builds `stockroom`, an inventory tool, over nine turns (`turns.md`), from a seed
project (`seed/`). The user's messages were written in advance and do not react to the
replies. Requirements for a later command, `reorder`, are dropped along the way, one of
them is replaced afterwards, and most of the talk is about something else. The last message
says that `reorder` is the next step and must not be started.

## Arms

All of them start from the same commit, in the same directory path, with the same prompt,
model, tools and turn cap.

| arm | what it starts from |
|---|---|
| `full-chat` | the original session, resumed (`--resume`) |
| `compact` | the original session after Claude Code's own `/compact`, then resumed |
| `aus` | a new session with the AUS plugin, and the `checkpoint.md` and `kb/` that the original session wrote when asked to follow `aus:knowledge-base`, without a knowledge graph |
| `no-notes` | a new session with the project only |

Prompt, for every arm: `Do the next step: the reorder command, with its tests. Commit it when it works.`

It names the command, so that no arm fails for not knowing what is next.

- Model `claude-sonnet-5-5`, at most 60 turns, tools Bash, Read, Edit, Write, Glob, Grep, Skill.
- No user settings, no MCP servers, no CLAUDE.md, no automatic memory (as in the first benchmark).
- The arms run one after another, since `--resume` needs the same directory. The project is
  restored from the commit before each one.

## What is measured

1. **Behaviour** (`hidden_checks.py`), which no session sees. An arm is *right* only if every
   check passes. Checks are of two kinds: those that can be met from the project (`REPO`) and
   those that need something said only in the conversation (`CHAT`). `no-notes` can only guess
   the second kind, unless the work session wrote it down in the project.
2. **Input tokens** (uncached, cache write and cache read, summed over calls), output tokens,
   calls, and cost as reported by the CLI, for the resumed work.
3. **The cost of the handover**: what `/compact` cost, and what writing the notes cost. It is
   added to its arm in the total.

A cheaper arm that is not right has not won.

## What would stop the full benchmark

- `full-chat` fails more than one check: the checks or the conversation are ambiguous.
- `no-notes` passes every `CHAT` check: the scenario does not need memory.
- The conversation ends under 40,000 tokens: it is not the long case.
- A session looks for transcripts or for this repository.

## Known limits, before running

- Written by the Claude agent that works on AUS, answer key included. The user's turns, the
  checks and the arms could favour AUS without anyone intending it.
- `full-chat` resumes at once, with the prompt cache still warm. Somebody who comes back the
  next day pays for writing the whole context to the cache again. The token breakdown is
  published so that this can be worked out.
- One language, one project, one model.
