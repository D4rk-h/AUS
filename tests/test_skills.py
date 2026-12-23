import re

import pytest

from conftest import SKILLS_DIR, baseline
from eval.frontmatter import parse_frontmatter

# The per-skill cap comes from eval/baseline.json, where it is reconciled with
# the ceiling: this file used to carry its own 400, which three skills over
# would have taken past the 900-character ceiling while still passing here.


def _skill_files():
    return sorted(d / "SKILL.md" for d in SKILLS_DIR.iterdir() if d.is_dir())


def test_frontmatter_name_matches_directory():
    skills = _skill_files()
    assert skills
    for path in skills:
        assert parse_frontmatter(path)["name"] == path.parent.name


def test_every_description_is_within_the_per_skill_cap():
    cap = baseline()["cap_per_skill_chars"]
    for path in _skill_files():
        assert 0 < len(parse_frontmatter(path)["description"]) <= cap, path


def test_description_is_a_real_trigger_within_the_cap():
    fm = parse_frontmatter(SKILLS_DIR / "knowledge-base" / "SKILL.md")
    desc = fm["description"]
    assert 0 < len(desc) <= baseline()["cap_per_skill_chars"]
    for trigger in ("session", "compact", "/clear", "knowledge base", "tokens"):
        assert trigger in desc.lower()


@pytest.mark.parametrize("marker", [">", ">-", "|", "|-", ""])
def test_parse_frontmatter_rejects_multiline_values(tmp_path, marker):
    f = tmp_path / "SKILL.md"
    f.write_text(f"---\nname: x\ndescription: {marker}\n  long folded text\n---\n", encoding="utf-8")
    with pytest.raises(ValueError):
        parse_frontmatter(f)


def test_parse_frontmatter_handles_quoted_and_plain_scalars(tmp_path):
    f = tmp_path / "SKILL.md"
    f.write_text('---\nname: "quoted"\ndescription: plain: text here\n---\n# body\n', encoding="utf-8")
    assert parse_frontmatter(f) == {"name": "quoted", "description": "plain: text here"}


def _pages(skill):
    """The skill's own file and the references it opens on demand."""
    return [skill, *sorted(skill.parent.glob("references/*.md"))]


def _kb_body():
    return "\n".join(p.read_text(encoding="utf-8") for p in _pages(SKILLS_DIR / "knowledge-base" / "SKILL.md"))


def test_knowledge_base_states_the_protocol_it_needs_to_stand_alone():
    body = _kb_body()
    low = body.lower()
    # cold-start test and golden rule
    assert "the cold-start test" in low
    assert "never the chat" in low
    # the four layers, in order
    layers = [body.index(row) for row in ("| Chat |", "| `checkpoint.md` |", "| `kb/` |", "| `graphify-out/` |")]
    assert layers == sorted(layers)
    # source precedence
    assert "the real repository > `checkpoint.md` > `kb/`" in body
    # escalation ladder, in order, ending with one question to the user
    ladder = body.index("escalation ladder")
    steps = [body.index(s, ladder) for s in ("`kb/00-brief.md`", "`graphify query`", "the specific note",
                                             "a specific section of `checkpoint.md`", "scripts/recall", "**one** precise question")]
    assert steps == sorted(steps)
    # superseded notes are never deleted
    assert "never delete" in low and "`superseded`" in body
    # the secret scan itself, not just the word
    assert "sk-[A-Za-z0-9]{20,}" in body and "ghp_[A-Za-z0-9]{30,}" in body


# Spec G4: no prescribing a language or framework for the user's project.
# Tools AUS itself requires are allowed.
ALLOWED_TOOLS = ("graphify", "uv", "pip", "bash", "powershell")
_BANNED_ANY_CASE = (r"python", r"javascript", r"typescript", r"java", r"rust", r"golang", r"kotlin",
                    r"node\.?js", r"next\.?js", r"react", r"django", r"flask", r"fastapi", r"spring",
                    r"angular", r"vue", r"laravel", r"hexagonal", r"mvc", r"c#", r"\.NET")
_BANNED_CAPITALISED = (r"Ruby", r"Rails", r"Swift", r"Go")  # ordinary words when lowercase
_FILE_EXT = r"\.(?:py|js|ts|tsx|jsx|rs|go|rb|java|kt|cs|swift|php)\b"


def _language_hits(text):
    for tool in ALLOWED_TOOLS:
        text = re.sub(rf"\b{re.escape(tool)}\b", " ", text, flags=re.I)
    hits = [w for w in _BANNED_ANY_CASE if re.search(rf"(?<![\w]){w}(?![\w])", text, re.I)]
    hits += [w for w in _BANNED_CAPITALISED if re.search(rf"\b{w}\b(?! step| to\b)", text)]
    hits += re.findall(_FILE_EXT, text)
    return hits


def test_language_lint_is_strong_enough_to_catch_real_violations():
    for bad in ("Use Django here", "write it in Flask", "a Rails app", "in C# or Go", "a .NET service",
                "src/db.py", "Next.js", "use Rust"):
        assert _language_hits(bad), bad
    for ok in ("trust the robust reaction", "uv tool install graphifyy", "pip install", "Go to the next step",
               "frustrating", "a springboard"):
        assert not _language_hits(ok), ok


def test_no_skill_names_a_language_or_framework():
    for path in (p for s in _skill_files() for p in _pages(s)):
        assert not _language_hits(path.read_text(encoding="utf-8")), path


_HOOK_CLAIM = re.compile(r"\bhooks?\b.{0,20}\b(guarantee[sd]?|enforce[sd]?|ensure[sd]?|inject[sd]?|will)\b|sessionstart")


def test_hook_claim_pattern_catches_what_it_should():
    for bad in ("the hook guarantees it", "Hooks inject the brief", "a hook will run", "hooks enforce this",
                "the SessionStart hook loads the brief"):
        assert _HOOK_CLAIM.search(bad.lower()), bad
    assert not _HOOK_CLAIM.search("the optional graphify hook only nudges toward the graph")


def test_no_skill_claims_a_hook_enforces_it():
    # spec C7/section 7.6: skills must read as complete advice with no hooks running
    for path in (p for s in _skill_files() for p in _pages(s)):
        assert not _HOOK_CLAIM.search(path.read_text(encoding="utf-8").lower()), path


def test_the_chat_rule_names_the_bootstrap_as_an_exception_not_a_contradiction():
    """The golden rule forbade the chat; step 3 told the model to synthesise from it."""
    body = _kb_body()
    rule = body[body.index("## Golden rule"):body.index("## The cold-start test")]
    assert "exactly **two exceptions**" in rule
    assert "**Ingestion.**" in rule
    assert "**Bootstrap, when there is no checkpoint yet.**" in rule
    assert "start-of-turn step 3 below" in rule
    assert "not licence to reread the chat on later turns" in rule
    # And the step itself points back at the exception rather than standing alone.
    step = body[body.index("3. If neither exists, create `checkpoint.md` now"):]
    step = step[:step.index("\n4. ")]
    assert "bootstrap exception to the golden rule" in step
    assert "only while there is no checkpoint" in step


def test_the_secret_scan_covers_both_committed_surfaces():
    """Constraint C8 names kb/ AND checkpoint.md, and the skill says to commit both.

    checkpoint.md has to be passed conditionally: a project without one would
    otherwise get grep's "No such file" and exit 2 where the checklist says the
    expected result is "nothing", which reads as a failed check to anyone
    following the protocol.
    """
    body = _kb_body()
    scan = next(line for line in body.splitlines() if "ghp_[A-Za-z0-9]{30,}" in line)
    assert scan.rstrip().endswith("' kb $([ -f checkpoint.md ] && printf checkpoint.md)"), scan


def test_the_structural_headings_are_pinned_to_english():
    body = _kb_body()
    assert "the prose in the user's language" in body
    assert "stay in English whatever language the prose is in" in body
    # Named with the reason, because the reason is what makes it non-negotiable.
    assert "greps `^## How to resume` literally" in body
    assert "reads `Status: IN PROGRESS` literally" in body
    assert "report STALE on every turn" in body


def test_the_shell_blocks_declare_the_shell_they_need():
    """C6 says Windows/PowerShell is primary; these pipelines are POSIX-only."""
    body = _kb_body()
    assert "assumes a POSIX shell, and that is a requirement" in body
    assert "Git Bash" in body
    assert "will not run in PowerShell as written" in body
    # Stated once, so it cannot drift into several half-answers.
    assert body.count("assumes a POSIX shell") == 1


def test_the_graphify_hook_overlap_is_settled_in_the_skill():
    """AUS's redirect supersedes graphify's; running both is two nudges on one read."""
    body = _kb_body()
    assert "**Do not also run `graphify claude install`.**" in body
    assert "two redirects on the same read" in body
    assert "`--strict`" in body
    # The reader is told what AUS's redirect does, and how to prefer graphify's.
    assert "fires once per session" in body
    assert "remove the `PreToolUse` entry from AUS's `hooks/hooks.json`" in body


def test_knowledge_base_admits_nothing_forces_compliance():
    body = _kb_body().lower()
    assert "nothing forces you to follow this" in body
    assert "nothing forces compliance" in body


def test_claude_md_block_restores_both_checkpoint_and_kb_discipline():
    body = _kb_body()
    block = body[body.index("## Checkpoint and knowledge base"):]
    block = block[:block.index("```")]
    for needed in ("Status: IN PROGRESS", "Status: CLOSED", "not by the clock",
                   "If `kb/` exists", "kb/00-brief.md", "graphify query"):
        assert needed in block, needed


@pytest.mark.parametrize("body", [
    "description: foo\n  bar",            # plain multi-line scalar
    "description: foo\n\n  bar",          # blank line, then continuation
    'description: "foo\n  bar"',          # multi-line double-quoted
    "description: 'foo\n  bar'",          # multi-line single-quoted
    'description: "foo\nbar"',            # unindented quoted continuation
    "description: foo\ndescription: bar",  # duplicate key, last one silently wins
])
def test_parse_frontmatter_rejects_other_multiline_or_ambiguous_forms(tmp_path, body):
    f = tmp_path / "SKILL.md"
    f.write_text(f"---\nname: x\n{body}\n---\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SKILL.md"):
        parse_frontmatter(f)


def test_parse_frontmatter_accepts_indented_blocks_under_other_keys(tmp_path):
    f = tmp_path / "SKILL.md"
    f.write_text("---\nname: x\ndescription: short\nmetadata:\n  origin: a\n  tags:\n    - b\ntools: |\n  Read\n---\n", encoding="utf-8")
    fm = parse_frontmatter(f)
    assert fm["name"] == "x" and fm["description"] == "short"
    f.write_text("---\nname: x\nmetadata:\n  a: b\ndescription: foo\n  bar\n---\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SKILL.md"):
        parse_frontmatter(f)


@pytest.mark.parametrize("sep", ["\x85", "\u2028", "\x0b", "\x0c", "\x1c"])
def test_parse_frontmatter_does_not_split_on_non_yaml_line_breaks(tmp_path, sep):
    f = tmp_path / "SKILL.md"
    desc = "hello" + sep + "x" * 2000
    f.write_text(f"---\nname: x\ndescription: {desc}\n---\n", encoding="utf-8", newline="")
    try:
        got = parse_frontmatter(f)["description"]
    except ValueError:
        return
    assert len(got) == len(desc)


def test_parse_frontmatter_still_handles_crlf(tmp_path):
    f = tmp_path / "SKILL.md"
    f.write_text("---\r\nname: x\r\ndescription: hello\r\n---\r\n", encoding="utf-8", newline="")
    assert parse_frontmatter(f) == {"name": "x", "description": "hello"}


def test_parse_frontmatter_rejects_when_to_use(tmp_path):
    f = tmp_path / "SKILL.md"
    f.write_text("---\nname: x\ndescription: short\nwhen_to_use: " + "y" * 2000 + "\n---\n", encoding="utf-8")
    with pytest.raises(ValueError, match="when_to_use"):
        parse_frontmatter(f)


def test_indented_terminator_is_not_a_terminator(tmp_path):
    f = tmp_path / "SKILL.md"
    f.write_text("---\nname: x\ndescription: short\n  ---\n", encoding="utf-8")
    with pytest.raises(ValueError):
        parse_frontmatter(f)


def test_the_knowledge_base_core_stays_small_and_names_its_references():
    """The core is carried on every later call of the session that loads it."""
    skill = SKILLS_DIR / "knowledge-base" / "SKILL.md"
    text = skill.read_text(encoding="utf-8")
    assert len(text.encode("utf-8")) <= 6500
    named = set(re.findall(r"`(references/[\w-]+\.md)`", text))
    assert named == {p.relative_to(skill.parent).as_posix() for p in _pages(skill)[1:]}


def test_the_checkpoint_is_not_written_on_a_timer():
    """Each timed update was a call of its own, over the whole context, every minute or two."""
    body = _kb_body()
    assert "**Write when something would be lost, never by the clock.**" in body
    assert "in the same message as the next tool call" in body
    assert not re.search(r"every \d+ ?(min|s)\b|\b(60|120) s\b", body)


def test_the_brief_carries_the_whole_next_step():
    """The first benchmark's briefs said "details in checkpoint.md", and every session opened it."""
    formats = (SKILLS_DIR / "knowledge-base" / "references" / "formats.md").read_text(encoding="utf-8")
    brief = formats[formats.index("**`00-brief.md`**"):]
    assert "The FULL specification of the next step" in brief
    assert "**The next step is written out, not pointed to.**" in brief
    assert "Current index:" not in brief
    core = (SKILLS_DIR / "knowledge-base" / "SKILL.md").read_text(encoding="utf-8")
    assert "**from `kb/00-brief.md` alone**" in core
