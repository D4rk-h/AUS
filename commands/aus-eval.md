---
description: "Run AUS's own measurements: always-on size, guard accuracy, cold-start size."
disable-model-invocation: true
---

# Run the AUS evals

Run this from the project the user wants measured. It is free: it calls no model, changes nothing in the project, and executes none of the commands in its corpus.

```bash
bash "${CLAUDE_PLUGIN_ROOT}/scripts/run-evals" "$PWD"
```

Report the figures as printed, then say what they do not show:

- **Always-on size** is characters of description, not tokens.
- **Guard accuracy** is over a fixed corpus. It tests the rules, not how often a model attempts such a thing, and a command outside the corpus can still be missed.
- **Cold-start size** compares how much text there is to read with and without `kb/`. A ratio of `None` means not comparable, usually because there is no `kb/` here. It is not a measurement of tokens saved.

If anything exits non-zero, show the message as it is. A miss or a false positive in the guard section is a bug worth reporting at https://github.com/D4rk-h/AUS/issues.
