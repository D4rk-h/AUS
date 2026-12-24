<div align="center">

<img src="assets/icon.svg" alt="AUS logo: a banded boomerang" width="120">

# AUS

**Amazingly Useful Skill-set for Claude Code**

Fewer tokens in long sessions. Memory between them. A guard before anything destructive.

<a href="https://github.com/D4rk-h/AUS/releases"><img src="https://img.shields.io/github/v/release/D4rk-h/AUS?color=d99a1c" alt="Latest release"></a> <a href="https://github.com/D4rk-h/AUS/actions/workflows/tests.yml"><img src="https://github.com/D4rk-h/AUS/actions/workflows/tests.yml/badge.svg?branch=main" alt="Tests"></a> <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-1c1c1c" alt="License: AGPL-3.0"></a>

[Install](#install) · [Features](#features) · [Does it work?](#does-it-work) · [Docs](#documentation)

</div>

## Why

Claude reads the whole conversation again on every call. AUS offers to compact it earlier, and `recall` helps find what the summary left out.

![Tokens saved per session, simulated: nothing under 120K, 41% in the middle case above](bench/early_compaction/plots/saved-by-session.svg)

After compacting, `recall` finds most of what the summary dropped:

![Facts found after compacting: summary 64%, with recall 88%, random search 71%](bench/early_compaction/plots/kept-all-sessions.svg)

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

## Features

| Feature | What it does |
|---|---|
| **Fewer tokens** | Compacts long sessions earlier, and `recall` finds what was said before |
| **Memory** | Short notes in `kb/`, so a new session starts where the last one stopped |
| **A guard** | Asks before force-pushes, merges, mass deletes, destructive SQL and leaked keys |
| **A workflow** | Planning, TDD, debugging and review, by [superpowers](https://github.com/obra/superpowers) |

Three skills, for any language or architecture.

## Does it work?

- **Tokens:** 56% fewer input tokens than Claude Code's default, and 28% less input cost, over 441 real sessions of one person. Simulated. 367 of them were short and save nothing. The saving comes from a Claude Code setting that AUS offers to turn on.
- **Memory:** after 21 real compactions, 64% of the facts used again were in the summary, and 88% with `recall` (71% with a random search). It was improved on those same sessions, so expect less. In the only live benchmark, on two tiny projects, AUS did not save tokens.
- **Guard:** it misses about one dangerous command in three. It is a safety net, not a sandbox.

See your own sessions, free and locally, from a copy of the repository:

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
