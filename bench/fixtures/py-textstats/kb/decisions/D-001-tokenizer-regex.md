---
id: D-001
type: decision
status: current
updated: 2026-12-10
---
# Tokenizer uses regex (?:[^\W_]|')+
Underscore is a separator because the spec allows only letters, digits, apostrophes; Unicode letters kept. Apostrophes stripped from edges, empties dropped. In `textstats/tokenize.py`.
Related: [[R-001]]
