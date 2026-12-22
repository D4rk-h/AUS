---
name: guard
description: "Use when a prompt says [AUS guard], and before force-pushing, merging, pushing to the default branch, deleting recursively, dropping data, migrating a remote database, or sending secrets or personal data out. What to check first, and how to tune or switch off the guard."
---

# Guard: stop and ask before what cannot be undone

Some actions cannot be taken back, and an agent takes them at the speed of a keystroke. Before any action in the table, **stop, tell the user what it is, what it hits, and whether it can be undone, and wait for a clear yes.** That is the rule whether or not anything else reminds you.

Claude Code can also run a check that raises this question by itself; its prompts begin `[AUS guard]`. It recognises common spellings and misses others, and in some setups it is not running at all. Its silence is not permission.

## What needs a yes

| Family | Actions | Before asking, check |
|---|---|---|
| `vcs` | Force-push; push to the default branch; merge a pull request, or merge into the default branch locally; force-delete a branch; delete a remote branch, a release or a repository; hard reset; discard every uncommitted change; clear the stash; force a worktree away; rewrite history or expire the reflog; make a repository public | Who else has the branch? Was it reviewed, and did the checks pass? `git status` for work a reset would destroy |
| `filesystem` | Recursive delete, whether by flag, search or pipeline; delete untracked files; sync with deletion; shred; empty a file; write outside the workspace | List the targets first. Is every variable in the path set? Is any of it uncommitted? |
| `data` | `DROP`, `TRUNCATE`, `DELETE` or `UPDATE` with no `WHERE`; database reset; a migration on a database that is not local; deleting volumes, buckets, namespaces, cloud databases or a whole managed stack | Which host is it really? Is there a backup newer than the data? Count the rows with a `SELECT` first |
| `secrets` | An API key, token, private key, password, or personal data going into a commit, a `kb/` note, a file, or a request; a credentials file or directory being sent | Can the value stay in the environment or a git-ignored file, with only its name written down? |

A yes covers the action that was described. It does not cover the next one, a wider target, or the same command tomorrow.

## When the question comes up

1. **Do not retry another way.** Rewording a command, putting it in a script, or splitting it so that it is not recognised defeats the user's decision, not a technicality.
2. Say in one or two sentences why you wanted it and what the safer route is: a feature branch and a pull request, `git revert`, `--force-with-lease`, moving instead of deleting, a transaction, a dry run.
3. If the user says no, take the safer route or stop. If they say yes, do exactly what was described and report the result.
4. If a secret was already committed or sent, say so plainly. It has to be **rotated**: deleting it from the latest commit does not take it back.

Where nobody can answer, as in a non-interactive run or a mode that never asks, the action is refused. Leave it undone and say so at the end. In a mode that bypasses permissions the question may never appear at all, so the rule at the top is all there is: ask in your reply and wait.

## What the check does not see

It reads commands and never runs them, so it is a tripwire for common mistakes, **not a sandbox** and no defence against someone who wants to get past it. It does not see:

- what a script, a build target, an alias or an interpreter one-liner does once started;
- a migration file being written with `DROP TABLE` in it, or one run through a project script: say what it drops before running it;
- `git branch -d` (git itself refuses to lose work there), discarding named files or directories (`git checkout HEAD -- <dir>` too), dropping one stash, rebases, `git update-ref -d`, and pulling another branch into this one;
- a plain delete of named files or a glob, and a copy, move or redirect over a file that already exists;
- SQL sent from a program, a console or a connected server, Redis keys deleted one by one, cloud and cluster deletions other than the ones listed above, disk tools, and anything inside a container except database commands;
- **an archive or a database dump being sent out** (`tar ... | ssh`, `pg_dump ... | curl`): say what is in it and where it goes;
- keys in formats it does not know, secrets or files held in variables or read by a PowerShell `(Get-Content ...)`, and personal data other than payment cards, IBANs, US social security numbers and Spanish DNIs. Names, emails, phone numbers and addresses pass unremarked.

It stays quiet on purpose for build output and dependency folders, temporary directories, local databases in migrations, a key sent to the service that issued it, and a secret written to a git-ignored file.

## Tuning it, honestly

It arms itself in a repository the first time it catches something there, and remembers that outside the repository. To change it, in that repository:

```bash
bash "${CLAUDE_PLUGIN_ROOT}/hooks/run-hook.cmd" guard status
bash "${CLAUDE_PLUGIN_ROOT}/hooks/run-hook.cmd" guard off filesystem   # one family: vcs, filesystem, data, secrets
bash "${CLAUDE_PLUGIN_ROOT}/hooks/run-hook.cmd" guard off              # all of it, in this repository only
bash "${CLAUDE_PLUGIN_ROOT}/hooks/run-hook.cmd" guard on               # everything back on
```

- Only at the user's request. Never propose `off` as a way to get your own command through.
- Prefer switching off one family to switching off all of it, and tell the user what is unprotected afterwards. Switching it off changes the check, not the rule at the top of this page.
- If it interrupted something harmless, that is a bug, and worth reporting with the command at https://github.com/D4rk-h/AUS/issues.
- A user who wants a refusal rather than a question can add the command to `permissions.deny` in their own settings.
