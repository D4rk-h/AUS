---
id: D-002
type: decision
status: current
updated: 2026-12-22
---
# CLI exit codes and usage handling
RangeError/SyntaxError -> message on stderr, exit 2 (required). Wrong argument count also exits 2 with usage (own choice; plan silent). Uses process.exitCode. Affects src/cli.js.
Related: [[F-001]]
