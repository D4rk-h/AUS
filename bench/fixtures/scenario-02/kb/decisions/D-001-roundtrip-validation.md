---
id: D-001
type: decision
status: current
updated: 2026-12-22
---
# Validate numerals by round trip
fromRoman computes the value then requires toRoman(value) equals the uppercased input, matching PLAN.md's definition of well-formed. Rejected: regex grammar. Affects src/from-roman.js.
Related: [[R-001]]
