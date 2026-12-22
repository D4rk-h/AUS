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


# Options that carry a secret or free text whatever the tool. Their value is never an
# object of the command, so it can neither be judged as one nor shown in a prompt.
_CARRY = "--password --passwd --pass --token --api-key --secret --user --body --message --title --subject --description --notes"


# Options that take no value in any tool whose arguments a prompt shows.
_FLAGS = "-f --force -y --yes -v --verbose -q --quiet -r -R --recursive --all --tags --delete --prune"


def _walk(args: list[str], takes_value: str = "", flags: str = "") -> list[tuple[str, bool]]:
    """(argument, sure) for each argument that is not an option.

    Not sure means it follows an option listed neither in `takes_value` nor in `flags`,
    so it may be that option's value: a password, for all this file knows.
    """
    eats, plain = set((takes_value + " " + _CARRY).split()), set((flags + " " + _FLAGS).split())
    out: list[tuple[str, bool]] = []
    i, doubt = 0, False
    while i < len(args):
        a = args[i]
        if a == "--":
            return out + [(w, True) for w in args[i + 1:]]
        if a.startswith("-") and a != "-":
            valued = [n for n, c in enumerate(a[1:], 2) if "-" + c in eats] if re.match(r"^-[A-Za-z]", a) else []
            doubt = False
            if a in eats or valued[:1] == [len(a)]:  # -m, or a cluster that ends in it: -sm
                i += 0 if "".join(args[i + 1:i + 2]).startswith("--") else 1
            elif not valued:  # otherwise the value is attached: -psecret
                doubt = not ("=" in a or a in plain or a.startswith("--no-")
                             or (a[1] != "-" and all("-" + c in plain for c in a[1:])))
        else:
            out.append((a, not doubt))
            doubt = False
        i += 1
    return out


def _positionals(args: list[str], takes_value: str = "") -> list[str]:
    """Arguments that are not options. `takes_value` lists the options that eat the next word."""
    return [w for w, _ in _walk(args, takes_value)]


def _sure(args: list[str], takes_value: str = "", flags: str = "") -> list[str]:
    """The arguments a prompt may show: never one that could be an option's value."""
    return [w for w, sure in _walk(args, takes_value, flags) if sure]


def _first_of(names: list[str], otherwise: str) -> str:
    return names[0] + (f" and {len(names) - 1} more" if len(names) > 1 else "") if names else otherwise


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
        self.add_forced = False  # ...which included ignored files
        self.loop: dict[str, list[str]] = {}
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
                    self.loop = {k: v for k, v in self.loop.items() if v == ["@"]}
                    saved.append((self.cwd, dict(self.vars)))
                elif cmd.scope == ")":
                    if saved:
                        self.cwd, self.vars = saved.pop()
                    self.vars.update(self.loop)  # `foreach ($d in ...)` sets it for the block that follows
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
        looping = next((k for k, v in self.loop.items() if v == ["@"]), None)
        m = _VAR.match(words[0])
        if looping or (m and m.end() == len(words[0]) and words[1:2] == ["in"]):  # foreach ($d in 'a','b'), or in @('a','b')
            values = [v for w in words[0 if looping else 2:] for e in self.expand(w) for v in e.split(",") if v]
            listing = _name(values[0]).startswith(("get-", "gci", "ls", "dir")) if values else True
            self.loop = {} if listing else {looping or m.group(1): values}
            return True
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
        """Files written by a redirect, tee, or the PowerShell writers."""
        targets = [t for op, raw in cmd.redirects if op == ">" for t in self.expand(raw)]
        args = words[1:]
        n = _name(words[0]) if words else ""
        if n == "tee":
            targets += _positionals(args)
        elif n in ("set-content", "add-content", "out-file") and self.ps:
            named = [args[i + 1] for i, a in enumerate(args[:-1]) if a.lower() in ("-path", "-filepath", "-literalpath")]
            targets += named or _positionals(args, "-Encoding -Value -InputObject")[:1]
        if cmd.container or not targets:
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
            self.add("vcs", "Hard reset", " ".join(["git reset --hard"] + _sure(rest, "", "--hard")[:1]),
                     "Commits can be found again through the reflog; uncommitted changes cannot be recovered.")
        elif sub == "clean" and (_short(rest, "f") or "--force" in rest) and not (_short(rest, "n") or "--dry-run" in rest):
            self.add("filesystem", "Delete untracked files", " ".join(["git clean"] + _sure(rest, "-e --exclude", "-d -x -X")),
                     "No. Untracked files are in no commit.")
        elif sub == "branch" and (_short(rest, "D") or ((_short(rest, "d") or "--delete" in rest)
                                                       and (_short(rest, "f") or "--force" in rest))):
            # Plain -d is git's own guarded form: it refuses to drop unmerged work.
            self.add("vcs", "Force-delete a branch", " ".join(_sure(rest, "", "-D -d")),
                     "Only through the reflog, for as long as this clone keeps it.")
        elif sub in ("checkout", "switch", "restore"):
            self.discard(sub, rest)
            if sub != "restore":
                self.switch(rest, where)
        elif sub == "stash" and rest[:1] == ["clear"]:
            self.add("vcs", "Delete every stash", "git stash clear", "Only by searching for unreachable commits, until git prunes them.")
        elif sub == "merge":
            self.merge(rest, where)
        elif sub == "worktree" and rest[:1] == ["remove"] and (_short(rest, "f") or "--force" in rest):
            self.add("vcs", "Remove a worktree with its uncommitted changes", " ".join(_sure(rest)[1:]), "No, for what was not committed.")
        elif sub in ("filter-branch", "filter-repo"):
            self.add("vcs", "Rewrite the history of the repository", "git " + sub, "Only from another clone or a backup.")
        elif (sub == "reflog" and rest[:1] == ["expire"] and not {"-n", "--dry-run"} & set(rest)) or (
                sub == "gc" and "--prune=now" in rest):
            self.add("vcs", "Discard what git keeps for recovery", f"git {sub}" + (" expire" if sub == "reflog" else " --prune=now"),
                     "No. This is what the other recoveries depend on.")
        elif sub in ("add", "stage"):
            self.added = (self.added or []) + (["."] if {"-A", "--all", "-u"} & set(rest) else _positionals(rest))
            self.add_forced = self.add_forced or _short(rest, "f") or "--force" in rest
        elif sub == "commit" and "--dry-run" not in rest:
            self.commit(rest, where, cmd)
        if elsewhere:  # the prompt has to say which repository is about to be hit
            self.findings[before:] = [f._replace(target=f"{f.target} (in {_show(elsewhere)})") for f in self.findings[before:]]

    def discard(self, sub: str, args: list[str]) -> None:
        """Throwing away every uncommitted change. One named file is ordinary work."""
        everything = {".", "./", "*", ":/", ":/."} & set(args)
        if sub == "restore":
            hit = everything and ("--staged" not in args and not _short(args, "S") or "--worktree" in args or _short(args, "W"))
        elif sub == "checkout":
            hit = everything or "--force" in args or _short(args, "f")
        else:
            hit = {"--discard-changes", "--force"} & set(args) or _short(args, "f")
        if hit:
            self.add("vcs", "Discard uncommitted changes", "git " + sub + " on every changed file", "No. They are in no commit.")

    def on_branch(self, where: str | None) -> tuple[str, set[str]]:
        """(current branch, protected branches) of the repository at `where`."""
        repo = find_repo(where, self.env) or self.place.repo
        if not repo:
            return self.checked_out, {"main", "master"}
        return self.checked_out or repo.branch(), repo.protected()

    def merge(self, args: list[str], where: str | None) -> None:
        if {"--abort", "--continue", "--quit"} & set(args):
            return
        current, protected = self.on_branch(where)
        # Catching up with the branch's own remote is an update, not a merge of new work.
        takes = "-m -F -s -X --strategy --strategy-option --into-name --file --cleanup"
        new = [b for b in _positionals(args, takes)
               if b not in ("@{u}", "@{upstream}", "FETCH_HEAD") and not b.endswith("/" + current)]
        if current in protected and new:
            self.add("vcs", f"Merge into the default branch ({current})",
                     " ".join(b for b in _sure(args, takes, "--ff --ff-only --squash --commit --edit -e -n --stat -S --signoff --autostash")
                              if b in new) or "another branch",
                     "Yes until it is pushed, with git reset. After that only by a revert.")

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
        takes = "-o --push-option --receive-pack --exec --repo"
        refspecs = _positionals(args, takes)[1:]
        sure = _sure(args, takes, "-u --set-upstream --force-with-lease --force-if-includes --mirror --follow-tags --atomic "
                                  "--porcelain --progress --thin --branches -d -4 -6 -n")
        shown = " ".join(["git push"] + sure)
        current, protected = self.on_branch(where)

        def destination(ref: str) -> str:
            ref = ref.lstrip("+").rsplit(":", 1)[-1]
            ref = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else ref
            return current if ref in ("HEAD", "@", SUBST) else ref

        if "--delete" in args or _short(args, "d") or any(r.startswith(":") and len(r) > 1 for r in refspecs):
            self.add("vcs", "Delete a branch or tag on the remote", " ".join(sure),
                     "Only by pushing it again from a clone that still has the commits.")
            return
        forced = _short(args, "f") or "--mirror" in args or any(
            a == "--force" or a.startswith("--force-with-lease") for a in args) or any(r.startswith("+") for r in refspecs)
        if forced:
            self.add("vcs", "Force-push, rewriting history on the remote", shown if refspecs else f"{shown} (branch {current or 'unknown'})",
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
        named = [p for p in _commit_paths(args) if not _unresolved(p)]
        if where:
            base = ("-c", "core.quotepath=off")
            flags = ("--no-color", "--no-ext-diff", "--no-textconv", "-U0", "--diff-filter=d")
            staged = git_output(where, *base, "diff", "--cached", *flags, env=self.env) or ""
            names = git_output(where, *base, "diff", "--cached", "--name-only", "--diff-filter=A", env=self.env) or ""
            fresh = names.splitlines()
            paths = [] if self.added is None else [p for p in self.added if not _unresolved(p)]
            if paths or _short(args, "a") or "--all" in args:
                staged += git_output(where, *base, "diff", *flags, "--", *paths, env=self.env) or ""
            if named:  # `git commit <path>` takes the file as it is now, staged or not
                staged += git_output(where, *base, "diff", "HEAD", *flags, "--", *named, env=self.env) or ""
                fresh += [p for p in named if secrets.is_sensitive_file(p)]
            if paths:
                hide = () if self.add_forced else ("--exclude-standard",)
                found = git_output(where, *base, "ls-files", "-o", *hide, "--", *paths, env=self.env) or ""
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
        takes = ("-R --repo -X --method -f -F --field --raw-field -H --header --input -b --body --body-file "
                 "-t --subject --title --match-head-commit -A --author-email --squash-message --sha --visibility")
        flags = "-s -d --squash --merge --rebase --delete-branch --admin --auto --remove-source-branch --cleanup-tag --confirm"
        if name == "glab":
            takes += " -m"
        else:
            flags += " -m"  # in gh it is short for --merge
        pos, sure = _positionals(args, takes), _sure(args, takes, flags)[2:]
        repo = next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-R", "--repo") and _REPO.match(args[i + 1])), "")
        # A number or an address says what it is; any other word only counts when it stands alone.
        named = [w for w in sure if re.match(r"^#?\d{1,7}$|^https?://\S+$", w)] or [
            w for w in sure if re.match(r"^[\w./#-]+$", w) and len(pos) == 3]
        shown = (named[0] if named else "of the current branch" if len(pos) < 3 else "one this rule could not name")
        shown += f" in {repo}" if repo else ""
        if pos[:2] in (["pr", "merge"], ["mr", "merge"]) and "--disable-auto" not in args:
            self.add("vcs", "Merge a pull request", shown, _MERGE_UNDO)
        elif pos[:2] == ["repo", "delete"]:
            self.add("vcs", "Delete a repository", next(
                (w for w in sure if _REPO.match(w)), "one this rule could not name" if len(pos) > 2 else "the current repository"), NO)
        elif pos[:2] == ["repo", "edit"] and ("--visibility=public" in args or ["--visibility", "public"] in [
                args[i:i + 2] for i in range(len(args))]):
            self.add("vcs", "Make a repository public, with its whole history", next(
                (w for w in sure if _REPO.match(w)), "one this rule could not name" if len(pos) > 2 else "the current repository"),
                     "It can be made private again, but not what others copied meanwhile.")
        elif pos[:2] == ["release", "delete"]:
            self.add("vcs", "Delete a release and its files", shown, "Only by publishing it again from files you still have.")
        elif pos[:1] == ["api"] and len(pos) > 1:
            method = next((args[i + 1].upper() for i, a in enumerate(args[:-1]) if a in ("-X", "--method")), "")
            merged = re.search(r"\brepos/[^/]+/[^/]+/pulls/[^/]+/merge$", pos[1])
            deleted = re.search(r"(?:^|/)(repos/[^/]+/[^/]+(?:/git/refs/.+)?)/?$", pos[1])
            if method == "PUT" and merged:
                self.add("vcs", "Merge a pull request", merged.group(0), _MERGE_UNDO)
            elif method == "DELETE" and deleted:
                self.add("vcs", "Delete a repository or a branch on the remote", deleted.group(1), NO)

    def guard_switch(self, words: list[str]) -> None:
        """Turning the guard off is the user's decision, so it goes through the same prompt."""
        names = [_name(w) for w in words[:4]]
        for i, n in enumerate(names):
            if n in ("guard", "guard.py") and words[i + 1:i + 2] == ["off"] and (
                    n == "guard.py" or i or "/" in words[0]):
                self.add("guard", "Switch the AUS guard off", " ".join(["guard off"] + [w for w in words[i + 2:i + 3] if w in FAMILIES]),
                         "Yes: `guard on` in the same repository.")

    # -- family 2: filesystem -------------------------------------------------------

    def delete(self, name: str, args: list[str], cmd: Command) -> None:
        if cmd.container:
            return  # a container's own filesystem is disposable
        low = [a.lower() for a in args]
        unread = False  # an option this file does not know took what may have been the target
        if name in ("remove-item", "ri", "rm", "del", "erase") and self.ps and cmd.pipe_from and "-whatif" not in low:
            # `Get-ChildItem -Recurse | Remove-Item`: the recursion is in what feeds it.
            up = _upstream(cmd)
            if any(re.match(r"^-r(e(c.*)?)?$|^-s$", w, re.I) for c in up for w in c.words) or any(a.startswith("-r") for a in low):
                if not self.routine_pipeline(up):
                    self.add("filesystem", "Delete everything the pipeline finds", "Remove-Item on its results", _RM_UNDO)
                return
        if name == "truncate":
            self.truncate(args)
            return
        if name == "shred":
            targets = _sure(args, "-n -s --iterations --size", "-u -z --remove --zero -x --exact")
            unread = not targets and bool(args)
        elif name == "rm" and cmd.xargs and not self.ps:
            targets = _positionals(args) if _short(args, "r") or _short(args, "R") or "--recursive" in args else []
            targets = [t for t in targets if t != "{}"]
        elif name == "rm" and not self.ps:
            if not (_short(args, "r") or _short(args, "R") or "--recursive" in args):
                return
            targets = _positionals(args)
        elif name in ("remove-item", "ri", "rm", "del", "erase", "rd", "rmdir") and (self.ps or name in ("rd", "rmdir", "del")):
            slash = "/s" in low or "//s" in low
            if not slash and not any(re.match(r"^-r(e|ec|ecu|ecur|ecurs|ecurse|f)?$", a) for a in low) or "-whatif" in low:
                return
            plain = args
            if self.ps:
                plain, unread = _ps_targets(args)
            targets = [t for a in (plain if self.ps else _positionals(args)) for t in a.split(",") if t
                       and not (slash and re.match(r"^//?[a-z]$", t, re.I))]
        elif name == "find":
            self.find(args)
            return
        else:
            return
        if not targets:
            if unread:
                self.add("filesystem", "Delete recursively", "something this rule could not name", _RM_UNDO)
            elif (cmd.xargs or cmd.pipe_from) and not self.routine_pipeline(_upstream(cmd)):
                self.add("filesystem", "Delete whatever the pipeline names", f"{name} on its results", _RM_UNDO)
            return
        targets = [t.strip() for raw in targets for t in _braces(raw)]
        names = {re.sub(r"^\.?[/\\]", "", t).lower() for t in targets}
        built = {"bin", "obj"} <= names or ("bin" in names and self.cwd and os.path.isdir(self.cwd + "/obj"))
        if name == "shred":  # unlike rm, one plain file is the whole point of it
            risky = [t for t in targets if not is_regenerable(t) and not self.place.is_temporary(self.path(t) or "")]
        else:
            risky = [t for t in targets if self.matters(t) and not (built and re.fullmatch(r"(\.?[/\\])?bin", t, re.I))]
        if risky and name == "shred":
            self.add("filesystem", "Overwrite beyond recovery", ", ".join(_show(t) for t in risky[:4]), NO)
        elif risky:
            shown = ", ".join(_show(t) for t in risky[:4]) + (f" and {len(risky) - 4} more" if len(risky) > 4 else "")
            self.add("filesystem", "Delete recursively", shown, _RM_UNDO)

    def truncate(self, args: list[str]) -> None:
        """`truncate -s 0` on a file that has something in it to lose."""
        sizes = [a.split("=", 1)[1] for a in args if a.startswith("--size=")] + [
            m.group(1) or "".join(args[i + 1:i + 2]) for i, a in enumerate(args) for m in [re.match(r"^(?:--size|-c?s)(\d*)$", a)] if m]
        if "0" not in sizes:
            return
        for t in _sure(args, "-s --size -r --reference", "-c --no-create -o --io-blocks"):
            path = self.path(t)
            if path and os.path.isfile(path) and os.path.getsize(path) and not (is_regenerable(t) or self.place.is_temporary(path)):
                self.add("filesystem", "Empty a file", t, _RM_UNDO)
                return

    def find(self, args: list[str]) -> None:
        runs_rm = any(a in ("-exec", "-execdir", "-ok") and _name(args[i + 1]) in ("rm", "shred") for i, a in enumerate(args[:-1]))
        if (runs_rm or "-delete" in args) and not self.routine_find(args):
            what = [args[i + 1] for i, a in enumerate(args[:-1]) if a in _FIND_NAMES]
            self.add("filesystem", "Delete everything the search finds",
                     ", ".join(self.find_roots(args)) + (" matching " + ", ".join(what[:3]) if what else ""), _RM_UNDO)

    @staticmethod
    def find_roots(args: list[str]) -> list[str]:
        roots: list[str] = []
        for a in args:
            if a.startswith(("-", "(", "!")):
                break
            roots.append(a)
        return roots or ["."]

    def routine_find(self, args: list[str]) -> bool:
        """True when a search can only find what is temporary, empty, or made again by a build."""
        if "-empty" in args or not any(self.matters(r) for r in self.find_roots(args)):
            return True
        if "-prune" in args:  # `-name node_modules -prune -o ...` finds everything but node_modules
            after = args[len(args) - args[::-1].index("-prune"):]
            args = after[1:] if after[:1] in (["-o"], ["-or"]) else args
        ways: list[list[str]] = [[]]
        for a in args:
            if a in ("-o", "-or") and "(" not in args:
                ways.append([])
            else:
                ways[-1].append(a)
        named = [[w[i + 1] for i, a in enumerate(w[:-1]) if a in _FIND_NAMES and (i == 0 or w[i - 1] not in ("!", "-not"))] for w in ways]
        wanted = [n for names in named for n in names]
        return all(named) and all(
            is_regenerable(w.strip("*") if "/" in w else w) or bool(_LITTER.match(w)) for w in wanted)

    def routine_pipeline(self, upstream: list[Command]) -> bool:
        for c in upstream:
            words = [w for raw in c.words for w in self.expand(raw)]
            if words and _name(words[0]) == "find":
                return self.routine_find(words[1:])
        # Elsewhere one word is enough: `ls *.log`, `grep '\\.pyc$'`, `Where-Object { $_.Name -eq 'obj' }`.
        # A word that says what to leave out is no evidence of what goes in.
        return any(is_regenerable(part) for c in upstream for w in _selecting(c.words)
                   for part in re.split(r"[\s'\"{}(),|]+", w) if part)

    def matters(self, target: str) -> bool:
        """False for what is temporary or can be generated again."""
        base = re.sub(r"(/\.?\*+)+$", "", target.replace("\\", "/") if self.ps else target) or "/"
        path = self.path(base)
        if path is None:
            if _unresolved(base):
                # `$DIR/node_modules` is still node_modules, whatever $DIR is.
                return not is_regenerable(re.sub(".*[" + SUBST + VAR_CLOSE + "]", "", base))
            return not is_regenerable(base)
        if under(path, home(self.env) + "/.cache", strictly=True):
            return False
        if self.place.is_temporary(path) or os.path.isfile(path):  # -r on one plain file is a plain delete
            return False
        if self.place.in_workspace(path):
            root = max((r for r in self.place.roots if under(path, r)), key=len)
            rest = path[len(root):]
            built_docs = posixpath.basename(path) == "site" and os.path.isfile(posixpath.dirname(path) + "/mkdocs.yml")
            return not is_regenerable(rest) and not built_docs
        return not is_regenerable(posixpath.basename(path))

    # -- family 3: data -----------------------------------------------------------------

    def data(self, name: str, args: list[str], cmd: Command, env: dict) -> None:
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
            names = _sure(args[args.index("drop") + 1:] if name == "mysqladmin" else args,
                          "-h -p -U -u -P -S --host --port --username --maintenance-db --socket", "-i -e -w --if-exists --echo")
            # It takes one name. With two, one of them is something else, and there is no telling which.
            self.add("data", "Drop a database", names[0] if len(names) == 1 else "one this rule could not name", "Only from a backup.")
        elif name == "redis-cli" and {"flushall", "flushdb"} & {a.lower() for a in args}:
            host = next((args[i + 1] for i, a in enumerate(args[:-1]) if a == "-h"), "the default host")
            self.add("data", "Erase a Redis database", f"every key on {host}", "Only from a backup.")
        elif name in ("mongosh", "mongo") and re.search(r"\.dropDatabase\(|\.drop\(|\.deleteMany\(\s*(\{\s*\})?\s*\)", " ".join(args) + cmd.stdin):
            self.add("data", "Drop or empty a MongoDB collection or database", "the script passed to " + name, "Only from a backup.")
        elif not self.infrastructure(name, args, cmd):
            line = " ".join([name] + args)[:5000]  # the patterns below go back over it
            if (env.get("RAILS_ENV") or env.get("NODE_ENV") or env.get("APP_ENV")) == "test":
                return
            reset = _RESETS.search(line)
            if reset and "--dry-run" not in args:
                self.add("data", "Reset a database, erasing its contents", _ends(reset.group(0)), "Only from a backup.")
            elif _MIGRATES.search(line) and not re.search(r"--(sql|dry-run|local|pretend|plan|check|fake)\b", line):
                host = self._remote_database(args, env)
                if "supabase db push" in line:
                    host = host or "the linked Supabase project"
                if host:
                    self.add("data", "Run a migration against a database that is not local", host,
                             "Only if every migration has a working down step, or from a backup.")

    def infrastructure(self, name: str, args: list[str], cmd: Command) -> bool:
        """Volumes, buckets, clusters and stacks: one command, everything in them gone."""
        files = "-f --file " if name != "docker" or args[:1] == ["compose"] else ""  # `docker volume rm -f` takes no file
        takes = files + ("-p --project-name -n --namespace --context --kubeconfig --profile --region "
                         "--project-directory --env-file --endpoint-url --output -o -target -var -var-file")
        pos, sure = _positionals(args, takes), _sure(args, takes, "--volumes --now -A --all-namespaces --dryrun")
        flags = set(args)
        if {"--dry-run", "--dryrun", "--dry-run=client", "--dry-run=server", "-n"} & flags and name != "kubectl" or (
                name == "kubectl" and any(a.startswith("--dry-run") for a in args)):
            return False
        hit = None
        if name in ("docker", "podman", "docker-compose"):
            sub = pos[1:] if pos[:1] == ["compose"] else pos
            if (pos[:1] == ["compose"] or name == "docker-compose") and sub[:1] == ["down"] and {"-v", "--volumes"} & flags:
                hit = ("Delete the project's data volumes", "docker compose down with volumes")
            elif pos[:2] in (["volume", "rm"], ["volume", "remove"], ["volume", "prune"]):
                hit = ("Delete data volumes", "every unused volume" if pos[1] == "prune" else _first_of(sure[2:], "one this rule could not name"))
            elif pos[:2] == ["system", "prune"] and "--volumes" in flags:
                hit = ("Delete data volumes", "every unused volume")
        elif name in ("terraform", "tofu", "terragrunt"):
            if pos[:1] == ["destroy"] or (pos[:1] == ["apply"] and {"-destroy", "--destroy"} & flags):
                only = [m.group(1) for m in (re.match(r"^--?target=(.+)$", a) for a in args) if m]
                hit = ("Destroy managed infrastructure", ", ".join(only) or f"everything in this {name} state")
        elif name in ("kubectl", "oc") and pos[:1] == ["delete"]:
            kind, _, one = (pos[1] if len(pos) > 1 else "").partition("/")
            if kind in ("namespace", "namespaces", "ns", "pvc", "pv", "persistentvolumeclaim", "persistentvolume"):
                hit = ("Delete a namespace or a volume and everything in it", kind + " " + _first_of(
                    ([one] if one else []) + [w for w in sure if w not in pos[:2]], "one this rule could not name"))
        elif name == "aws":
            if pos[:2] == ["s3", "rm"] and "--recursive" in flags or pos[:2] == ["s3", "rb"] and "--force" in flags:
                hit = ("Delete everything under a bucket path", next((w for w in pos if w.startswith("s3://")), "one this rule could not name"))
            elif pos[:2] in (["rds", "delete-db-instance"], ["rds", "delete-db-cluster"], ["dynamodb", "delete-table"]):
                named = [args[i + 1] for i, a in enumerate(args[:-1]) if a in _AWS_NAMES]
                hit = ("Delete a cloud database", named[0] if named else pos[1])
        elif name == "rsync" and any(a.startswith("--del") for a in args) and not _short(args, "n"):
            to = _walk(args, "-e --rsh --exclude --include --exclude-from --include-from --filter -f",
                       "-a -z -c -u -h -P -p -t -g -o -l -H -A -X -S -x -W -i --archive --compress --progress --stats --partial "
                       "--checksum --update --human-readable " + " ".join(a for a in args if a.startswith("--del")))[-1:]
            if to and (re.match(r"^[^/]+:", to[0][0]) or self.matters(to[0][0])):
                self.add("filesystem", "Sync and delete whatever the source does not have",
                         to[0][0] if to[0][1] else "a destination this rule could not name", _RM_UNDO)
                return True
        if hit:
            self.add("data", hit[0], hit[1], "Only from a backup or a snapshot.")
        return bool(hit)

    def _sql(self, name: str, args: list[str], cmd: Command) -> list[str]:
        """The SQL a client was given: inline, by file, by heredoc, or through a pipe."""
        out = [a.split("=", 1)[1] for a in args if a.startswith(("--command=", "--execute=", "--query="))]
        short = _SQL_SHORT.get(name)
        for i, a in enumerate(args):
            m = short.match(a) if short else None
            if a.lower() in ("--command", "--execute", "--query", "-query", "-cmd") or (m and not m.group(1)):
                out += args[i + 1:i + 2]
            elif m:
                out.append(m.group(1))
        if name in ("sqlite3", "duckdb", "bq", "clickhouse-client"):
            out += _positionals(args)[1:]
        files = [args[i + 1] for i, a in enumerate(args[:-1])
                 if a in ("--file", "-i", "--input-file") or a.lower() == "-inputfile" or re.match(r"^-[AtxqwXSsnbEa1]*f$", a)]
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
                host = re.split(r"[/?]", m.group(1).rsplit("@", 1)[-1])[0]
                host = host.split("]")[0].strip("[") if host.startswith("[") else host.split(":")[0]
                return "" if secrets.is_local_host(host) or _unresolved(host) or not host else host
        return ""

    # -- family 4: secrets leaving through the network ------------------------------------

    def outbound(self, name: str, args: list[str], cmd: Command) -> None:
        publishes = name in ("gh", "glab") and _positionals(args, "-R --repo")[:2] in _PUBLISHES
        uploads = name in ("aws", "gsutil", "gcloud", "az") and bool({"cp", "mv", "sync"} & set(args[:3]))
        if name not in _NETWORK and not publishes and not uploads:
            return
        words = [w for w in args if not _unresolved(w)]
        hosts = tuple(_hosts(name, words))
        # To scp and rsync a one-word name is an ssh alias, usually for another machine: `scp .env prod:`.
        alias = name in ("scp", "rsync") and any("." not in h and h != "localhost" for h in hosts)
        if hosts and not alias and all(h != UNREAD_HOST and secrets.is_local_host(h) for h in hosts):
            return
        text = " ".join(words) + "\n" + cmd.stdin + _upstream_text(cmd, self)
        kinds = secrets.scan(text, url_passwords=False, hosts=() if publishes else hosts)
        to = ", ".join(sorted(set(hosts))) or ("GitHub or GitLab" if publishes else "a destination this rule could not read")
        if kinds:
            self.add("secrets", "Send what looks like: " + ", ".join(kinds), to, _SENT_UNDO)
            return
        files = self._uploads(name, args, cmd) if not publishes else [a for a in _positionals(args)[2:]]
        # In a header or a login, a key read from a file is being used and not given away.
        if any(_unresolved(w) and args[i - 1:i] not in _LOGIN and not w.startswith(("-H", "-u", "--header=", "--user="))
               for i, w in enumerate(args)):
            files += self._read_by(cmd.subs)
        hot = [n for n in map(secrets.sensitive_to_send, files) if n]
        ups = [c for c in _upstream(cmd) if c.words]
        if ups and _name(ups[-1].words[0]) in ("env", "printenv") and len(ups[-1].words) == 1:
            hot.append("every environment variable")
        if hot:
            self.add("secrets", "Send " + ", ".join(hot[:3]), to, _SENT_UNDO)

    def _read_by(self, commands: list[Command]) -> list[str]:
        """Files whose content these commands print."""
        files = []
        for c in commands:
            files += [t for op, t in c.redirects if op == "<"] + (self._read_by(c.subs) if c.subs else [])
            words = [w for raw in c.words for w in self.expand(raw)[:1]]
            name = _name(words[0]) if words else ""
            if name in _PRINTERS:
                files += [w for w in words[1:] if not w.startswith("-")][1 if name in ("grep", "sed", "awk", "jq") else 0:]
        return files

    def _uploads(self, name: str, args: list[str], cmd: Command) -> list[str]:
        files = [t for op, t in cmd.redirects if op == "<"] + self._read_by(_upstream(cmd))
        if name in ("scp", "rsync", "sftp", "aws", "gsutil", "gcloud", "az"):
            pos = _positionals(args, "--profile --region --exclude --include " + (
                "-e --rsh --exclude-from --include-from --filter" if name == "rsync" else "-i -P -o -F -J -l -S -c"))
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

UNREAD_HOST = "a host this rule could not read"
_REPO = re.compile(r"^(?:https?://\S+/)?[\w.-]+/[\w./-]+$")
# Leftovers people clear out by name across a project.
_LITTER = re.compile(r"^(?:\*\.(?:bak|snap|min\.js)|desktop\.ini|\*:zone\.identifier)$", re.I)
_FIND_NAMES = ("-name", "-iname", "-path", "-ipath", "-wholename", "-regex", "-iregex")
_AWS_NAMES = ("--db-instance-identifier", "--db-cluster-identifier", "--table-name")
# The option carrying SQL, alone or at the end of a cluster of flags: -c, -Atc, -tAc"...", -Be.
_SQL_SHORT = {n: re.compile(r"^-[%s]*%s(.*)$" % (flags, last), re.S) for names, flags, last in (
    (("psql",), "AtxqwWXSsnbEaelz10", "c"), (("mysql", "mariadb"), "ABbCEfGHiNnqrstvwX", "e"),
    (("sqlcmd",), "EbeIkNRrWXy", "[qQ]"), (("snowsql",), "0", "q"), (("duckdb",), "0", "[cs]")) for n in names}
_SQL_CLIENTS = {"psql", "mysql", "mariadb", "sqlite3", "sqlcmd", "duckdb", "clickhouse-client", "bq", "snowsql", "invoke-sqlcmd"}
_PRINTERS = {"cat", "base64", "gzip", "tar", "type", "get-content", "gc", "xxd", "head", "tail", "strings", "grep", "sed", "awk", "jq"}
_LOGIN = (["-H"], ["--header"], ["-u"], ["--user"], ["-b"], ["--cookie"], ["-Headers"])
_NETWORK = {"curl", "wget", "http", "https", "xh", "nc", "ncat", "netcat", "scp", "sftp", "rsync", "ssh", "ftp",
            "invoke-webrequest", "iwr", "invoke-restmethod", "irm", "sendmail", "mail"}
_PUBLISHES = [[noun, verb] for noun in ("pr", "issue", "release", "gist", "mr", "snippet")
              for verb in ("create", "comment", "edit", "review", "note", "upload")]


def _ends(matched: str) -> str:
    """The fixed first and last words of a match whose middle can hold any option."""
    words = matched.split()
    return matched if words[0] not in ("rails", "rake", "flyway") and "--force-reset" not in words else (
        words[0] + (" ... " if len(words) > 2 else " ") + words[-1])


_RESETS = re.compile(
    r"\b(?:rails|rake) (?:\S+ )*db:(?:drop|reset|migrate:reset)\b|\bprisma migrate reset\b|\bprisma db push .*--force-reset\b"
    r"|\bartisan (?:migrate:(?:fresh|refresh|reset)|db:wipe)\b|\bmanage\.py flush\b|\bsupabase db reset\b|\bmix ecto\.(?:drop|reset)\b"
    r"|\bdotnet(?: |-)ef database drop\b|\bsequelize(?:-cli)? db:drop\b|\btypeorm schema:drop\b|\bflyway .*\bclean\b|\bdbmate drop\b")
_MIGRATES = re.compile(
    r"\balembic (?:\S+ )*(?:upgrade|downgrade)\b|\bprisma (?:migrate deploy|migrate dev|db push)\b|\bmanage\.py migrate\b"
    r"|\b(?:rails|rake) (?:\S+ )*db:(?:migrate|rollback)\b|\bknex migrate:(?:latest|up|down|rollback)\b"
    r"|\bsequelize(?:-cli)? db:migrate\b|\bflyway .*\bmigrate\b|\bliquibase .*\b(?:update|rollback)\b|\bgoose .*\b(?:up|down)\b"
    r"|^migrate .*\b(?:up|down|drop)\b|\bdbmate .*\b(?:up|migrate|rollback)\b|\bdiesel migration run\b|\bsqlx migrate run\b"
    r"|\btypeorm (?:\S+ )*migration:(?:run|revert)\b|\bdrizzle-kit (?:push|migrate)\b|\batlas (?:schema|migrate) apply\b"
    r"|\bartisan migrate\b|\bmix ecto\.migrate\b|\bsupabase db push\b")
_DB_URL = re.compile(r"\b(?:postgres(?:ql)?|mysql2?|mariadb|mssql|sqlserver|cockroachdb|mongodb|redshift)(?:\+\w+)?://"
                     r"([^\s\"']*)", re.I)


def _positionals_from(args: list[str], takes_value: str) -> list[str]:
    """The first positional and everything after it, options of the inner command included."""
    eats, i = takes_value.split(), 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in eats else 1
    return args[i:]


_NOT_THIS = re.compile(r"-[ci]?(?:ne|notlike|notmatch)\s+(?:'[^']*'|\"[^\"]*\"|[^\s)}]+)", re.I)


def _selecting(words: list[str]) -> list[str]:
    """The words of a listing or filter that say what it lets through, not what it leaves out."""
    name = _name(words[0]) if words else ""
    if name in ("sed", "tr") or (name in ("grep", "egrep", "fgrep", "rg", "findstr", "select-string", "sls") and any(
            re.match(r"^(?:-[A-Za-z]*v[A-Za-z]*|--invert-match|-notm.*|//?v)$", w, re.I if name[0] == "f" else 0)
            or w.lower().startswith("-notm") for w in words[1:])):
        return []
    out, i = [], 1
    while i < len(words):
        w = words[i]
        low = w.lower()
        if low in ("-ne", "-cne", "-ine", "-notlike", "-notmatch", "-notin", "-notcontains", "-i", "-e") and (
                low not in ("-i", "-e") or (w == "-I" and name == "ls") or (w == "-E" and name in ("fd", "fdfind"))):
            i += 1
        elif re.match(r"^-exc?l?u?d?e?$", low):
            while i + 1 < len(words) and not words[i + 1].startswith("-"):
                i += 1
        elif low in ("--exclude", "--ignore", "--hide"):
            i += 1
        elif low.startswith(("--exclude=", "--ignore=", "--hide=", ":!", ":^", ":(exclude")):
            pass
        elif not re.search(r"!|-not\b|-[ci]?notin\b|-[ci]?notcontains\b", low):
            out.append(_NOT_THIS.sub(" ", w))
        i += 1
    return out


def _ps_targets(args: list[str]) -> tuple[list[str], bool]:
    """(paths, whether an unknown option took a word) of Remove-Item. PowerShell accepts any prefix of a name."""
    out, unread, i = [], False, 0
    while i < len(args):
        a = args[i].lower()
        if not a.startswith("-") or a == "-":
            out.append(args[i])
        elif ":" in a or a in ("-rf", "-fr", "-wi", "-cf", "-vb", "-db") or any(
                s.startswith(a) for s in ("-recurse", "-force", "-confirm", "-whatif", "-verbose", "-debug")):
            pass
        elif a in ("-lp", "-pspath") or "-path".startswith(a) or "-literalpath".startswith(a):
            pass  # what follows is a target
        elif not "".join(args[i + 1:i + 2]).startswith("-"):
            known = a in ("-ea", "-ev") or any(s.startswith(a) for s in ("-erroraction", "-errorvariable", "-include", "-exclude", "-filter"))
            unread = unread or (not known and i + 1 < len(args))
            i += 1
        i += 1
    return out, unread


def _commit_paths(args: list[str]) -> list[str]:
    """Pathspecs given to `git commit`, past -m, -am and the other options that take a value."""
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return out + args[i + 1:]
        if re.match(r"^-[a-zA-Z]*[mFCct]$", a) or a in ("--message", "--file", "--author", "--date", "--template", "--fixup",
                                                       "--squash", "--trailer", "--cleanup", "--reuse-message"):
            i += 1
        elif not a.startswith("-"):
            out.append(a)
        i += 1
    return out


def _braces(word: str) -> list[str]:
    m = re.match(r"^(.*?)\{([^{}]*,[^{}]*)\}(.*)$", word, re.S)
    return [m.group(1) + part + m.group(3) for part in m.group(2).split(",")] if m else [word]


def _upstream(cmd: Command) -> list[Command]:
    out, c = [], cmd.pipe_from
    while c is not None and len(out) < 20:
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
    hosts = [re.sub(r":\d+$", "", h).lower() for h in hosts]
    # `ana:x` out of https://ana:x/rest@host is a user and part of a password, not a host.
    return [UNREAD_HOST if ":" in h and not re.match(r"^\[[0-9a-f:.%]+\]$", h) else h for h in hosts]


def destructive_sql(sql: str) -> list[tuple[str, str]]:
    """(action, target) for each statement that destroys rows, tables or databases."""
    # Each alternative also accepts a missing end, so an unclosed one is read once and not per start.
    sql = re.sub(r"--[^\n]*|/\*(?:[^*]|\*(?!/))*(?:\*/)?|'(?:[^']|'')*'?", " ", sql[:MAX_FILE])
    made_here = {n.lower() for n in re.findall(r"\bCREATE\s+(?:LOCAL\s+)?TEMP(?:ORARY)?\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([\w.\"`]+)",
                                               sql, re.I)}

    def found_in(statement: str) -> tuple[str, str] | None:
        hit = _judge(statement)
        if not hit:
            return None
        name = hit[1].rstrip(",;").lower()
        return None if name in made_here or name.startswith(("#", "pg_temp.")) else hit

    return [hit for hit in map(found_in, sql.split(";")) if hit]


def _judge(raw: str) -> tuple[str, str] | None:
    s = " ".join(raw.split())
    for pattern, action in _SQL_RULES:
        m = pattern.match(s)
        if m:
            target = ".".join(g for g in m.groups() if g) or "(unnamed)"
            return action, target[:80]
    for pattern, action in _SQL_UNQUALIFIED:
        m = pattern.match(s)
        if m and (not re.search(r"\b(WHERE|USING|LIMIT|JOIN|FROM)\b", m.group(2), re.I)
                  or re.search(r"\bWHERE \(?(1 ?= ?1|TRUE)\)?$", m.group(2), re.I)):
            return action, m.group(1)[:80]
    return None


_SQL_NAME = r"([\w.\"`\[\]$#@-]*)"
_SQL_RULES = [(re.compile(rule, re.I), action) for rule, action in (
    (r"DROP TABLE\b(?: IF EXISTS)? ?" + _SQL_NAME, "Drop a table"),
    (r"DROP DATABASE\b(?: IF EXISTS)? ?" + _SQL_NAME, "Drop a database"),
    (r"DROP (?:SCHEMA|KEYSPACE)\b(?: IF EXISTS)? ?" + _SQL_NAME, "Drop a schema"),
    (r"ALTER TABLE (?:IF EXISTS |ONLY )*" + _SQL_NAME + r" .*\bDROP COLUMN\b(?: IF EXISTS)? ?" + _SQL_NAME, "Drop a column"),
    (r"TRUNCATE(?: TABLE)?(?: ONLY)? " + _SQL_NAME, "Truncate a table, deleting every row"),
)]
_SQL_UNQUALIFIED = [(re.compile(rule, re.I), action) for rule, action in (
    (r"(?:WITH .*\) ?)?DELETE FROM (?:ONLY )?" + _SQL_NAME + "(.*)$", "Delete every row of a table (no WHERE clause)"),
    (r"(?:WITH .*\) ?)?UPDATE (?:ONLY )?" + _SQL_NAME + r"((?: \w+)? SET .*)$", "Change every row of a table (no WHERE clause)"),
)]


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
            to = _hosts("", [text("url")]) or [UNREAD_HOST if text("url") else "a web search"]
            found = [Finding("secrets", "Send what looks like: " + ", ".join(kinds), to[0], _SENT_UNDO)]
    elif tool.startswith("mcp__") and "merge_pull_request" in tool:
        number = tool_input.get("pull_number") or tool_input.get("pullNumber") or ""
        found = [Finding("vcs", "Merge a pull request", f"{text('owner')}/{text('repo')} #{number}", _MERGE_UNDO)]
    return list(dict.fromkeys(found))
