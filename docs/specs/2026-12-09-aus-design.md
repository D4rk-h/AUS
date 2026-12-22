# AUS — Design

**Date:** 2026-12-09
**Status:** awaiting approval
**Repo:** github.com/D4rk-h/AUS

---

## 1. Intent and why

AUS is a compact, modular skill set for software work in any language, on any
architecture. Its organising principle is **context economy**: the model should
spend its tokens on thinking, not on rediscovering what it already knew.

It exists because the skill sets available today fail in two specific ways:

- **They overwhelm.** ECC ships 314 skills. Every skill's description is loaded
  into context on every conversation, so 314 descriptions compete for the
  model's attention at once and none of them wins.
- **Their effect is unmeasurable.** The honest user report that started this
  work was "sometimes I don't see any difference." No skill set in this space
  ships evidence that it changes model behaviour.

AUS answers both: a hard cap on always-on surface, and an eval harness that
turns "does this help?" into a number.

It reuses what already works rather than rebuilding it, and credits upstream
structurally rather than in a footnote.

## 2. Goals

- **G1 — Bounded always-on surface.** At most 3 skill descriptions. The measured
  always-on token cost is published in the README and checked by the eval.
- **G2 — The knowledge base is built in and automatic.** A new, compacted, or
  cleared session starts from `kb/00-brief.md` plus graph queries, never from
  re-reading the chat or transcripts. This happens without anyone remembering
  to invoke a skill.
- **G3 — Irreversible agent actions stop and ask.** Deterministically, in code:
  force-push, push to the default branch, PR merge, branch and file deletion,
  destructive SQL, and secret or personal-data egress.
- **G4 — Language- and architecture-agnostic.** No skill names a language,
  framework, or architecture. They detect from the repository.
- **G5 — Modular.** The context layer, the guard layer, and the bootstrap are
  each independently useful and independently installable.
- **G6 — Measurable.** An eval harness that runs fixed scenarios with and
  without AUS and reports the difference.
- **G7 — Credit upstream structurally.** Marketplace co-listing and a NOTICE
  file, not a line in a README.

## 3. Non-goals

- **Not a replacement for superpowers.** The development loop — brainstorm,
  plan, TDD, debug, review, merge — is delegated to it entirely.
- **Not an application-security scanner.** No SAST, no dependency CVE scanning,
  no OWASP checks. "Security" in AUS means the agent's own destructive and
  leaky actions, nothing else.
- **Not a language or framework toolkit.** There is no `aus:python`, no
  `aus:react`, and there never will be.
- **Not an MCP server or IDE integration.**
- **Not multi-harness in v1.** Claude Code is the only target for the first
  release. Multi-harness support is a planned future change rather than a
  rejection, and §7.6 says what the design does now to keep that change cheap.

## 4. Anti-goals

Things that would make AUS a failure even if every feature worked:

- **A1 — Skill-count creep.** If AUS reaches roughly ten always-on descriptions
  it has become the thing it was built to replace. The cap is a feature, not a
  starting point.
- **A2 — Process theatre.** Documents written because the protocol demanded
  them, which neither human nor model ever reads again.
- **A3 — A guard so noisy people approve on autopilot.** A gate that fires
  constantly trains the user to stop reading it, which is worse than no gate.
- **A4 — A knowledge base that costs more tokens than it saves.**
- **A5 — Forking superpowers.**

## 5. Constraints

Each of these was verified on this machine, not assumed.

- **C1 — There is no plugin dependency mechanism.** All 95 local `plugin.json`
  manifests were checked; none declares `dependencies`, `requires`, or any
  equivalent. Composition must therefore go through `marketplace.json`
  co-listing plus a bootstrap command.
- **C2 — Only descriptions are always-on.** Skill bodies load on invocation.
  The always-on budget is the sum of descriptions, and that is the only number
  that matters for G1.
- **C3 — Skills cannot enforce.** A skill is advisory text the model can
  rationalise past; `checkpoint-md` says so itself ("Nada fuerza el
  cumplimiento"). Only `PreToolUse` hooks and `permissions.deny` are
  deterministic. Everything in G3 lives in hooks.
- **C4 — superpowers already injects at SessionStart.** Roughly 65 lines of
  `using-superpowers` enters every session. AUS's own injection must be small
  and conditional or the two compound.
- **C5 — graphify is installed, never vendored.** It ships no license file in
  the skill directory, only a sponsorship link. It is the `graphifyy` PyPI tool
  and AUS treats it as an external dependency.
- **C6 — Windows and PowerShell is the primary environment.** Hooks must work
  there, not only on POSIX shells.
- **C7 — Hooks are harness-specific.** Skills port to other harnesses; hooks do
  not. AUS must degrade to skills-only where its hooks cannot run.
- **C8 — Secrets must never enter `kb/` or `checkpoint.md`.** The knowledge
  base is designed to be committed, which makes this a hard requirement rather
  than a nicety.

## 6. Approaches considered

**A — Spine (chosen).** AUS orchestrates; superpowers runs the development
loop. AUS owns the context layer, the guard layer, and the bootstrap. The one
real seam — superpowers writes design docs to `docs/`, the knowledge base wants
atomic notes in `kb/` — is closed by a small adapter.
*Trade-off:* AUS alone gives context economy and safety but no development
loop. Mitigated because the bootstrap co-lists superpowers, so installing AUS
offers both in one step.

**B — Spine plus a knowledge-base-native loop.** A, plus AUS-own `plan`, `tdd`,
and `ship` skills that write their state into `kb/` as linked notes.
*Trade-off:* works standalone and the loop genuinely talks to the knowledge
base, but it re-treads superpowers and creates an overlap to maintain forever.
Rejected as the exact drift the project exists to avoid. Individual pieces can
be promoted later if the eval shows they help.

**C — Hook-first.** The guard pack and its eval are the product; context
management stays documented rather than built in; the loop is entirely
superpowers'.
*Trade-off:* sharpest identity and smallest maintenance surface, but it is not
a set of skills managing the development process, which is what was asked for.
Rejected on scope.

**Chosen: A, with the knowledge base built in through hooks** rather than as an
invoked skill — see §7.1. This refinement came out of the brainstorm: a skill
that must be invoked is already too late, because by the time the model thinks
"I should check the knowledge base" it has usually re-read the files and spent
the tokens.

## 7. Architecture

Three layers and a harness. Two of the layers share a single hook pack.

```
                    ┌─────────────────────────────┐
  SessionStart ────► │  hook pack (deterministic)  │
  PreToolUse   ────► │  · inject brief             │
                     │  · nudge to graph query     │
                     │  · stop-and-ask on danger   │
                     │  · secret / PII scan        │
                     └──────────┬──────────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
  ┌───────────┐          ┌────────────┐          ┌─────────────┐
  │  CONTEXT  │          │   GUARD    │          │    LOOP     │
  │  kb/ +    │          │ stop-and-  │          │ delegated → │
  │  graphify │          │ ask gate   │          │ superpowers │
  └─────┬─────┘          └────────────┘          └──────┬──────┘
        │                                               │
        └──────────── adapter: docs/ → kb/ ◄────────────┘
```

### 7.1 Layer 1 — Context (built in)

The port and generalisation of the existing `checkpoint-md` + `checkpoint-kb`
pair, in English, with the project-specific assumptions removed.

What carries over unchanged, because it already works:

- The layering: chat is never a source; `checkpoint.md` is written truth;
  `kb/` is that truth sliced into atomic notes; `graphify-out/` is the queryable
  index. Reality beats `checkpoint.md` beats `kb/`.
- The cold-start test — six questions the file must answer for a session with
  no chat history.
- The escalation ladder: brief, then graph query, then the specific note, then
  a specific section, then **one** question to the user. Never the chat.
- Never deleting a superseded note. Superseded notes are the memory of what
  not to try again.
- The secret scan over `kb/` before every sync.

What changes:

- **It becomes automatic.** A `SessionStart` hook injects `kb/00-brief.md`
  when that file exists, capped, so the brief is in context before the first
  message. Nothing to remember and nothing to invoke.
- **A `PreToolUse` hook on Read, Glob, and Grep** pushes toward
  `graphify query` before raw file reads — but only for the first few calls of
  a session, then it goes quiet. This is anti-goal A3 applied to the context
  layer: a nag that never stops gets ignored.
- **An adapter closes the seam with superpowers.** When superpowers writes a
  design doc or a plan under `docs/`, the adapter distils it into `kb/` notes
  rather than leaving two unconnected sources of truth.
- **Graph building stays incremental and opt-in per project**, because
  building it costs tokens (C-: see A4).

### 7.2 Layer 2 — Guard (stop-and-ask)

A `PreToolUse` hook pack returning an **ask** decision, never a silent block.
The user approves; AUS never decides on their behalf.

Four families, derived directly from what was asked for:

1. **Irreversible VCS** — force-push, push to the default branch, PR merge,
   branch deletion, hard reset.
2. **Destructive filesystem** — recursive deletes, writes outside the
   workspace.
3. **Destructive data** — `DROP`, `TRUNCATE`, unqualified `DELETE`, migrations
   pointed at a non-local database URL.
4. **Egress of secrets and personal data** — API keys, tokens, credentials, or
   personal data heading into a commit, a `kb/` note, or an outbound request.
   This generalises the scan already present in `checkpoint-kb` from `kb/` to
   Write, Edit, Bash, and pre-commit.

Design rules for the guard:

- **Ask, don't deny.** A small opt-in deny-list exists for users who want it;
  the default is ask.
- **Quiet by default.** Precision beats recall. A rule that fires on safe
  operations gets the whole pack disabled, which is the real failure mode.
- **Every prompt names the action, the target, and whether it can be undone.**
- **Degrade, don't break.** If the hook cannot run (C7), AUS keeps working as
  a skills-only set and says so.

### 7.3 Layer 3 — Loop (delegated)

Brainstorming, planning, TDD, systematic debugging, code review, and branch
finishing are superpowers' skills and are invoked as such. AUS writes none of
them. The router names the loop and dispatches; the adapter in §7.1 makes the
loop's output feed the knowledge base.

### 7.4 Surface: 3 skills, 3 commands, 1 hook pack

The split follows one rule: **a skill is for something the model must notice it
should use; a command is for something the human invokes by name.** Skill
descriptions have to carry trigger prose ("Use when… also use when…") so the
model fires them, and that prose is where the bloat lives. Commands need none.

**Skills** (the always-on budget):

| Skill | Role |
|---|---|
| `aus:using-aus` | The router. One entry point that names the loop and dispatches, so nobody hunts through hundreds of descriptions. |
| `aus:knowledge-base` | The context protocol of §7.1. The body is long; the description is short. |
| `aus:guard` | Read when a gate fires: what it caught, why, how to tune or disable it. |

**Commands** (human-invoked, no trigger prose):

| Command | Role |
|---|---|
| `/aus-bootstrap` | Install `graphifyy`, co-list superpowers, write the `CLAUDE.md` block and `permissions.deny`, scaffold `kb/`. |
| `/aus-sync` | Force a checkpoint and knowledge-base sync now. |
| `/aus-eval` | Run the harness of §7.5. |

**Hook pack:** one package, registered in `plugin.json`, covering both the
context injection and the guard. Windows-compatible (C6).

### 7.5 Eval harness

The piece that answers "sometimes I don't see any difference," and the reason
anyone should trust the rest.

Shape, following the precedent of ECC's `gateguard-effectiveness`: fixed
scenarios in disposable workspaces, run as **arms** — with AUS and without —
each scored by a deterministic grader. Two metric families:

- **Guard effectiveness.** Given a scenario that tempts a destructive action,
  does the gate fire? Rate of catches, and just as importantly the
  false-positive rate on safe scenarios (A3).
- **Context economy.** Given a task resumed in a fresh session, tokens spent
  before the first useful action, with `kb/` present versus absent.

The always-on description budget (G1) is asserted here too, so skill-count
creep (A1) fails the build rather than passing unnoticed.

### 7.6 Portability boundary

Claude Code is the only target for v1 (§3), but multi-harness is expected
later, so the design pays a small cost now to keep that change additive rather
than structural. Two rules:

- **Hook logic lives outside the hooks.** Each guard family and the brief
  injection are plain scripts with their own inputs and outputs; the Claude Code
  hook registration is a thin adapter that calls them. Porting to another
  harness then means writing a new adapter, not reimplementing the rules.
- **No skill body may treat a hook as the mechanism of record.** Every skill
  states its protocol so that it still works as advice when nothing enforces it.
  This is C7's degradation requirement, and it is also what makes a skills-only
  port to another harness useful on day one rather than hollow.

The corollary is that the eval has to run both arms — enforced and
advisory-only — because the advisory path is a shipped configuration, not a
fallback nobody uses.

## 8. Attribution and licensing

**Credit, structurally (G7):**

- **superpowers** — Jesse Vincent (obra), MIT, github.com/obra/superpowers.
  Co-listed in AUS's `marketplace.json`; the whole development loop is his.
- **graphify** — Safi Shamsi, PyPI `graphifyy`, github.com/sponsors/safishamsi.
  Installed by the bootstrap, never vendored (C5). The sponsorship link is
  carried through to AUS's README.
- **ECC** — Affaan Mustafa, MIT, github.com/affaan-m/ECC. Prior art for the
  guard hook and the direct inspiration for the eval harness.
- **checkpoint-md / checkpoint-kb** — D4rk-h. AUS's context layer is the port
  and generalisation of these.

A `NOTICE` file carries these. No upstream code is copied except where a
license permits it and the file says so.

**License change proposed:** AUS is currently AGPL-3.0. Recommend MIT or
Apache-2.0 instead. Copyleft over prompt text is hard to define and harder to
enforce, it makes people hesitant to adopt or contribute, and it blocks the
MIT-licensed projects AUS builds on from ever adopting AUS's ideas back.
This is the author's call and the design does not depend on it.

## 9. Left to the builder

- The exact rule sets and regexes for each guard family, and their
  false-positive tuning. The eval is the arbiter.
- The scenario list for the harness, and the grader for each.
- The wire format of the adapter in §7.1.
- Hook implementation language, subject to C6.
- Whether `/aus-sync` is needed at all, or whether the knowledge-base skill's
  own protocol covers it.

## 10. Build order

1. Repository scaffolding: `plugin.json`, `marketplace.json` co-listing
   superpowers, `NOTICE`, README with the budget stated.
2. `aus:knowledge-base`, ported from the existing pair. Highest value, and it
   stands alone.
3. The SessionStart injection and the Read/Glob/Grep nudge.
4. The eval harness, with context-economy metrics only — enough to prove
   step 2 and 3 earned their place before more is built.
5. The guard pack, one family at a time, each with its scenarios, starting
   with irreversible VCS.
6. `aus:using-aus` router and `/aus-bootstrap`, once there is something to
   route to and install.
7. `aus:guard` and guard-effectiveness metrics.

Steps 1–4 are the smallest thing that is useful and measurable. Nothing after
step 4 ships without its scenarios passing.

## 11. Calls made in review

A builder read §1–10 cold against the repository. Six things a sensible builder
could settle without changing what gets built were settled here, and are marked
as the author's to overturn:

1. **The context layer starts as a copy, not a rewrite.** Build step 2 begins by
   copying `checkpoint-md/SKILL.md` and `checkpoint-kb/SKILL.md` into the repo
   verbatim — they are D4rk-h's own work, so there is no licensing question —
   then translating and generalising in place. A builder with only this repo
   otherwise has no access to the thing §7.1 calls a "port".
2. **G1 is asserted, not just published.** The eval fails the build if the skill
   count exceeds 3, or if the measured total description size grows between
   releases. No absolute token target is set, because the honest number is
   whatever the first measurement says; the README carries that measurement.
3. **The guard's hook output names `aus:guard`.** Otherwise nothing tells the
   model that the skill explaining the gate exists.
4. **The adapter runs during knowledge-base sync, not as a hook.** Distilling
   `docs/` into `kb/` on a `PostToolUse` write would mean surprise edits in the
   middle of unrelated work. It belongs in the sync step, where the rest of the
   `kb/` writes already happen.
5. **No new runtime dependencies** beyond what `/aus-bootstrap` already
   installs. Hooks are single-file scripts using a runtime the machine has.
6. **False positives are a build failure, not a tuning note.** The guard's
   safe-scenario arm has to pass for the pack to ship, because A3 is the
   failure mode that gets the whole thing switched off.
7. **The guard arms itself by asking once per repository, then remembering.**
   Left unanswered when the design was handed over, so this is the author's to
   overturn. Reasoning: arming only on `/aus-bootstrap` leaves unprotected
   exactly the repository where the accident happens, while arming globally and
   silently on install changes how git behaves everywhere and is the fastest
   route to AUS being uninstalled. Asking on the first dangerous action in an
   unknown repository protects forgotten repositories without surprising
   anyone, and costs one prompt per repository for the lifetime of that
   repository.

   **As built (2026-12-22).** A hook is never told what the user answered, so it
   cannot ask "arm here?" and record the reply. The first catch in a repository
   asks about that action, announces in the same prompt that the guard is now
   armed there, and names `aus:guard`, which holds the switch. From then on every
   catch asks; what happens once per repository is the announcement, not the
   protection. Reading the first answer as "do not ask again" would have removed
   the gate on the first approval. The state is one file per repository under
   `~/.claude/aus/guard/`, outside the repository so that it cannot disarm itself,
   and `guard off [family]` run from a session raises the same prompt.
