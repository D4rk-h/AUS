---
id: F-001
type: finding
status: current
updated: 2026-12-22
---
# toRoman rejects non-integers and non-numbers
Number.isInteger check means '5', null, NaN, 1.5 throw RangeError; tests cover this. Note digit-only CLI input is converted with Number() first.
