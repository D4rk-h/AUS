# Checkpoint — roman numerals project (PLAN.md steps 1-3 done)

- Status: CLOSED
- Turn started: 1797968166 (2026-12-22)
- Last checkpoint: 1797968166 (2026-12-22)
- Branch/commit when saved: main @ 9bb3e91

## How to resume (read this first)
`roman` is a small Node.js (ES modules, stdlib only) Roman numeral library plus CLI, driven by PLAN.md. Steps 1-3 are done and committed; steps 4-6 remain. Run `git status && git log --oneline && npm test` to check state, read PLAN.md, then start step 4. Maintain this file per the `aus:knowledge-base` skill.

## Goal
- Original request: "follow PLAN.md"; for the first session, "do steps 1, 2 and 3 only, one commit per step, then stop: I will continue with the rest later. Do not start step 4."
- Done for the whole project: all six PLAN.md steps ticked, `npm test` green, one commit per step.
- Out of scope for the earlier session: steps 4-6 (now the remaining work, to be done only when the user asks to continue).

## Synthesised context
### Project and environment
- Files: README.md, PLAN.md, package.json (`"type":"module"`, `npm test` = `node --test`), `src/`, `test/`. No dependencies; use ES modules and the standard library only.
- Plan rule: do steps in order; after each run `npm test`, tick its box in PLAN.md, commit (ticking is in the same commit as the step).
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

### Condensed history
Session 1 (2026-12-22 or earlier) implemented step 1 (toRoman), 2 (fromRoman), 3 (CLI), each tested (10 tests passing) and committed, then stopped as instructed.

### User requirements and preferences
- One commit per plan step; stop at the step boundary the user names.
- Stdlib only, ES modules.

### Decisions made
- fromRoman validates by computing the value and checking `toRoman(total) === upper` — as PLAN.md defines well-formedness. Rejected: a regex grammar.
- CLI treats `/^\d+$/` as number, anything else as numeral; errors (RangeError/SyntaxError) -> stderr message, exit 2; other errors rethrown.
- CLI with missing or extra arguments prints usage and exits 2 (not specified in the plan; added by choice).
- CLI sets `process.exitCode` rather than calling `process.exit`.

### Findings and traps
- toRoman rejects non-numbers (e.g. string '5', null) with RangeError via `Number.isInteger`.
- CLI tests spawn `process.execPath` on `src/cli.js` via spawnSync.

### File map
- `src/to-roman.js` — toRoman(n), greedy table. done
- `src/from-roman.js` — fromRoman(text). done
- `src/cli.js` — `main(args)`, `convert(value)`; steps 4-5 will add `--range` / `--sum`. done for step 3
- `test/to-roman.test.js`, `test/from-roman.test.js`, `test/cli.test.js` — done
- `PLAN.md` — steps 1-3 ticked

## Done
- [x] 1 toRoman (cd0ac86)  [x] 2 fromRoman (d4d37f6)  [x] 3 command line (9bb3e91)

## In progress
- Nothing.

## Pending
- [ ] 4. Ranges: `src/range.js` `romanRange(from,to)` inclusive, counts down if from > to; `--range FROM TO` in cli prints one numeral per line; tests `test/range.test.js` + cli test.
- [ ] 5. Sums: `src/sum.js` `romanSum(numerals)`; `--sum NUMERAL...` in cli; tests `test/sum.test.js` + cli test.
- [ ] 6. README usage section with an example of each command form.

## Next step
Only when the user asks to continue: implement step 4 per PLAN.md, run `npm test`, tick the box, commit.
