# Conventions

The rules this repository is actually built on. They existed only as comments
scattered through three files and a ledger nobody outside one work session would
read, so they are written down here.

## Hooks fail open and silent

Every unexpected condition in a hook allows the operation and exits 0.

A hook that crashes, blocks, or writes a diagnostic mid-session is worse than one
that does nothing at all: it breaks work the user did not ask it to touch, and it
is indistinguishable to them from the harness being broken. So:

- No `set -e`, no `set -u` in `hooks/session-start`: every path through it exits 0.
- `nudge.decide` wraps its whole body in `except Exception: return allow`. If the
  state file cannot be written, the nudge allows rather than firing forever.
- No brief, an empty brief, no graph, a malformed payload, an unwritable temp
  directory: all of them allow, and none of them says anything.
- "Allow" means **silence**, never an explicit `"allow"` decision. An explicit
  allow would bypass the user's own permission prompts, which is not AUS's call
  to make.
- `guard.decide` does the same around its rules, so the guard misses what it cannot
  parse. Its corpus gate therefore counts the rules that raise: an exception would
  otherwise look like a perfect score on the safe side.
- EPIPE is absorbed: on Windows the harness can close stdout early, and
  `printf: write error` must not appear as a startup diagnostic every session.

The cost of this rule is that a broken hook is invisible. That is the trade
accepted on purpose, and it is why the hooks are tested by direct invocation
rather than by being watched in a session.

## Evals and the build fail loud

Every unexpected condition in `eval/` raises, with the path in the message.

These exist to produce numbers someone can dispute. A silent zero or a swallowed
error flatters the project, which is the one outcome that makes the whole eval
worthless:

- A `kb/` with no `00-brief.md` is malformed and raises `ValueError` naming the
  directory. It does not count as 0.
- A brief or `checkpoint.md` that is not valid UTF-8 raises naming the file,
  rather than being counted as empty.
- A skill directory with no `SKILL.md`, or a `SKILL.md` with no description,
  raises naming it.
- `ratio` is `None`, never `0.0`, when the two sides are not comparable. Zero
  would read as a perfect score.
- Files that genuinely cannot be read are *counted* (`with_kb_skipped`,
  `without_kb_skipped`) rather than dropped, so a number is never quietly
  smaller than it should be.

## Where the line is

The line is the audience. A hook's audience is a session in progress, which did
not ask for AUS's opinion and must not be disrupted by it. An eval's audience is
a person reading a number and deciding whether to believe it; for them, a missing
error is a lie.

**The one place the rule is deliberately bent:** a `kb/00-brief.md` containing
invalid UTF-8 makes `hooks/session-start` emit malformed JSON, which Claude Code
drops. No injection, exit 0, nothing on stderr, every session. This is silent
*and* broken, which neither rule above wants. It stands because the hook may run
before `PATH` is usable, so it has shell builtins and nothing else, and there is
no cheap builtin-only UTF-8 validation; the extglob approach was considered and
rejected because a pathological match in the hook that runs at every session
start would replace a quiet drop with a hang, which is worse. It is disclosed in
`docs/reference.md` under "The three hooks" instead of being fixed, and that disclosure is
the compensating control. Byte-cap truncation does not cause it: a cut landing
inside a multi-byte character is walked back to a character boundary.

If a future hook faces this choice again: prefer a visible failure through the
hook's normal output channel over a payload known to be unparseable, and bend the
rule only when the alternative risks hanging or crashing the session.

## Where constants live

- **`eval/baseline.json`** — the always-on budget: `cap_skills`,
  `cap_per_skill_chars`, `ceiling_description_chars`, and the published
  `measured_description_chars`. Tests read them from there and never keep their
  own copy; three files once did, and one of them disagreed with the other two.
  A test asserts `cap_skills * cap_per_skill_chars <= ceiling_description_chars`,
  so the three numbers cannot contradict each other again.
  Slash commands have their own three caps and measurement beside these
  (`*_command*`), so room left by one kind cannot be spent on the other.
- **`eval/guard_corpus.py`** — what the guard must ask about and what it must leave
  alone. A rule is changed by adding the case first. One false positive fails the
  build; so does one miss, or one prompt that repeats a secret back. Prompts are
  built from the verb and its object, never from the whole argument list. Cases with
  `origin="review"` came from someone else and stopped being independent evidence
  the moment they were added. Credentials in it are assembled at import, so the file
  itself holds nothing a secret scanner would report.
- **`tests/conftest.py`** — every repository path the suite uses, plus
  `baseline()`. A test derives a path itself only to locate a *module's own
  source* (`tests/test_nudge.py` reads `nudge.__file__` and
  `context_economy.__file__` to check that each names the other), which is the
  one thing conftest cannot hand it. Repository paths come from conftest.
- **The hooks' own caps** (`MAX_LINES`, `MAX_BYTES` in `hooks/session-start`) stay
  in the hook, because it may not have an interpreter to read JSON with. The
  `docs/reference.md` states both figures and a test asserts that it and the hook agree.

## The one shared exempt set

The knowledge base's own paths — `kb`, `graphify-out`, `.kb-archive` and
`checkpoint.md`, matched at the top level of the project — are:

- never redirected by the `PreToolUse` nudge, because the graph does not contain
  them, so a deny would point the model at an index that cannot answer it; and
- excluded from the without-knowledge-base side of the context-economy eval,
  because they are the thing being compared against — except `checkpoint.md`,
  which is the opposite case: when it exists it *is* the without-side, since
  `_without_kb` returns on it before any listing happens, so that member never
  filters anything there and is in the set for the nudge's sake and to keep one
  definition rather than two.

The literal is **duplicated** in exactly two places, `EXEMPT_PATHS` in
`hooks/aus_hooks/nudge.py` and `KB_PATHS` in `eval/context_economy.py`, each with
a comment naming the other. A single shared module would have to be importable
from `hooks/` (which is only on `sys.path` through the hook wrapper) and from
`eval/` (which must import standalone, as `docs/results.md` tells users to do), so
neither can import the other without breaking a documented entry point. A test
asserts the two are equal, and that each file names its duplicate.

## The standing test rule

**If deleting the behaviour or the sentence a test claims to protect does not
fail that test, the test is decoration.**

This is the required method, not a suggestion, for any test asserting on prose:
delete the sentence, run the test, watch it fail, put the sentence back. The
review that produced these conventions found eight tests that passed for the
wrong reason, and two of them were caught exactly this way.

The same applies to behaviour. Every case added for the brief's byte cap was run
against a mutated hook — cap removed, early `break` removed, character-boundary
walk-back removed — and each failed as it should before being kept.

Prefer pinning something distinctive and load-bearing (a phrase that carries the
reason, a figure the code also uses) over a loose substring that any rewrite
would satisfy.
