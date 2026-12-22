---
checkpoint_sha: 23f2f632b824f0276b4f28ee7eb304799bb72a4932dc5cd9b2156778e9bd30b4
synced: 1797968190 (2026-12-22)
graph_json: graphify-out/graph.json
graph: stale
---
# Brief — roman numerals project
How to resume: Node.js ES-module stdlib-only Roman numeral lib + CLI driven by PLAN.md. Check with `git log --oneline && npm test`; read PLAN.md.
Goal and definition of done: all six PLAN.md steps done, tests green, one commit per step (tick box in same commit).
Do not do / limits: no dependencies; only continue to step 4+ when the user asks.
Status: done steps 1-3 (toRoman, fromRoman, CLI; 10 tests) · in progress none · pending 4 ranges (--range), 5 sums (--sum), 6 README usage.
Next step: when asked to continue, implement step 4 (src/range.js, --range in src/cli.js, tests), npm test, tick, commit.
Current index: R-001 commit per step; R-002 stdlib ESM; D-001 round-trip validation; D-002 CLI exit 2; F-001 toRoman input types
