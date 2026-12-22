---
id: D-003
type: decision
status: current
updated: 2026-12-10
---
# CLI reads UTF-8, writes UTF-8 with LF, exit 2 on unreadable input
OSError and UnicodeDecodeError both give exit 2 and `textstats: cannot read FILE: ...` on stderr. Stdout is reconfigured so Windows output matches other platforms. `main(argv=None)` in `textstats/__main__.py`.
Related: [[F-001]]
