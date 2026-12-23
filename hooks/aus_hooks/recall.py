"""Search what was said and done earlier in a conversation, and print only the passages that match.

Claude Code keeps the whole transcript on disk after it compacts a session. This makes a
map of it: every paragraph, and every tool call (the file, command or search, not its
output), becomes a sparse vector of its words and word pieces, weighted
by how rare they are (TF-IDF), and the question is compared with all of them by cosine.
It is an index, not a learned embedding: it matches words and spellings, not meaning, and
in exchange it needs no model, no download and no network. The vectors stay here; only
the text of the best passages is printed, at most MAX_CHARS of it, with secrets masked.
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aus_hooks.guard_secrets import redact  # noqa: E402

TOP = 5
MAX_CHARS = 4000            # about 1,000 tokens
PASSAGE = 700               # characters
CALL = 500                  # characters of a tool call
_CONTENTS = {"content", "old_string", "new_string", "edits", "new_source"}     # what a file holds is on disk
_NOISE = re.compile(r"<(system-reminder|local-command-[\w-]+|command-[\w-]+|task-notification)\b.*?</\1>", re.S)
_COMMON = set("the a an and or of to in is it that this for on with as be are was not no you i we do does did what which "
              "how when who de la el los las un una y o que en es se por con para lo no si del al como mas pero su "
              "cual cuando donde".split())


def _long(path: Path) -> str:
    """Windows refuses paths over 260 characters without this prefix, and these often are."""
    p = os.path.abspath(path)
    return "\\\\?\\" + p if os.name == "nt" and not p.startswith("\\\\") else p


def _projects(env) -> Path:
    return Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def transcripts(session: str | None, cwd: str, env=os.environ) -> list[Path]:
    """The session's transcript, or every one of this directory's, newest first."""
    root = _projects(env)
    if session:
        if not re.fullmatch(r"[\w-]+", session):
            return []
        dirs = [root / d for d in os.listdir(_long(root))] if os.path.isdir(_long(root)) else []
        return [f for d in dirs if os.path.isfile(_long(f := d / f"{session}.jsonl"))]
    here = root / re.sub(r"[^A-Za-z0-9]", "-", cwd)
    if not os.path.isdir(_long(here)):
        return []
    found = [here / n for n in os.listdir(_long(here)) if n.endswith(".jsonl")]
    return sorted(found, key=lambda f: os.path.getmtime(_long(f)), reverse=True)


def _split(text: str) -> list[str]:
    """Paragraphs, joined while short and cut while long, so that each one is a passage."""
    out, cur = [], ""
    for para in re.split(r"\n(?=\s*(?:[-*#|]|\d+\.))|\n\s*\n", text):
        while len(para) > PASSAGE:
            cut = para.rfind(" ", 0, PASSAGE)
            cut = cut if cut > PASSAGE // 2 else PASSAGE
            out += [cur, para[:cut]]
            cur, para = "", para[cut:]
        if len(cur) + len(para) > PASSAGE:
            out.append(cur)
            cur = ""
        cur = f"{cur}\n{para}" if cur else para
    return [p.strip() for p in out + [cur] if len(p.strip()) > 20]


def call(block: dict) -> str:
    """What a tool was asked to do. Masked before it is cut: half a secret would not be recognised."""
    given = block.get("input")
    if block.get("type") != "tool_use" or not isinstance(given, dict):
        return ""
    return redact(" ".join(v for k, v in given.items() if isinstance(v, str) and k not in _CONTENTS))[:CALL].strip()


def passages(path: Path) -> list[tuple[str, str]]:
    """(who, text) for what the user and Claude wrote and for what Claude ran: no tool output."""
    out = []
    with open(_long(path), encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") not in ("user", "assistant") or e.get("isMeta") or e.get("isCompactSummary") or e.get("isSidechain"):
                continue
            content = (e.get("message") or {}).get("content")
            texts = [content] if isinstance(content, str) else [
                b["text"] for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]
            who = f"{'User' if e['type'] == 'user' else 'Claude'}, {str(e.get('timestamp', ''))[:16].replace('T', ' ')}".rstrip(", ")
            for t in texts:
                out += [(who, p) for p in _split(_NOISE.sub("", t))]
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and len(done := call(b)) > 20:
                    out.append((f"{who}, {b.get('name', 'tool')}", done))
    return list(dict.fromkeys(out))


def _terms(text: str) -> Counter:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    terms = Counter()
    for w in re.findall(r"[a-z0-9]+", text):
        if w in _COMMON or len(w) < 2:
            continue
        terms[w] += 1
        if len(w) > 4:
            for i in range(len(w) - 3):
                terms["~" + w[i:i + 4]] += 0.3      # so that "reordering" is near "reorder"
    return terms


def search(items: list[tuple[str, str]], question: str, top: int = TOP) -> list[tuple[str, str]]:
    docs = [_terms(t) for _, t in items]
    seen = Counter(t for d in docs for t in d)
    idf = {t: math.log(1 + len(docs) / n) for t, n in seen.items()}

    def vector(terms: Counter) -> dict[str, float]:
        v = {t: (1 + math.log(1 + n)) * idf[t] for t, n in terms.items() if t in idf}
        size = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / size for t, x in v.items()}

    q = vector(_terms(question))
    scored = []
    for i, d in enumerate(docs):
        if q.keys() & d.keys():
            v = vector(d)
            scored.append((sum(x * v.get(t, 0.0) for t, x in q.items()), i))
    best = sorted(scored, key=lambda s: (-s[0], -s[1]))[:top]
    return [items[i] for _, i in sorted(best, key=lambda s: s[1])]      # in the order it was said


def render(found: list[tuple[str, str]], limit: int = MAX_CHARS) -> str:
    out = ""
    for who, text in found:
        block = f"[{who}]\n{redact(text)}\n\n"
        if len(out) + len(block) > limit:
            break
        out += block
    return out


def main(args: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    session = None
    if args[:1] == ["--project"]:
        args = args[1:]
    elif args[:1] == ["--session"]:
        # An unsubstituted placeholder means the caller does not know the session.
        session, args = args[1] if len(args) > 1 and "$" not in args[1] and args[1] else None, args[2:]
    question = " ".join(args).strip()
    if not question or question.startswith("--"):
        print('usage: recall [--session ID | --project] "what you are looking for"', file=sys.stderr)
        return 2
    items = [p for f in transcripts(session, os.getcwd()) for p in passages(f)]
    text = render(search(items, question))
    print(text.rstrip() or "Nothing found. Ask the user rather than guess.")
    if text:
        print("\nThis is a search result, not the whole conversation. If two passages disagree, the later one wins.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
