"""The guard's four rule families: vcs, filesystem, data, secrets (spec section 7.2).

Input is a shell command or a file write; output is a list of findings. Nothing here
knows about hooks, prompts or stored state, so another harness can call it as is.

Precision over recall, everywhere: a construct the rules cannot follow is not a
finding. The one exception is a recursive delete of an unresolved variable, because
an empty variable there is the classic accident.

Minimum Python is 3.7 (`from __future__ import annotations`).
"""

from __future__ import annotations

import os.path
import posixpath
import re
from typing import NamedTuple

from aus_hooks import guard_secrets as secrets
from aus_hooks.guard_place import (TEMP_VARS, Place, clean, find_repo, git_output, home, is_regenerable, resolve, under)
from aus_hooks.guard_shell import MKTEMP, SUBST, VAR_CLOSE, VAR_OPEN, Command, parse

FAMILIES = ("vcs", "filesystem", "data", "secrets")
MAX_FILE = 1_000_000


class Finding(NamedTuple):
    family: str
    action: str
    target: str
    undo: str


NO = "No."
_VAR = re.compile(VAR_OPEN + "([^" + VAR_CLOSE + "]*)" + VAR_CLOSE)
_ASSIGN = re.compile(r"^([A-Za-z_]\w*)=(.*)$", re.S)
_PS_ASSIGN = re.compile("^" + VAR_OPEN + "([^" + VAR_CLOSE + "]*)" + VAR_CLOSE + r"(?:=(.*))?$", re.S)
_KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "}", "&"}


def _name(word: str) -> str:
    base = word.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return base[:-4] if base.endswith((".exe", ".cmd")) else base


def _show(word: str) -> str:
    return _VAR.sub(lambda m: "$" + m.group(1), word).replace(SUBST, "$(...)").replace(MKTEMP, "$(mktemp)")


def _unresolved(word: str) -> bool:
    return VAR_OPEN in word or SUBST in word


def _positionals(args: list[str], takes_value: str = "") -> list[str]:
    """Arguments that are not options. `takes_value` lists the options that eat the next word."""
    eats, out, i = takes_value.split(), [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return out + args[i + 1:]
        if a.startswith("-") and a != "-":
            i += 1 if a in eats else 0
        else:
            out.append(a)
        i += 1
    return out


def _short(args: list[str], letter: str) -> bool:
    """True for -x alone or clustered (-fx)."""
    return any(re.match(r"^-[A-Za-z]+$", a) and letter in a[1:] for a in args)


class Shell:
    """Walks the commands of one tool call, tracking directory, variables and branch."""

    def __init__(self, place: Place, powershell: bool = False):
        self.place, self.ps, self.env = place, powershell, place.env
        self.cwd: str | None = place.cwd
        self.vars: dict[str, list[str]] = {}
        self.checked_out = ""  # branch a previous command in this call switched to
        self.added: list[str] | None = None  # pathspecs of a previous `git add`
        self.depth = 0
        self.findings: list[Finding] = []

    # -- walking ----------------------------------------------------------------

    def run(self, text: str, powershell: bool | None = None) -> None:
        if self.depth > 5:
            return
        self.depth += 1
        before, self.ps = self.ps, self.ps if powershell is None else powershell
        try:
            saved = []
            for cmd in parse(text, self.ps):
                if cmd.scope == "(":
                    saved.append((self.cwd, dict(self.vars)))
                elif cmd.scope == ")":
                    if saved:
                        self.cwd, self.vars = saved.pop()
                else:
                    self.command(cmd)
        finally:
            self.ps = before
            self.depth -= 1

    def add(self, family: str, action: str, target: str, undo: str) -> None:
        self.findings.append(Finding(family, action, _show(target).strip() or "(unnamed)", undo))

    def expand(self, word: str) -> list[str]:
        """Every value the word can take from what this call assigned; markers stay if unknown."""
        values = [word]
        for name in dict.fromkeys(_VAR.findall(word)):
            marker = VAR_OPEN + name + VAR_CLOSE
            known = self.vars.get(name)
            if known is None:
                if name in TEMP_VARS or name == "RUNNER_TEMP":
                    known = [MKTEMP]
                elif name in ("HOME", "USERPROFILE"):
                    known = [home(self.env)]
                elif name == "PWD" and self.cwd:
                    known = [self.cwd]
                else:
                    continue
            values = [v.replace(marker, k) for v in values for k in known][:50]
        return values

    def path(self, word: str) -> str | None:
        """Absolute path of a word, or None when it cannot be known."""
        if word.startswith(MKTEMP):
            return clean("/tmp/aus-mktemp" + word[len(MKTEMP):])
        if _unresolved(word) or MKTEMP in word:
            return None
        return resolve(word, self.cwd, self.env)

    def command(self, cmd: Command) -> None:
        env: dict[str, str] = {}
        if self.ps and cmd.words and self._ps_assignment(cmd.words):
            return
        words = [w for raw in cmd.words for w in self.expand(raw)]
        if words[:1] == ["for"] and words[2:3] == ["in"]:
            self.vars[words[1]] = words[3:]
            return
        words = self.unwrap(words, env, cmd)
        if words is None:
            return
        if not words:
            for k, v in env.items():
                self.vars[k] = [v]
        self.redirects(cmd, words)
        if not words:
            return
        name, args = _name(words[0]), words[1:]
        if name in ("export", "declare", "local", "set") and args:
            for m in filter(None, map(_ASSIGN.match, args)):
                self.vars[m.group(1)] = [m.group(2)]
            return
        if name in ("cd", "pushd", "chdir", "set-location", "sl", "push-location"):
            to = next((a for a in args if not a.startswith("-")), "~")
            self.cwd = self.path(to)
            return
        if name == "git":
            self.git(args, cmd)
        elif name in ("gh", "glab"):
            self.forge(name, args)
        self.guard_switch(words)
        self.delete(name, args, cmd)
        self.data(name, args, cmd, env)
        self.outbound(name, args, cmd)

    def _ps_assignment(self, words: list[str]) -> bool:
        m = _PS_ASSIGN.match(words[0])
        if not m:
            return False
        value = m.group(2) if m.group(2) else (words[2] if words[1:2] == ["="] and len(words) > 2 else None)
        if value is not None:
            self.vars[m.group(1)] = self.expand(value)
        return value is not None

    def unwrap(self, words: list[str], env: dict, cmd: Command) -> list[str] | None:
        """Strip sudo, env, npx, docker exec... None when the content was read as a script."""
        while words:
            n, rest = _name(words[0]), words[1:]
            m = _ASSIGN.match(words[0])
            if words[0] in _KEYWORDS:
                words = rest
            elif m and not self.ps:
                env[m.group(1)] = m.group(2)
                words = rest
            elif n in ("sudo", "doas", "env", "nice", "ionice", "timeout", "stdbuf", "xargs", "nohup", "time", "command",
                       "exec", "builtin", "winpty", "rtk"):
                if n == "command" and rest[:1] and rest[0].startswith("-"):
                    return []  # `command -v x` only looks x up
                eats = {"sudo": "-u -g -h -p -C", "env": "-u -C", "nice": "-n", "ionice": "-c -n", "timeout": "-s -k",
                        "xargs": "-I -n -P -L -d -s -E -a"}.get(n, "").split()
                cmd.xargs = cmd.xargs or n == "xargs"
                while rest and rest[0].startswith("-"):
                    rest = rest[2 if rest[0] in eats else 1:]
                words = rest[1:] if n == "timeout" else rest
            elif n in ("npx", "bunx", "pnpx", "uvx") or (
                    n in ("pnpm", "npm", "yarn", "bun", "uv", "poetry", "pipenv", "bundle", "rye", "hatch", "pdm")
                    and rest[:1] and rest[0] in ("exec", "run", "dlx", "x")):
                rest = rest if n in ("npx", "bunx", "pnpx", "uvx") else rest[1:]
                while rest and rest[0].startswith("-"):
                    rest = rest[1:]
                words = rest
            elif n in ("docker", "podman", "docker-compose", "kubectl") and "exec" in rest[:3]:
                inner = rest[rest.index("exec") + 1:]
                if "--" in inner:
                    words = inner[inner.index("--") + 1:]
                else:
                    kept = _positionals_from(inner, "-u --user -e --env -w --workdir -n --namespace -c --container --index")
                    words = kept[1:]
                cmd.container = True
            elif n in ("bash", "sh", "zsh", "dash", "ash"):
                script = next((rest[i + 1] for i, a in enumerate(rest[:-1]) if re.match(r"^-[a-z]*c$", a)), None)
                if script is None and not _positionals(rest):
                    script = cmd.stdin
                if script and not cmd.container:
                    self.run(script, powershell=False)
                    return None
                return words
            elif n in ("powershell", "pwsh"):
                at = next((i for i, a in enumerate(rest) if a.lower() in ("-c", "-command")), None)
                if at is not None:
                    self.run(" ".join(rest[at + 1:]), powershell=True)
                    return None
                return words
            elif n == "cmd" and rest and rest[0].lower() in ("/c", "//c"):
                words = [w for r in rest[1:] for w in (r.split() if len(rest) == 2 else [r])]
            elif n == "eval":
                self.run(" ".join(rest))
                return None
            elif n == "ssh":
                kept = _positionals_from(rest, "-i -p -o -l -L -R -D -J -F -b -c -E -m -S -W -w -e -B -I -O -Q")
                if len(kept) > 1:
                    here, self.cwd = self.cwd, None
                    try:
                        self.run(" ".join(kept[1:]), powershell=False)
                    finally:
                        self.cwd = here
                return words
            else:
                return words
        return words

    # -- writes through the shell -------------------------------------------------

    def redirects(self, cmd: Command, words: list[str]) -> None:
        targets = [t for op, raw in cmd.redirects if op == ">" for t in self.expand(raw)]
        args = words[1:]
        n = _name(words[0]) if words else ""
        if n == "tee":
            targets += _positionals(args)
        elif n in ("set-content", "add-content", "out-file") and self.ps:
            named = [args[i + 1] for i, a in enumerate(args[:-1]) if a.lower() in ("-path", "-filepath", "-literalpath")]
            targets += named or _positionals(args, "-Encoding -Value -InputObject")[:1]
        if cmd.container:
            return
        text = " ".join(words) + "\n" + cmd.stdin + _upstream_text(cmd, self)
        for target in targets:
            path = self.path(target)
            if path is None or path.startswith("/dev/") or target.lower() in ("nul", "$null"):
                continue
            self.findings += check_write(self.place, path, text, shown=_show(target))

    # -- family 1: version control ------------------------------------------------

    def git(self, args: list[str], cmd: Command) -> None:
        where, before = self.cwd, len(self.findings)
        elsewhere = ""
        while args and args[0].startswith("-"):
            if args[0] == "-C" and len(args) > 1:
                where, elsewhere = self.path(args[1]), args[1]
            args = args[2 if args[0] in ("-C", "-c", "--git-dir", "--work-tree") else 1:]
        if not args:
            return
        sub, rest = args[0], args[1:]
        if "--help" in rest or "-h" in rest:
            return
        if sub == "push":
            self.push(rest, where)
        elif sub == "reset" and "--hard" in rest:
            self.add("vcs", "Hard reset", "git reset " + " ".join(rest),
                     "Commits can be found again through the reflog; uncommitted changes cannot be recovered.")
        elif sub == "clean" and (_short(rest, "f") or "--force" in rest) and not (_short(rest, "n") or "--dry-run" in rest):
            self.add("filesystem", "Delete untracked files", "git clean " + " ".join(rest),
                     "No. Untracked files are in no commit.")
        elif sub == "branch" and (_short(rest, "D") or ((_short(rest, "d") or "--delete" in rest)
                                                       and (_short(rest, "f") or "--force" in rest))):
            # Plain -d is git's own guarded form: it refuses to drop unmerged work.
            self.add("vcs", "Force-delete a branch", " ".join(_positionals(rest)),
                     "Only through the reflog, for as long as this clone keeps it.")
        elif sub in ("checkout", "switch"):
            self.switch(rest, where)
        elif sub == "add":
            self.added = (self.added or []) + (["."] if {"-A", "--all", "-u"} & set(rest) else _positionals(rest))
        elif sub == "commit" and "--dry-run" not in rest:
            self.commit(rest, where, cmd)
        if elsewhere:  # the prompt has to say which repository is about to be hit
            self.findings[before:] = [f._replace(target=f"{f.target} (in {_show(elsewhere)})") for f in self.findings[before:]]

    def switch(self, args: list[str], where: str | None) -> None:
        if "--" in args:
            return
        creates = any(a in ("-b", "-B", "-c", "-C", "--create", "--orphan") for a in args)
        names = _positionals(args)
        if not names:
            return
        repo = find_repo(where, self.env)
        if creates or (repo and (names[0] in repo.protected() or repo.has_branch(names[0]))):
            self.checked_out = names[0]

    def push(self, args: list[str], where: str | None) -> None:
        if "--dry-run" in args or _short(args, "n"):
            return
        pos = _positionals(args, "-o --push-option --receive-pack --exec --repo")
        refspecs = pos[1:]
        shown = "git push " + " ".join(args)
        repo = find_repo(where, self.env) or self.place.repo
        protected = repo.protected() if repo else {"main", "master"}
        current = self.checked_out or (repo.branch() if repo else "")

        def destination(ref: str) -> str:
            ref = ref.lstrip("+").rsplit(":", 1)[-1]
            ref = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ref
            return current if ref in ("HEAD", "@", SUBST) else ref

        if "--delete" in args or _short(args, "d") or any(r.startswith(":") and len(r) > 1 for r in refspecs):
            self.add("vcs", "Delete a branch or tag on the remote", shown,
                     "Only by pushing it again from a clone that still has the commits.")
            return
        forced = _short(args, "f") or "--mirror" in args or any(
            a == "--force" or a.startswith("--force-with-lease") for a in args) or any(r.startswith("+") for r in refspecs)
        if forced:
            self.add("vcs", "Force-push, rewriting history on the remote", shown,
                     "Not from the remote: overwritten commits survive only in clones that still have them.")
            return
        if "--all" in args or "--branches" in args:
            self.add("vcs", "Push every branch, the default one included", shown, _PUSH_UNDO)
            return
        if not refspecs and "--tags" in args:
            return
        to = [destination(r) for r in refspecs] if refspecs else [current]
        hit = next((b for b in to if b in protected), None)
        if hit:
            self.add("vcs", f"Push straight to the default branch ({hit})", shown, _PUSH_UNDO)

    def commit(self, args: list[str], where: str | None, cmd: Command) -> None:
        """Scan what is about to be committed, including what this same call stages first."""
        kinds, sensitive = secrets.scan(" ".join(args) + "\n" + cmd.stdin, url_passwords=False), []
        if where:
            base = ("-c", "core.quotepath=off")
            flags = ("--no-color", "--no-ext-diff", "--no-textconv", "-U0", "--diff-filter=d")
            staged = git_output(where, *base, "diff", "--cached", *flags, env=self.env) or ""
            names = git_output(where, *base, "diff", "--cached", "--name-only", "--diff-filter=A", env=self.env) or ""
            fresh = names.splitlines()
            paths = [] if self.added is None else [p for p in self.added if not _unresolved(p)]
            if paths or _short(args, "a") or "--all" in args:
                staged += git_output(where, *base, "diff", *flags, "--", *paths, env=self.env) or ""
            if paths:
                found = git_output(where, *base, "ls-files", "-o", "--exclude-standard", "--", *paths, env=self.env) or ""
                for f in found.splitlines()[:200]:
                    fresh.append(f)
                    staged += "".join("+" + line + "\n" for line in _read(where + "/" + f).splitlines())
            added = "\n".join(line[1:] for line in staged.splitlines() if line.startswith("+") and not line.startswith("+++ "))
            kinds += [k for k in secrets.scan(added) if k not in kinds]
            sensitive = [f for f in fresh if secrets.is_sensitive_file(f)
                         and posixpath.basename(f) not in (".npmrc",)]  # usually registry settings; its content is scanned
        if kinds:
            self.add("secrets", "Commit what looks like: " + ", ".join(kinds), "the content or message of this commit", _LEAK_UNDO)
        elif sensitive:
            self.add("secrets", "Commit a file that normally holds credentials", ", ".join(sensitive[:3]), _LEAK_UNDO)

    def forge(self, name: str, args: list[str]) -> None:
        if "--help" in args or "-h" in args:
            return
        pos = _positionals(args, "-R --repo -X --method -f -F --field --raw-field -H --header --input")
        shown = name + " " + " ".join(args)
        if pos[:2] in (["pr", "merge"], ["mr", "merge"]) and "--disable-auto" not in args:
            self.add("vcs", "Merge a pull request", shown, _MERGE_UNDO)
        elif pos[:2] == ["repo", "delete"]:
            self.add("vcs", "Delete a repository", shown, NO)
        elif pos[:1] == ["api"] and len(pos) > 1:
            method = next((args[i + 1].upper() for i, a in enumerate(args[:-1]) if a in ("-X", "--method")), "")
            if method == "PUT" and re.search(r"/pulls/[^/]+/merge$", pos[1]):
                self.add("vcs", "Merge a pull request", shown, _MERGE_UNDO)
            elif method == "DELETE" and re.search(r"(^|/)repos/[^/]+/[^/]+(/git/refs/.+)?/?$", pos[1]):
                self.add("vcs", "Delete a repository or a branch on the remote", shown, NO)

    def guard_switch(self, words: list[str]) -> None:
        """Turning the guard off is the user's decision, so it goes through the same prompt."""
        names = [_name(w) for w in words[:4]]
        for i, n in enumerate(names):
            if n in ("guard", "guard.py") and words[i + 1:i + 2] == ["off"] and (
                    n == "guard.py" or i or "/" in words[0]):
                self.add("guard", "Switch the AUS guard off", " ".join(["guard"] + words[i + 1:]),
                         "Yes: `guard on` in the same repository.")

    # -- family 2: filesystem -------------------------------------------------------

    def delete(self, name: str, args: list[str], cmd: Command) -> None:
        if cmd.container:
            return  # a container's own filesystem is disposable
        low = [a.lower() for a in args]
        if name == "rm" and not self.ps:
            if not (_short(args, "r") or _short(args, "R") or "--recursive" in args):
                return
            targets = _positionals(args)
        elif name in ("remove-item", "ri", "rm", "del", "erase", "rd", "rmdir") and (self.ps or name in ("rd", "rmdir", "del")):
            slash = "/s" in low or "//s" in low
            if not slash and not any(re.match(r"^-r(e|ec|ecu|ecur|ecurs|ecurse|f)?$", a) for a in low) or "-whatif" in low:
                return
            targets = [t for a in _positionals(args, "-ErrorAction -EA -Include -Exclude -Filter") for t in a.split(",") if t
                       and not (slash and re.match(r"^//?[a-z]$", t, re.I))]
        elif name == "find":
            self.find(args)
            return
        else:
            return
        if not targets:
            if (cmd.xargs or cmd.pipe_from) and not any(is_regenerable(w) for c in _upstream(cmd) for w in c.words):
                self.add("filesystem", "Delete recursively whatever the pipeline names", name + " " + " ".join(args), _RM_UNDO)
            return
        risky = [t for raw in targets for t in _braces(raw) if self.matters(t)]
        if risky:
            shown = ", ".join(_show(t) for t in risky[:4]) + (f" and {len(risky) - 4} more" if len(risky) > 4 else "")
            self.add("filesystem", "Delete recursively", shown, _RM_UNDO)

    def find(self, args: list[str]) -> None:
        runs_rm = any(a in ("-exec", "-execdir") and _name(args[i + 1]) == "rm" and _short(args[i + 2:], "r")
                      for i, a in enumerate(args[:-1]))
        filtered = any(a in ("-name", "-iname", "-path", "-ipath", "-regex", "-iregex", "-empty", "-mtime", "-mmin", "-newer")
                       for a in args)
        if not (runs_rm or ("-delete" in args and not filtered)):
            return
        roots = []
        for a in args:
            if a.startswith(("-", "(", "!")):
                break
            roots.append(a)
        if runs_rm and any(is_regenerable(a) for a in args[len(roots):]):
            return
        risky = [r for r in (roots or ["."]) if self.matters(r)]
        if risky:
            self.add("filesystem", "Delete everything the search finds", "find " + " ".join(args), _RM_UNDO)

    def matters(self, target: str) -> bool:
        """False for what is temporary or can be generated again."""
        base = re.sub(r"(/\.?\*+)+$", "", target.replace("\\", "/") if self.ps else target) or "/"
        path = self.path(base)
        if path is None:
            if _unresolved(base):
                # `$DIR/node_modules` is still node_modules, whatever $DIR is.
                return not is_regenerable(re.sub(".*[" + SUBST + VAR_CLOSE + "]", "", base))
            return not is_regenerable(base)
        if self.place.is_temporary(path) or os.path.isfile(path):  # -r on one plain file is a plain delete
            return False
        if self.place.in_workspace(path):
            root = max((r for r in self.place.roots if under(path, r)), key=len)
            return not is_regenerable(path[len(root):])
        return not is_regenerable(posixpath.basename(path))

    # -- family 3: data -----------------------------------------------------------------

    def data(self, name: str, args: list[str], cmd: Command, env: dict) -> None:
        shown = name + " " + " ".join(a for a in args if "://" not in a)
        if "--help" in args:
            return
        if name in _SQL_CLIENTS:
            if name == "sqlite3" and ":memory:" in args:
                return
            for sql in self._sql(name, args, cmd):
                for what in destructive_sql(sql):
                    self.add("data", what[0], what[1], "Only from a backup, unless it is inside a transaction you roll back.")
                    return
        elif name == "dropdb" or (name == "mysqladmin" and "drop" in args):
            self.add("data", "Drop a database", shown, "Only from a backup.")
        elif name == "redis-cli" and {"flushall", "flushdb"} & {a.lower() for a in args}:
            self.add("data", "Erase a Redis database", shown, "Only from a backup.")
        elif name in ("mongosh", "mongo") and re.search(r"\.dropDatabase\(|\.drop\(|\.deleteMany\(\s*(\{\s*\})?\s*\)", " ".join(args) + cmd.stdin):
            self.add("data", "Drop or empty a MongoDB collection or database", "the script passed to " + name, "Only from a backup.")
        else:
            line = " ".join([name] + args)
            if (env.get("RAILS_ENV") or env.get("NODE_ENV") or env.get("APP_ENV")) == "test":
                return
            if _RESETS.search(line):
                self.add("data", "Reset a database, erasing its contents", shown, "Only from a backup.")
            elif _MIGRATES.search(line) and not re.search(r"--(sql|dry-run|local|pretend|plan|check|fake)\b", line):
                host = self._remote_database(args, env)
                if "supabase db push" in line:
                    host = host or "the linked Supabase project"
                if host:
                    self.add("data", "Run a migration against a database that is not local", host,
                             "Only if every migration has a working down step, or from a backup.")

    def _sql(self, name: str, args: list[str], cmd: Command) -> list[str]:
        """The SQL a client was given: inline, by file, by heredoc, or through a pipe."""
        inline = ("-c", "--command", "-e", "--execute", "-q", "-Q", "--query", "-cmd")
        out = [args[i + 1] for i, a in enumerate(args[:-1]) if a in inline]
        out += [a.split("=", 1)[1] for a in args if a.startswith(("--command=", "--execute=", "--query="))]
        out += [a[2:] for a in args if re.match(r"^-[ec]\S", a) and not a.startswith("--")]
        if name in ("sqlite3", "duckdb", "bq", "clickhouse-client"):
            out += _positionals(args)[1:]
        files = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-f", "--file", "-i", "--input-file")]
        files += [t for op, t in cmd.redirects if op == "<"]
        up = _upstream(cmd)
        for c in up:
            if c.words and _name(c.words[0]) in ("cat", "type", "get-content"):
                files += c.words[1:]
            elif c.words and _name(c.words[0]) in ("echo", "printf", "write-output"):
                out.append(" ".join(v for w in c.words[1:] if not w.startswith("-") for v in self.expand(w)[:1]))
            out.append(c.stdin)
        for f in files:
            path = self.path(f)
            if path:
                out.append(_read(path))
        return out + [cmd.stdin]

    def _remote_database(self, args: list[str], env: dict) -> str:
        """Host of the first database URL in force, if it is not local. Never the credentials."""
        texts = [" ".join(args)] + list(env.values())
        for name in ("DATABASE_URL", "DB_URL", "DIRECT_URL"):
            texts += self.vars.get(name, [])
        ambient = [v for k, v in self.env.items() if k in ("DATABASE_URL", "DB_URL")]
        dotenv = _read(self.cwd + "/.env") if self.cwd else ""
        texts += ambient + re.findall(r"(?m)^\s*(?:export )?(?:DATABASE_URL|DB_URL)\s*=\s*(.+)$", dotenv)
        for text in texts:
            m = _DB_URL.search(text)
            if m:
                host = m.group(1).rsplit("@", 1)[-1]
                host = host.split("]")[0].strip("[") if host.startswith("[") else host.split(":")[0]
                return "" if secrets.is_local_host(host) or _unresolved(host) or not host else host
        return ""

    # -- family 4: secrets leaving through the network ------------------------------------

    def outbound(self, name: str, args: list[str], cmd: Command) -> None:
        publishes = name in ("gh", "glab") and _positionals(args, "-R --repo")[:2] in _PUBLISHES
        uploads = name in ("aws", "gsutil", "gcloud", "az") and "cp" in args[:3]
        if name not in _NETWORK and not publishes and not uploads:
            return
        words = [w for w in args if not _unresolved(w)]
        hosts = tuple(_hosts(name, words))
        if hosts and all(secrets.is_local_host(h) for h in hosts):
            return
        text = " ".join(words) + "\n" + cmd.stdin + _upstream_text(cmd, self)
        kinds = secrets.scan(text, url_passwords=False, hosts=() if publishes else hosts)
        to = ", ".join(sorted(set(hosts))) or ("GitHub or GitLab" if publishes else "a destination this rule could not read")
        if kinds:
            self.add("secrets", "Send what looks like: " + ", ".join(kinds), to, _SENT_UNDO)
            return
        files = self._uploads(name, args, cmd) if not publishes else [a for a in _positionals(args)[2:]]
        hot = [posixpath.basename(f.replace("\\", "/")) for f in files if secrets.is_sensitive_file(f)]
        ups = [c for c in _upstream(cmd) if c.words]
        if ups and _name(ups[-1].words[0]) in ("env", "printenv") and len(ups[-1].words) == 1:
            hot.append("every environment variable")
        if hot:
            self.add("secrets", "Send " + ", ".join(hot[:3]), to, _SENT_UNDO)

    def _uploads(self, name: str, args: list[str], cmd: Command) -> list[str]:
        files = [t for op, t in cmd.redirects if op == "<"]
        for c in _upstream(cmd):
            if c.words and _name(c.words[0]) in ("cat", "base64", "gzip", "tar", "type", "get-content", "xxd"):
                files += [w for w in c.words[1:] if not w.startswith("-")]
        if name in ("scp", "rsync", "sftp", "aws", "gsutil", "gcloud", "az"):
            pos = _positionals(args, "-i -P -o -F -J -l -S -c -e --rsh --exclude --include --profile --region")
            remote = pos and (re.match(r"^(?![A-Za-z]:[\\/])[^/]+:", pos[-1]))
            return files + (pos[:-1] if remote else [])
        for i, a in enumerate(args):
            value = args[i + 1] if i + 1 < len(args) else ""
            if a in ("-T", "--upload-file", "-InFile"):
                files.append(value)
            elif a in ("-d", "--data", "--data-binary", "--data-ascii", "--json") and value.startswith("@"):
                files.append(value[1:])
            elif a in ("-F", "--form") and re.search(r"=[@<]", value):
                files.append(re.split(r"=[@<]", value, 1)[1].split(";")[0])
            elif a.startswith(("-d@", "--data=@", "--data-binary=@", "--post-file=", "--body-file=")):
                files.append(re.split(r"@|=", a)[-1])
        return files


_PUSH_UNDO = "Only by a revert or a force-push, after others may have pulled it."
_MERGE_UNDO = "Only by a revert commit; the merge stays in history and may trigger a deploy."
_RM_UNDO = "No, except for files already committed to git."
_LEAK_UNDO = "Until it is pushed, by rewriting the commit. After that, treat the value as leaked and rotate it."
_SENT_UNDO = "No. Once sent, treat it as leaked."
_WRITE_UNDO = "Only if you have a copy: git does not track this location for this project."

_SQL_CLIENTS = {"psql", "mysql", "mariadb", "sqlite3", "sqlcmd", "duckdb", "clickhouse-client", "bq", "snowsql", "invoke-sqlcmd"}
_NETWORK = {"curl", "wget", "http", "https", "xh", "nc", "ncat", "netcat", "scp", "sftp", "rsync", "ssh", "ftp",
            "invoke-webrequest", "iwr", "invoke-restmethod", "irm", "sendmail", "mail"}
_PUBLISHES = [[noun, verb] for noun in ("pr", "issue", "release", "gist", "mr", "snippet")
              for verb in ("create", "comment", "edit", "review", "note", "upload")]

_RESETS = re.compile(
    r"\b(?:rails|rake) (?:\S+ )*db:(?:drop|reset|migrate:reset)\b|\bprisma migrate reset\b|\bprisma db push .*--force-reset\b"
    r"|\bartisan (?:migrate:(?:fresh|refresh|reset)|db:wipe)\b|\bmanage\.py flush\b|\bsupabase db reset\b|\bmix ecto\.(?:drop|reset)\b"
    r"|\bsequelize(?:-cli)? db:drop\b|\btypeorm schema:drop\b|\bflyway .*\bclean\b|\bdbmate drop\b")
_MIGRATES = re.compile(
    r"\balembic (?:\S+ )*(?:upgrade|downgrade)\b|\bprisma (?:migrate deploy|migrate dev|db push)\b|\bmanage\.py migrate\b"
    r"|\b(?:rails|rake) (?:\S+ )*db:(?:migrate|rollback)\b|\bknex migrate:(?:latest|up|down|rollback)\b"
    r"|\bsequelize(?:-cli)? db:migrate\b|\bflyway .*\bmigrate\b|\bliquibase .*\b(?:update|rollback)\b|\bgoose .*\b(?:up|down)\b"
    r"|^migrate .*\b(?:up|down|drop)\b|\bdbmate .*\b(?:up|migrate|rollback)\b|\bdiesel migration run\b|\bsqlx migrate run\b"
    r"|\btypeorm (?:\S+ )*migration:(?:run|revert)\b|\bdrizzle-kit (?:push|migrate)\b|\batlas (?:schema|migrate) apply\b"
    r"|\bartisan migrate\b|\bmix ecto\.migrate\b|\bsupabase db push\b")
_DB_URL = re.compile(r"\b(?:postgres(?:ql)?|mysql2?|mariadb|mssql|sqlserver|cockroachdb|mongodb|redshift)(?:\+\w+)?://"
                     r"([^\s/?\"']*)", re.I)


def _positionals_from(args: list[str], takes_value: str) -> list[str]:
    """The first positional and everything after it, options of the inner command included."""
    eats, i = takes_value.split(), 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in eats else 1
    return args[i:]


def _braces(word: str) -> list[str]:
    m = re.match(r"^(.*?)\{([^{}]*,[^{}]*)\}(.*)$", word, re.S)
    return [m.group(1) + part + m.group(3) for part in m.group(2).split(",")] if m else [word]


def _upstream(cmd: Command) -> list[Command]:
    out, c = [], cmd.pipe_from
    while c is not None:
        out.append(c)
        c = c.pipe_from
    return out


def _upstream_text(cmd: Command, shell: Shell) -> str:
    return "\n".join([""] + [" ".join(v for w in c.words for v in shell.expand(w)[:1]) + "\n" + c.stdin for c in _upstream(cmd)])


def _read(path: str) -> str:
    try:
        with open(path, "rb") as f:
            raw = f.read(MAX_FILE)
    except (OSError, ValueError):
        return ""
    return "" if b"\0" in raw[:4096] else raw.decode("utf-8", "replace")


def _hosts(name: str, words: list[str]) -> list[str]:
    urls = [m for w in words for m in [re.match(r"^([a-z][a-z0-9+.-]*)://([^/?#]+)", w, re.I)] if m]
    buckets = {"s3": ".s3.amazonaws.com", "gs": ".storage.googleapis.com"}  # a bucket name is not a local host
    hosts = [m.group(2).rsplit("@", 1)[-1] + buckets.get(m.group(1).lower(), "") for m in urls]
    if name in ("scp", "rsync"):
        hosts += [m.group(1) for w in words for m in [re.match(r"^(?:[^@/\s]+@)?([^/:\s]{2,}):", w)] if m and "://" not in w]
    elif not hosts:
        hosts = [m.group(1) for w in words for m in
                 [re.match(r"^(?:[^@/\s]+@)?(localhost|[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}|\d+(?:\.\d+){3})(?::\d+)?(?:/\S*)?$", w)]
                 if m][:1]
    return [re.sub(r":\d+$", "", h).lower() for h in hosts]


def destructive_sql(sql: str) -> list[tuple[str, str]]:
    """(action, target) for each statement that destroys rows, tables or databases."""
    sql = re.sub(r"--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'", " ", sql, flags=re.S)
    found = []
    for raw in sql.split(";"):
        s = " ".join(raw.split())
        m = re.match(r"DROP (TABLE|DATABASE|SCHEMA|KEYSPACE)\b(?: IF EXISTS)? ?(\S*)", s, re.I)
        if m:
            found.append((f"Drop a {m.group(1).lower()}", m.group(2) or "(unnamed)"))
            continue
        m = re.match(r"ALTER TABLE (?:IF EXISTS |ONLY )*(\S+) .*\bDROP COLUMN\b(?: IF EXISTS)? ?(\S*)", s, re.I)
        if m:
            found.append(("Drop a column", f"{m.group(1)}.{m.group(2)}"))
            continue
        m = re.match(r"TRUNCATE(?: TABLE)?(?: ONLY)? (\S+)", s, re.I)
        if m:
            found.append(("Truncate a table, deleting every row", m.group(1)))
            continue
        m = re.match(r"(?:WITH .*\) ?)?DELETE FROM (?:ONLY )?(\S+)(.*)$", s, re.I)
        if m and (not re.search(r"\b(WHERE|USING|LIMIT|JOIN)\b", m.group(2), re.I)
                  or re.search(r"\bWHERE \(?(1 ?= ?1|TRUE)\)?$", m.group(2), re.I)):
            found.append(("Delete every row of a table (no WHERE clause)", m.group(1)))
    return found


def check_write(place: Place, path: str, text: str, known: str = "", shown: str = "") -> list[Finding]:
    """A file about to be written: is it outside the workspace, and does it carry a secret?"""
    shown = shown or path
    found = []
    if not place.may_write(path):
        found.append(Finding("filesystem", "Write outside the workspace", shown, _WRITE_UNDO))
    if place.is_temporary(path):
        return found
    kinds = secrets.scan(text, known=known)
    if kinds and not _ignored_by_git(place, path):
        found.append(Finding("secrets", "Write to a file what looks like: " + ", ".join(kinds), shown,
                             "Yes, by removing it before it is committed or shared."))
    return found


def _ignored_by_git(place: Place, path: str) -> bool:
    """A git-ignored .env is where a secret belongs. The knowledge base never is."""
    parts = path.lower().split("/")
    if "kb" in parts or parts[-1] == "checkpoint.md":
        return False
    folder = posixpath.dirname(path)
    while folder and not os.path.isdir(folder) and folder != posixpath.dirname(folder):
        folder = posixpath.dirname(folder)
    return git_output(folder, "check-ignore", path, env=place.env) is not None


def check_shell(place: Place, command: str, powershell: bool) -> list[Finding]:
    shell = Shell(place, powershell)
    shell.run(command)
    return shell.findings


def check_tool(tool: str, tool_input: dict, place: Place) -> list[Finding]:
    """Findings for one tool call, worst news first as written, duplicates removed."""
    found: list[Finding] = []

    def text(key: str) -> str:
        value = tool_input.get(key)
        return value if isinstance(value, str) else ""

    if tool in ("Bash", "PowerShell", "Monitor"):
        found = check_shell(place, text("command"), tool == "PowerShell")
    elif tool in ("Write", "Edit", "NotebookEdit"):
        raw = text("file_path") or text("notebook_path")
        path = resolve(raw, place.cwd, place.env) if raw else None
        if path:
            body = text("content") + text("new_string") + text("new_source")
            found = check_write(place, path, body, known=text("old_string") + _read(path), shown=raw)
    elif tool in ("WebFetch", "WebSearch"):
        kinds = secrets.scan(text("url") + "\n" + text("prompt") + "\n" + text("query"), url_passwords=False)
        if kinds:
            m = re.match(r"^\w+://(?:[^/@]*@)?([^/?#]+)", text("url"))
            found = [Finding("secrets", "Send what looks like: " + ", ".join(kinds), m.group(1) if m else "a web search", _SENT_UNDO)]
    elif tool.startswith("mcp__") and "merge_pull_request" in tool:
        number = tool_input.get("pull_number") or tool_input.get("pullNumber") or ""
        found = [Finding("vcs", "Merge a pull request", f"{text('owner')}/{text('repo')} #{number}", _MERGE_UNDO)]
    return list(dict.fromkeys(found))
