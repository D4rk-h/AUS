---
name: using-aus
description: "Use when starting software work and unsure which skill applies. Routes design, planning, TDD, debugging and review to superpowers, resuming and handover to aus:knowledge-base, and destructive or leaking actions to aus:guard."
---

# Using AUS

AUS is small on purpose: it owns the context and the guard, and sends everything else to the set that already does it well. This page only points. Read the skill it points to; do not work from this summary of it.

## Where to go

| The moment | Skill |
|---|---|
| A session starts, resumes, or was compacted, and `kb/` or `checkpoint.md` exists | `aus:knowledge-base`, first, before reading anything else |
| An idea, a feature, or a change of behaviour with no agreed design | `superpowers:brainstorming` |
| An agreed design that takes several steps | `superpowers:writing-plans`, then `superpowers:executing-plans` or `superpowers:subagent-driven-development` |
| About to write the code | `superpowers:test-driven-development` |
| A bug, a failing test, a surprise | `superpowers:systematic-debugging` |
| About to say it is done | `superpowers:verification-before-completion`, then `superpowers:requesting-code-review` |
| Review comments arrived | `superpowers:receiving-code-review` |
| Ready to merge, push or open a pull request | `superpowers:finishing-a-development-branch`, with `aus:guard` in mind |
| About to push to the default branch, merge, force, delete, drop, migrate, or send data out; or a prompt begins `[AUS guard]` | `aus:guard` |
| A work turn ends | `aus:knowledge-base`: checkpoint, then sync |

If two fit, take the earlier row, except that `aus:guard` always applies. A question that touches no files needs none of them.

## The one rule AUS adds to the loop

superpowers writes designs and plans under `docs/`; the next session starts from `kb/`. When a turn that wrote such a document ends, distil its decisions into `kb/decisions/` notes that link back to it. Otherwise there are two sources of truth and the next session finds only one.

## Without superpowers

If no `superpowers:` skill is available, say so once, mention that AUS's marketplace lists it, and keep to the same order by hand: agree the design, write the plan down, test before code, find the cause before the fix, verify before claiming.

## Typed by the user

`/aus-bootstrap` sets a project up, `/aus-sync` forces a checkpoint and sync, `/aus-eval` prints the measurements. Suggest them; they are not yours to run. Claude Code may show them as `/aus:aus-bootstrap` and so on.
