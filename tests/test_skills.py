from conftest import SKILLS_DIR
from eval.frontmatter import parse_frontmatter

DESCRIPTION_CAP = 400  # per-skill always-on budget (AUS ships three skills)


def _skill_files():
    return sorted(d / "SKILL.md" for d in SKILLS_DIR.iterdir() if d.is_dir())


def test_frontmatter_name_matches_directory():
    skills = _skill_files()
    assert skills
    for path in skills:
        assert parse_frontmatter(path)["name"] == path.parent.name


def test_description_is_a_real_trigger_within_the_cap():
    fm = parse_frontmatter(SKILLS_DIR / "knowledge-base" / "SKILL.md")
    desc = fm["description"]
    assert 0 < len(desc) <= DESCRIPTION_CAP
    for trigger in ("session", "compact", "/clear", "knowledge base", "tokens"):
        assert trigger in desc.lower()


def test_parse_frontmatter_handles_quoted_and_plain_scalars(tmp_path):
    f = tmp_path / "SKILL.md"
    f.write_text('---\nname: "quoted"\ndescription: plain: text here\n---\n# body\n', encoding="utf-8")
    assert parse_frontmatter(f) == {"name": "quoted", "description": "plain: text here"}


def test_knowledge_base_states_the_protocol_it_needs_to_stand_alone():
    body = (SKILLS_DIR / "knowledge-base" / "SKILL.md").read_text(encoding="utf-8")
    for required in ("cold-start", "escalation", "superseded", "never the chat", "secret"):
        assert required.lower() in body.lower()


def test_no_skill_names_a_language_or_framework():  # spec G4
    banned = ("python", "javascript", "typescript", "java ", "rust", "golang",
              "react", "django", "spring", "hexagonal", "mvc")
    for path in _skill_files():
        body = path.read_text(encoding="utf-8").lower()
        assert not [w for w in banned if w in body]


def test_no_skill_claims_a_hook_enforces_it():
    # spec C7/§7.6: skills must read as complete advice with no hooks running
    for path in _skill_files():
        body = path.read_text(encoding="utf-8").lower()
        assert "the hook guarantees" not in body
        assert "the hook will" not in body
