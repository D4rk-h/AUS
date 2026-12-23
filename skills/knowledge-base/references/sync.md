# Sync: when closing each work turn

Order: **(1)** `checkpoint.md` brought up to date → **(2)** `Status: CLOSED` → **(3) this sync, the last thing before answering**. If something interrupts between (2) and (3), the drift is detected at the next start.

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
   If the sync comes after an interruption, or you do not know what changed, do a **full reconciliation**: read `checkpoint.md` once and compare it with `ls kb/*/` and with `grep -rl` by ID.
3. **Edit what changed in `00-brief.md`** (its next step above all; write it again only if the task changed), add 1-3 lines to `history.md` (condense if it passes 40), and touch `files.md` / `glossary.md` only if there are new entries.
4. **Checks** (before updating the graph), all in one command:
   ```bash
   wc -l < kb/00-brief.md                                               # ≤ 60
   ls kb/*/ | grep -oE '^[RDF]-[0-9]+' | sort | uniq -d                  # duplicate IDs: nothing
   grep -rhoE '\[\[[RDF]-[0-9]+\]\]' kb | tr -d '[]' | sort -u | while read id; do
     ls kb/*/"$id"-*.md >/dev/null 2>&1 || echo "broken link: $id"; done  # broken: nothing
   # Secret scan over BOTH committed surfaces, kb/ and checkpoint.md: nothing.
   # checkpoint.md is passed only if it exists, so a project without one gets
   # "nothing" rather than grep's "No such file" and exit 2.
   grep -rnEi '(api[_-]?key|secret|token|passw(or)?d)[[:space:]]*[:=][[:space:]]*[^[:space:]]{8,}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}' kb $([ -f checkpoint.md ] && printf checkpoint.md)
   ```
5. **Update the graph only if an atomic note changed** (`R-`, `D-`, `F-`, `files`, `glossary`, `history`): invoke the `graphify` skill with `./kb --update`, which re-extracts only the changed files (SHA256 cache). If the turn only moved Done / In progress / Pending, rewriting the brief is enough: it is read directly, not through the graph. Do not paste graphify's output into the chat.
   - If graphify fails or is missing, do not block the close. Set `graph: stale` in the brief and retry at the start of the next session.
   - Notes changed since the last graph: `find kb -name '*.md' ! -name 00-brief.md -newer "<graph_json>"`.
6. **Close**: write `checkpoint_sha: $H`, `synced` (`date +%s`) and `graph: up_to_date` in the brief. Answer with at most one line: "✓ checkpoint and base updated".
