# AUS: Amazingly Useful Skill-set

A small Claude Code plugin that spends fewer tokens in long sessions, remembers your project between them, and asks before anything destructive. It works with any language or architecture, and it has three skills, not three hundred.

![Input tokens of 439 real sessions by the largest context each reached: 2,164M as recorded, 539M compacting at 120K, simulated](bench/early_compaction/plots/own-sessions.svg)

## What you get

| | |
|---|---|
| **Fewer tokens** | Compacts long sessions earlier, and `recall` finds what was said before |
| **Memory** | Short notes in `kb/`, so a new session starts where the last one stopped |
| **A guard** | Asks before force-pushes, merges, mass deletes, destructive SQL and leaked keys |
| **A workflow** | Planning, TDD, debugging and review, by [superpowers](https://github.com/obra/superpowers) |

## Install

```
/plugin marketplace add D4rk-h/AUS
/plugin install aus@aus
/plugin install superpowers@aus
```

Then run `/aus-bootstrap` in your project. It asks before every change.

| Command | What it does |
|---|---|
| `/aus-bootstrap` | Sets a project up |
| `/aus-sync` | Saves the progress now |
| `/aus-eval` | Prints the measurements |

## Does it work?

- **Tokens:** 75% fewer input tokens over the sessions above. Simulated, and short sessions save nothing.
- **Memory:** after a real `/compact`, 31 of 35 answers were still there, and 34 with `recall`. In the only live benchmark, on two tiny projects, AUS did not save tokens.
- **Guard:** it misses about one dangerous command in three. It is a safety net, not a sandbox.

To see your own sessions, for free and without sending anything, run this from a copy of the repository:

```
python -m bench.replay --mine my-sessions.svg
```

## Documentation

- [Results](docs/results.md): every measurement, with its limits
- [The guard](docs/guard.md): what it catches, what it misses, how to switch it off
- [Reference](docs/reference.md): hooks, install details, tests
- For contributors: [the benchmark](bench/README.md) and [the conventions](docs/conventions.md)

## Credits

[superpowers](https://github.com/obra/superpowers) by Jesse Vincent, [graphify](https://github.com/sponsors/safishamsi) by Safi Shamsi, and [ECC](https://github.com/affaan-m/ECC) by Affaan Mustafa. [Details](docs/reference.md#credits).

AGPL-3.0.
