"""A small shell reader: enough of Bash and PowerShell to tell a command from its text.

The guard must fire on `git push --force` and stay silent on
`git commit -m "stop using git push --force"`. A regex over the raw string cannot
tell those apart; splitting into simple commands with quoting respected can.

This is a reader, not a shell. It resolves nothing and runs nothing. A variable or
a command substitution becomes a marker inside the word, for the rules to resolve
or to give up on. Input it cannot follow raises, and the guard then stays silent.

Minimum Python is 3.7 (`from __future__ import annotations`).
"""

from __future__ import annotations

import re

# Private-use characters, stripped from the input first, so they cannot be forged.
VAR_OPEN, VAR_CLOSE, SUBST, MKTEMP = "\ue000", "\ue001", "\ue002", "\ue003"
_FORGED = re.compile("[\ue000-\ue003]")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DUP = re.compile(r"&(\d+|-)?")
MAX_DEPTH = 20
MAX_INPUT = 200_000  # characters; a longer command is read up to here


class Command:
    """One simple command. `scope` is '(' or ')' for a subshell boundary, else ''."""

    def __init__(self, scope: str = ""):
        self.words: list[str] = []
        self.redirects: list[tuple[str, str]] = []  # (">" or "<", target)
        self.stdin = ""  # heredoc or here-string text
        self.pipe_from: Command | None = None
        self.subs: list[Command] = []  # what runs inside its $(...), whose output is part of its words
        self.scope = scope
        self.xargs = self.container = False  # set by the rules while unwrapping


def parse(text: str, powershell: bool = False) -> list[Command]:
    reader = _Reader(_FORGED.sub("", text[:MAX_INPUT]), powershell)
    try:
        reader.read(0, "", 0)
    except ValueError:
        if len(text) <= MAX_INPUT:
            raise
        # The cut fell inside a string. What was read before it is still worth judging.
    return reader.out


class _Reader:
    def __init__(self, text: str, powershell: bool):
        self.t = text
        self.ps = powershell
        self.escape = "`" if powershell else "\\"
        self.out: list[Command] = []
        self.subs: list[Command] = []  # substitutions read since the current command began

    def nested(self, i: int, stop: str, depth: int) -> tuple[str, int]:
        """Read a command substitution; its commands are emitted in their own scope."""
        first, outer, self.subs = len(self.out), self.subs, []
        self.out.append(Command("("))
        i = self.read(i, stop, depth + 1)
        self.subs = outer + [c for c in self.out[first:] if not c.scope]
        inner = [c for c in self.out[first:] if c.words]
        self.out.append(Command(")"))
        made_temp = len(inner) == 1 and inner[0].words[0] == "mktemp"
        return (MKTEMP if made_temp else SUBST), i

    def dollar(self, i: int, depth: int, quoted: bool = False) -> tuple[str, int]:
        """self.t[i] is '$'. Returns the marker (or a literal) and the next index."""
        t = self.t
        if t.startswith("$((", i):
            end = t.find("))", i)
            if end < 0:
                raise ValueError("unterminated arithmetic")
            return SUBST, end + 2
        if t.startswith("$(", i):
            return self.nested(i + 2, ")", depth)
        if t.startswith("${", i):
            end = self.closing_brace(i + 2, quoted)
            name = t[i + 2:end]
            if name.lower().startswith("env:"):
                name = name[4:]
            m = _NAME.match(name)
            # ${VAR} is resolvable; ${VAR%x}, ${#VAR} and the rest are not.
            if m and (m.end() == len(name) or name[m.end():].startswith((":-", ":?"))):
                return VAR_OPEN + m.group(0) + VAR_CLOSE, end + 1
            return SUBST, end + 1
        if self.ps and t[i + 1:i + 5].lower() == "env:":
            m = _NAME.match(t, i + 5)
            if m:
                return VAR_OPEN + m.group(0) + VAR_CLOSE, m.end()
        m = _NAME.match(t, i + 1)
        if m:
            return VAR_OPEN + m.group(0) + VAR_CLOSE, m.end()
        if i + 1 < len(t) and t[i + 1] in "0123456789@*#?!$":
            return SUBST, i + 2
        return "$", i + 1

    def closing_brace(self, i: int, quoted: bool) -> int:
        """Index of the } that ends a ${...}, past nested braces, and past quotes outside a string."""
        t, open_braces = self.t, 1
        while i < len(t):
            c = t[i]
            if c == self.escape:
                i += 1
            elif c in "'\"" and not quoted:
                end = t.find(c, i + 1)
                if end < 0:
                    break
                i = end
            elif c == "{":
                open_braces += 1
            elif c == "}":
                open_braces -= 1
                if not open_braces:
                    return i
            i += 1
        raise ValueError("unterminated ${")

    def double_quoted(self, i: int, depth: int) -> tuple[str, int]:
        """i is just past the opening quote."""
        t, buf = self.t, []
        while i < len(t):
            c = t[i]
            if c == '"':
                if self.ps and t[i + 1:i + 2] == '"':
                    buf.append('"')
                    i += 2
                    continue
                return "".join(buf), i + 1
            if c == self.escape and i + 1 < len(t):
                nxt = t[i + 1]
                if self.ps or nxt in '"\\$`':
                    buf.append(nxt)
                elif nxt != "\n":
                    buf.append(c + nxt)
                i += 2
            elif c == "$":
                piece, i = self.dollar(i, depth, quoted=True)
                buf.append(piece)
            elif c == "`":
                piece, i = self.nested(i + 1, "`", depth)
                buf.append(piece)
            else:
                buf.append(c)
                i += 1
        raise ValueError("unterminated double quote")

    def single_quoted(self, i: int, ansi: bool = False) -> tuple[str, int]:
        t, buf = self.t, []
        while i < len(t):
            c = t[i]
            if ansi and c == "\\" and i + 1 < len(t):
                buf.append({"n": "\n", "t": "\t"}.get(t[i + 1], t[i + 1]))
                i += 2
            elif c == "'":
                if self.ps and t[i + 1:i + 2] == "'":
                    buf.append("'")
                    i += 2
                    continue
                return "".join(buf), i + 1
            else:
                buf.append(c)
                i += 1
        raise ValueError("unterminated single quote")

    def heredoc(self, i: int, delim: str, strip_tabs: bool) -> tuple[str, int]:
        lines = []
        while i < len(self.t):
            end = self.t.find("\n", i)
            end = len(self.t) if end < 0 else end
            line = self.t[i:end].rstrip("\r")
            i = end + 1
            if (line.lstrip("\t") if strip_tabs else line) == delim:
                return "\n".join(lines), min(i, len(self.t))
            lines.append(line)
        return "\n".join(lines), len(self.t)  # bash also ends it at the end of the input

    def read(self, i: int, stop: str, depth: int) -> int:  # one state machine, on purpose
        if depth > MAX_DEPTH:
            raise ValueError("nested too deeply")
        t = self.t
        cmd = Command()
        buf: list[str] | None = None
        pending = ""  # what the next finished word is: a redirect operator, "<<", "<<-" or "<<<"
        docs: list[tuple[Command, str, bool]] = []
        opened = 0

        def put(piece: str) -> None:
            nonlocal buf
            if buf is None:
                buf = []
            buf.append(piece)

        def end_word() -> None:
            nonlocal buf, pending
            if buf is None:
                return
            word, buf = "".join(buf), None
            if pending in ("<<", "<<-"):
                docs.append((cmd, word, pending == "<<-"))
            elif pending == "<<<":
                cmd.stdin += word
            elif pending:
                cmd.redirects.append((pending, word))
            else:
                cmd.words.append(word)
            pending = ""

        def end_command(pipe: bool = False) -> None:
            nonlocal cmd, pending
            end_word()
            pending = ""
            done = cmd
            done.subs, self.subs = self.subs, []
            if done.words or done.redirects:
                self.out.append(done)
            cmd = Command()
            if pipe:
                cmd.pipe_from = done

        while i < len(t):
            c = t[i]
            if stop and c == stop and not opened:
                end_command()
                return i + 1
            if c == self.escape and i + 1 < len(t):
                step = 3 if t.startswith("\r\n", i + 1) else 2
                if t[i + 1] not in "\r\n":
                    put(t[i + 1])
                i += step
            elif self.ps and t.startswith(("@'", '@"'), i) and t[i + 2:i + 3] in ("\n", "\r"):
                end = t.find("\n" + t[i + 1] + "@", i)
                if end < 0:
                    raise ValueError("unterminated here-string")
                put(t[i + 2:end].lstrip("\r\n"))
                i = end + 3
            elif c == "'":
                piece, i = self.single_quoted(i + 1)
                put(piece)
            elif c == '"':
                piece, i = self.double_quoted(i + 1, depth)
                put(piece)
            elif not self.ps and t.startswith("$'", i):
                piece, i = self.single_quoted(i + 2, ansi=True)
                put(piece)
            elif c == "$":
                piece, i = self.dollar(i, depth)
                put(piece)
            elif c == "`" and not self.ps:
                piece, i = self.nested(i + 1, "`", depth)
                put(piece)
            elif self.ps and t.startswith("<#", i):  # block comment
                end = t.find("#>", i)
                i = len(t) if end < 0 else end + 2
            elif c == "#" and buf is None:
                end = t.find("\n", i)
                i = len(t) if end < 0 else end
            elif c == "\n":
                end_command()
                i += 1
                for target, delim, strip_tabs in docs:
                    body, i = self.heredoc(i, delim, strip_tabs)
                    target.stdin += body
                docs = []
            elif c in " \t\r":
                end_word()
                i += 1
            elif c in "<>" and t[i + 1:i + 2] == "(" and not self.ps:
                piece, i = self.nested(i + 2, ")", depth)
                put(piece)
            elif c in "<>" or (c == "&" and t[i + 1:i + 2] == ">"):
                if buf is not None and "".join(buf).isdigit():
                    buf = None  # the file descriptor in `2>x`
                end_word()
                if c == "&":
                    i += 1
                    c = ">"
                if c == "<":
                    op = next(o for o in ("<<<", "<<-", "<<", "<") if t.startswith(o, i))
                    i += len(op)
                else:
                    op = ">"
                    i += 2 if t[i + 1:i + 2] in (">", "|") else 1
                if op in ("<", ">") and t[i:i + 1] == "&":  # 2>&1, >&-
                    m = _DUP.match(t, i)
                    i = m.end()
                    if not m.group(1):
                        pending = op  # `>& file`
                else:
                    pending = op
            elif c == "|":
                double = t[i + 1:i + 2] == "|"
                end_command(pipe=not double)
                i += 2 if double or t[i + 1:i + 2] == "&" else 1
            elif c in ";&":
                end_command()
                i += 1
            elif c == "(":
                end_command()
                self.out.append(Command("("))
                opened += 1
                i += 1
            elif c == ")":
                end_command()
                if opened:
                    self.out.append(Command(")"))
                    opened -= 1
                i += 1
            elif self.ps and c == "{":
                # A script block runs its own commands, fed by the same pipeline, and is
                # still an argument of the command it belongs to.
                first, start = len(self.out), i
                self.out.append(Command("("))
                i = self.read(i + 1, "}", depth + 1)
                for inner in self.out[first + 1:]:
                    if inner.pipe_from is None:
                        inner.pipe_from = cmd.pipe_from
                self.out.append(Command(")"))
                put(t[start:i])
            elif self.ps and c == "}":
                end_command()
                i += 1
            else:
                put(c)
                i += 1
        if stop:
            raise ValueError("unterminated substitution")
        end_command()
        return i
