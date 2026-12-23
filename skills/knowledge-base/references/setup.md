# Setup (once)

0. **Every shell block in this skill and its references assumes a POSIX shell, and that is a requirement, not a preference.** The sync's sha check, the duplicate-ID check, the broken-link check, the secret scan and the staleness check are pipelines over `sed`, `sha256sum`, `grep`, `wc` and `find`. On Windows, run them in Git Bash (which Git for Windows installs); they will not run in PowerShell as written. No PowerShell translation is given on purpose: an untested second copy of five pipelines would be a second thing to get wrong, and the only command here with a PowerShell form given inline is reading the clock, because it is one call and is needed every turn.

1. `command -v graphify`. If missing, ask permission to install it: `uv tool install graphifyy` or `pip install graphifyy`, then `graphify install` (the package has two "y"s; the command is `graphify`). Run `graphify --help` and `graphify query --help` and **adapt the commands in this skill to what your version supports**.
2. Create `kb/` with the structure above and `kb/.graphifyignore`. If the project already uses graphify for its code, leave that alone: the base lives in its own graph (`kb/`) and notes link to code by path.
3. **Initial bootstrap**: if `checkpoint.md` exists, generate `kb/` from it (not from the chat). If it does not, create it first (the one time you read the chat) and derive `kb/` from it.
4. Build the graph: invoke the `graphify` skill on `./kb` (`/graphify ./kb`). Locate the result with `find . -path '*graphify-out*' -name graph.json` and record the path in `graph_json` in the brief. Check: `graphify query "next step" --budget 300 --graph <path>` must return something.
5. **Offer** (edit nothing without permission):
   - Adding to `CLAUDE.md`:
     ```markdown
     ## Checkpoint and knowledge base
     In every work turn follow the `knowledge-base` skill. At the start, read `checkpoint.md` (if it says Status: IN PROGRESS, reconcile first). Before the final answer, update it with the synthesised context and state and set Status: CLOSED. During long tasks, update it when a decision, a finding or a finished piece would otherwise be lost, not by the clock.
     If `kb/` exists: at session start, after compaction or /clear, do NOT reread the chat or transcripts. Read `kb/00-brief.md`, run `graphify query`, and open only the notes it returns. If something said earlier is missing, use the `recall` step of the skill. When closing each work turn, also sync `kb/` with `checkpoint.md` and update the graph.
     ```
   - Blocking transcript reads in `.claude/settings.json`: `{"permissions": {"deny": ["Read(~/.claude/projects/**)"]}}` (it does not cover reads through the shell).
   - **Compacting earlier**, in `.claude/settings.json` (this project) or `~/.claude/settings.json` (all of them): `{"autoCompactWindow": 120000}`. This is where most of the saving is: every call processes the whole context again, and current models with a 1M window otherwise compact near 400,000 tokens. The cost is that Claude may have to read some files again after compacting; what was said stays findable with `recall`. Needs Claude Code v2.1.288 or later. A window saved with `/autocompact` wins over it, and `/autocompact auto` clears that.
   - **Do not also run `graphify claude install`.** It adds a pre-Glob/Grep nudge of its own, and with `--strict` it stops the first raw file read: the same job AUS already does, so running both means two redirects on the same read. Two nudges on one read is noise, and noise is what gets the whole arrangement switched off. AUS's own redirect fires once per session, exempts `kb/`, `graphify-out/`, `.kb-archive/` and `checkpoint.md`, and allows the operation whenever anything is unexpected. If you would rather have graphify's, remove the `PreToolUse` entry from AUS's `hooks/hooks.json` first (the `pre-tool-use` one; the other is the guard), so only one of the two is active. Either way, `graphify claude install` also writes a reminder into `CLAUDE.md`, which is independent of the redirect and does no harm; `graphify claude uninstall` removes both.
   - Whether to version `kb/` and `graphify-out/` (they are the handover, so usually yes) or add them to `.gitignore`. The same goes for `checkpoint.md`; to continue in a new chat the user only needs to say "Read checkpoint.md and continue".

## Switching tasks

If the checkpoint is replaced by a different task, **do not delete** the old base: move `kb/` and its graph to `.kb-archive/<slug>-<date>/`, add it to `.graphifyignore`, and create a new base.

## Limits (be clear with the user if asked)

- **Nothing forces compliance.** This is a protocol, not a mechanism: you can forget it, especially in very long tasks, and the optional graphify hook only nudges toward the graph before Glob/Grep. A pre-read redirect, graphify's or AUS's, covers one read per session and nothing after it. The `deny` rule does not cover shell reads. Once compaction dilutes this skill, the `CLAUDE.md` block in step 5 above is what brings back both the checkpoint discipline and the knowledge-base clause, so offer it even when you keep only `checkpoint.md` and no `kb/` (without editing anything unasked).
- **Synthesis quality depends on you.** The cold-start test and checking against the repository are the defence against vague or outdated summaries.
- **Interruptions**: when the user presses Esc you get no chance to write. This is mitigated by the plan saved at the start and detected at the next turn through `Status: IN PROGRESS`.
- **What was not written down is lost.** There is no timed save: if a session dies between two updates, the next one has the plan from the start of the turn and the state of the repository.
- **The document graph costs tokens to build** (graphify extracts the markdown with the model). It pays off because only changed notes are re-extracted and every start stops rereading the chat. Atomic notes and few edits per turn keep that cost low.
- **graphify's commands** (flags, location of `graphify-out/`) come from its public documentation and may change between versions: when in doubt, `graphify --help` wins.
- **Quality depends on the notes.** A vague note makes a vague query result.
