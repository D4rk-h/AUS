---
id: F-001
type: finding
status: current
updated: 2026-12-10
---
# Windows stdout defaults would break output
Cause: text-mode stdout uses locale encoding and CRLF. Fix: `sys.stdout.reconfigure(encoding="utf-8", newline="\n")`. CLI tests run the module with cwd = repo root, decode as UTF-8, and write temp files with `newline=""`.
Related: [[D-003]]
