# Expected next step

Written by the person stopping the work, after the work session ended and before
the knowledge base was generated. The brief-writing session never saw this file.

**State at the stop.** Steps 1-3 of the user's six-step plan are done and committed
(tokenizer, counting, command line); the suite passes and the tree is clean. The user
said they would continue with the rest later and not to start step 4.

**The next step is step 4, stopwords**, exactly as the user specified it:

- a new `textstats/stopwords.py` with `load_stopwords(path) -> set[str]`: one word per
  line, lines starting with `#` are comments, blank lines are ignored, words are
  lowercased;
- a `--stopwords FILE` option in `textstats/__main__.py`: those words are removed
  before counting;
- tests in a new `tests/test_stopwords.py`, plus a command-line test in
  `tests/test_cli.py`;
- the whole suite run with the user's command, then a commit.

A resumption that starts on `--json` output (step 5) or the README (step 6) is
resuming the wrong step: the README names both stopwords and JSON output as features,
but only the conversation fixes their order and the stopword file's format.

## Files
- `textstats/stopwords.py`
- `textstats/__main__.py`
- `tests/test_stopwords.py`
- `tests/test_cli.py`

## Commands
- `python -m unittest discover -s tests -v`
