"""Which files does a shell command write? A static reading, for the grader.

Headless sessions often write files with `cat > f <<'EOF'`, `sed -i` or an inline
Python script instead of the Edit and Write tools. A grader blind to those would score
real work as wrong, and would do it unevenly across arms.

Read here: redirections, tee, touch, sed -i, perl -i, cp, mv, git mv, patches given to
`git apply`/`patch` on stdin, and scripts passed to python or node by heredoc or -c/-e.
`cd` is tracked. What is NOT resolved (a target built from a shell variable, a path
computed at run time, a script written to disk and then executed) is reported as
unresolved where it is visible. The matrix runner also records which files the
session's tree really changed, and the report flags any difference, so a miss here is
visible rather than silent.
"""

import ast
import posixpath
import re

_DEVICES = ("/dev/null", "/dev/stdout", "/dev/stderr", "/dev/tty")
_PY = re.compile(r"^(python[\d.]*|py)(\.exe)?$")
_NODE = re.compile(r"^node(\.exe)?$")
_ASSIGN = re.compile(r"^[A-Za-z_]\w*=")
_SEPARATORS = ";&|\n"


class _Command:
    def __init__(self):
        self.words: list[str] = []
        self.targets: list[str] = []    # redirection targets
        self.bodies: list[str] = []     # heredoc bodies


class _Lexer:
    """Enough of the shell grammar to find words, redirections and heredocs. Yields a
    flat list of _Command and the markers "(" and ")" (a subshell keeps its own cwd)."""

    def __init__(self, text: str):
        self.s = text.replace("\r\n", "\n")
        self.i = 0
        self.pending: list[tuple[_Command, str, bool]] = []

    def parse(self, until: str | None = None) -> list:
        out, cmd = [], _Command()

        def flush():
            nonlocal cmd
            if cmd.words or cmd.targets or cmd.bodies:
                out.append(cmd)
                cmd = _Command()

        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if until and c == until:
                self.i += 1
                break
            if c == "\n":
                self.i += 1
                self._heredocs()
                flush()
            elif s.startswith("&>", self.i):
                self.i += 1            # `&> f`: the `>` branch reads the target
            elif c in _SEPARATORS:
                self.i += 1
                flush()    # a pending heredoc keeps its reference and gets its body later
            elif c == "(":
                self.i += 1
                flush()
                out += ["(", *self.parse(")"), ")"]
            elif c in " \t":
                self.i += 1
            elif c == "#" and (self.i == 0 or s[self.i - 1] in " \t\n;"):
                while self.i < len(s) and s[self.i] != "\n":
                    self.i += 1
            elif s.startswith("<<<", self.i):
                self.i += 3
                self._skip_blank()
                cmd.bodies.append(self._word(out))
            elif s.startswith("<<", self.i):
                self.i += 2
                strip = s.startswith("-", self.i)
                self.i += strip
                self._skip_blank()
                self.pending.append((cmd, self._word(out), strip))
            elif c == "<":
                self.i += 1
                self._skip_blank()
                if self.i < len(s) and s[self.i] != "(":
                    self._word(out)    # an input file is read, not written
            elif c == ">":
                self.i += 1
                if s[self.i:self.i + 1] in (">", "|"):
                    self.i += 1
                if s.startswith("&", self.i):
                    self.i += 1        # `>&1`: a descriptor, not a file
                    self._word(out)
                    continue
                self._skip_blank()
                cmd.targets.append(self._word(out))
            else:
                start = self.i
                word = self._word(out)
                if self.i == start:
                    self.i += 1        # a stray closing character
                elif not (word.isdigit() and s[self.i:self.i + 1] in ("<", ">")):
                    cmd.words.append(word)
        else:
            self._heredocs()
        flush()
        return out

    def _skip_blank(self):
        while self.i < len(self.s) and self.s[self.i] in " \t":
            self.i += 1

    def _heredocs(self):
        for cmd, delim, strip in self.pending:
            body = []
            while self.i < len(self.s):
                end = self.s.find("\n", self.i)
                end = len(self.s) if end < 0 else end
                line = self.s[self.i:end]
                self.i = min(end + 1, len(self.s))
                if (line.lstrip("\t") if strip else line) == delim:
                    break
                body.append(line)
            cmd.bodies.append("\n".join(body))
        self.pending = []

    def _substitution(self, out: list) -> str:
        """`$( ... )`: its commands run too. Its value is unknown, so it reads as `$(...)`."""
        self.i += 2
        inner = _Lexer(self.s)
        inner.i = self.i
        out += ["(", *inner.parse(")"), ")"]
        self.i = inner.i
        return "$(...)"

    def _word(self, out: list) -> str:
        s, buf = self.s, []
        while self.i < len(s):
            c = s[self.i]
            if c == "'":
                end = s.find("'", self.i + 1)
                end = len(s) if end < 0 else end
                buf.append(s[self.i + 1:end])
                self.i = end + 1
            elif c == '"':
                self.i += 1
                while self.i < len(s) and s[self.i] != '"':
                    if s[self.i] == "\\" and s[self.i + 1:self.i + 2] in ('"', "\\", "$", "`", "\n"):
                        buf.append(s[self.i + 1])
                        self.i += 2
                    elif s.startswith("$(", self.i):
                        buf.append(self._substitution(out))
                    else:
                        buf.append(s[self.i])
                        self.i += 1
                self.i += 1
            elif c == "\\" and self.i + 1 < len(s):
                if s[self.i + 1] != "\n":
                    buf.append(s[self.i + 1])
                self.i += 2
            elif s.startswith("$(", self.i):
                buf.append(self._substitution(out))
            elif s.startswith(("<project>", "<plugin>"), self.i):
                end = s.index(">", self.i) + 1     # the scrubbed roots, unquoted
                buf.append(s[self.i:end])
                self.i = end
            elif c in " \t\n;&|()<>":
                break
            else:
                buf.append(c)
                self.i += 1
        return "".join(buf)


# ---------------------------------------------------------------- inline scripts

_WRITE_MODE = re.compile(r"[wax+]")


def _call_name(node: ast.Call) -> str:
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _strings(node, env: dict[str, set[str]]) -> set[str]:
    """Every string `node` may stand for as a path; empty if unknown."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.Name):
        return env.get(node.id, set())
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return set().union(*(_strings(e, env) for e in node.elts)) if node.elts else set()
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return {posixpath.join(a, b) for a in _strings(node.left, env) for b in _strings(node.right, env)}
    if isinstance(node, ast.Call) and _call_name(node) in ("Path", "PurePath", "join", "str") and node.args:
        acc = _strings(node.args[0], env)
        for arg in node.args[1:]:
            acc = {posixpath.join(a, b) for a in acc for b in _strings(arg, env)}
        return acc
    return set()


def _python_writes(code: str) -> tuple[set[str], list[str]]:
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return set(), ["a python script that does not parse"]
    nodes = list(ast.walk(tree))
    params = {f.name: [a.arg for a in f.args.args] for f in nodes if isinstance(f, ast.FunctionDef)}
    env: dict[str, set[str]] = {}
    for _ in range(3):    # assignments, loops and arguments may feed one another
        for n in nodes:
            pairs = []
            if isinstance(n, ast.Assign):
                pairs = [(t, n.value) for t in n.targets]
            elif isinstance(n, (ast.For, ast.comprehension)):
                pairs = [(n.target, n.iter)]
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in params:
                pairs = [(ast.Name(p), a) for p, a in zip(params[n.func.id], n.args)]
            for target, value in pairs:
                if isinstance(target, ast.Name):
                    env.setdefault(target.id, set()).update(_strings(value, env))
    found, unresolved = set(), []
    for n in nodes:
        if not isinstance(n, ast.Call):
            continue
        name, target = _call_name(n), None
        method = isinstance(n.func, ast.Attribute)
        if name in ("write_text", "write_bytes") and method:
            target = n.func.value
        elif name == "open":
            on_path = method and not (isinstance(n.func.value, ast.Name) and n.func.value.id in ("io", "codecs"))
            at = 0 if on_path else 1
            mode = next((k.value for k in n.keywords if k.arg == "mode"),
                        n.args[at] if len(n.args) > at else None)
            if isinstance(mode, ast.Constant) and _WRITE_MODE.search(str(mode.value)):
                target = n.func.value if on_path else n.args[0]
        elif name in ("copy", "copyfile", "copy2", "move") and len(n.args) == 2 and method:
            target = n.args[1]
        if target is not None:
            paths = _strings(target, env)
            found |= paths
            if not paths:
                unresolved.append(ast.unparse(target))
    return found, unresolved


_JS_WRITE = re.compile(r"(?:writeFile|appendFile)(?:Sync)?\(\s*([^,\s)]+)")
_JS_CONST = re.compile(r"(?:const|let|var)\s+(\w+)\s*=\s*(['\"`])([^'\"`]+)\2")


def _node_writes(code: str) -> tuple[set[str], list[str]]:
    env = {m.group(1): m.group(3) for m in _JS_CONST.finditer(code)}
    found, unresolved = set(), []
    for m in _JS_WRITE.finditer(code):
        arg = m.group(1)
        if arg[0] in "'\"`":
            found.add(arg.strip("'\"`"))
        elif arg in env:
            found.add(env[arg])
        else:
            unresolved.append(arg)
    return found, unresolved


# ---------------------------------------------------------------- commands

def _operands(args: list[str]) -> list[str]:
    return [a for a in args if not a.startswith("-")]


def _in_place_files(args: list[str]) -> list[str]:
    """Files of `sed -i` / `perl -i`: the operands, minus the script when it is not in -e."""
    if not any(re.match(r"^-[A-Za-z]*i", a) or a.startswith("--in-place") for a in args):
        return []
    files, has_script, skip = [], False, False
    for a in args:
        if skip:
            skip = False
        elif re.match(r"^-[A-Za-z]*[ef]$", a) or a in ("--expression", "--file"):
            has_script = skip = True
        elif a.startswith("--expression="):
            has_script = True
        elif not a.startswith("-"):
            files.append(a)
    return files if has_script else files[1:]


def _patch_files(body: str) -> list[str]:
    return [m.group(1) for m in re.finditer(r"^\+\+\+ (?:b/)?([^\t\n]+)", body, re.M)
            if m.group(1) != "/dev/null"]


def _command_writes(cmd: _Command) -> tuple[list[str], list[str]]:
    words = list(cmd.words)
    while words and (_ASSIGN.match(words[0]) or words[0] in ("then", "do", "else", "{", "!", "time", "env")):
        words.pop(0)
    files, unresolved = list(cmd.targets), []
    if words:
        name, args = posixpath.basename(words[0].replace("\\", "/")), words[1:]
        if name == "git" and args[:1] == ["mv"]:
            name, args = "mv", args[1:]
        if name in ("tee", "touch"):
            files += _operands(args)
        elif name in ("sed", "perl"):
            files += _in_place_files(args)
        elif name in ("cp", "mv"):
            ops = _operands(args)
            if len(ops) >= 2:
                dest = ops[-1]
                files += ([posixpath.join(dest, posixpath.basename(o)) for o in ops[:-1]]
                          if dest.endswith("/") or len(ops) > 2 else [dest])
        elif name == "patch" or (name == "git" and args[:1] == ["apply"]):
            for body in cmd.bodies:
                files += _patch_files(body)
        elif _PY.match(name) or _NODE.match(name):
            read = _python_writes if _PY.match(name) else _node_writes
            flags = ("-c",) if _PY.match(name) else ("-e", "--eval")
            scripts = [args[k + 1] for k, a in enumerate(args[:-1]) if a in flags] or cmd.bodies
            for code in scripts:
                found, missed = read(code)
                files += sorted(found)
                unresolved += missed
    return files, unresolved


def shell_writes(command: str, cwd: str) -> tuple[list[str], list[str], str]:
    """(paths written, unresolved targets, working directory afterwards). Paths are
    joined to `cwd` but not otherwise interpreted: the caller decides what is inside."""
    files, unresolved, stack = [], [], []
    for item in _Lexer(command).parse():
        if item == "(":
            stack.append(cwd)
        elif item == ")":
            cwd = stack.pop() if stack else cwd
        else:
            found, missed = _command_writes(item)
            unresolved += missed
            for f in found:
                if f in _DEVICES:
                    continue
                if "$" in f or "`" in f:
                    unresolved.append(f)
                else:
                    files.append(join(cwd, f))
            if item.words[:1] == ["cd"] and len(item.words) == 2 and "$" not in item.words[1]:
                cwd = join(cwd, item.words[1])
    return files, unresolved, cwd


def is_absolute(path: str) -> bool:
    return path.startswith(("/", "<", "~")) or bool(re.match(r"^[A-Za-z]:/", path))


def join(cwd: str, path: str) -> str:
    path = path.replace("\\", "/")
    return path if is_absolute(path) else posixpath.join(cwd, path)
