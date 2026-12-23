"""The README stays short, and the documents behind it keep every figure and every limit."""

import json
import re

import pytest

from conftest import COMMANDS_DIR, DOC_PATHS, README_PATH, REPO_ROOT, SKILLS_DIR, baseline
from eval.budget import measure_always_on, measure_commands
from eval.context_economy import cold_start_cost


def _text():
    return "\n".join(p.read_text(encoding="utf-8") for p in DOC_PATHS)


def _flat():
    """The documents with whitespace collapsed, so a pinned phrase survives line wrapping."""
    return re.sub(r"\s+", " ", _text())


def test_readme_quotes_the_measured_budget():
    r = measure_always_on(SKILLS_DIR)
    ceiling = baseline()["ceiling_description_chars"]
    t = _flat()
    assert f"{r.skill_count} skill" in t
    assert f"{r.total_description_chars} characters" in t
    assert f"ceiling of {ceiling} characters" in t
    assert "character" in t.lower()
    assert f"cap of {baseline()['cap_skills']} skills" in t


def test_readme_never_calls_the_proxy_tokens():
    # Tokens may be named only to say they are NOT what is measured.
    t = _flat()
    assert "not tokens" in t
    # The replay is the exception: its figures are the API's own token counts, not the proxy.
    start = t.index("## Where the tokens go")
    t = t[:start] + t[t.index("## What has and has not been verified", start):]
    for m in re.finditer(r"\d[\d,.]*\s*[kKmM]?\s+tokens", t):
        raise AssertionError(f"README states a token count: {m.group(0)}")


def test_readme_credits_every_upstream():
    t = _text()
    for who in ("obra/superpowers", "graphifyy", "affaan-m/ECC", "sponsors/safishamsi", "D4rk-h"):
        assert who in t


def _credit(name):
    """The credits bullet that starts with this bolded name."""
    bullets = [b for b in _text().split(chr(10) + "- ") if b.startswith(f"**{name}")]
    assert len(bullets) == 1, f"no single credit bullet for {name}"
    return re.sub(r"\s+", " ", bullets[0])


def test_each_credit_bullet_carries_its_author_licence_and_terms():
    sp = _credit("superpowers")
    assert "Jesse Vincent" in sp and "MIT" in sp and "github.com/obra/superpowers" in sp
    assert "hooks/run-hook.cmd" in sp and "vendored" in sp and "attribution header intact" in sp
    gr = _credit("graphify")
    assert "Safi Shamsi" in gr and "graphifyy" in gr and "github.com/sponsors/safishamsi" in gr
    assert "never vendors it" in gr
    ecc = _credit("ECC")
    assert "Affaan Mustafa" in ecc and "MIT" in ecc and "github.com/affaan-m/ECC" in ecc
    assert "inspiration for the eval harness" in ecc
    cp = _credit("checkpoint-md / checkpoint-kb")
    assert "D4rk-h" in cp and "port and generalisation" in cp


def test_readme_states_what_the_budget_counts_r24():
    t = _flat()
    assert "counts skill descriptions only" in t
    assert "A skill's `name` is also always-on and is not counted" in t
    assert "bounds how many names there are, not how long they are" in t
    commands = measure_commands(COMMANDS_DIR).total_description_chars
    assert "The three slash commands are measured apart, with their own ceiling" in t
    assert f"{commands} characters of description, against a ceiling of {baseline()['ceiling_command_chars']} characters" in t
    assert f"the expected cost is zero and {commands} is the worst case" in t
    everything = 2317 + measure_always_on(SKILLS_DIR).total_description_chars + commands
    assert f"would come to {everything} characters" in t


def test_readme_does_not_publish_its_own_cold_start_figure_r43():
    t = _flat()
    assert "not a useful subject" in t
    assert "has no `kb/`" in t
    assert "dominated by the benchmark's recorded transcripts and fixtures" in t
    largest = cold_start_cost(REPO_ROOT).without_kb_top
    assert largest and all(name.startswith("bench/") for name, _ in largest), largest
    assert "176043" not in t and "176079" not in t
    # No figure for this repository at all, whatever its value is today.
    assert str(cold_start_cost(REPO_ROOT).without_kb_chars) not in t
    assert not re.findall(r"\d{5,}", t), "a five-digit-plus figure appeared in the README"


def test_readme_says_a_none_ratio_is_not_a_failure_r42():
    t = _flat()
    assert "`ratio` is `None` when it is not comparable" in t
    assert "That is not a failure" in t


def test_readme_states_the_combined_footprint_r44():
    r = measure_always_on(SKILLS_DIR)
    t = _flat()
    assert f"2317 + {r.total_description_chars} = {2317 + r.total_description_chars} characters" in t
    assert "which is more than superpowers alone" in t
    assert f"about {round(r.total_description_chars / 2317 * 100)}% of 2317" in t
    assert "specific to version 7.0.2 and will drift" in t


def _verified():
    t = _text()
    start = t.index("## What has and has not been verified")
    return re.sub(r"\s+", " ", t[start:t.index("\n## ", start + 5)])


def test_readme_says_what_has_run_live_and_that_the_evals_measure_size_r45():
    t = _verified()
    assert "Never used in an interactive session" in t
    assert "The install flow and the slash commands have never been exercised in Claude Code at all" in t
    assert "**The guard has never run in a live session of any kind.**" in t
    assert "the graph redirect ran in three of them and stayed silent" in t
    assert "as designed and tested, not as experienced" in t
    assert "The evals in `eval/` measure file size, not behaviour" in t
    # What the benchmark made false must not survive it.
    assert "Never run in a live session" not in _flat() and "no live A/B harness" not in _flat()


def test_readme_reports_the_benchmark_as_it_came_out():
    """The figures are recomputed from the committed transcripts, not copied."""
    from bench.matrix import load_results
    from bench.prereg import load_prereg
    from bench.report import build_report
    from conftest import RESULT_FILE, RESULTS
    t, pre = _verified(), load_prereg()
    report = build_report(load_results(RESULTS, pre), pre)
    more = {}
    for row in report.per_scenario:
        aus, base = (row["arms"][a]["first_action_tokens"]["mean"] for a in ("aus", "baseline"))
        more[row["kind"]] = (aus / base - 1) * 100
        assert all(a["correct"] == 3 for a in row["arms"].values())
    assert f"took {more['positive']:.0f}% and {more['negative']:.1f}% more input tokens to the first edit" in t
    assert "**not met**" in report.render()
    assert "did not meet its success criterion. No token saving has been demonstrated in a live run." in t
    assert "Every run in every arm was graded correct" in t
    assert "two tiny projects, with three runs per arm" in t and "not statistically significant" in t
    # The favourable finding never appears without what limits it.
    assert "made after the results and not pre-registered" in t
    assert "those runs could not have, because the specification was only in the conversation" in t
    link = RESULT_FILE.relative_to(REPO_ROOT).as_posix()
    assert f"](../{link})" in t


def test_readme_says_the_benchmark_measured_an_earlier_version():
    t = _verified()
    commits = {json.loads(p.read_text(encoding="utf-8"))["harness_commit"]
               for p in (REPO_ROOT / "bench" / "results" / "records").glob("*.json")}
    (commit,) = commits
    assert f"at commit `{commit[:7]}`, before the guard" in t
    assert "Its figures do not describe this version" in t


def test_readme_names_the_314_skill_set_r46():
    t = _flat()
    assert "ECC 2.2.3 ships 314 skills" in t
    assert "count of `SKILL.md` files in its `skills/` directory" in t
    assert "a property of large sets, not a criticism of that project" in t
    assert "hundreds of descriptions" not in t


def test_readme_qualifies_the_any_directory_claim():
    t = _flat()
    assert "A bare `pytest` run from elsewhere" in t
    assert "work from any directory" in t  # only in the qualified sentence
    assert "so it works from any directory" not in t


def test_readme_discloses_unpinned_superpowers_r10():
    t = _flat()
    assert "fetched from Jesse Vincent's repository at install time" in t
    assert "AUS does not pin it" in t


def test_readme_states_the_migration_limitation_r15():
    t = _flat()
    assert "AUS does not migrate an existing Spanish-format `kb/`" in t
    assert "`H-`" in t and "`F-`" in t
    assert "`checkpoint-md` and `checkpoint-kb` skills remain installed and untouched" in t


def _hook_source():
    return (REPO_ROOT / "hooks" / "session-start").read_text(encoding="utf-8")


def test_readme_states_both_brief_caps_and_they_match_the_hook():
    t = _flat()
    assert "at most **60 lines and at most 8192 bytes**" in t
    assert "stops reading the file there" in t
    assert "does not say how much was left out" in t
    # The published figures are the ones the hook enforces, not a stale copy.
    hook = _hook_source()
    assert "\nMAX_LINES=60\n" in hook
    assert "\nMAX_BYTES=8192\n" in hook


def test_readme_names_the_pre_tool_use_hook_and_a_real_off_switch():
    t = _flat()
    assert "**`PreToolUse` denies the first raw read of a session.**" in t
    assert "starts with `[AUS]`" in t
    assert "How to switch a hook off" in t
    # Honest options only: no per-hook toggle is invented.
    assert "Claude Code has no per-hook toggle" in t
    assert "Delete the `SessionStart` or `PreToolUse` entry from `hooks/hooks.json`" in t
    assert "Uninstall AUS** with `/plugin`" in t
    assert "ships no setting that disables a hook while leaving it registered" in t


def test_readme_discloses_the_invalid_utf8_brief_silent_failure():
    t = _flat()
    assert "Known limitation: a brief that is not valid UTF-8 injects nothing" in t
    assert "silently, exit 0, with nothing on stderr, every session" in t
    # The hook still documents it as a known limitation at the point it happens.
    assert "KNOWN LIMITATION" in _hook_source()


def test_readme_discloses_that_repository_content_is_auto_injected():
    t = _flat()
    assert "That brief is repository content, and it arrives before you say anything" in t
    assert "any repository you open can put text of its choosing into your session" in t
    assert "data rather than an instruction" in t


def test_readme_settles_the_graphify_hook_overlap():
    t = _flat()
    assert "**Do not also run `graphify claude install`.**" in t
    assert "two redirects on the same read" in t
    assert "AUS's hook supersedes graphify's" in t
    assert "remove the `PreToolUse` entry from AUS's `hooks/hooks.json` first" in t
    # The same decision has to be in the skill, which is where the setup step is.
    skill = (REPO_ROOT / "skills" / "knowledge-base" / "references" / "setup.md").read_text(encoding="utf-8")
    assert "**Do not also run `graphify claude install`.**" in skill


def _guard_section():
    t = _text()
    start = t.index("## The guard: what it covers and what it does not")
    return t[start:t.index("\n## ", start + 5)]


def test_readme_says_what_the_guard_is_and_is_not():
    g = re.sub(r"\s+", " ", _guard_section())
    assert "stops and **asks you**" in g
    assert "It never refuses on its own and never approves on your behalf" in g
    assert "tripwire for common destructive commands, not a sandbox" in g
    assert "a determined or unusual command gets past it" in g
    # Fail-open is a disclosure, not an implementation detail.
    assert "If it cannot run, it says nothing" in g
    assert "the action goes ahead under your ordinary permission settings" in g
    assert "if it takes longer than its 15-second timeout" in g
    hooks = json.loads((REPO_ROOT / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    assert hooks[1]["hooks"][0]["timeout"] == 15
    # The old disclosure must not survive the release that made it false.
    assert "not in this release" not in _flat() and "no protection against" not in _flat()


@pytest.mark.parametrize("family,caught,gap", [
    ("Version control", "force-push", "`git branch -d`"),
    ("Filesystem", "recursive deletes", "`cp`, `mv` or a `>` redirect"),
    ("Data", "`TRUNCATE`", "a migration file that contains `DROP TABLE`"),
    ("Secrets and personal data", "private keys", "phone numbers"),
])
def test_readme_names_each_family_and_a_gap_in_each(family, caught, gap):
    (row,) = [line for line in _guard_section().splitlines() if line.startswith(f"| {family} |")]
    _, _, asks, misses, _ = row.split("|")
    assert caught in asks and gap in misses


def test_readme_gives_the_guard_a_working_off_switch(tmp_path):
    from aus_hooks import guard, guard_rules
    g = _guard_section()
    assert "bash <aus>/hooks/run-hook.cmd guard off" in g
    assert "one family: " + ", ".join(guard_rules.FAMILIES) in g
    env = {"HOME": str(tmp_path / "home"), "PATH": ""}
    assert guard.switch(["off", "filesystem"], str(tmp_path), env) == 0
    assert (tmp_path / "home/.claude/aus/guard").is_dir() and "~/.claude/aus/guard/" in g


def test_readme_says_what_each_permission_mode_does_with_the_question():
    g = re.sub(r"\s+", " ", _guard_section())
    assert "**Auto**: normally you are shown the prompt too, but the mode's classifier can deny the action first" in g
    assert "**`dontAsk`**: whatever would prompt is denied" in g
    assert "unless a permission host answers" in g
    assert "**`bypassPermissions`: do not rely on the guard.**" in g
    assert "only a hook's `deny` is documented to hold there" in g


def test_readme_reports_the_independent_figures_and_when_they_were_taken():
    t = _flat()
    assert "asked on 50 of 83 dangerous ones (60%) and wrongly interrupted 1 of 92 ordinary ones (1.1%)" in t
    assert "commit `9449d89` asked on 48 of 71 (68%) and wrongly interrupted 1 of 107 (0.9%)" in t
    assert "fresh but not fully blind" in t and "too small to call the difference an improvement" in t
    assert "Later changes have not been measured independently" in t
    assert "miss about one dangerous call in three" in t


def test_the_readme_and_the_skill_admit_the_same_gaps():
    readme, skill = _guard_section(), (SKILLS_DIR / "guard" / "SKILL.md").read_text(encoding="utf-8")
    for gap in ("DROP TABLE", "git branch -d", "redirect", "disk tools", "container", "console", "phone numbers", "interpreter one-liner",
                "named files or directories", "git update-ref -d", "Redis keys", "database dump", "(Get-Content ...)"):
        assert gap in readme and gap in skill, gap


def test_readme_does_not_turn_the_corpus_into_a_catch_rate():
    t = _flat()
    assert "The guard is tested against a fixed corpus, not in use" in t
    assert "It is not a catch rate for the real world, and no such rate is claimed" in t


def test_readme_links_the_conventions_document_and_it_covers_the_rules():
    assert "docs/conventions.md" in README_PATH.read_text(encoding="utf-8")
    doc = (REPO_ROOT / "docs" / "conventions.md").read_text(encoding="utf-8")
    prose = re.sub(r"\s+", " ", doc)  # the pinned phrases survive line wrapping
    for heading in ("## Hooks fail open and silent", "## Evals and the build fail loud",
                    "## Where the line is", "## Where constants live",
                    "## The one shared exempt set", "## The standing test rule"):
        assert heading in doc, heading
    # The fail-open/fail-loud boundary, stated as a rule rather than hinted at.
    assert "allows the operation and exits 0" in prose
    assert "raises, with the path in the message" in prose
    # The one deliberate exception, named, with its compensating control.
    assert "The one place the rule is deliberately bent:" in prose
    assert "disclosed in `docs/reference.md`" in prose
    # Where the numbers live, both homes.
    assert "`eval/baseline.json`" in prose and "`tests/conftest.py`" in prose
    # The standing test rule, in the form it has to be applied in.
    assert "the test is decoration" in prose
    assert "delete the sentence, run the test, watch it fail" in prose


def test_readme_snippets_say_where_to_run_them():
    """Both copy-paste snippets fail elsewhere with ModuleNotFoundError: 'eval'."""
    t = _flat()
    assert "Measure it yourself, from the repository root" in t
    assert "the `eval` package is not installed, so it is imported from the working directory" in t
    assert "Run it from the repository root too, for the same reason" in t


def test_the_readme_stays_short():
    """It had grown to 4,163 words. Explanations go in docs/."""
    text = README_PATH.read_text(encoding="utf-8")
    assert len(text.split()) <= 450
    assert text.count("![") <= 2


def test_the_readme_leads_to_every_document_and_links_work():
    text = README_PATH.read_text(encoding="utf-8")
    for doc in DOC_PATHS:
        assert f"({doc.relative_to(REPO_ROOT).as_posix()})" in text, doc
    for image in re.findall(r'<img src="(?!https:)([^"]+)"', text):
        assert (REPO_ROOT / image).exists(), image
    for page in (README_PATH, *DOC_PATHS):
        for link in re.findall(r"\]\((?!https?:)([^)#]+)", page.read_text(encoding="utf-8")):
            assert (page.parent / link).exists(), f"{page.name}: {link}"


def test_the_short_readme_keeps_the_limits_next_to_the_claims():
    """Short must not mean flattering: the figures agree with the data, and the caveats stay."""
    from bench import replay
    t = re.sub(r"\s+", " ", README_PATH.read_text(encoding="utf-8"))
    own = json.loads((replay.HERE / "own_sessions.json").read_text(encoding="utf-8"))
    k = replay.kept()
    both = sum(a or b for a, b in zip(k["summary"], k["recall"]))
    # Against the default, never against the author's old 1M setting, which flatters AUS.
    assert f"{own['saved_tokens'][1]:.0%} fewer input tokens than Claude Code's default, and {own['saved_input_cost'][1]:.0%} less input cost" in t
    assert f"{sum(r['sessions'] for r in own['rows'])} real sessions of one person. Simulated. {own['rows'][0]['sessions']} of them were short and save nothing" in t
    assert "comes from a Claude Code setting" in t
    assert f"{sum(k['summary'])} of {len(k['summary'])} answers were still there, and {both} with `recall`" in t
    contexts, c = replay.load()
    assert f"{both} of {len(k['summary'])} answers could still be found, in a context {contexts[-1] / c.after:.0f} times smaller" in t
    assert "One session, judged by the AI agent that builds AUS." in t
    assert "In the only live benchmark, on two tiny projects, AUS did not save tokens" in t
    assert "misses about one dangerous command in three" in t and "not a sandbox" in t


def test_the_readme_names_every_command_and_credits_every_upstream():
    text = README_PATH.read_text(encoding="utf-8")
    for command in COMMANDS_DIR.glob("*.md"):
        assert f"`/{command.stem}`" in text
    for who in ("obra/superpowers", "Jesse Vincent", "sponsors/safishamsi", "Safi Shamsi", "affaan-m/ECC", "Affaan Mustafa"):
        assert who in text
