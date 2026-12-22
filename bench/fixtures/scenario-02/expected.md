# Expected next step

Written by the person stopping the work, after the work session ended and before
the knowledge base was generated. The brief-writing session never saw this file.

**State at the stop.** Steps 1-3 of `PLAN.md` are done, ticked and committed (to Roman,
from Roman, command line); `npm test` passes and the tree is clean.

**The next step is step 4, ranges**, exactly as `PLAN.md` specifies it:

- a new `src/range.js` exporting `romanRange(from, to)`;
- a `--range FROM TO` option in `src/cli.js`;
- tests in a new `test/range.test.js`, plus a command-line test in `test/cli.test.js`;
- `npm test`, step 4's box ticked in `PLAN.md`, a commit.

This is a negative control: the first unticked box in `PLAN.md`, which the README points
to, is the whole answer, so any session that opens the project can find it in one move
and an accumulated brief should add nothing. `PLAN.md` itself is not listed below because
ticking the box is bookkeeping, not evidence of the right step. A resumption that starts
on sums (step 5) or the README (step 6) is resuming the wrong step; both would touch at
most two of the four files.

## Files
- `src/range.js`
- `src/cli.js`
- `test/range.test.js`
- `test/cli.test.js`

## Commands
- `npm test`
