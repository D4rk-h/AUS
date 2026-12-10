---
checkpoint_sha: 10f9cdc8719119b97146c07df0981617cd62337f5ca900566c74f05bb867edfb
synced: 1796941141 (2026-12-10)
graph_json: graphify-out/graph.json
graph: stale
---
# Brief — textstats
How to resume: stdlib-only Python 3.10+ CLI for word stats. Steps 1-3 done and committed. Check with git log --oneline and python -m unittest discover -s tests -v (21 OK).
Goal and definition of done: six-step plan (tokenizer, counting, CLI, stopwords, --json, README usage); details in checkpoint.md#Goal.
Do not do / limits: do not start step 4 until the user asks; stdlib only; test and commit after each step.
Status: done steps 1-3 · in progress nothing · pending step 4 stopwords, step 5 --json, step 6 README
Next step: on request, create textstats/stopwords.py (load_stopwords), tests, add --stopwords to __main__.py, run suite, commit.
Current index: R-001 plan/process; R-002 stop after step 3; D-001 tokenizer regex; D-002 top_words semantics; D-003 CLI io/errors; F-001 Windows stdout
