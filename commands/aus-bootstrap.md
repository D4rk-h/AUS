---
description: "Set AUS up in this project: graphify, kb/, and optional config, each with your consent."
disable-model-invocation: true
---

# Set AUS up in this project

Do these in order. **Edit nothing the user has not agreed to in this conversation.** Typing this command is not that agreement: before each step that installs a tool, or creates or changes any file, `kb/` and `checkpoint.md` included, show exactly what would change, ask, and accept "no" as a final answer. Skip what is already in place and say so.

1. **graphify.** Run `command -v graphify`. If it is missing, ask before installing it: `uv tool install graphifyy` if `uv` exists, otherwise `pip install graphifyy` (two "y"s; the command is `graphify`). If it cannot be installed, continue: `kb/` works without the graph and is searched with `grep`.
2. **superpowers.** AUS leaves brainstorming, planning, TDD, debugging and review to it. If no `superpowers:` skill is available in this session, tell the user they can add it from AUS's own marketplace with `/plugin install superpowers@aus`. Do not install it for them.
3. **The knowledge base.** Name the files it would create, and after a yes follow `references/setup.md` of the `aus:knowledge-base` skill to create `checkpoint.md` and `kb/`. If `kb/` exists already, leave its notes alone and only run the staleness check. Building the graph spends tokens, so ask about that separately.
4. **The `CLAUDE.md` block.** Offer the block given in step 5 of that same file. Show the diff against the project's current `CLAUDE.md`, and append it only after a yes.
5. **`permissions.deny`.** Offer these for `.claude/settings.json`, as separate choices, merging with whatever is there and never replacing it:
   - `"Read(~/.claude/projects/**)"` keeps transcripts from being reread. It does not cover reads through the shell.
   - `"Bash(git push --force *)"` refuses a force-push outright, for a user who wants a refusal instead of the guard's question. It matches commands that begin exactly like that, and not `git push -f` or `git push origin x --force`.
6. **Compacting earlier.** Offer `"autoCompactWindow": 120000`, as given in step 5 of that same file, for this project's `.claude/settings.json` or for the user's own. Say what it trades: far fewer tokens in long sessions, and some files read again after each compaction. If the key is already there, show its value and leave it unless the user wants it changed.
7. **The guard.** Say what is true: it asks before the actions listed in the `aus:guard` skill, it is a tripwire and not a sandbox, it arms itself in a repository the first time it catches something there, and it cannot be relied on in `bypassPermissions` mode. There is nothing to configure.

Finish with a short list: done, already there, declined. Suggest `/aus-eval` to see the numbers.
