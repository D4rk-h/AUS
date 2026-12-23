# Format of `checkpoint.md`

A single file, with the prose in the user's language. **The structural headings (`## How to resume`, `## Goal`, `## Done` and the rest) and the metadata keys (`Status:`, `Turn started:`, `Last checkpoint:`, and `IN PROGRESS` / `CLOSED` as values) stay in English whatever language the prose is in.** The sync below greps `^## How to resume` literally and the drift check reads `Status: IN PROGRESS` literally, so translating either makes the sync report STALE on every turn and the "stop here if SYNCED" step never fires. Translate the content, not the skeleton.

If it does not exist, create it with this structure:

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
graph: up_to_date            # up_to_date | stale | none
---
# Brief: <task>
State: <2-3 lines: what this is, what is done, what is in progress; the command that checks it>
Limits: <what must not be done; only what still applies>

## Next step
<The FULL specification of the next step. Everything the user asked for or that was decided about
it, so that it can be done from this file and the code alone: files to create or change, exact
names and signatures, formats, defaults, error cases, edge cases already settled, traps that
affect it, how to test it, whether to commit.>

After that: <the following steps, one line each>
More: `checkpoint.md` by section, or `ls kb/*/` and open the one note you need.
```

- **The next step is written out, not pointed to.** "Details in checkpoint.md" makes every new session open that file, which costs more than the lines it saved. Requirements that only matter for later steps stay out: they are in their notes.
- **The metadata goes between the `---` lines and nowhere else.** It is for the sync, not for the reader.
- **No index of notes.** The file names carry the titles, so `ls kb/*/` is the index and costs nothing until somebody needs it.
- Test it: could someone do the next step correctly with this file and the repository, opening nothing else in `kb/`? If not, what is missing goes in.
