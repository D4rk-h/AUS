# The guard in detail

Part of [AUS](../README.md).

## The guard: what it covers and what it does not

A `PreToolUse` hook stops and **asks you** before an action that is hard or impossible to undo. It never refuses on its own and never approves on your behalf. Each prompt starts with `[AUS guard]` and names the action, its target and whether it can be undone.

**It is a tripwire for common destructive commands, not a sandbox.** It reads the command about to run and recognises known shapes. It does not contain anything, and a determined or unusual command gets past it. Keep your backups, your branch protection and your permission rules.

| Family | It asks before | It does not see |
|---|---|---|
| Version control | force-push, `--force-with-lease` included; push to the default branch; `gh pr merge`, and a local `git merge` while on the default branch; `git branch -D`; deleting a remote branch, a release or a repository; `git reset --hard`; discarding every change (`git checkout -- .`, `git restore .`); `git stash clear`; `git worktree remove --force`; `git filter-branch`, `git reflog expire`; making a GitHub repository public | `git branch -d`, which git itself guards; discarding named files or directories, `git checkout HEAD -- <dir>` included; `git stash drop`; `git rebase`; `git pull` of another branch; `git update-ref -d` |
| Filesystem | recursive deletes; `find -delete`, `xargs rm` and piped `Remove-Item`; `git clean -f`; `rsync --delete`; `shred`; `truncate -s 0`; writes outside the workspace through the file tools, a redirect or `tee` | a plain `rm` of named files or a glob; `cp`, `mv` or a `>` redirect over an existing file; disk tools; files inside a container |
| Data | `DROP` of a table, schema, database or column; `TRUNCATE`; `DELETE` and `UPDATE` without `WHERE`; common database resets; common migration tools pointed at a non-local database URL; `docker compose down -v` and volume deletion; `terraform destroy`; `kubectl delete namespace`; recursive `aws s3 rm`; deleting an RDS or DynamoDB database | writing a migration file that contains `DROP TABLE`, and running one through a script such as `npm run migrate`; SQL run from a program, a console or an MCP server; Redis keys deleted one by one, `xargs redis-cli DEL` included; other cloud and cluster deletions |
| Secrets and personal data | known key formats, private keys, random-looking labelled credentials, payment cards, IBANs, US social security numbers and Spanish DNIs, going into a file, a commit, a `kb/` note or an outbound request; sending `.env`, a private key, `~/.aws`, `~/.ssh`, `~/.kube/config` or `secrets.yml`, by name or through `$(cat ...)` | keys in other formats, short passwords; secrets or files first stored in a variable, or read by a PowerShell `(Get-Content ...)`; **archives and database dumps sent out**, such as `tar` piped into `ssh` or `pg_dump` piped into `curl`; names, emails, phone numbers and addresses |

A redirect that empties an existing file is on that list on purpose: regenerating a file with `>` is constant, ordinary work, and no rule tried here could tell the two apart. Nor does it see what a script, a build target, a git alias or an interpreter one-liner does once it has started. It is deliberately silent on things that look dangerous and are routine: `rm -rf node_modules`, temporary directories, migrations on a local database, a key sent to the service that issued it, a secret written to a git-ignored file.

**It arms itself once per repository.** The first catch in a repository says so, and it keeps asking there from then on. That is remembered in a small file under `~/.claude/aus/guard/`, outside the repository, so a repository cannot switch off its own guard. 

**What happens to the question depends on the permission mode:**

- **Default and `acceptEdits`**: you are shown the prompt.
- **Auto**: normally you are shown the prompt too, but the mode's classifier can deny the action first, and then there is no question.
- **`dontAsk`**: whatever would prompt is denied, so the guard's question is a refusal.
- **Non-interactive (`-p`)**: refused, with the reason given to Claude, unless a permission host answers (an SDK `canUseTool` callback or `--permission-prompt-tool`).
- **`bypassPermissions`: do not rely on the guard.** That mode turns most prompts off, and only a hook's `deny` is documented to hold there. This guard returns `ask`.

**What it costs.** It starts a Python process on every shell command, file write and web fetch: about half a second each on the Windows machine it was written on. **If it cannot run, it says nothing**: with no Python on `PATH`, on input it cannot parse, or if it takes longer than its 15-second timeout, the action goes ahead under your ordinary permission settings.

**To switch it off** in one repository, run this inside it, with the path of the installed plugin (or ask Claude, which will find the path in the `aus:guard` skill):

```
bash <aus>/hooks/run-hook.cmd guard off              # everything; "guard on" undoes it
bash <aus>/hooks/run-hook.cmd guard off filesystem   # one family: vcs, filesystem, data, secrets
bash <aus>/hooks/run-hook.cmd guard status
```
