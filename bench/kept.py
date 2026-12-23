"""What survives the real compactions of your own sessions? No model runs, and nothing is sent.

    python -m bench.kept [FILE.json]      print the totals, and save them if FILE is given

The rule was fixed before looking at any result, and nobody judges anything by hand. It was
changed once, also before any result: it first looked only at written text, and real sessions
turned out to have too little of it (counts were seen, not percentages), because the work is in
the tool calls.

- A FACT is a file name, code identifier, link, or number of three digits or more that the user
  or Claude used at least twice since the previous compaction, in what they wrote or in a tool
  call (its first 500 characters: paths, commands, searches; not file contents or tool output).
- HARSH test: the share of all those facts that the real summary still contains. Most of them
  never matter again, so this is a floor and not a grade.
- REALISTIC test: only the facts that the user or Claude used again after the compaction. Is it
  in the summary? Does `recall` print it, asked with the later passage with the fact hidden?
  `recall` searches written text only, so a fact seen only in tool calls counts as not found.
  Facts that the summary kept are more likely to be used again, which favours the summary.
- CONTROL: the same search asked with the later passage of another fact, to see what luck gives.

Every compaction counts the same, however long it was. At most SAMPLE facts of each are searched.
Only counts and percentages are printed or saved: no text, names or projects.
"""

import json
import math
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import mean, quantiles

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))
from aus_hooks import recall  # noqa: E402

SAMPLE = 30
CALL = 500                  # characters of a tool call that count
SKIP = {"content", "old_string", "new_string", "edits", "new_source"}      # file contents
MIN_FACTS = 5               # a compaction with fewer reused facts says nothing
FACT = re.compile(r"https?://[^\s)>\"'`\]]+|[\w./\\-]*\w\.[A-Za-z]\w{0,4}\b|\b[A-Za-z]\w*_\w+\b|\b[a-z]+[A-Z]\w+\b|\b\d[\d.,]*\d{2}\b")


def facts(text: str) -> set[str]:
    return {re.split(r"[\\/]", f)[-1].lower() if not f.startswith("http") else f.lower().rstrip(".,") for f in FACT.findall(text)} - {""}


def has(text: str, fact: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(fact)}(?!\w)", text, re.I) is not None


def segments(path: Path) -> list[dict]:
    """The conversation cut at each real compaction: passages before, the summary, passages after."""
    parts, used, cuts = [[]], [[]], []
    boundary = {}
    with open(recall._long(path), encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("subtype") == "compact_boundary":
                boundary = e.get("compactMetadata") or {}
            if e.get("type") not in ("user", "assistant") or e.get("isMeta") or e.get("isSidechain"):
                continue
            content = (e.get("message") or {}).get("content")
            texts = [content] if isinstance(content, str) else [b["text"] for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]
            if e.get("isCompactSummary"):
                cuts.append({"summary": "\n".join(texts), "before": boundary.get("preTokens"), "after": boundary.get("postTokens")})
                parts.append([])
                used.append([])
                continue
            for t in texts:
                new = recall._split(recall._NOISE.sub("", t))
                parts[-1] += [("", p) for p in new]
                used[-1] += new
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("input"), dict):
                    used[-1].append(" ".join(v for k, v in b["input"].items() if isinstance(v, str) and k not in SKIP)[:CALL])
    return [{**c, "used": list(dict.fromkeys(used[i])), "earlier": list(dict.fromkeys(sum(parts[:i + 1], []))), "later": list(dict.fromkeys(used[i + 1]))}
            for i, c in enumerate(cuts)]


class Index:
    """`recall.search`, with the map built once instead of once per question."""

    def __init__(self, items: list[tuple[str, str]]):
        self.items, docs = items, [recall._terms(t) for _, t in items]
        seen = Counter(t for d in docs for t in d)
        self.idf = {t: math.log(1 + len(docs) / n) for t, n in seen.items()}
        self.where: dict[str, list[tuple[int, float]]] = {}
        for i, d in enumerate(docs):
            for t, x in self._vector(d).items():
                self.where.setdefault(t, []).append((i, x))

    def _vector(self, terms: Counter) -> dict[str, float]:
        v = {t: (1 + math.log(1 + n)) * self.idf[t] for t, n in terms.items() if t in self.idf}
        size = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {t: x / size for t, x in v.items()}

    def search(self, question: str) -> list[tuple[str, str]]:
        score: dict[int, float] = {}
        for t, x in self._vector(recall._terms(question)).items():
            for i, y in self.where.get(t, ()):
                score[i] = score.get(i, 0.0) + x * y
        best = sorted(((s, i) for i, s in score.items()), key=lambda s: (-s[0], -s[1]))[:recall.TOP]
        return [self.items[i] for _, i in sorted(best, key=lambda s: s[1])]


def measure(seg: dict) -> dict | None:
    count = Counter(f for p in seg["used"] for f in facts(p))
    known = {f for f, n in count.items() if n >= 2}
    first = {}
    for p in seg["later"]:
        for f in facts(p) & known:
            first.setdefault(f, p)
    if len(first) < MIN_FACTS or not seg["earlier"]:
        return None
    chosen = random.Random(0).sample(sorted(first), min(SAMPLE, len(first)))
    index = Index(seg["earlier"])
    hide = lambda f: re.sub(re.escape(f), " ", first[f], flags=re.I)
    found = lambda f, question: has(recall.render(index.search(question)), f)
    kept = [has(seg["summary"], f) for f in chosen]
    searched = [found(f, hide(f)) for f in chosen]
    luck = [found(f, re.sub(re.escape(f), " ", first[g], flags=re.I)) for f, g in zip(chosen, chosen[1:] + chosen[:1])]
    share = lambda v: sum(v) / len(v)
    return {"facts": len(known), "reused": len(first), "all_in_summary": share([has(seg["summary"], f) for f in known]), "summary": share(kept),
            "recall": share(searched), "either": share([a or b for a, b in zip(kept, searched)]),
            "either_by_luck": share([a or b for a, b in zip(kept, luck)]), "before": seg["before"], "after": seg["after"]}


def own(root: Path) -> tuple[int, list[dict]]:
    """Every real compaction once, although forked sessions copy them."""
    seen, out = set(), []
    for folder, _, names in os.walk(recall._long(root)):
        for name in sorted(n for n in names if n.endswith(".jsonl")):
            path = os.path.join(folder, name)
            with open(path, encoding="utf-8", errors="replace") as f:
                if not any('"isCompactSummary"' in line for line in f):
                    continue
            for seg in segments(path):
                if seg["summary"] in seen:
                    continue
                seen.add(seg["summary"])
                out.append(measure(seg))
    return len(out), [m for m in out if m]


def totals(found: int, rows: list[dict]) -> dict:
    out = {"compactions": found, "measured": len(rows), "facts": sum(r["facts"] for r in rows), "facts_used_again": sum(r["reused"] for r in rows)}
    for k in ("all_in_summary", "summary", "recall", "either", "either_by_luck"):
        v = [r[k] for r in rows]
        low, mid, high = quantiles(v, n=4)
        rng = random.Random(0)
        means = sorted(mean(rng.choices(v, k=len(v))) for _ in range(2000))
        out[k] = {"mean": round(mean(v), 3), "ci95": [round(means[50], 3), round(means[1949], 3)], "quartiles": [round(x, 3) for x in (low, mid, high)]}
    sizes = [(r["before"], r["after"]) for r in rows if r["before"] and r["after"]]
    out["tokens_before"], out["tokens_after"] = (round(quantiles([s[i] for s in sizes], n=2)[0]) for i in (0, 1))
    out["times_smaller"] = round(quantiles([b / a for b, a in sizes], n=2)[0], 1)
    return out


def main(args: list[str]) -> int:
    t = totals(*own(Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"))
    print(json.dumps(t, indent=1))
    if args:
        Path(args[0]).write_text(json.dumps(t, indent=1), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
