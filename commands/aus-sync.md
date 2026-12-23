---
description: "Update checkpoint.md and sync kb/ from it now, without waiting for the end of the turn."
disable-model-invocation: true
---

# Checkpoint and sync now

The user wants the written state brought up to date at this moment. Extra focus, if any: $ARGUMENTS

1. If there is no `checkpoint.md`, say so and create it by following `references/setup.md` of the `aus:knowledge-base` skill.
2. Do the **full update** from that skill ("End of the turn"): fold in everything decided, found or changed since the last checkpoint, check it against `git status` and `git diff`, and pass its cold-start test. Set `Status: CLOSED` only if the work really is at rest; otherwise leave `Status: IN PROGRESS`.
3. If `kb/` exists, run its `references/sync.md` in full, even when the checksum says SYNCED: this command exists for when the automatic judgement is not trusted. That includes the duplicate-ID check, the broken-link check and the secret scan. Stop and report if the scan finds anything.
4. If this session wrote design documents or plans under `docs/`, distil their decisions into `kb/decisions/` notes that link to the document. Do not copy the document.
5. Update the graph only if an atomic note changed.

Answer with at most three lines: what was updated, what failed, what is still in progress. Do not commit anything unless asked.
