"""Plain-English translator for Bash shell scripts.

Bash is not brace-structured, so this module has its own structure walker:
a small stack tracks ``if``/``then``/``elif``/``else``/``fi``,
``for``/``while``/``until`` … ``do`` … ``done``, ``case`` … ``esac``,
function bodies (both ``name() {`` and ``function name {`` forms) and bare
``{ … }`` command groups. Each physical line is first cut into statements at
top-level ``;`` marks, so one-line forms like ``if [ -f x ]; then echo hi; fi``
land at the right depths. Every unrecognized statement falls back to quoting
the code verbatim — :meth:`translate` never raises.
"""

from __future__ import annotations

import re

from ..core import Explanation, Translator, quote, register

# ---------------------------------------------------------------------------
# low-level text helpers
# ---------------------------------------------------------------------------

_IDENT = r"[A-Za-z_]\w*"
_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")

# what a backslash escape actually puts on the screen
_ESCAPE_TEXT = {"n": " ", "t": " ", "r": "", "a": "", "0": "", "e": ""}


def _mask(line: str) -> str:
    """Length-preserving mask: the contents of '…', "…" and `…` become '~'
    so keywords, semicolons and comment marks inside text never confuse the
    structural parsing. The quote characters themselves are kept."""
    out: list[str] = []
    state = ""  # "", "'", '"' or "`"
    i = 0
    while i < len(line):
        ch = line[i]
        if state == "'":
            # single quotes: no escapes at all in shell
            if ch == "'":
                state = ""
                out.append(ch)
            else:
                out.append("~")
            i += 1
            continue
        if state:
            if ch == "\\" and i + 1 < len(line):
                out.append("~~")
                i += 2
                continue
            if ch == state:
                state = ""
                out.append(ch)
            else:
                out.append("~")
            i += 1
            continue
        if ch == "\\" and i + 1 < len(line):
            out.append("~~")
            i += 2
            continue
        if ch in "'\"`":
            state = ch
        out.append(ch)
        i += 1
    return "".join(out)


def _scan(masked: str):
    """Yield (position, char) for characters outside any ( … ) nesting.

    The input must already be string-masked. Only parentheses count as
    nesting: they protect $( … ) substitutions and $(( … )) arithmetic."""
    depth = 0
    for i, ch in enumerate(masked):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
        elif depth == 0:
            yield i, ch


def _find_top(text: str, token: str) -> int:
    """Position of the first top-level occurrence of ``token``, or -1."""
    masked = _mask(text)
    for i, ch in _scan(masked):
        if ch == token[0] and masked[i : i + len(token)] == token:
            return i
    return -1


def _split_words(text: str) -> list[str]:
    """Split a command into words, keeping quoted pieces whole."""
    words: list[str] = []
    buf = ""
    state = ""
    i = 0
    while i < len(text):
        ch = text[i]
        if state == "'":
            buf += ch
            if ch == "'":
                state = ""
            i += 1
            continue
        if state:
            if ch == "\\" and i + 1 < len(text):
                buf += text[i : i + 2]
                i += 2
                continue
            buf += ch
            if ch == state:
                state = ""
            i += 1
            continue
        if ch == "\\" and i + 1 < len(text):
            buf += text[i : i + 2]
            i += 2
            continue
        if ch in "'\"`":
            state = ch
            buf += ch
            i += 1
            continue
        if ch == "(":
            # keep $( … ) and ( … ) groups glued to the current word
            depth = 1
            buf += ch
            i += 1
            while i < len(text) and depth:
                buf += text[i]
                if text[i] == "(":
                    depth += 1
                elif text[i] == ")":
                    depth -= 1
                i += 1
            continue
        if ch.isspace():
            if buf:
                words.append(buf)
                buf = ""
            i += 1
            continue
        buf += ch
        i += 1
    if buf:
        words.append(buf)
    return words


def _tidy_text(text: str) -> str:
    """Tidy a piece of text for quoting back at the reader: a `\\n` stands for
    the line break it produces, and the gap a trailing line break leaves is
    dropped. Spacing *inside* the text is the program's own — a run of spaces
    is there because the programmer put it there — so it is left alone.
    """
    return text.replace("\\n", " ").rstrip()


def _strip_comment(line: str):
    """Split a line into (code, comment). A '#' starts a comment only when it
    begins the line or follows whitespace, and is not part of $# or ${#…}."""
    masked = _mask(line)
    for i, ch in _scan(masked):
        if ch != "#":
            continue
        prev = masked[i - 1] if i else " "
        if prev.isspace() or prev == ";":
            return line[:i].rstrip(), line[i + 1 :].strip()
    return line, None


def _split_statements(code: str) -> list[str]:
    """Cut a line into statements at top-level ';' marks. A ';;' (which ends
    a case arm) is returned as its own ';;' token."""
    masked = _mask(code)
    parts: list[str] = []
    start = 0
    positions = dict(_scan(masked))
    i = 0
    while i < len(masked):
        if i in positions and masked[i] == ";":
            if masked[i : i + 2] == ";;":
                piece = code[start:i].strip()
                if piece:
                    parts.append(piece)
                parts.append(";;")
                start = i + 2
                i += 2
                continue
            piece = code[start:i].strip()
            if piece:
                parts.append(piece)
            start = i + 1
        i += 1
    tail = code[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _split_chain(code: str, ops: tuple[str, ...]):
    """Split on top-level two-character operators like && and ||, returning
    [first, (op, part), (op, part), …]. Single '|' is matched only when the
    next character is not another '|'."""
    masked = _mask(code)
    positions = {i for i, _ in _scan(masked)}
    result: list = []
    start = 0
    i = 0
    while i < len(masked):
        if i in positions:
            for op in ops:
                if masked[i : i + len(op)] == op:
                    if op == "|" and masked[i + 1 : i + 2] == "|":
                        break
                    if op == "|" and i and masked[i - 1] == "|":
                        break
                    piece = code[start:i].strip()
                    result.append(piece if not result else (last_op, piece))  # noqa: F821
                    last_op = op
                    start = i + len(op)
                    i += len(op) - 1
                    break
        i += 1
    tail = code[start:].strip()
    if not result:
        return [code.strip()]
    result.append((last_op, tail))
    return result


def _join(items) -> str:
    """Join phrases like a human: 'a', 'a and b', 'a, b and c'."""
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _join_or(items) -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " or " + items[-1]


def _lower(sentence: str) -> str:
    """Lowercase a sentence's first letter so it can join a larger one."""
    sentence = sentence.strip().rstrip(".")
    return sentence[0].lower() + sentence[1:] if sentence else sentence


# ---------------------------------------------------------------------------
# vocabulary
# ---------------------------------------------------------------------------

_ORDINALS = {
    "1": "first", "2": "second", "3": "third", "4": "fourth", "5": "fifth",
    "6": "sixth", "7": "seventh", "8": "eighth", "9": "ninth",
}

# Built-in names whose meaning a reader would not guess.
_NAMED_VARS = {
    "HOME": "the current person's home folder",
    "USER": "the name of the person logged in",
    "PWD": "the folder the script is currently working in",
    "OLDPWD": "the folder the script was in before",
    "HOSTNAME": "this computer's name",
    "RANDOM": "a freshly picked random number",
    "SECONDS": "how many seconds the script has been running",
    "PATH": "the list of places the computer looks for programs",
    "IFS": "the characters used to split text into pieces",
    "LINENO": "the current line number in this script",
}

_FILE_TESTS = {
    "f": "there is a file {0}",
    "d": "there is a folder {0}",
    "e": "there is a file or folder {0}",
    "s": "there is a file {0} and it is not empty",
    "r": "there is a file {0} that can be read",
    "w": "there is a file {0} that can be changed",
    "x": "there is a file {0} that can be run as a program",
    "L": "there is a shortcut (link) {0}",
    "h": "there is a shortcut (link) {0}",
    "p": "there is a named pipe {0}",
}

_NUM_COMPARES = {
    "eq": "is equal to",
    "ne": "is not",
    "lt": "is less than",
    "le": "is at most",
    "gt": "is more than",
    "ge": "is at least",
}

_ARITH_COMPARES = {
    "==": "is equal to",
    "!=": "is not",
    ">=": "is at least",
    "<=": "is at most",
    ">": "is more than",
    "<": "is less than",
}

# date +FORMAT pieces, in plain words
_DATE_HINTS = (
    ("%Y-%m-%d_%H-%M-%S", "year-month-day_hour-minute-second"),
    ("%Y-%m-%d-%H%M", "year-month-day-time"),
    ("%Y-%m-%d", "year-month-day"),
    ("%Y%m%d", "yearmonthday, with no separators"),
    ("%d/%m/%Y", "day/month/year"),
    ("%m/%d/%Y", "month/day/year"),
    ("%H:%M:%S", "hours:minutes:seconds"),
    ("%H:%M", "hours:minutes"),
    ("%s", "the number of seconds since 1970"),
)

_SET_FLAGS = {
    "e": "stop the whole script the moment any step fails",
    "u": "treat using a value that was never created as an error",
    "x": "show each command on the screen just before running it",
    "pipefail": "count a chained command as failed if any link in it fails",
}


# ---------------------------------------------------------------------------
# the translator
# ---------------------------------------------------------------------------

@register
class BashTranslator(Translator):
    name = "bash"
    display_name = "Bash"
    aliases = ("sh", "shell", "zsh")
    extensions = (".sh", ".bash")
    signature_patterns = (
        r"^#!\s*/(?:usr/)?bin/(?:env\s+)?(?:ba|z|da)?sh\b",  # shebang
        r"^\s*fi\s*$",                                       # closers on own lines
        r"^\s*done\s*$",
        r"^\s*esac\s*$",
        r";\s*then\b",
        r"^\s*then\s*$",
        r";\s*do\b",
        r"^\s*do\s*$",
        r"^\s*elif\s+\[",
        r"\[\[\s+[^\]]*\]\]",                                # [[ … ]] tests
        r"\$\(\(",                                            # $(( arithmetic ))
        r"\$\{\w+\}",                                         # ${var}
        r"\$\{[#!]?\w+[:%#/^,@\[]",                           # fancier ${…} forms
        r"\becho\s+[\"'$-]",                                  # echo "…" / echo $x
        r"^\s*(?:local|export|readonly)\s+\w+",
        r"^\s*\w+\(\)\s*\{",                                  # name() {
        r"^\s*function\s+\w+",
        r"\$\(\s*\w+",                                        # $(command …)
        r'"\$[@*{\w]',                                        # "$var" / "$@"
        r"\$[?#@*]",                                          # $? $# $@ $*
        r"(?:^|\s)2>&1\b|>\s*/dev/null\b",
        r"^\s*case\s+\S+\s+in\s*$",
        r"\bgetopts\s+[\"']?\w+",
    )

    def translate(self, code) -> Explanation:
        exp = self.new_explanation()
        try:
            text = code if isinstance(code, str) else str(code)
        except Exception:  # pragma: no cover - defensive
            return exp
        walker = _Walker(exp)
        walker.lines = text.splitlines()
        # cheap check first: without a closing `done` that pipes or redirects
        # the whole loop onwards there is nothing to look ahead for
        walker.has_diverted_closer = bool(
            re.search(r"(?:\b(?:done|fi|esac)\b|\})[^\n]*[|>]", text)
        )
        try:
            for pos, raw in enumerate(walker.lines):
                walker.index = pos
                try:
                    walker.feed(raw)
                except Exception:
                    stripped = raw.strip()
                    walker.pending = ""
                    walker._note = ""
                    if stripped:
                        exp.add(walker.depth, f"Run this instruction: `{stripped}`")
        except Exception:  # pragma: no cover - defensive
            pass
        return exp


class _Walker:
    """Consumes script lines one at a time, tracking nesting with a stack."""

    def __init__(self, exp: Explanation):
        self.exp = exp
        self.stack: list[tuple[str, object]] = []  # (kind, data)
        self.known: set[str] = set()   # value names already introduced
        self.ints: set[str] = set()    # names declared as whole numbers (-i)
        self.assoc: set[str] = set()   # names declared as lookup tables (-A)
        self.funcs: set[str] = set()   # function names already defined
        self.heredoc: str | None = None  # closing word of an open <<WORD block
        self.pending = ""              # joined text of a line ending in '\'
        self.seen_shebang = False
        self._note = ""                # comment waiting to ride along
        self._swallow_brace = False    # a '{' belonging to a function header
        self._pipe_head = False        # this command is feeding a `|`, not the screen
        # where this one command's normal output is being sent, if not the
        # screen: (mode, file description, complaints too) — see _sink_sentence
        self._sink: tuple[str, str, bool] | None = None
        self._sink_used = False        # did the sentence already say where it goes?
        # blocks we are inside whose whole output is redirected away from the
        # screen, innermost last: (stack depth, reason)
        self._out_blocks: list[tuple[int, str]] = []
        self.lines: list[str] = []     # the whole script, for looking ahead
        self.index = 0                 # which of those lines we are on
        self.has_diverted_closer = False   # any closer with a `|` or a `>` ?
        self._look_budget = 20_000     # total look-ahead work allowed

    @property
    def depth(self) -> int:
        return len(self.stack)

    def _in_func(self) -> bool:
        return any(kind == "func" for kind, _ in self.stack)

    @property
    def _out_mode(self) -> str:
        """Where this command's normal output lands: ``"screen"``, ``"pipe"``
        (handed straight to another command) or ``"sink"`` (a file, or thrown
        away). A `|`, a `>` on the command, or a `>` / `|` written on the
        enclosing block's closing line all take it off the screen."""
        if self._sink is not None:
            return "sink"
        if self._pipe_head:
            return "pipe"
        if self._out_blocks:
            return "pipe" if self._out_blocks[-1][1] == "pipe" else "sink"
        return "screen"

    @property
    def _to_screen(self) -> bool:
        """True only when this command's normal output really does show up on
        the screen."""
        return self._out_mode == "screen"

    def _emit(self, what: str, tail: str = "") -> str:
        """Sentence for a command that prints ``what``.

        Where the text ends up comes first, because a reader who stops after
        the opening words must not be left with the wrong idea. On the left of
        a pipe, or with the output redirected, nothing reaches the screen.
        """
        if self._sink is not None:
            return self._sink_sentence(what, tail)
        if self._pipe_head:
            return f"Take {what}{tail}"
        if self._out_blocks:
            if self._out_blocks[-1][1] == "pipe":
                return (
                    f"Hand {what} on to the next command instead of the "
                    f"screen{tail}"
                )
            return f"Send {what} out, but not to the screen{tail}"
        return f"Display {what} on the screen{tail}"

    def _sink_sentence(self, what: str, tail: str = "") -> str:
        """Sentence for a command whose own output is redirected: it opens with
        the file (or the wastebasket), never with the screen."""
        self._sink_used = True
        mode, pd, both = self._sink or ("null", "", False)
        extra = ", complaints and all," if both else ""
        if mode == "append":
            return f"Add {what}{extra} onto the end of the file {pd}{tail}"
        if mode == "write":
            return (
                f"Write {what}{extra} into the file {pd} (replacing anything "
                f"already there){tail}"
            )
        return f"Throw {what}{extra} away instead of showing it{tail}"

    def _out_clause(self, sink: tuple[str, str, bool]) -> str:
        """Trailing clause for a redirection the sentence never mentioned —
        used when the sentence did not claim the screen in the first place."""
        mode, pd, both = sink
        what = (
            "everything it prints (complaints included)"
            if both
            else "whatever it prints"
        )
        if mode == "null":
            hidden = (
                "any messages or complaints it prints"
                if both
                else "whatever it prints"
            )
            return f", hiding {hidden}"
        if mode == "append":
            return f", adding {what} onto the end of the file {pd}"
        return (
            f", saving {what} into the file {pd} "
            "(replacing anything already there)"
        )

    def _declare_local(self, name: str) -> None:
        """Record a name as belonging to the function currently being read, so
        it stops counting as 'already known' once that function ends."""
        for kind, data in reversed(self.stack):
            if kind == "func" and isinstance(data, dict):
                if name not in self.known:
                    data["locals"].add(name)
                break
        self.known.add(name)

    def _end_func(self, data: object) -> None:
        """Forget the names that only existed inside a function body."""
        if isinstance(data, dict):
            gone = data.get("locals") or set()
            self.known -= gone
            self.ints -= gone
            self.assoc -= gone

    def _add(self, depth: int, text: str) -> None:
        if self._note:
            text = text.rstrip() + self._note
            self._note = ""
        self.exp.add(depth, text)

    # ------------------------------------------------------------------
    # one physical line at a time
    # ------------------------------------------------------------------

    def feed(self, raw: str) -> None:
        line = raw.rstrip("\n")
        if self.heredoc is not None:
            # inside a << WORD … WORD text block: the lines are prose, not code
            if line.strip() == self.heredoc:
                self.heredoc = None
            return
        stripped = line.strip()
        if self.pending:
            stripped = (self.pending + " " + stripped).strip()
            self.pending = ""
        if not stripped:
            return
        if stripped.endswith("\\") and not stripped.endswith("\\\\"):
            self.pending = stripped[:-1].strip()
            return
        if stripped.startswith("#!") and not self.seen_shebang:
            self.seen_shebang = True
            prog = stripped[2:].strip()
            self._add(
                self.depth,
                f"The first line, `{stripped}`, is a note to the computer, "
                f"not to a person: it says this file's instructions should be "
                f"carried out by the program {quote(prog)} — the shell.",
            )
            return
        self.seen_shebang = True
        code, comment = _strip_comment(stripped)
        code = code.strip()
        if comment is not None and not code:
            self._add(self.depth, f'Note from the programmer: "{comment}"')
            return
        if not code:
            return
        self._note = f' (the programmer notes: "{comment}")' if comment else ""
        for token in _split_statements(code):
            self._token(token)
        self._note = ""

    # ------------------------------------------------------------------
    # one statement token at a time
    # ------------------------------------------------------------------

    def _token(self, tok: str) -> None:
        tok = tok.strip()
        if not tok:
            return
        self._prune_out_blocks()   # anything closed since the last statement
        if tok == ";;" or tok == ";&" or tok == ";;&":
            if self.stack and self.stack[-1][0] == "casearm":
                self.stack.pop()
            return
        masked = _mask(tok)

        # ---- arms of an open case … esac -------------------------------
        if self.stack and self.stack[-1][0] in ("case", "casearm"):
            if not re.match(r"^esac\b", masked):
                m = re.match(r"^\(?\s*([^()]*?)\s*\)\s*(.*)$", masked)
                if m:
                    if self.stack[-1][0] == "casearm":
                        self.stack.pop()
                    pattern = tok[m.start(1) : m.end(1)]
                    rest = tok[m.start(2) :].strip()
                    self._add(self.depth, self._case_arm(pattern))
                    self.stack.append(("casearm", None))
                    if rest:
                        self._token(rest)
                    return

        # ---- block glue and closers ------------------------------------
        if masked in ("then", "do", "in"):
            return
        m = re.match(r"^(then|do)\s+(.+)$", masked)
        if m and not masked.startswith("done"):
            self._token(tok[m.start(2) :])
            return
        m = re.match(r"^fi\b\s*(.*)$", masked)
        if m:
            if self.stack and self.stack[-1][0] == "if":
                self.stack.pop()
            self._close_extras(tok[m.start(1) :].strip())
            return
        m = re.match(r"^done\b\s*(.*)$", masked)
        if m:
            data = None
            if self.stack and self.stack[-1][0] in ("for", "while", "until"):
                data = self.stack.pop()[1]
            rest = tok[m.start(1) :].strip()
            rm = re.match(r"^<(?!<)\s*(\S+)\s*", rest) if rest else None
            if rm and isinstance(data, tuple) and data[0] == "read":
                # `done < file`: the loop reads that file, not the incoming
                # text — go back and correct the loop's opening sentence.
                idx = data[1]
                depth, text = self.exp._steps[idx]
                source = f"the file {self._path_desc(rest[rm.start(1) : rm.end(1)])}"
                self.exp._steps[idx] = (
                    depth,
                    text.replace("the incoming text", source, 1),
                )
                rest = rest[rm.end() :].strip()
            self._close_extras(rest)
            return
        m = re.match(r"^esac\b\s*(.*)$", masked)
        if m:
            if self.stack and self.stack[-1][0] == "casearm":
                self.stack.pop()
            if self.stack and self.stack[-1][0] == "case":
                self.stack.pop()
            self._close_extras(tok[m.start(1) :].strip())
            return
        if masked.startswith("}"):
            if self.stack and self.stack[-1][0] in ("func", "group"):
                kind, data = self.stack.pop()
                if kind == "func":
                    self._end_func(data)
            self._close_extras(tok[1:].strip())
            return
        if masked == "{":
            if self._swallow_brace:
                self._swallow_brace = False
                return
            self._add(self.depth, "Do the following steps together, as one group:")
            was = len(self.stack)
            self.stack.append(("group", None))
            self._mark_block_output(tok, was)
            return
        if masked.startswith("{ "):
            if self._swallow_brace:
                self._swallow_brace = False
            else:
                self._add(
                    self.depth, "Do the following steps together, as one group:"
                )
                was = len(self.stack)
                self.stack.append(("group", None))
                self._mark_block_output(tok, was)
            self._token(tok[1:].strip())
            return

        # ---- structure openers -----------------------------------------
        m = re.match(r"^if\s+(.+)$", masked)
        if m:
            was = len(self.stack)
            self._open_if(tok[m.start(1) :], otherwise=False)
            self._mark_block_output(tok, was)
            return
        m = re.match(r"^elif\s+(.+)$", masked)
        if m:
            self._open_if(tok[m.start(1) :], otherwise=True)
            return
        if masked == "else":
            self._add(max(self.depth - 1, 0), "Otherwise, do the following instead:")
            return
        m = re.match(r"^for\s+(.+)$", masked)
        if m:
            was = len(self.stack)
            self._open_for(tok[m.start(1) :])
            self._mark_block_output(tok, was)
            return
        m = re.match(r"^(while|until)\s+(.+)$", masked)
        if m:
            was = len(self.stack)
            self._open_while(m.group(1), tok[m.start(2) :])
            self._mark_block_output(tok, was)
            return
        m = re.match(r"^case\s+(.+?)(?:\s+in)?$", masked)
        if m:
            subject = tok[m.start(1) : m.end(1)]
            self._add(
                self.depth,
                f"Look at {self._operand(subject)} and pick whichever of the "
                "following cases matches it:",
            )
            was = len(self.stack)
            self.stack.append(("case", None))
            self._mark_block_output(tok, was)
            return

        # ---- function definitions --------------------------------------
        m = re.match(r"^(?:function\s+)?([\w.-]+)\s*\(\s*\)\s*(\{)?\s*(.*)$", masked)
        if m and (m.group(2) or not m.group(3)):
            self._open_func(m.group(1), bool(m.group(2)))
            rest = tok[m.start(3) :].strip() if m.group(3) else ""
            if rest:
                self._token(rest)
            return
        m = re.match(r"^function\s+([\w.-]+)\s*(\{)?\s*(.*)$", masked)
        if m:
            self._open_func(m.group(1), bool(m.group(2)))
            rest = tok[m.start(3) :].strip() if m.group(3) else ""
            if rest:
                self._token(rest)
            return

        # ---- ordinary statements ---------------------------------------
        sentence = self._statement(tok)
        self._add(self.depth, sentence)

    # ------------------------------------------------------------------
    # looking ahead to a block's closing line
    # ------------------------------------------------------------------

    def _prune_out_blocks(self) -> None:
        """Forget blocks that have since been closed."""
        while self._out_blocks and self._out_blocks[-1][0] > len(self.stack):
            self._out_blocks.pop()

    def _mark_block_output(self, header: str, was: int) -> None:
        """A block has just been opened. If its closing line hands the whole
        block's output to another command, or sends it to a file, the steps
        inside must not claim they print on the screen — so settle that now,
        before the body is translated."""
        if len(self.stack) <= was or not self.has_diverted_closer:
            return
        reason = self._block_output_elsewhere(header.strip())
        if reason:
            self._out_blocks.append((len(self.stack), reason))

    def _block_output_elsewhere(self, header: str) -> str | None:
        """Find the `done` / `fi` / `esac` that closes the block starting on
        this line and say where it sends the block's output: ``"pipe"``,
        ``"away"``, or None for the screen as usual. None is also the answer
        whenever the closer cannot be found with confidence — a plain sentence
        beats a confident wrong one."""
        opened = 0
        counting = False
        swallow_brace = False
        # a window plus a shared budget: a real block closes within a few dozen
        # lines, and this way a huge file of unclosed block openers cannot turn
        # the look-ahead into a crawl
        for offset, raw in enumerate(self.lines[self.index : self.index + 200]):
            if self._look_budget <= 0:
                return None
            code, _ = _strip_comment(raw.strip())
            code = code.strip()
            if not code:
                continue
            self._look_budget -= 1
            for piece in _split_statements(code):
                # `do`/`then` glue is not part of the statement it introduces,
                # and the walker strips it too before looking at the statement
                piece = re.sub(r"^(?:then|do|else)\s+", "", piece.strip())
                if not counting:
                    # skip anything sitting before our own header on this same
                    # line; a header split over several lines ends on this one,
                    # so start counting from the next line either way
                    if offset == 0 and piece != header:
                        continue
                    counting = True
                    opened = 1
                    continue
                masked = _mask(piece)
                m = re.match(r"^(?:done|fi|esac)\b\s*(.*)$", masked)
                if m:
                    opened -= 1
                    if opened <= 0:
                        return self._closer_output(piece[m.start(1) :].strip())
                    continue
                if masked.startswith("}"):
                    opened -= 1
                    if opened <= 0:
                        return self._closer_output(piece[1:].strip())
                    continue
                if re.match(r"^(?:if|for|while|until|select|case)\b", masked):
                    opened += 1
                    continue
                # function headers open a body too, and the `{` of a header
                # written Allman-style belongs to it rather than starting a
                # group of its own — the walker treats it the same way
                fm = re.match(
                    r"^(?:function\s+[\w.-]+\s*(?:\(\s*\))?|[\w.-]+\s*\(\s*\))"
                    r"\s*(\{)?",
                    masked,
                )
                if fm:
                    opened += 1
                    swallow_brace = not fm.group(1)
                    continue
                if masked.startswith("{"):
                    if swallow_brace:
                        swallow_brace = False
                    else:
                        opened += 1
                    continue
            if not counting:
                counting = True
                opened = 1
        return None

    def _closer_output(self, rest: str) -> str | None:
        """Read the text written after a closer: does it take the whole block's
        output off the screen, and how?"""
        guard = 0
        while rest and guard < 12:
            guard += 1
            masked = _mask(rest)
            if re.match(r"^\|(?!\|)", masked):
                return "pipe"
            m = re.match(r"^2\s*(?:>>|>)\s*\S+\s*", masked)  # complaints only
            if m:
                rest = rest[m.end() :].strip()
                continue
            m = re.match(r"^(?:2>&1|<(?!<)\s*\S+)\s*", masked)
            if m:
                rest = rest[m.end() :].strip()
                continue
            m = re.match(r"^(?:1|&)?(?:>>|>)\s*(\S+)\s*", masked)
            if m:
                # `>&2` still lands on the screen; anything else does not
                if m.group(1) in ("&1", "&2"):
                    rest = rest[m.end() :].strip()
                    continue
                return "away"
            return None
        return None

    # ------------------------------------------------------------------
    # if / while / for / case headers
    # ------------------------------------------------------------------

    def _open_if(self, cond: str, otherwise: bool) -> None:
        cond = re.sub(r"\s*;?\s*then\s*$", "", cond.strip())
        depth = max(self.depth - 1, 0) if otherwise else self.depth
        phrase = self._cond_phrase(cond)
        if phrase is not None:
            lead = "Otherwise, if" if otherwise else "If"
            self._add(depth, f"{lead} {phrase}, then do the following:")
        else:
            step = _lower(self._statement(cond))
            lead = "Otherwise, try" if otherwise else "Try"
            self._add(
                depth,
                f"{lead} this step: {step}. If it works, do the following:",
            )
        if not otherwise:
            self.stack.append(("if", None))

    def _open_while(self, kw: str, cond: str) -> None:
        cond = re.sub(r"\s*;?\s*do\s*$", "", cond.strip())
        if kw == "while" and cond in ("true", ":", "[ 1 ]", "[[ 1 ]]"):
            self._add(
                self.depth,
                "Repeat the following over and over, without end (until "
                "something inside stops it):",
            )
            self.stack.append(("while", None))
            return
        m = re.match(
            r"^(?:IFS=\S*\s+)?read\s+(?:-r\s+)?(%s(?:\s+%s)*)$" % (_IDENT, _IDENT),
            cond,
        )
        if kw == "while" and m:
            names = m.group(1).split()
            for n in names:
                self.known.add(n)
            if len(names) == 1:
                naming = f"call each line {quote(names[0])}"
            else:
                naming = (
                    "split each line into pieces called "
                    + _join([quote(n) for n in names])
                )
            self._add(
                self.depth,
                f"Read the incoming text one line at a time; {naming} and "
                "do the following:",
            )
            # remember where this sentence landed so a later `done < file`
            # can correct where the lines come from
            self.stack.append(("while", ("read", len(self.exp._steps) - 1)))
            return
        m = re.match(r"^getopts\s+\S+\s+(%s)$" % _IDENT, cond)
        if kw == "while" and m:
            self.known.add(m.group(1))
            self._add(
                self.depth,
                "Go through the dashed options given to the program one at a "
                f"time; store the current option letter in {quote(m.group(1))} "
                "and do the following:",
            )
            self.stack.append(("while", None))
            return
        phrase = self._cond_phrase(cond)
        if phrase is not None:
            if kw == "while":
                self._add(
                    self.depth,
                    f"Keep repeating the following as long as {phrase}:",
                )
            else:
                self._add(self.depth, f"Keep repeating the following until {phrase}:")
        else:
            if kw == "while":
                self._add(
                    self.depth,
                    f"Keep repeating the following as long as this step keeps "
                    f"working: {_lower(self._statement(cond))}:",
                )
            else:
                self._add(
                    self.depth,
                    f"Keep repeating the following until this step works: "
                    f"{_lower(self._statement(cond))}:",
                )
        self.stack.append((kw, None))

    def _open_for(self, rest: str) -> None:
        rest = re.sub(r"\s*;?\s*do\s*$", "", rest.strip())
        # C-style: for ((i=0; i<5; i++))
        m = re.match(r"^\(\(\s*(.*?)\s*\)\)$", rest, re.S)
        if m:
            self._add(self.depth, self._c_style_for(m.group(1)))
            self.stack.append(("for", None))
            return
        m = re.match(r"^(%s)\s+in\s+(.+)$" % _IDENT, rest, re.S)
        if m:
            var, items_src = m.group(1), m.group(2).strip()
            self.known.add(var)
            self._add(self.depth, self._for_in_sentence(var, items_src))
            self.stack.append(("for", None))
            return
        m = re.match(r"^(%s)$" % _IDENT, rest)
        if m:
            self.known.add(m.group(1))
            self._add(
                self.depth,
                f"Go through every input given to the program one at a time; "
                f"call each one {quote(m.group(1))} and do the following:",
            )
            self.stack.append(("for", None))
            return
        self._add(self.depth, f"Repeat the following for `{rest}`:")
        self.stack.append(("for", None))

    def _c_style_for(self, inner: str) -> str:
        parts = [p.strip() for p in inner.split(";")]
        if len(parts) == 3:
            m1 = re.match(r"^(%s)\s*=\s*(-?\d+)$" % _IDENT, parts[0])
            m2 = re.match(r"^(%s)\s*(<|<=)\s*(-?\d+)$" % _IDENT, parts[1])
            simple_post = parts[2].replace(" ", "") in (
                (m1.group(1) + "++") if m1 else "",
                (m1.group(1) + "+=1") if m1 else "",
            )
            if m1 and m2 and m1.group(1) == m2.group(1) and simple_post:
                self.known.add(m1.group(1))
                start, op, end = int(m1.group(2)), m2.group(2), int(m2.group(3))
                count = end - start + (1 if op == "<=" else 0)
                v = quote(m1.group(1))
                if count > 0 and start == 0 and op == "<":
                    return (
                        f"Repeat the following {count} times, counting {v} up "
                        "from 0:"
                    )
                if count > 0:
                    last = end if op == "<=" else end - 1
                    return (
                        f"Repeat the following {count} times, counting {v} "
                        f"from {start} up to {last}:"
                    )
        return f"Repeat the following (controlled by `(({inner}))`):"

    def _for_in_sentence(self, var: str, items_src: str) -> str:
        v = quote(var)
        if items_src in ('"$@"', "$@", '"$*"', "$*"):
            whose = "these instructions" if self._in_func() else "the program"
            return (
                f"Go through every input given to {whose} one at a time; "
                f"call each one {v} and do the following:"
            )
        m = re.match(r"^\{(-?\d+)\.\.(-?\d+)(?:\.\.(-?\d+))?\}$", items_src)
        if m:
            step = f", moving {m.group(3)} at a time" if m.group(3) else ""
            return (
                f"Count from {m.group(1)} to {m.group(2)}{step}; call the "
                f"current number {v} and do the following:"
            )
        m = re.match(r"^\$\(\s*seq\s+(\S+)\s+(\S+)\s*\)$", items_src)
        if m:
            return (
                f"Count from {self._operand(m.group(1))} to "
                f"{self._operand(m.group(2))}; call the current number {v} "
                "and do the following:"
            )
        m = re.match(r'^"?\$\{!(%s)\[[@*]\]\}"?$' % _IDENT, items_src)
        if m:
            if m.group(1) in self.assoc:
                return (
                    f"Go through every entry name in the lookup table "
                    f"{quote(m.group(1))} one at a time; call each one {v} "
                    "and do the following:"
                )
            return (
                f"Go through every position in the list {quote(m.group(1))} one "
                f"at a time; call each one {v} and do the following:"
            )
        m = re.match(r'^"?\$\{(%s)\[@\]\}"?$' % _IDENT, items_src)
        if m:
            return (
                f"Go through {quote(m.group(1))} one item at a time; call each "
                f"one {v} and do the following:"
            )
        m = re.match(r"^\$\(\s*(.+?)\s*\)$", items_src)
        if m:
            return (
                f"Run the command `{m.group(1)}` and go through what it prints "
                f"one piece at a time; call each one {v} and do the following:"
            )
        words = _split_words(items_src)
        if words and any("*" in _mask(w) or "?" in _mask(w) for w in words):
            pats = _join_or([f"`{w}`" for w in words])
            return (
                f"Go through every file whose name matches {pats} one at a "
                f"time; call each one {v} and do the following:"
            )
        if words and all(self._is_simple_word(w) for w in words):
            named = _join([self._operand(w) for w in words])
            return (
                f"Go through these one at a time: {named}; call each one "
                f"{v} and do the following:"
            )
        return (
            f"Go through each item in `{items_src}` one item at a time; call "
            f"each one {v} and do the following:"
        )

    def _case_arm(self, pattern: str) -> str:
        choices = [p.strip() for p in pattern.split("|") if p.strip()]
        if choices == ["*"]:
            return "If it is anything else:"
        described = []
        for c in choices:
            bare = c.strip("\"'")
            if "*" in bare or "?" in bare or "[" in bare:
                if re.fullmatch(r"[\w.-]+\*", bare):
                    described.append(f'anything starting with "{bare[:-1]}"')
                elif re.fullmatch(r"\*[\w.-]+", bare):
                    described.append(f'anything ending with "{bare[1:]}"')
                else:
                    described.append(f"anything matching `{c}`")
            else:
                described.append(f'"{bare}"')
        return f"If it is {_join_or(described)}:"

    def _open_func(self, name: str, brace_on_line: bool) -> None:
        self.funcs.add(name)
        # Shell functions declare no inputs and hand back only an exit status,
        # so the "To use it, you give it …" and "It hands back …" sentences the
        # other languages add are simply unknowable here and stay unsaid.
        self._add(
            self.depth,
            f"Define a set of instructions called {quote(name)}. "
            "Here is what it does:",
        )
        self.stack.append(("func", {"name": name, "locals": set()}))
        self._swallow_brace = not brace_on_line

    # ------------------------------------------------------------------
    # conditions
    # ------------------------------------------------------------------

    def _cond_phrase(self, cond: str) -> str | None:
        """A yes/no phrase for a condition — or None when it is a command
        whose success/failure decides."""
        cond = cond.strip()
        if not cond:
            return None
        # several tests joined with && / ||: phrase each side on its own
        # (an operator inside [[ … ]] leaves an un-phrasable side, so this
        # steps aside and lets the [[ … ]] handling below deal with it)
        splits = [
            (pos, op)
            for op in ("&&", "||")
            if (pos := _find_top(cond, op)) > 0
        ]
        if splits:
            pos, op = min(splits)
            left = self._cond_phrase(cond[:pos])
            right = self._cond_phrase(cond[pos + 2 :])
            if left is not None and right is not None:
                word = "and" if op == "&&" else "or"
                return f"{left} {word} {right}"
        if cond == "true":
            return "always (this check always passes)"
        if cond == "false":
            return "never (this check never passes)"
        m = re.match(r"^!\s+(.+)$", cond)
        if m:
            inner = self._cond_phrase(m.group(1))
            if inner is not None:
                return f"it is NOT the case that {inner}"
            m2 = re.match(r"^command\s+-v\s+(\S+)", m.group(1))
            if m2:
                return (
                    f"the program {quote(m2.group(1).strip(chr(34)+chr(39)))} "
                    "is NOT installed on this computer"
                )
            return f"the command `{m.group(1)}` fails"
        m = re.match(r"^\[\[\s+(.+?)\s+\]\]$", cond, re.S)
        if m:
            return self._test_phrase(m.group(1), double=True)
        m = re.match(r"^\[\s+(.+?)\s+\]$", cond, re.S)
        if m:
            return self._test_phrase(m.group(1), double=False)
        m = re.match(r"^test\s+(.+)$", cond)
        if m:
            return self._test_phrase(m.group(1), double=False)
        m = re.match(r"^\(\(\s*(.+?)\s*\)\)$", cond, re.S)
        if m:
            return self._arith_cond(m.group(1))
        # commands whose outcome reads naturally as a yes/no fact
        bare = re.sub(r"\s*(?:>\s*/dev/null|2>\s*/dev/null|2>&1|&>\s*/dev/null)\s*", " ", cond).strip()
        m = re.match(r"^command\s+-v\s+(\S+)$", bare)
        if m:
            return (
                f"the program {quote(m.group(1).strip(chr(34)+chr(39)))} is "
                "installed on this computer"
            )
        m = re.match(r"^grep\s+(?:-\w*q\w*\s+)(.+?)\s+(\S+)$", bare)
        if m:
            return (
                f"the file {self._path_desc(m.group(2))} contains the text "
                f"{self._operand(m.group(1))}"
            )
        return None

    def _test_phrase(self, inner: str, double: bool) -> str:
        inner = inner.strip()
        pos = _find_top(inner, "||")
        if pos == -1 and not double:
            pos = _find_top(inner, " -o ")
        if pos > 0:
            skip = 2 if inner[pos] == "|" else 4
            return (
                self._test_phrase(inner[:pos], double)
                + " or "
                + self._test_phrase(inner[pos + skip :], double)
            )
        pos = _find_top(inner, "&&")
        if pos == -1 and not double:
            pos = _find_top(inner, " -a ")
        if pos > 0:
            skip = 2 if inner[pos] == "&" else 4
            return (
                self._test_phrase(inner[:pos], double)
                + " and "
                + self._test_phrase(inner[pos + skip :], double)
            )
        if inner.startswith("! "):
            return f"it is NOT the case that {self._test_phrase(inner[2:], double)}"

        m = re.match(r"^-([a-zA-Z])\s+(.+)$", inner)
        if m and m.group(1) in _FILE_TESTS:
            return _FILE_TESTS[m.group(1)].format(self._pd_called(m.group(2)))
        if m and m.group(1) == "z":
            return f"{self._cond_operand(m.group(2))} is empty (holds nothing)"
        if m and m.group(1) == "n":
            return f"{self._cond_operand(m.group(2))} is not empty"
        if m and m.group(1) == "t":
            return "the script is talking to a real person's screen"
        if m and m.group(1) == "v":
            return f"a value called {self._cond_operand(m.group(2))} exists"

        m = re.match(r"^(.+?)\s+-(eq|ne|lt|le|gt|ge)\s+(.+)$", inner)
        if m:
            return (
                f"{self._cond_operand(m.group(1))} {_NUM_COMPARES[m.group(2)]} "
                f"{self._cond_operand(m.group(3))}"
            )
        m = re.match(r"^(.+?)\s+-(nt|ot)\s+(.+)$", inner)
        if m:
            word = "newer" if m.group(2) == "nt" else "older"
            return (
                f"the file {self._pd_called(m.group(1))} is {word} than the "
                f"file {self._pd_called(m.group(3))}"
            )
        m = re.match(r"^(.+?)\s+=~\s+(.+)$", inner)
        if m:
            return (
                f"{self._cond_operand(m.group(1))} matches the pattern "
                f"`{m.group(2).strip()}`"
            )
        m = re.match(r"^(.+?)\s+(==|=|!=)\s+(.+)$", inner)
        if m:
            left = self._cond_operand(m.group(1))
            right_raw = m.group(3).strip()
            bare = right_raw.strip("\"'")
            if m.group(2) in ("=", "==") and right_raw == bare and "*" in bare:
                if bare.endswith("*") and "*" not in bare[:-1]:
                    return f'{left} starts with "{bare[:-1]}"'
                if bare.startswith("*") and "*" not in bare[1:]:
                    return f'{left} ends with "{bare[1:]}"'
                return f"{left} matches the pattern `{bare}`"
            right = self._operand(right_raw)
            if m.group(2) == "!=":
                return f"{left} is not {right}"
            return f"{left} is exactly {right}"
        m = re.match(r"^(.+?)\s+(<|>)\s+(.+)$", inner)
        if m and double:
            word = "earlier" if m.group(2) == "<" else "later"
            return (
                f"{self._cond_operand(m.group(1))} comes {word} in alphabetical "
                f"order than {self._cond_operand(m.group(3))}"
            )
        if inner:
            return f"{self._cond_operand(inner)} is not empty"
        return "the check passes"

    def _file_named(self, w: str) -> str:
        """A whole noun phrase for a file argument.

        ``_path_desc`` gives back a bare ``'notes.txt'`` for a plain name but
        a dangling ``named in 'tmp'`` for a value, which only reads as English
        once "the file" is in front of it."""
        pd = self._path_desc(w)
        return pd if pd.startswith("'") else f"the file {pd}"

    def _pd_called(self, w: str) -> str:
        """A path description that reads well after 'a file …'."""
        pd = self._path_desc(w)
        return f"called {pd}" if pd.startswith("'") else pd

    def _cond_operand(self, w: str) -> str:
        """Like _operand, but a plain $name reads as just 'name' — the way
        people talk about a value inside a comparison."""
        w = (w or "").strip()
        inner = w[1:-1] if len(w) >= 2 and w[0] == '"' and w[-1] == '"' else w
        m = re.match(r"^\$(%s)$|^\$\{(%s)\}$" % (_IDENT, _IDENT), inner)
        if m:
            name = m.group(1) or m.group(2)
            if name not in _NAMED_VARS and not self._special_var(name):
                return quote(name)
        return self._operand(w)

    def _arith_cond(self, inner: str) -> str:
        for op in ("==", "!=", ">=", "<=", ">", "<"):
            pos = _find_top(inner, op)
            if pos > 0 and not (
                op in ("<", ">") and inner[pos + 1 : pos + 2] in ("=", op)
            ):
                left = self._arith_value(inner[:pos])
                right = self._arith_value(inner[pos + len(op) :])
                return f"{left} {_ARITH_COMPARES[op]} {right}"
        return f"the calculation `(({inner.strip()}))` comes out as true"

    # ------------------------------------------------------------------
    # statements
    # ------------------------------------------------------------------

    def _statement(self, tok: str) -> str:
        """One statement (no structure keywords) as a full sentence."""
        tok = tok.strip()
        masked = _mask(tok)

        # here-documents: cmd << WORD
        m = re.search(r"<<-?\s*(['\"]?)(\w+)\1", masked)
        if m and "<<<" not in masked:
            self.heredoc = tok[m.start(2) : m.end(2)]
            head = tok[: m.start()].strip()
            # a redirection can ride along after the closing word, as in
            # `cat <<EOF > notes.txt`, and it decides where the text lands
            trailing = tok[m.end() :].strip()
            cmd, suffix, sink = self._extract_redirects(
                f"{head} {trailing}".strip() if trailing else head
            )
            block = (
                "the block of text written on the lines just below (down to "
                f"the line that says {self.heredoc})"
            )
            if re.match(r"^cat\s*$", cmd or "cat"):
                return self._with_sink(
                    sink, suffix, lambda: self._emit(block) + "."
                )
            return self._with_sink(
                sink, suffix, lambda: f"Run `{cmd}`, feeding it {block}."
            )

        # && / || chains
        chain = _split_chain(tok, ("&&", "||"))
        if len(chain) > 1:
            return self._chain_sentence(chain)

        # | pipes
        pipe = _split_chain(tok, ("|",))
        if len(pipe) > 1:
            # every link except the last hands its text on instead of printing
            # it, so those are described with _pipe_head switched on
            outer = self._pipe_head
            self._pipe_head = True
            try:
                first = self._statement(pipe[0]).rstrip(".")
            finally:
                self._pipe_head = outer
            rest = []
            for pos, (_, part) in enumerate(pipe[1:]):
                self._pipe_head = pos < len(pipe) - 2 or outer
                try:
                    rest.append(_lower(self._statement(part)))
                finally:
                    self._pipe_head = outer
            return (
                first
                + ", and hand everything it prints to the next step: "
                + "; after that, ".join(rest)
                + "."
            )

        # a trailing & runs the command in the background
        if masked.endswith("&") and not masked.endswith("&&"):
            inner = self._statement(tok[: len(tok) - 1].strip()).rstrip(".")
            return (
                f"{inner} — in the background, while the script moves on "
                "without waiting."
            )

        # redirections
        tok, suffix, sink = self._extract_redirects(tok)
        masked = _mask(tok)
        if not tok:
            if sink is not None:
                suffix = self._out_clause(sink) + suffix
            return f"Run this instruction: `{suffix.strip()}`" if suffix else ""

        return self._with_sink(
            sink, suffix, lambda: self._plain_statement(tok, masked)
        )

    def _with_sink(self, sink, suffix: str, describe) -> str:
        """Build a sentence while the output destination is known.

        _emit() uses it to lead with where the text goes; a sentence that never
        mentioned it (because it never claimed the screen either) gets the
        plain trailing clause instead.
        """
        outer_sink, outer_used = self._sink, self._sink_used
        self._sink, self._sink_used = sink, False
        try:
            sentence = describe()
            said_where = self._sink_used
        finally:
            self._sink, self._sink_used = outer_sink, outer_used
        if sink is not None and not said_where:
            suffix = self._out_clause(sink) + suffix
        if suffix:
            return sentence.rstrip(".") + suffix + "."
        return sentence

    def _chain_sentence(self, chain: list) -> str:
        first = chain[0]
        phrase = self._cond_phrase(first)
        if phrase is not None and len(chain) == 2:
            op, part = chain[1]
            action = _lower(self._statement(part))
            if op == "&&":
                return f"If {phrase}, {action}."
            return f"If it is NOT the case that {phrase}, {action}."
        pieces = [self._statement(first).rstrip(".")]
        for op, part in chain[1:]:
            action = _lower(self._statement(part))
            if op == "&&":
                pieces.append(f"If that works, {action}")
            else:
                pieces.append(f"If that fails, {action}")
        return ". ".join(pieces) + "."

    def _close_extras(self, rest: str) -> None:
        """Anything written after a `fi` / `done` / `esac` / `}` closer.

        Usually a redirection, and it applies to the whole block above, so it
        gets its own follow-up step instead of being quietly thrown away.
        """
        # the block has just been popped, so its steps are behind us
        self._prune_out_blocks()
        rest = rest.strip()
        if not rest:
            return
        notes: list[str] = []
        guard = 0
        while rest and guard < 20:
            guard += 1
            masked = _mask(rest)
            m = re.match(r"^(&>|>)\s*/dev/null\s*(2>&1)?\s*", masked)
            if m:
                if m.group(2) or m.group(1) == "&>":
                    notes.append(
                        "nothing the steps above print, not even complaints, "
                        "reaches the screen"
                    )
                else:
                    notes.append(
                        "everything the steps above print is thrown away "
                        "instead of shown"
                    )
                rest = rest[m.end() :].strip()
                continue
            m = re.match(r"^<(?!<)\s*(\S+)\s*", masked)
            if m:
                target = rest[m.start(1) : m.end(1)]
                notes.append(
                    "the steps above take their input from the file "
                    + self._path_desc(target)
                )
                rest = rest[m.end() :].strip()
                continue
            m = re.match(r"^(2|1|&)?(>>|>)\s*(\S+)\s*", masked)
            if not m:
                break
            target = rest[m.start(3) : m.end(3)]
            fd, arrow = m.group(1) or "1", m.group(2)
            rest = rest[m.end() :].strip()
            if target == "&1":
                notes.append(
                    "any complaints from the steps above go to the same place "
                    "as their normal messages"
                )
                continue
            if target == "&2":
                notes.append(
                    "everything the steps above print is shown as an error "
                    "message"
                )
                continue
            what, verb = {
                "1": ("everything the steps above print", "is"),
                "2": ("any complaints the steps above print", "are"),
                "&": (
                    "everything the steps above print, complaints included",
                    "is",
                ),
            }[fd]
            if target == "/dev/null":
                notes.append(f"{what} {verb} thrown away instead of shown")
            elif arrow == ">>":
                notes.append(
                    f"{what} {verb} added onto the end of the file "
                    f"{self._path_desc(target)}"
                )
            else:
                notes.append(
                    f"{what} {verb} saved into the file "
                    f"{self._path_desc(target)} "
                    "(replacing anything already there)"
                )
        if notes:
            sentence = _join(notes)
            self._add(self.depth, sentence[0].upper() + sentence[1:] + ".")
        if not rest:
            return
        # something else rode along, e.g. `fi && echo ok` or `done | sort`
        m = re.match(r"^\|(?!\|)\s*(.+)$", rest)
        if m:
            self._add(
                self.depth,
                "Take everything the steps above print and feed it into "
                "this: " + _lower(self._statement(m.group(1))) + ".",
            )
            return
        m = re.match(r"^(&&|\|\|)\s*(.+)$", rest)
        if m:
            lead = "If that works, " if m.group(1) == "&&" else "If that fails, "
            self._add(self.depth, lead + _lower(self._statement(m.group(2))) + ".")
            return
        self._add(self.depth, f"Run this instruction: `{rest}`")

    def _extract_redirects(self, tok: str):
        """Peel common redirections off the end.

        Returns (command, suffix, sink). ``sink`` describes where the command's
        *normal* output goes when that is no longer the screen, so the sentence
        can open with it; ``suffix`` holds the clauses that do not change where
        the normal output goes (complaints, input files, `>&2`).
        """
        suffix = ""
        sink: tuple[str, str, bool] | None = None
        changed = True
        rounds = 0
        # real commands never stack more than a couple of redirections; the
        # cap keeps absurd input from taking forever (it just falls back to
        # quoting the line verbatim)
        while changed and rounds < 12:
            rounds += 1
            changed = False
            masked = _mask(tok)
            m = re.search(
                r"(?<![0-9>])\s*(&>>?|2>&1\s*>>?|>>?)\s*/dev/null\s*(2>&1)?\s*$",
                masked,
            )
            if m:
                everything = bool(m.group(2)) or m.group(1).startswith("&>")
                # the rightmost redirection is the one that wins, and it is the
                # one peeled first, so an earlier one stays a plain clause
                if sink is None:
                    sink = ("null", "", everything)
                else:
                    suffix = self._out_clause(("null", "", everything)) + suffix
                tok = tok[: m.start()].strip()
                changed = True
                continue
            m = re.search(r"\s*2>>?\s*/dev/null\s*$", masked)
            if m:
                suffix = ", hiding any complaints it prints" + suffix
                tok = tok[: m.start()].strip()
                changed = True
                continue
            m = re.search(r"\s*2>&1\s*$", masked)
            if m:
                suffix = (
                    ", sending its complaints to the same place as its "
                    "normal messages" + suffix
                )
                tok = tok[: m.start()].strip()
                changed = True
                continue
            # `2> file` (complaints only), `1> file`, `&> file` (both)
            m = re.search(r"(?:^|\s)(2|1|&)(>>|>)\s*(\S+)\s*$", masked)
            if m and m.group(3) not in ("&1", "&2"):
                target = tok[m.start(3) : m.end(3)]
                pd = self._path_desc(target)
                mode = "append" if m.group(2) == ">>" else "write"
                if m.group(1) == "2":
                    # only the complaints move; the normal messages are
                    # unaffected, so this stays a trailing clause
                    what = "any complaints it prints"
                    if mode == "append":
                        suffix = (
                            f", adding {what} onto the end of the file {pd}"
                            + suffix
                        )
                    else:
                        suffix = (
                            f", saving {what} into the file {pd} "
                            "(replacing anything already there)" + suffix
                        )
                elif sink is None:
                    sink = (mode, pd, m.group(1) == "&")
                else:
                    suffix = (
                        self._out_clause((mode, pd, m.group(1) == "&")) + suffix
                    )
                tok = tok[: m.start()].strip()
                changed = True
                continue
            m = re.search(r"(?<![0-9&])\s*(>>|>)\s*(\S+)\s*$", masked)
            if m and m.group(2) != "&2":
                target = tok[m.start(2) : m.end(2)]
                pd = self._path_desc(target)
                mode = "append" if m.group(1) == ">>" else "write"
                if sink is None:
                    sink = (mode, pd, False)
                else:
                    suffix = self._out_clause((mode, pd, False)) + suffix
                tok = tok[: m.start()].strip()
                changed = True
                continue
            # `< file`, but never `<<` (here-document) or `<<<` (here-string)
            m = re.search(r"(?<!<)\s*<(?!<)\s*(\S+)\s*$", masked)
            if m:
                target = tok[m.start(1) : m.end(1)]
                suffix = (
                    f", reading its input from the file "
                    f"{self._path_desc(target)}" + suffix
                )
                tok = tok[: m.start()].strip()
                changed = True
                continue
        # errors sent to the screen: >&2 stays a plain marker
        masked = _mask(tok)
        m = re.search(r"\s*(?:1?>&2)\s*$", masked)
        if m:
            suffix = ", as an error message" + suffix
            tok = tok[: m.start()].strip()
        return tok, suffix, sink

    # ------------------------------------------------------------------
    # plain statements (no chains, no redirects)
    # ------------------------------------------------------------------

    def _plain_statement(self, tok: str, masked: str) -> str:
        # (( arithmetic )) as its own statement
        m = re.match(r"^\(\(\s*(.+?)\s*\)\)$", tok, re.S)
        if m:
            return self._arith_statement(m.group(1))

        # [ … ] / [[ … ]] standing alone
        phrase = self._cond_phrase(tok)
        if phrase is not None and re.match(r"^(\[|test\s)", tok):
            return f"Check whether {phrase}."

        # assignments (possibly with local/export/readonly/declare in front)
        assign = self._assignment(tok, masked)
        if assign:
            return assign

        # simple keywords
        m = re.match(r"^exit(?:\s+(\S+))?$", masked)
        if m:
            code_arg = m.group(1)
            if code_arg in (None, "0"):
                return (
                    "Stop the whole script right here, reporting that "
                    "everything went fine."
                )
            if _NUMBER.match(code_arg or ""):
                return (
                    "Stop the whole script right here, reporting that "
                    f"something went wrong (failure code {code_arg})."
                )
            return (
                "Stop the whole script right here, handing back "
                f"{self._operand(tok.split(None, 1)[1])} as its failure code."
            )
        m = re.match(r"^return(?:\s+(\S+))?$", masked)
        if m:
            code_arg = m.group(1)
            if code_arg is None:
                return (
                    "Finish these instructions here and go back to wherever "
                    "they were used from."
                )
            if code_arg == "0":
                return (
                    "Finish these instructions here, reporting that they "
                    "worked."
                )
            if _NUMBER.match(code_arg):
                return (
                    "Finish these instructions here, reporting that they "
                    f"failed (failure code {code_arg})."
                )
            return (
                "Finish these instructions here, handing back "
                f"{self._operand(tok.split(None, 1)[1])} as the result code."
            )
        if masked == "break":
            # In shell a `break` always leaves the enclosing loop — a case block
            # is ended by `;;`, never by `break` — so this can say so plainly.
            return (
                "Stop repeating right here and move on to whatever comes after "
                "this repeating block."
            )
        if masked == "continue":
            return "Skip the rest of this round and start the next round."
        if masked == "shift":
            return (
                "Set aside the first input and slide the remaining inputs "
                "forward by one place."
            )
        if masked in (":", "true"):
            return "Do nothing for this step (a deliberate placeholder)."

        # commands with friendly explanations
        sentence = self._command(tok, masked)
        if sentence:
            return sentence
        return f"Run this instruction: `{tok}`"

    # ---- assignments --------------------------------------------------

    def _assignment(self, tok: str, masked: str) -> str | None:
        prefix = ""
        kinds: list[str] = []
        m = re.match(
            r"^(local|export|readonly|declare|typeset)((?:\s+-\w+)*)\s+(.+)$",
            masked,
        )
        if m:
            prefix = m.group(1)
            # `-i` / `-A` say what kind of thing this is, and that decides how
            # a later `+=` or `[key]` reads
            kinds = [f for w in m.group(2).split() for f in w.lstrip("-")]
            tok = tok[m.start(3) :]
            masked = _mask(tok)
            am = re.match(r"^(%s)(\+?)=(.*)$" % _IDENT, masked, re.S)
            if not am:
                names = [w for w in tok.split() if re.fullmatch(_IDENT, w)]
                if not names:
                    return None
                for n in names:
                    self._remember(n, kinds, prefix)
                named = _join([quote(n) for n in names])
                only = (
                    " — it exists only inside these instructions"
                    if prefix == "local"
                    else ""
                )
                if "A" in kinds:
                    return (
                        f"Create an empty lookup table called {named}, where "
                        f"each entry has a name and a value{only}."
                    )
                if "a" in kinds:
                    return f"Create an empty list called {named}{only}."
                if "i" in kinds:
                    return (
                        f"Create a whole number called {named}, starting at "
                        f"0{only}."
                    )
                if prefix == "local":
                    return (
                        f"Create a value called {named}, just for use inside "
                        "these instructions (empty for now)."
                    )
                if prefix == "export":
                    return (
                        f"Share the value {named} with any other programs "
                        "this script starts."
                    )
                if prefix == "readonly":
                    return f"Lock the value {named} so it can never be changed."
                return f"Create a value called {named}."

        # one entry of a list or lookup table: counts["$word"]=…
        em = re.match(r"^(%s)\[([^\]]+)\](\+?)=(.*)$" % _IDENT, masked, re.S)
        if em:
            spot = self._table_item(
                em.group(1), tok[em.start(2) : em.end(2)]
            )
            item_value = tok[em.start(4) :].strip()
            described = self._value_desc(item_value)
            if em.group(3) == "+":
                return f"Add {described} onto the end of {spot}."
            return f"Set {spot} to {described}."

        am = re.match(r"^(%s)(\+?)=(.*)$" % _IDENT, masked, re.S)
        if not am:
            return None
        name = am.group(1)
        plus = am.group(2) == "+"
        value = tok[am.start(3) :].strip()
        is_new = name not in self.known
        self._remember(name, kinds, prefix)

        tail = ""
        if prefix == "local":
            tail = " (this value exists only inside these instructions)"
        elif prefix == "export" or "x" in kinds:
            tail = " and share it with any other programs this script starts"
        elif prefix == "readonly" or "r" in kinds:
            tail = " — it can never be changed after this"

        # arrays: name=(a b c)  /  name+=(x)
        vm = _mask(value)
        if vm.startswith("(") and vm.endswith(")"):
            items = _split_words(value[1:-1].strip())
            described = _join([self._operand(i) for i in items])
            if plus:
                return f"Add {described or 'nothing'} to the end of the list {quote(name)}{tail}."
            if not items:
                return f"Create an empty list called {quote(name)}{tail}."
            return f"Create a list called {quote(name)} containing {described}{tail}."

        if plus:
            if name in self.ints:
                # a whole number grows by the amount; only text gets glued on
                return f"Increase {quote(name)} by {self._arith_value(value)}{tail}."
            return (
                f"Add {self._operand(value) if value else 'nothing'} onto the "
                f"end of {quote(name)}{tail}."
            )

        if "i" in kinds and is_new:
            start = self._value_desc(value) if value else "0"
            return (
                f"Create a whole number called {quote(name)}, starting at "
                f"{start}{tail}."
            )

        if not value:
            verb = "Create a value called" if is_new else "Empty out"
            if is_new:
                return f"Create a value called {quote(name)}, empty for now{tail}."
            return f"Empty out the value {quote(name)}{tail}."

        # x=$(command …) — capture what a command prints
        m = re.match(r"^\$\(\s*(.+?)\s*\)$", value, re.S)
        if not m:
            m = re.match(r"^`\s*(.*?)\s*`$", value, re.S)
        if m and not value.startswith("$(("):
            desc = self._subst_desc(m.group(1))
            verb = "save it as a value called" if is_new else "save it back into"
            if desc:
                if is_new:
                    return f"Create a value called {quote(name)} holding {desc}{tail}."
                return f"Set {quote(name)} to {desc}{tail}."
            return (
                f"Run the command `{m.group(1)}` and {verb} {quote(name)}{tail}."
            )

        # x=$((a + b)) — arithmetic
        m = re.match(r"^\$\(\(\s*(.+?)\s*\)\)$", value, re.S)
        if m:
            grow = self._accumulation(name, m.group(1))
            if grow:
                return f"{grow}{tail}."
            calc = self._arith_value(m.group(1))
            if is_new:
                return f"Create a value called {quote(name)} set to {calc}{tail}."
            return f"Change {quote(name)} to {calc}{tail}."

        described = self._operand(value)
        if is_new:
            return f"Create a value called {quote(name)} and set it to {described}{tail}."
        return f"Change {quote(name)} to {described}{tail}."

    def _remember(self, name: str, kinds: list[str], prefix: str) -> None:
        """Note that a name now exists, and what kind of thing it holds."""
        if "i" in kinds:
            self.ints.add(name)
        if "A" in kinds:
            self.assoc.add(name)
        if prefix == "local":
            self._declare_local(name)
        else:
            self.known.add(name)

    def _value_desc(self, value: str) -> str:
        """Describe the right-hand side of an assignment."""
        value = (value or "").strip()
        if not value:
            return "nothing"
        m = re.match(r"^\$\(\(\s*(.+?)\s*\)\)$", value, re.S)
        if m:
            return self._arith_value(m.group(1))
        return self._operand(value)

    @staticmethod
    def _single_term(expr: str, ops: str = "+-") -> bool:
        """True when ``expr`` carries no top-level arithmetic of its own.

        ``total - a + b`` is not ``total`` decreased by ``a + b``, so a sum with
        more parts than one must not be folded into "Increase … by …". Times and
        divided-by bind tighter still, so they pass a wider set of ``ops``:
        ``total * 3 + 5`` multiplies first and is no "multiply by 3 + 5", and
        ``total / a / b`` divides by both, not by ``a / b``."""
        depth = 0
        for ch in expr.strip():
            if ch in "({[":
                depth += 1
            elif ch in ")}]":
                depth -= 1
            elif depth == 0 and ch in ops:
                return False
        return True

    def _accumulation(self, name: str, expr: str) -> str | None:
        """``total = total + price`` reads as "Increase 'total' by 'price'", and
        ``total = total * 3`` as "Multiply 'total' by 3".

        Saying "Change 'total' to 'total' plus 'price'" only restates the code;
        this spots the value that grows, shrinks, or scales into itself.
        Returns None when the sum is not a plain two-part one, so the caller
        falls back to spelling it out."""
        expr = (expr or "").strip()
        if not expr or len(expr) > 200:
            return None
        ref = r"(?:%s|\$%s|\$\{%s\})" % ((re.escape(name),) * 3)
        for op, verb, blockers in (
            ("+", "Increase", "+-"),
            ("-", "Decrease", "+-"),
            ("*", "Multiply", "+-*/%"),
            ("/", "Divide", "+-*/%"),
        ):
            m = re.fullmatch(r"%s\s*\%s\s*(.+)" % (ref, op), expr, re.S)
            if m and self._single_term(m.group(1), blockers):
                return f"{verb} {quote(name)} by {self._arith_value(m.group(1))}"
        # `total = price + total` grows it too; taking away does not commute
        m = re.fullmatch(r"(.+?)\s*\+\s*%s" % ref, expr, re.S)
        if m and self._single_term(m.group(1)):
            return f"Increase {quote(name)} by {self._arith_value(m.group(1))}"
        return None

    def _arith_statement(self, inner: str) -> str:
        inner = inner.strip()
        m = re.match(r"^(%s)\+\+$|^\+\+(%s)$" % (_IDENT, _IDENT), inner)
        if m:
            return f"Increase {quote(m.group(1) or m.group(2))} by 1."
        m = re.match(r"^(%s)--$|^--(%s)$" % (_IDENT, _IDENT), inner)
        if m:
            return f"Decrease {quote(m.group(1) or m.group(2))} by 1."
        m = re.match(r"^(%s)\s*\+=\s*(.+)$" % _IDENT, inner)
        if m:
            return f"Increase {quote(m.group(1))} by {self._arith_value(m.group(2))}."
        m = re.match(r"^(%s)\s*-=\s*(.+)$" % _IDENT, inner)
        if m:
            return f"Decrease {quote(m.group(1))} by {self._arith_value(m.group(2))}."
        m = re.match(r"^(%s)\s*\*=\s*(.+)$" % _IDENT, inner)
        if m:
            return f"Multiply {quote(m.group(1))} by {self._arith_value(m.group(2))}."
        m = re.match(r"^(%s)\s*/=\s*(.+)$" % _IDENT, inner)
        if m:
            return f"Divide {quote(m.group(1))} by {self._arith_value(m.group(2))}."
        m = re.match(r"^(%s)\s*=\s*(.+)$" % _IDENT, inner)
        if m:
            name = m.group(1)
            is_new = name not in self.known
            self.known.add(name)
            grow = self._accumulation(name, m.group(2))
            if grow:
                return grow + "."
            calc = self._arith_value(m.group(2))
            if is_new:
                return f"Create a value called {quote(name)} set to {calc}."
            return f"Change {quote(name)} to {calc}."
        return f"Work out the calculation `(({inner}))`."

    # ---- friendly commands --------------------------------------------

    def _command(self, tok: str, masked: str) -> str | None:  # noqa: C901
        words = _split_words(tok)
        if not words:
            return None
        cmd = words[0]
        args = words[1:]
        flags = "".join(
            w[1:] for w in args if re.fullmatch(r"-[a-zA-Z]+", _mask(w))
        )
        plain = [w for w in args if not re.fullmatch(r"-[a-zA-Z]+", _mask(w))]

        if cmd == "echo":
            return self._echo_sentence(args)
        if cmd == "printf":
            return self._printf_sentence(args)
        if cmd == "read":
            return self._read_sentence(args)
        if cmd == "cd":
            if not plain:
                return "Go back to the current person's home folder."
            return f"Go into the folder {self._path_desc(plain[0])}."
        if cmd == "mkdir":
            targets = _join([self._path_desc(p) for p in plain])
            extra = (
                " (creating any folders along the way, and not complaining "
                "if it already exists)"
                if "p" in flags
                else ""
            )
            return f"Make a new folder {targets}{extra}."
        if cmd in ("rm", "rmdir"):
            targets = _join([self._path_desc(p) for p in plain])
            if cmd == "rmdir":
                return f"Delete the empty folder {targets}."
            if "r" in flags.lower():
                base = f"Delete the folder {targets} and everything inside it"
            else:
                base = f"Delete the file {targets}"
            if "f" in flags:
                base += " — without asking, and without complaining if it is missing"
            return base + "."
        if cmd == "cp":
            if len(plain) >= 2:
                srcs = _join([self._file_named(p) for p in plain[:-1]])
                inside = " (including everything inside it)" if "r" in flags.lower() else ""
                return f"Copy {srcs}{inside} to {self._file_named(plain[-1])}."
        if cmd == "mv":
            if len(plain) >= 2:
                srcs = _join([self._file_named(p) for p in plain[:-1]])
                return f"Move (or rename) {srcs} to {self._file_named(plain[-1])}."
        if cmd == "touch" and plain:
            return (
                f"Make sure a file {_join([self._path_desc(p) for p in plain])} "
                "exists (creating it empty if it does not)."
            )
        if cmd == "cat" and plain:
            return self._emit(
                "the entire contents of the file "
                + _join([self._path_desc(p) for p in plain])
            ) + "."
        if cmd == "ls":
            where = (
                f" inside {_join([self._path_desc(p) for p in plain])}"
                if plain
                else " in the current folder"
            )
            mode = self._out_mode
            if mode == "pipe":
                return f"Take a list of the files{where}."
            if mode == "sink":
                return f"Make a list of the files{where}."
            return f"List the files{where} on the screen."
        if cmd == "grep":
            return self._grep_sentence(args, flags, plain)
        if cmd == "tar":
            return self._tar_sentence(args)
        if cmd == "find":
            return self._find_sentence(args)
        if cmd == "date":
            fmt = next((a for a in args if a.lstrip("\"'").startswith("+")), None)
            if fmt:
                return self._emit(
                    "the current date and time",
                    f", written as {self._date_fmt(fmt)}",
                ) + "."
            return self._emit("the current date and time") + "."
        if cmd == "sleep" and plain:
            n = plain[0]
            unit = "second" if n == "1" else "seconds"
            if _NUMBER.match(n):
                return f"Wait for {n} {unit} before continuing."
            return f"Wait for {self._operand(n)} seconds before continuing."
        if cmd in ("source", ".") and plain:
            return (
                f"Run all the commands written in the file "
                f"{self._path_desc(plain[0])} as part of this script."
            )
        if cmd == "set":
            wants = []
            rest = " ".join(args)
            for flag, meaning in _SET_FLAGS.items():
                if (
                    len(flag) == 1 and re.search(r"-\w*%s" % flag, rest)
                ) or (len(flag) > 1 and flag in rest):
                    wants.append(meaning)
            if wants:
                return f"From here on, {_join(wants)}."
            return f"Adjust how the shell behaves: `{tok}`."
        if cmd == "trap" and plain:
            what = plain[0].strip("\"'")
            when = " ".join(plain[1:]) or "it is told to stop"
            return (
                f"If the script is interrupted or reaches `{when}`, first run "
                f"`{what}` before actually stopping."
            )
        if cmd == "chmod" and len(plain) >= 2:
            if plain[0] in ("+x", "u+x", "a+x", "755"):
                return (
                    f"Mark the file {self._path_desc(plain[1])} as allowed to "
                    "run as a program."
                )
            return (
                f"Change who is allowed to use the file "
                f"{self._path_desc(plain[-1])} (using the setting `{plain[0]}`)."
            )
        if cmd == "wc" and "l" in flags:
            shown = " and display the count" if self._to_screen else ""
            if plain:
                return (
                    f"Count how many lines the file {self._path_desc(plain[0])} "
                    f"holds{shown}."
                )
            return f"Count how many lines its input holds{shown}."
        if cmd in ("head", "tail"):
            # `-n N` swallows the count that follows it: that word is a number
            # of lines, never a file to read
            n = "10"
            files: list[str] = []
            i = 0
            while i < len(args):
                a = args[i]
                if a in ("-n", "-c") and i + 1 < len(args):
                    n = args[i + 1]
                    i += 2
                    continue
                if re.fullmatch(r"-\d+", a):
                    n = a[1:]
                    i += 1
                    continue
                if a.startswith("-"):
                    i += 1
                    continue
                files.append(a)
                i += 1
            part = "first" if cmd == "head" else "last"
            src = (
                f"of the file {self._path_desc(files[-1])}"
                if files
                else "of its input"
            )
            bare = n.strip("\"'").lstrip("+")
            if _NUMBER.match(bare):
                return self._emit(f"only the {part} {bare} lines {src}") + "."
            return self._emit(
                f"only the {part} lines {src}",
                f" — as many lines as {self._operand(n)} says",
            ) + "."
        if cmd == "sort":
            src = f" the file {self._path_desc(plain[0])}" if plain else " its input"
            numeric = "n" in flags
            if "r" in flags:
                order = (
                    " in order from the biggest number down"
                    if numeric
                    else " in reverse alphabetical order"
                )
            elif numeric:
                order = " in order from the smallest number up"
            else:
                order = " in order"
            dedup = ", dropping repeats" if "u" in flags else ""
            if not self._to_screen:
                return f"Arrange the lines of{src}{order}{dedup}."
            return f"Arrange the lines of{src}{order}{dedup} and display them."
        if cmd == "uniq":
            return "Remove repeated neighboring lines from its input."
        if cmd == "getopts":
            return (
                "Read the next dashed option given to the program (this is "
                "usually repeated once per option)."
            )
        if cmd == "unset" and plain:
            return f"Forget the value called {_join([quote(p) for p in plain])}."
        if cmd == "eval":
            return f"Build a command out of `{' '.join(args)}` and run it."
        if cmd == "exec" and args:
            return (
                f"Replace this script entirely with the command "
                f"`{' '.join(args)}` and keep going from there."
            )
        if cmd == "wait":
            return "Wait here until all background steps have finished."
        if cmd == "pushd" and plain:
            return (
                f"Go into the folder {self._path_desc(plain[0])}, remembering "
                "where the script was so it can come back."
            )
        if cmd == "popd":
            return "Go back to the folder the script was in before."
        if cmd == "basename" and plain:
            return self._emit(
                "just the last part (the file name) of the path "
                + self._path_desc(plain[0])
            ) + "."
        if cmd == "dirname" and plain:
            return self._emit(
                "just the folder part of the path " + self._path_desc(plain[0])
            ) + "."
        if cmd == "sync":
            return "Make sure everything written so far is safely saved to disk."
        if cmd in ("curl", "wget"):
            url = next((p for p in plain if "://" in p or p.startswith("www.")), None)
            what = f" from `{url.strip(chr(34)+chr(39))}`" if url else ""
            return f"Fetch something over the internet{what}."

        # a call to a set of instructions defined earlier in this script
        base = cmd.strip("\"'")
        if base in self.funcs:
            giving = (
                f", giving it {_join([self._operand(a) for a in args])}"
                if args
                else ""
            )
            return f"Run the set of instructions called {quote(base)}{giving}."

        # unknown but simple command: name it and its inputs
        if re.fullmatch(r"[\w./-]+", base) and all(
            self._is_simple_word(a) for a in args
        ):
            giving = (
                f", giving it {_join([self._operand(a) for a in args])}"
                if args
                else ""
            )
            return f"Run the program {quote(base)}{giving}."
        return None

    # ---- echo / printf / read -----------------------------------------

    def _echo_sentence(self, args: list[str]) -> str:
        suffix = ""
        while args and re.fullmatch(r"-[neE]+", args[0]):
            if "n" in args[0]:
                suffix = ", without moving to a new line afterwards"
            args = args[1:]
        if not args:
            return self._emit("a blank line") + "."
        if len(args) == 1:
            return self._display_one(args[0], suffix)
        # echo with several words: bash joins them with single spaces
        joined = " ".join(args)
        # look at the raw words: _mask() blanks out quoted text, so a `$name`
        # inside quotes would otherwise be mistaken for ordinary letters.
        # Single-quoted words are exempt — there a `$` really is just a `$`.
        if all(
            a.startswith("'") or ("$" not in a and "`" not in a) for a in args
        ):
            text = " ".join(a.strip("\"'") for a in args)
            return self._emit(f'the message "{text}"', suffix) + "."
        return self._display_one('"' + " ".join(a.strip('"') for a in args) + '"', suffix)

    def _display_one(self, arg: str, suffix: str) -> str:
        template, fills = self._string_parts(arg)
        if template is not None:
            if not fills:
                return self._emit(f'the message "{template}"', suffix) + "."
            if len(fills) == 1:
                return self._emit(
                    f'the message "{template}"',
                    f", filling the blank in with {fills[0]}{suffix}",
                ) + "."
            return self._emit(
                f'the message "{template}"',
                f", filling the blanks in with {_join(fills)} "
                f"(in that order){suffix}",
            ) + "."
        return self._emit(self._operand(arg), suffix) + "."

    def _printf_sentence(self, args: list[str]) -> str:
        args = [a for a in args if not re.fullmatch(r"-v?\w*", _mask(a))] or args
        if not args:
            return self._emit("a message") + "."
        fmt, rest = args[0], args[1:]
        template, fills = self._string_parts(fmt)
        if template is None:
            return self._emit(f"a message built from the pattern `{fmt}`") + "."
        verbs = re.findall(r"%[-+ 0-9.]*[a-zA-Z]", template)
        if len(verbs) == len(rest) and rest:
            it = iter(rest)
            filled = re.sub(
                r"%[-+ 0-9.]*[a-zA-Z]",
                lambda _: "[" + self._operand(next(it)) + "]",
                template,
            )
            filled = _tidy_text(filled)
            return self._emit(
                f'the message "{filled}"',
                " — each part in [square brackets] is filled in with that value",
            ) + "."
        cleaned = _tidy_text(template)
        if not rest and not verbs:
            extra = f", filling the blanks with {_join(fills)}" if fills else ""
            return self._emit(f'the message "{cleaned}"', extra) + "."
        return self._emit(
            f'text shaped like "{cleaned}"',
            ", using "
            + (_join([self._operand(r) for r in rest]) or "the values given"),
        ) + "."

    def _read_sentence(self, args: list[str]) -> str:
        prompt = None
        names: list[str] = []
        limits: list[str] = []
        i = 0
        while i < len(args):
            a = args[i]
            # settings such as -n, -t and -p swallow the word right after
            # them, which is NOT a name to store the answer in. (`-a list`
            # is different: there the word after it IS the name, so it falls
            # through to be recorded below.)
            flag = re.fullmatch(r"-([A-Za-z]+)", a)
            last = flag.group(1)[-1] if flag else ""
            if last and last in "pnNtdui" and i + 1 < len(args):
                setting = args[i + 1].strip("\"'")
                if last == "p":
                    prompt = setting
                elif last in "nN":
                    unit = "letter" if setting == "1" else "letters"
                    limits.append(
                        f"stopping as soon as they have typed {setting} {unit}"
                    )
                elif last == "t":
                    unit = "second" if setting == "1" else "seconds"
                    limits.append(
                        f"giving up if they take longer than {setting} {unit}"
                    )
                i += 2
                continue
            if a.startswith("-"):
                i += 1
                continue
            names.append(a)
            i += 1
        for n in names:
            self.known.add(n)
        stored = (
            f"save their answer as a value called {quote(names[0])}"
            if len(names) == 1
            else (
                "split their answer into values called "
                + _join([quote(n) for n in names])
                if names
                else "save their answer for later"
            )
        )
        extra = ", " + _join(limits) if limits else ""
        if prompt:
            return (
                f'Ask the person at the keyboard: "{prompt}" — then '
                f"{stored}{extra}."
            )
        return (
            f"Wait for the person at the keyboard to type something and "
            f"press Enter, then {stored}{extra}."
        )

    # ---- grep / tar / find --------------------------------------------

    def _grep_sentence(self, args, flags, plain) -> str:
        pat = plain[0] if plain else "…"
        files = plain[1:]
        pdesc = self._operand(pat)
        if not pdesc.startswith("the text"):
            pdesc = f"the text {pdesc}"
        keep = "leaving out" if "v" in flags else "keeping only"
        if "q" in flags:
            where = (
                f"the file {self._path_desc(files[0])}" if files else "its input"
            )
            return f"Quietly check whether {where} contains {pdesc}."
        if files:
            fdesc = _join([f"the file {self._path_desc(f)}" for f in files])
            if "c" in flags:
                return f"Count how many lines of {fdesc} contain {pdesc}."
            shown = {"screen": "display", "pipe": "pass on"}.get(
                self._out_mode, "pick out"
            )
            if "v" in flags:
                lead = shown[0].upper() + shown[1:]
                return (
                    f"{lead} every line of {fdesc} that does NOT contain "
                    f"{pdesc}."
                )
            return f"Search {fdesc} and {shown} every line containing {pdesc}."
        return f"Go through its input, {keep} the lines containing {pdesc}."

    def _tar_sentence(self, args) -> str:
        if not args:
            return "Work with a bundled-up archive file."
        flags = args[0].lstrip("-")
        rest = [a for a in args[1:]]
        archive = rest[0] if "f" in flags and rest else None
        targets = rest[1:] if archive else rest
        zipped = "compressed " if ("z" in flags or "j" in flags) else ""
        if "c" in flags:
            what = (
                _join([f"the file or folder {self._path_desc(t)}" for t in targets])
                or "the files given"
            )
            if archive:
                return (
                    f"Pack {what} into a single {zipped}archive file "
                    f"{self._path_desc(archive)}."
                )
            return f"Pack {what} into a single {zipped}archive file."
        if "x" in flags:
            if archive:
                return (
                    f"Unpack everything inside the {zipped}archive file "
                    f"{self._path_desc(archive)}."
                )
            return f"Unpack everything inside the {zipped}archive it is given."
        if "t" in flags and archive:
            return (
                f"List what is stored inside the archive file "
                f"{self._path_desc(archive)}."
            )
        return f"Work with an archive file: `tar {' '.join(args)}`."

    def _find_sentence(self, args) -> str:
        where = None
        kind = "files or folders"
        name_pat = None
        age = None
        action = {
            "screen": "display each one it finds",
            "pipe": "pass on each one it finds",
        }.get(self._out_mode, "write out each one it finds")
        i = 0
        while i < len(args):
            a = args[i]
            if a == "-name" and i + 1 < len(args):
                name_pat = args[i + 1].strip("\"'")
                i += 2
                continue
            if a == "-type" and i + 1 < len(args):
                kind = {"f": "files", "d": "folders"}.get(args[i + 1], kind)
                i += 2
                continue
            if a == "-mtime" and i + 1 < len(args):
                n = args[i + 1]
                if n.startswith("+"):
                    age = f"last changed more than {n[1:]} days ago"
                elif n.startswith("-"):
                    age = f"changed within the last {n[1:]} days"
                else:
                    age = f"last changed exactly {n} days ago"
                i += 2
                continue
            if a == "-delete":
                action = "delete each one it finds"
                i += 1
                continue
            if a == "-exec":
                tail = []
                i += 1
                while i < len(args) and args[i] not in (";", "\\;", "+"):
                    tail.append(args[i])
                    i += 1
                shown = " ".join(t for t in tail if t != "{}")
                action = f"run `{shown}` on each one it finds"
                i += 1
                continue
            if not a.startswith("-") and where is None:
                where = a
                i += 1
                continue
            i += 1
        place = (
            f"the folder {self._path_desc(where)}" if where else "the current folder"
        )
        named = f" whose names match `{name_pat}`" if name_pat else ""
        aged = f" that were {age}" if age else ""
        return (
            f"Look through {place} (and everything inside it) for "
            f"{kind}{named}{aged}, and {action}."
        )

    # ------------------------------------------------------------------
    # values: words, expansions, substitutions, arithmetic
    # ------------------------------------------------------------------

    def _is_simple_word(self, w: str) -> bool:
        masked = _mask(w)
        return bool(
            re.fullmatch(r"[\w./*?@:+=%-]+", masked)
            or re.fullmatch(r'"~*"|\'~*\'', masked)
            or re.fullmatch(r"\$\w+|\$\{~*\}|\$\{\w[^}]*\}", masked)
            or re.fullmatch(r'"?\$\([^()]*\)"?', masked)
            or re.fullmatch(r'"?\$\(\([^()]*\)\)"?', masked)
        )

    def _positional(self, digit: str) -> str:
        whose = "these instructions" if self._in_func() else "the program"
        ordinal = _ORDINALS.get(digit, f"number-{digit}")
        return f"the {ordinal} input given to {whose}"

    def _special_var(self, ch: str) -> str | None:
        whose = "these instructions" if self._in_func() else "the program"
        if ch in _ORDINALS or ch.isdigit():
            if ch == "0":
                return "the name this script was started with"
            return self._positional(ch)
        if ch in ("@", "*"):
            return f"all the inputs given to {whose}"
        if ch == "#":
            return f"how many inputs were given to {whose}"
        if ch == "?":
            return (
                "the success report of the previous step (0 means it worked)"
            )
        if ch == "$":
            return "this script's own process number"
        if ch == "!":
            return "the process number of the last background step"
        return None

    def _var_desc(self, name: str) -> str:
        if name in _NAMED_VARS:
            return _NAMED_VARS[name]
        special = self._special_var(name)
        if special:
            return special
        return f"the value of {quote(name)}"

    def _pname_desc(self, name: str) -> str:
        """Describe a name that may also be a positional or special mark."""
        if re.fullmatch(_IDENT, name):
            return self._var_desc(name)
        m = re.fullmatch(r"(%s)\[(.+)\]" % _IDENT, name)
        if m:
            return self._table_item(m.group(1), m.group(2))
        return self._special_var(name) or f"the value of `${name}`"

    def _table_item(self, name: str, key: str) -> str:
        """One entry of a list or lookup table: ``counts[$word]``.

        The key is a word in its own right — never glue a `$` in front of it,
        or a plain `$word` turns into the `$$` of a process number.
        """
        table = quote(name)
        key = (key or "").strip()
        bare = key
        if len(bare) >= 2 and bare[0] in "\"'" and bare[-1] == bare[0]:
            bare = bare[1:-1]
        vm = re.fullmatch(r"\$(%s)|\$\{(%s)\}" % (_IDENT, _IDENT), bare)
        if name in self.assoc:
            if vm:
                return (
                    f"the entry named by {quote(vm.group(1) or vm.group(2))} "
                    f"in the lookup table {table}"
                )
            if "$" not in bare and "`" not in bare:
                return f'the entry named "{bare}" in the lookup table {table}'
            return (
                f"the entry named by {self._operand(key)} in the lookup table "
                f"{table}"
            )
        if vm or "$" in bare or "`" in bare:
            picker = self._operand(key)
        elif _NUMBER.match(bare):
            ordinal = {"0": "first", "1": "second", "2": "third"}.get(bare)
            if ordinal:
                return f"the {ordinal} item in the list {table}"
            return (
                f"the item at position {bare} (counting from 0) in the list "
                f"{table}"
            )
        else:
            # a bare word here is read as a value, not as literal letters
            picker = self._operand("$" + bare)
        return f"the item that {picker} picks out of the list {table}"

    def _expansion(self, inner: str) -> str:
        """Describe the inside of a ${…} expansion."""
        inner = inner.strip()
        m = re.match(r"^#(%s)\[@\]$" % _IDENT, inner)
        if m:
            return f"how many items the list {quote(m.group(1))} holds"
        m = re.match(r"^#(%s)$" % _IDENT, inner)
        if m:
            return f"how many characters {quote(m.group(1))} holds"
        m = re.match(r"^!(%s)\[([@*])\]$" % _IDENT, inner)
        if m:
            if m.group(1) in self.assoc:
                return f"all the entry names in the lookup table {quote(m.group(1))}"
            return f"all the positions in the list {quote(m.group(1))}"
        m = re.match(r"^(%s)\[([@*])\]$" % _IDENT, inner)
        if m:
            return f"all the items in the list {quote(m.group(1))}"
        m = re.match(r"^(%s)\[(\d+)\]$" % _IDENT, inner)
        if m:
            pos = m.group(2)
            ordinal = {"0": "first", "1": "second", "2": "third"}.get(pos)
            if ordinal:
                return f"the {ordinal} item in the list {quote(m.group(1))}"
            return (
                f"the item at position {pos} (counting from 0) in the list "
                f"{quote(m.group(1))}"
            )
        m = re.match(r"^(%s)\[(.+)\]$" % _IDENT, inner)
        if m:
            return self._table_item(m.group(1), m.group(2))
        m = re.match(r"^([\w@*#?]+(?:\[[^\]]*\])?):-(.*)$", inner)
        if m:
            fallback = self._operand(m.group(2)) if m.group(2) else "nothing"
            return f"{self._pname_desc(m.group(1))} (or {fallback} if it is empty)"
        m = re.match(r"^([\w@*#?]+(?:\[[^\]]*\])?):=(.*)$", inner)
        if m:
            fallback = self._operand(m.group(2)) if m.group(2) else "nothing"
            return (
                f"{self._pname_desc(m.group(1))} (first setting it to "
                f"{fallback} if it is empty)"
            )
        m = re.match(r"^(%s)(%%{1,2})(.+)$" % _IDENT, inner)
        if m:
            return (
                f"the value of {quote(m.group(1))} with `{m.group(3)}` "
                "trimmed off the end"
            )
        m = re.match(r"^(%s)(#{1,2})(.+)$" % _IDENT, inner)
        if m:
            return (
                f"the value of {quote(m.group(1))} with `{m.group(3)}` "
                "trimmed off the start"
            )
        m = re.match(r"^(%s)//?([^/]+)/(.*)$" % _IDENT, inner)
        if m:
            return (
                f"the value of {quote(m.group(1))} with `{m.group(2)}` "
                f'replaced by "{m.group(3)}"'
            )
        m = re.match(r"^(%s)\^\^$" % _IDENT, inner)
        if m:
            return f"the value of {quote(m.group(1))} in ALL CAPITAL letters"
        m = re.match(r"^(%s),,$" % _IDENT, inner)
        if m:
            return f"the value of {quote(m.group(1))} in all lowercase letters"
        m = re.match(r"^(%s):(\d+):?(\d+)?$" % _IDENT, inner)
        if m:
            take = f", taking {m.group(3)} characters" if m.group(3) else ""
            return (
                f"part of {quote(m.group(1))}, starting {m.group(2)} "
                f"characters in{take}"
            )
        if re.fullmatch(_IDENT, inner):
            return self._var_desc(inner)
        special = self._special_var(inner)
        if special:
            return special
        return f"the value worked out from `${{{inner}}}`"

    def _subst_desc(self, cmd: str) -> str | None:
        """A friendly noun phrase for what $(cmd) stands for, or None."""
        cmd = cmd.strip()
        m = re.match(r"^date\s+['\"]?\+(.+?)['\"]?$", cmd)
        if m:
            return f"the current date and time, written as {self._date_fmt('+' + m.group(1))}"
        if cmd == "date":
            return "the current date and time"
        if cmd == "pwd":
            return "the name of the folder the script is currently in"
        if cmd == "whoami":
            return "the name of the person running this script"
        if cmd == "hostname":
            return "this computer's name"
        m = re.match(r"^basename\s+(\S+)$", cmd)
        if m:
            return (
                f"just the last part (the file name) of the path "
                f"{self._path_desc(m.group(1))}"
            )
        m = re.match(r"^dirname\s+(\S+)$", cmd)
        if m:
            return f"just the folder part of the path {self._path_desc(m.group(1))}"
        m = re.match(r"^wc\s+-l\s*<?\s*(\S+)$", cmd)
        if m:
            return f"how many lines the file {self._path_desc(m.group(1))} holds"
        m = re.match(r"^cat\s+(\S+)$", cmd)
        if m:
            return f"the entire contents of the file {self._path_desc(m.group(1))}"
        m = re.match(r"^seq\s+(\S+)\s+(\S+)$", cmd)
        if m:
            return (
                f"the numbers from {self._operand(m.group(1))} to "
                f"{self._operand(m.group(2))}"
            )
        if cmd == "mktemp":
            return "the name of a brand-new scratch file to work in"
        if cmd == "mktemp -d":
            return "the name of a brand-new scratch folder to work in"
        return None

    def _date_fmt(self, fmt: str) -> str:
        fmt = fmt.strip("\"'").lstrip("+")
        for pattern, words in _DATE_HINTS:
            if fmt == pattern:
                return words
        return f"the pattern `{fmt}` describes"

    def _arith_value(self, expr: str) -> str:
        expr = expr.strip()
        peels = 0
        # cap the unwrapping so a wall of brackets cannot take forever; past
        # the cap the sum is simply quoted verbatim
        while expr.startswith("(") and expr.endswith(")") and peels < 24:
            peels += 1
            depth = 0
            whole = True
            for i, ch in enumerate(expr):
                depth += (ch == "(") - (ch == ")")
                if depth == 0 and i != len(expr) - 1:
                    whole = False
                    break
            if not whole:
                break
            expr = expr[1:-1].strip()
        if _NUMBER.match(expr):
            return expr
        m = re.match(r"^\$?(%s)$" % _IDENT, expr)
        if m:
            return quote(m.group(1))
        m = re.match(r"^\$\{(.+)\}$", expr, re.S)
        if m:
            return self._expansion(m.group(1))
        # one kind of + - * / % operator joining simple pieces
        for op, word in (
            ("+", " plus "),
            ("-", " minus "),
            ("*", " times "),
            ("/", " divided by "),
        ):
            depth = 0
            spots = []
            ok = True
            for i, ch in enumerate(expr):
                if ch in "({[":
                    depth += 1
                elif ch in ")}]":
                    depth -= 1
                elif depth == 0 and ch in "+-*/%":
                    if ch == op and not (
                        ch == "-" and (i == 0 or expr[i - 1] in "+-*/%( ")
                        and (i == 0 or not expr[:i].strip())
                    ):
                        spots.append(i)
                    elif ch != op:
                        ok = False
                        break
            if ok and spots:
                pieces = []
                start = 0
                for i in spots:
                    pieces.append(expr[start:i])
                    start = i + 1
                pieces.append(expr[start:])
                if any("(" in p for p in pieces):
                    # a bracketed group changes the order the sums happen in;
                    # flattening it into words would state the wrong answer
                    break
                return word.join(self._arith_value(p) for p in pieces)
        m = re.match(r"^(.+?)%(.+)$", expr)
        if m and "(" not in expr:
            return (
                f"the remainder of dividing {self._arith_value(m.group(1))} "
                f"by {self._arith_value(m.group(2))}"
            )
        return f"the result of the calculation `{expr}`"

    def _path_desc(self, w: str) -> str:
        """Describe a word standing for a file or folder name."""
        w = w.strip()
        stripped = w
        if len(w) >= 2 and w[0] == '"' and w[-1] == '"':
            stripped = w[1:-1]
        elif len(w) >= 2 and w[0] == "'" and w[-1] == "'":
            return quote(w[1:-1])
        m = re.match(r"^\$(%s)$|^\$\{(%s)\}$" % (_IDENT, _IDENT), stripped)
        if m:
            return f"named in {quote(m.group(1) or m.group(2))}"
        if "$" not in stripped and "`" not in stripped:
            return quote(stripped)
        template, fills = self._string_parts('"' + stripped + '"')
        if template is not None and fills:
            if len(fills) == 1:
                return f'named "{template}" (the blank filled in with {fills[0]})'
            return (
                f'named "{template}" (the blanks filled in with '
                f"{_join(fills)}, in that order)"
            )
        return f"at `{w}`"

    def _operand(self, w: str) -> str:
        """Describe one word used as a value."""
        w = (w or "").strip()
        if not w:
            return "nothing"
        if _NUMBER.match(w):
            return w
        if len(w) >= 2 and w[0] == "'" and w[-1] == "'":
            return f'the text "{w[1:-1]}"'
        if len(w) >= 2 and w[0] == '"' and w[-1] == '"':
            inner = w[1:-1]
            m = re.match(r"^\$(%s)$|^\$\{(%s)\}$" % (_IDENT, _IDENT), inner)
            if m:
                return self._var_desc(m.group(1) or m.group(2))
            m = re.match(r"^\$(.)$", inner)
            if m and self._special_var(m.group(1)):
                return self._special_var(m.group(1))
            m = re.match(r"^\$\{(.+)\}$", inner)
            if m:
                return self._expansion(m.group(1))
            m = re.match(r"^\$\(\((.+)\)\)$", inner, re.S)
            if m:
                return self._arith_value(m.group(1))
            m = re.match(r"^\$\((.+)\)$", inner, re.S)
            if m:
                return self._subst_desc(m.group(1)) or (
                    f"whatever the command `{m.group(1).strip()}` prints"
                )
            template, fills = self._string_parts(w)
            if template is not None:
                if not fills:
                    return f'the text "{template}"'
                if len(fills) == 1:
                    return (
                        f'the text "{template}", with the blank filled in by '
                        f"{fills[0]}"
                    )
                return (
                    f'the text "{template}", with the blanks filled in by '
                    f"{_join(fills)} (in that order)"
                )
            return f"the text {w}"
        m = re.match(r"^\$(%s)$" % _IDENT, w)
        if m:
            return self._var_desc(m.group(1))
        m = re.match(r"^\$(.)$", w)
        if m and self._special_var(m.group(1)):
            return self._special_var(m.group(1))
        m = re.match(r"^\$\{(.+)\}$", w, re.S)
        if m:
            return self._expansion(m.group(1))
        m = re.match(r"^\$\(\((.+)\)\)$", w, re.S)
        if m:
            return self._arith_value(m.group(1))
        m = re.match(r"^\$\((.+)\)$", w, re.S)
        if m:
            return self._subst_desc(m.group(1)) or (
                f"whatever the command `{m.group(1).strip()}` prints"
            )
        m = re.match(r"^`(.+)`$", w, re.S)
        if m:
            return self._subst_desc(m.group(1)) or (
                f"whatever the command `{m.group(1).strip()}` prints"
            )
        if re.fullmatch(r"[\w./@:,+-]+", w):
            return f'the text "{w}"'
        if "$" in w or "*" in w or "?" in w:
            template, fills = self._string_parts('"' + w + '"')
            if template is not None and fills:
                if len(fills) == 1:
                    return (
                        f'the text "{template}", with the blank filled in by '
                        f"{fills[0]}"
                    )
                return (
                    f'the text "{template}", with the blanks filled in by '
                    f"{_join(fills)} (in that order)"
                )
        return f"`{w}`"

    # ---- "template with blanks" for double-quoted text ------------------

    def _string_parts(self, literal: str):
        """'"Backup saved to $archive"' -> ('Backup saved to ___',
        ["the value of 'archive'"]) — or (None, None) if not a plain string."""
        lit = literal.strip()
        if len(lit) >= 2 and lit[0] == "'" and lit[-1] == "'":
            return lit[1:-1], []
        if not (len(lit) >= 2 and lit[0] == '"' and lit[-1] == '"'):
            return None, None
        if _mask(lit) != '"' + "~" * (len(lit) - 2) + '"':
            # embedded quotes ended early — not one whole literal
            if not re.fullmatch(r'"(?:\\.|[^"\\])*"', lit):
                return None, None
        body = lit[1:-1]
        parts: list[str] = []
        fills: list[str] = []
        buf = ""
        i = 0
        while i < len(body):
            ch = body[i]
            if ch == "\\" and i + 1 < len(body):
                # \n and \t stand for the line break / gap they produce, not
                # for the letters "n" and "t"
                buf += _ESCAPE_TEXT.get(body[i + 1], body[i + 1])
                i += 2
                continue
            if ch == "$" and i + 1 < len(body):
                nxt = body[i + 1]
                if nxt == "{":
                    depth = 1
                    j = i + 2
                    while j < len(body) and depth:
                        depth += (body[j] == "{") - (body[j] == "}")
                        j += 1
                    parts.append(buf)
                    buf = ""
                    fills.append(self._expansion(body[i + 2 : j - 1]))
                    parts.append("___")
                    i = j
                    continue
                if nxt == "(":
                    depth = 1
                    j = i + 2
                    while j < len(body) and depth:
                        depth += (body[j] == "(") - (body[j] == ")")
                        j += 1
                    inner = body[i + 2 : j - 1]
                    parts.append(buf)
                    buf = ""
                    if inner.startswith("(") and inner.endswith(")"):
                        fills.append(self._arith_value(inner[1:-1]))
                    else:
                        fills.append(
                            self._subst_desc(inner)
                            or f"whatever the command `{inner.strip()}` prints"
                        )
                    parts.append("___")
                    i = j
                    continue
                m = re.match(r"^(%s)" % _IDENT, body[i + 1 :])
                if m:
                    parts.append(buf)
                    buf = ""
                    fills.append(self._var_desc(m.group(1)))
                    parts.append("___")
                    i += 1 + len(m.group(1))
                    continue
                special = self._special_var(nxt)
                if special:
                    parts.append(buf)
                    buf = ""
                    fills.append(special)
                    parts.append("___")
                    i += 2
                    continue
            if ch == "`":
                j = body.find("`", i + 1)
                if j > i:
                    inner = body[i + 1 : j]
                    parts.append(buf)
                    buf = ""
                    fills.append(
                        self._subst_desc(inner)
                        or f"whatever the command `{inner.strip()}` prints"
                    )
                    parts.append("___")
                    i = j + 1
                    continue
            buf += ch
            i += 1
        parts.append(buf)
        return "".join(parts), fills
