"""Plain-English translator for JavaScript.

Line-based: uses :func:`code_decoder.core.iter_code_lines` for brace nesting
and a length-preserving string mask so operators and comment marks inside
string literals never confuse the parsing. Every unrecognized line falls back
to quoting the code verbatim — :meth:`translate` never raises.
"""

from __future__ import annotations

import re

from ..core import Translator, register, iter_code_lines, quote

# Same literal shapes core.mask_strings recognizes, but we substitute with a
# length-preserving filler so character positions found in the masked line can
# be used to slice the original line.
_STRING_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
    r"|`(?:\\.|[^`\\])*`"
)

_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
_IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*")

_KEYWORDS = {
    "if", "else", "for", "while", "do", "switch", "case", "default",
    "return", "function", "class", "new", "try", "catch", "finally",
    "throw", "break", "continue", "const", "let", "var", "typeof",
    "instanceof", "in", "of", "await", "async", "yield", "delete",
    "void", "this", "super", "import", "export", "extends", "static",
}


def _mask(line: str) -> str:
    """Blank out string contents but keep the line's length unchanged."""
    return _STRING_RE.sub(
        lambda m: m.group(0)[0] + "\x00" * (len(m.group(0)) - 2) + m.group(0)[-1],
        line,
    )


def _flatten_block_comments(code: str) -> str:
    """Turn /* ... */ comments into // lines so they become programmer notes."""

    def repl(m: re.Match) -> str:
        text = m.group(1)
        lines = [ln.strip().strip("*").strip() for ln in text.splitlines()]
        lines = [ln for ln in lines if ln]
        return "\n".join("// " + ln for ln in lines)

    try:
        return re.sub(r"/\*+(.*?)\*+/", repl, code, flags=re.S)
    except re.error:  # pragma: no cover - defensive
        return code


def _split_top(expr: str, sep: str) -> list[str]:
    """Split on a single character at nesting depth 0, ignoring strings."""
    masked = _mask(expr)
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(masked):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append(expr[start:i])
            start = i + 1
    parts.append(expr[start:])
    return parts


def _find_top(expr: str, token: str) -> int:
    """Index of a token at nesting depth 0 (outside strings), or -1."""
    masked = _mask(expr)
    depth = 0
    i = 0
    while i < len(masked):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and masked.startswith(token, i):
            return i
        i += 1
    return -1


def _join_words(items: list[str]) -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _plural(name: str) -> str:
    """Naive plural of a class name, for 'a blueprint for making dogs'."""
    word = name.strip()
    lowered = word[0].lower() + word[1:] if word else word
    if re.search(r"[^aeiou]y$", lowered):
        return lowered[:-1] + "ies"
    if lowered.endswith(("s", "x", "z", "ch", "sh")):
        return lowered + "es"
    return lowered + "s"


@register
class JavaScriptTranslator(Translator):
    name = "javascript"
    display_name = "JavaScript"
    aliases = ("js", "node", "ecmascript")
    extensions = (".js", ".mjs", ".jsx")
    signature_patterns = (
        r"\bconsole\.(?:log|warn|error|info)\s*\(",
        r"\blet\s+[A-Za-z_$][\w$]*\s*=",
        r"\bconst\s+[A-Za-z_$][\w$]*\s*=",
        r"\bfunction\s*[\w$]*\s*\([^)]*\)\s*\{",
        r"\)\s*=>",
        r"=>\s*\{",
        r"[!=]==",
        r"\bimport\s+.+\s+from\s+['\"]",
        r"\bdocument\.[\w$]+",
        r"\bmodule\.exports\b",
        r"\brequire\s*\(\s*['\"]",
        r"\bawait\s+fetch\b",
    )

    # ------------------------------------------------------------------
    # entry point
    # ------------------------------------------------------------------

    def translate(self, code: str):
        exp = self.new_explanation()
        try:
            source = _flatten_block_comments(str(code))
        except Exception:  # pragma: no cover - defensive
            source = str(code)
        class_depths: list[int] = []
        switch_depths: list[int] = []
        array_depth: int | None = None  # inside a multi-line [ ... ] literal
        for depth, line in iter_code_lines(source):
            try:
                # Leave class context once we are back at (or above) its level.
                while class_depths and depth <= class_depths[-1]:
                    class_depths.pop()
                while switch_depths and depth <= switch_depths[-1]:
                    switch_depths.pop()

                masked = _mask(line)

                # Comments ------------------------------------------------
                note = None
                ci = masked.find("//")
                if ci == 0:
                    exp.add(depth, self._note(line[2:]))
                    continue
                if ci > 0:
                    note = line[ci + 2:].strip()
                    line = line[:ci].rstrip()
                    masked = masked[:ci].rstrip()
                if not line:
                    if note:
                        exp.add(depth, self._note(note))
                    continue

                # Items of a multi-line array literal ---------------------
                if array_depth is not None:
                    if line.lstrip().startswith("]"):
                        array_depth = None
                        continue
                    item = line.rstrip(",").strip()
                    if item:
                        exp.add(depth + 1, f"One item: {self._value(item)}.")
                    if note:
                        exp.add(depth + 1, self._note(note))
                    continue

                # Indent the bodies of switch cases one extra level, so the
                # steps of each case sit visibly under their case label.
                stripped = line.strip()
                is_case_label = bool(
                    re.match(r"^(case\b.*|default\s*):?", _mask(stripped))
                    and _mask(stripped).rstrip().endswith(":")
                )
                bonus = 0
                for sd in switch_depths:
                    if depth > sd and not (is_case_label and depth == sd + 1):
                        bonus += 1
                disp = depth + bonus

                # `break` inside a switch leaves the cases, not a loop.
                if (
                    switch_depths
                    and depth > switch_depths[-1]
                    and stripped.rstrip(";").strip() == "break"
                ):
                    exp.add(disp, "Stop this case here and skip past the remaining cases.")
                    if note:
                        exp.add(disp, self._note(note))
                    continue

                sentence, opens_array, is_class = self._line_sentence(
                    line, masked, depth, class_depths
                )
                if opens_array:
                    array_depth = depth
                if is_class:
                    class_depths.append(depth)
                if re.match(r"^\}?\s*switch\s*\(", _mask(stripped)) and _mask(
                    stripped
                ).rstrip().endswith("{"):
                    switch_depths.append(depth)
                if sentence:
                    exp.add(disp, sentence)
                if note:
                    exp.add(disp, self._note(note))
            except Exception:
                try:
                    exp.add(depth, f"Run this instruction: `{line}`.")
                except Exception:  # pragma: no cover - defensive
                    pass
        return exp

    # ------------------------------------------------------------------
    # one line -> one sentence
    # ------------------------------------------------------------------

    def _line_sentence(self, line, masked, depth, class_depths):
        """Return (sentence_or_None, opens_multiline_array, opened_class)."""
        stripped = line.strip().rstrip(";").strip()
        m = re.match(r"^\}?\s*else\s+if\s*\((.*)\)\s*\{?$", _mask(stripped))
        if m:
            cond = self._inner(stripped, "(", ")")
            return (f"Otherwise, if {self._condition(cond)}, then:", False, False)
        if re.fullmatch(r"\}?\s*else\s*\{?", stripped):
            return ("Otherwise:", False, False)
        m = re.match(r"^\}?\s*catch\s*(?:\(([^)]*)\))?\s*\{?$", stripped)
        if m:
            name = (m.group(1) or "").strip()
            extra = f" (the problem is called {quote(name)})" if name else ""
            return (
                f"If anything went wrong above, do the following instead{extra}:",
                False,
                False,
            )
        if re.fullmatch(r"\}?\s*finally\s*\{?", stripped):
            return (
                "Afterwards, whether or not something went wrong, do the following:",
                False,
                False,
            )
        m = re.match(r"^\}\s*while\s*\((.*)\)$", _mask(stripped))
        if m:
            cond = self._inner(stripped, "(", ")")
            return (
                f"Repeat all of the steps above as long as {self._condition(cond)}.",
                False,
                False,
            )

        # Pure structural punctuation carries no meaning of its own.
        if re.fullmatch(r"[{}\[\]();,]+", stripped or line.strip()):
            return (None, False, False)

        # Header lines (end with an opening brace).
        if masked.rstrip().rstrip(";").endswith("{"):
            head = line.strip().rstrip(";").strip()
            head = head[: len(head) - 1].strip() if head.endswith("{") else head
            return self._header(head, depth, class_depths)

        # A declaration that opens a multi-line array literal.
        m = re.match(r"^(?:export\s+)?(?:const|let|var)\s+([\w$]+)\s*=\s*\[$", stripped)
        if m:
            return (
                f"Create a list called {quote(m.group(1))} containing the following items:",
                True,
                False,
            )

        # An object entry that opens a multi-line array: `classes: [`
        m = re.match(r"^(['\"]?)([\w$ ]+)\1\s*:\s*\[$", _mask(stripped))
        if m and m.group(2).strip() not in _KEYWORDS:
            return (
                f"Its {quote(m.group(2).strip())} is a list holding the "
                "following items:",
                True,
                False,
            )

        return (self._statement(stripped), False, False)

    # ------------------------------------------------------------------
    # block headers
    # ------------------------------------------------------------------

    def _header(self, head, depth, class_depths):
        """Sentence for a line that opens a `{ ... }` block."""
        exported = False
        if head.startswith("export default "):
            head, exported = head[len("export default "):], True
        elif head.startswith("export "):
            head, exported = head[len("export "):], True
        suffix = " (It is shared with other programs that use this file.)" if exported else ""
        masked = _mask(head)

        m = re.match(r"^if\s*\(", masked)
        if m:
            cond = self._inner(head, "(", ")")
            return (f"If {self._condition(cond)}, then:" + suffix, False, False)

        m = re.match(r"^for\s*\(", masked)
        if m:
            return (self._for_header(self._inner(head, "(", ")")) + suffix, False, False)

        m = re.match(r"^while\s*\(", masked)
        if m:
            cond = self._inner(head, "(", ")")
            return (
                f"As long as {self._condition(cond)}, keep repeating the following:" + suffix,
                False,
                False,
            )

        if re.fullmatch(r"do", head):
            return (
                "Do the following at least once (a condition at the end decides whether to repeat):",
                False,
                False,
            )

        m = re.match(r"^switch\s*\(", masked)
        if m:
            subject = self._inner(head, "(", ")")
            return (
                f"Look at {self._operand(subject)} and jump to whichever case below matches:",
                False,
                False,
            )

        if re.fullmatch(r"try", head):
            return (
                "Try the following steps, keeping watch in case something goes wrong:",
                False,
                False,
            )

        m = re.match(r"^class\s+([\w$]+)(?:\s+extends\s+([\w$.]+))?$", head)
        if m:
            name, base = m.group(1), m.group(2)
            sentence = (
                f"Define a blueprint called {quote(name)} for making {_plural(name)}"
            )
            if base:
                sentence += f", building on the {quote(base)} blueprint"
            return (sentence + ". It works like this:" + suffix, False, True)

        # function declarations (possibly async)
        m = re.match(r"^(async\s+)?function\s*\*?\s*([\w$]*)\s*\((.*)\)$", masked)
        if m:
            is_async = bool(m.group(1))
            name = m.group(2)
            params = self._inner(head, "(", ")")
            return (
                self._function_sentence(name, params, is_async) + suffix,
                False,
                False,
            )

        # arrow function with a block body: const f = (a, b) => {
        m = re.match(
            r"^(?:const|let|var)\s+([\w$]+)\s*=\s*(async\s*)?(?:\((.*)\)|([\w$]+))\s*=>$",
            masked,
        )
        if m:
            name = m.group(1)
            is_async = bool(m.group(2))
            params = head[m.start(3):m.end(3)] if m.group(3) is not None else m.group(4)
            return (
                self._function_sentence(name, params or "", is_async) + suffix,
                False,
                False,
            )

        # someList.forEach(item => {
        m = re.match(
            r"^([\w$][\w$.]*)\.forEach\(\s*(?:\(([^)]*)\)|([\w$]+))\s*=>$", masked
        )
        if m:
            coll, item = m.group(1), (m.group(2) or m.group(3) or "each one").strip()
            return (
                f"For each item in the list {quote(coll)} (calling it {quote(item)}), "
                "do the following:" + suffix,
                False,
                False,
            )

        # Inside a class body: constructor / methods
        inside_class = bool(class_depths) and depth == class_depths[-1] + 1
        m = re.match(r"^(?:async\s+)?(?:static\s+)?(?:get\s+|set\s+)?([\w$]+)\s*\((.*)\)$", masked)
        if m and inside_class and m.group(1) not in _KEYWORDS:
            name = m.group(1)
            params = self._inner(head, "(", ")")
            names = self._param_names(params)
            if name == "constructor":
                given = (
                    f" it is given {_join_words([quote(n) for n in names])} and"
                    if names
                    else ""
                )
                return (
                    f"Whenever a new one is created,{given} it does the following:",
                    False,
                    False,
                )
            given = (
                f" It needs to be given {_join_words([quote(n) for n in names])}."
                if names
                else ""
            )
            return (
                f"Give it an ability called {quote(name)}.{given} "
                "When someone uses it, it does the following:",
                False,
                False,
            )

        # object literal spread over several lines: const cart = {
        m = re.match(r"^(?:const|let|var)\s+([\w$]+)\s*=$", masked)
        if m:
            return (
                f"Create a collection of named details called {quote(m.group(1))}, "
                "holding the following:" + suffix,
                False,
                False,
            )

        # a call handed an anonymous callback: loadUsers(function (err, users) {
        m = re.match(
            r"^([\w$][\w$.]*)\s*\(\s*(?:async\s+)?function\s*\*?\s*[\w$]*\s*"
            r"\(([^)]*)\)\s*$",
            masked,
        )
        if not m:
            m = re.match(
                r"^([\w$][\w$.]*)\s*\(\s*(?:async\s*)?(?:\(([^)]*)\)|([\w$]+))"
                r"\s*=>\s*$",
                masked,
            )
            if m and m.group(2) is None:
                # normalize the single-parameter arrow form
                m = re.match(
                    r"^([\w$][\w$.]*)\s*\(\s*(?:async\s*)?(([\w$]+))\s*=>\s*$",
                    masked,
                )
        if m:
            fn_name = m.group(1)
            names = self._param_names((m.group(2) or "").strip())
            given = (
                f" It will be given {_join_words([quote(n) for n in names])}."
                if names
                else ""
            )
            return (
                f"Run the set of instructions called {quote(fn_name)}, handing "
                f"it a smaller set of instructions to run later.{given} "
                "That smaller set does the following:" + suffix,
                False,
                False,
            )

        # `key: value` opening a nested object, or anything else we don't know
        sentence = self._statement(head)
        if sentence.startswith("Run this instruction"):
            return (
                f"Under the instruction `{head}`, do the following:" + suffix,
                False,
                False,
            )
        return (sentence + " In detail:" + suffix, False, False)

    def _function_sentence(self, name, params, is_async):
        names = self._param_names(params)
        if name:
            sentence = f"Define a set of instructions called {quote(name)}."
        else:
            sentence = "Define a set of instructions (this one has no name)."
        if names:
            sentence += f" It needs to be given {_join_words([quote(n) for n in names])}."
        else:
            sentence += " It needs nothing to start."
        if is_async:
            sentence += " It is allowed to pause and wait for slow tasks."
        return sentence + " When used, it does the following:"

    def _param_names(self, params: str) -> list[str]:
        names = []
        for part in _split_top(params, ","):
            part = part.strip()
            if not part:
                continue
            part = _split_top(part, "=")[0].strip()  # drop default values
            m = _IDENT_RE.match(part.lstrip("."))
            names.append(m.group(0) if m and m.group(0) == part else f"`{part}`")
        return names

    # ------------------------------------------------------------------
    # for-loop headers
    # ------------------------------------------------------------------

    def _for_header(self, inner: str) -> str:
        masked = _mask(inner)
        m = re.match(r"^(?:const|let|var)\s+([\w$]+)\s+of\s+(.+)$", masked)
        if m:
            item = m.group(1)
            coll = inner[m.start(2):].strip()
            return (
                f"For each item in {self._operand(coll)} (calling it {quote(item)}), "
                "do the following:"
            )
        m = re.match(r"^(?:const|let|var)\s+([\w$]+)\s+in\s+(.+)$", masked)
        if m:
            key = m.group(1)
            coll = inner[m.start(2):].strip()
            return (
                f"For each named entry in {self._operand(coll)} (calling its name "
                f"{quote(key)}), do the following:"
            )
        parts = [p.strip() for p in _split_top(inner, ";")]
        if len(parts) == 3:
            init, cond, update = parts
            m_init = re.match(
                r"^(?:const|let|var)?\s*([\w$]+)\s*=\s*(.+)$", init
            )
            if m_init:
                var, start = m_init.group(1), m_init.group(2).strip()
                m_cond = re.match(
                    rf"^{re.escape(var)}\s*(<=|<)\s*(.+)$", cond
                )
                m_up = re.fullmatch(
                    rf"(?:{re.escape(var)}\+\+|\+\+{re.escape(var)}|{re.escape(var)}\s*\+=\s*1)",
                    update.replace(" ", ""),
                )
                if m_cond and m_up:
                    limit = m_cond.group(2).strip()
                    op = m_cond.group(1)
                    m_len = re.fullmatch(r"([\w$][\w$.]*)\.length", limit)
                    if start == "0" and m_len and op == "<":
                        return (
                            f"Go through the list {quote(m_len.group(1))} one item at a "
                            f"time (counting positions with {quote(var)}, starting at 0), "
                            "and do the following for each:"
                        )
                    if start == "0" and _NUMBER_RE.fullmatch(limit) and op == "<":
                        return (
                            f"Repeat the following {limit} times, counting {quote(var)} "
                            "up from 0:"
                        )
                    upper = (
                        f"up to and including {self._operand(limit)}"
                        if op == "<="
                        else f"up to (but not including) {self._operand(limit)}"
                    )
                    return (
                        f"Counting {quote(var)} from {self._operand(start)} {upper}, "
                        "repeat the following:"
                    )
            pieces = []
            if init:
                pieces.append(f"start with `{init}`")
            if cond:
                pieces.append(
                    f"keep repeating the following as long as {self._condition(cond)}"
                )
            if update:
                pieces.append(f"after each round, do `{update}`")
            if pieces:
                text = "; ".join(pieces)
                return (text[0].upper() + text[1:]) + ":"
        return f"Repeat the following (the loop is set up as `for ({inner})`):"

    # ------------------------------------------------------------------
    # simple statements
    # ------------------------------------------------------------------

    def _statement(self, line: str) -> str:
        line = line.strip().rstrip(";").strip()
        if not line:
            return ""
        masked = _mask(line)

        if line == "break":
            return "Stop here and leave this loop (or choice) right away."
        if line == "continue":
            return "Skip the rest of this round and start the next one."
        if line == "return":
            return "Stop here and hand control back to whoever used these instructions."

        m = re.match(r"^return\s+(.+)$", masked)
        if m:
            value = line[m.start(1):].strip()
            return f"Hand back {self._value(value)} as the answer."

        m = re.match(r"^throw\s+(.+)$", masked)
        if m:
            value = line[m.start(1):].strip()
            m_err = re.match(r"^new\s+\w*Error\s*\((.*)\)$", _mask(value))
            if m_err:
                msg = self._inner(value, "(", ")")
                return f"Stop everything here and report a problem, saying: {self._value(msg)}."
            return f"Stop everything here and report a problem: {self._value(value)}."

        # imports / exports ------------------------------------------------
        m = re.match(r"^import\s+(.+?)\s+from\s+(['\"])(.*)\2$", line)
        if m:
            what, module = m.group(1).strip(), m.group(3)
            what = what.strip("{} ")
            names = [quote(n.strip()) for n in what.split(",") if n.strip()]
            things = "tool" if len(names) == 1 else "tools"
            return (
                f"Bring in the {things} called {_join_words(names)} from the outside "
                f'package "{module}".'
            )
        m = re.match(r"^import\s+(['\"])(.*)\1$", line)
        if m:
            return f'Bring in the outside package "{m.group(2)}" so its setup runs.'
        m = re.match(r"^export\s+default\s+(.+)$", masked)
        if m:
            rest = line[m.start(1):].strip()
            if _IDENT_RE.fullmatch(rest):
                return (
                    f"Make {quote(rest)} available to other programs as the main thing "
                    "this file offers."
                )
            return (
                f"Make the following available to other programs as the main thing this "
                f"file offers: {self._value(rest)}."
            )
        if masked.startswith("export "):
            inner = self._statement(line[len("export "):])
            return inner + " (It is shared with other programs that use this file.)"
        m = re.match(r"^module\.exports\s*=\s*(.+)$", masked)
        if m:
            rest = line[m.start(1):].strip()
            return f"Make {self._value(rest)} available to other programs that use this file."

        # console output ---------------------------------------------------
        m = re.match(r"^console\.(log|info|warn|error)\s*\(", masked)
        if m:
            args = self._inner(line, "(", ")")
            described = _join_words(
                [self._value(a.strip()) for a in _split_top(args, ",") if a.strip()]
            ) or "a blank line"
            kind = m.group(1)
            if kind == "warn":
                return f"Show a warning on the screen: {described}."
            if kind == "error":
                return f"Show an error message on the screen: {described}."
            if "," in described or len(described) > 60:
                return f"Display this on the screen: {described}."
            return f"Display {described} on the screen."

        # declarations -------------------------------------------------
        m = re.match(r"^(const|let|var)\s+(.+)$", masked)
        if m and not re.match(r"^(const|let|var)\s+[\w$]+\s+(of|in)\b", masked):
            kind = m.group(1)
            rest = line[m.start(2):]
            sentences = []
            for part in _split_top(rest, ","):
                part = part.strip()
                if part:
                    sentences.append(self._declaration(kind, part))
            if sentences:
                return " ".join(sentences)

        # switch labels ------------------------------------------------
        m = re.match(r"^case\s+(.+):$", masked)
        if m:
            value = line[m.start(1):].rstrip(":").strip()
            return f"If it is {self._value(value)}:"
        if line == "default:":
            return "If none of the cases above matched:"

        # ++ / -- ------------------------------------------------------
        m = re.fullmatch(r"([\w$][\w$.]*)\s*\+\+|\+\+\s*([\w$][\w$.]*)", line)
        if m:
            return f"Increase {quote(m.group(1) or m.group(2))} by 1."
        m = re.fullmatch(r"([\w$][\w$.]*)\s*--|--\s*([\w$][\w$.]*)", line)
        if m:
            return f"Decrease {quote(m.group(1) or m.group(2))} by 1."

        # compound assignment -------------------------------------------
        m = re.match(r"^([\w$][\w$.\[\]\x00'\"]*)\s*([+\-*/])=\s*(.+)$", masked)
        if m and "==" not in masked:
            target = line[m.start(1):m.end(1)]
            value = line[m.start(3):].strip()
            verb = {
                "+": "Increase {t} by {v}.",
                "-": "Decrease {t} by {v}.",
                "*": "Multiply {t} by {v}.",
                "/": "Divide {t} by {v}.",
            }[m.group(2)]
            return verb.format(t=self._target(target), v=self._value(value))

        # plain assignment ----------------------------------------------
        eq = self._find_assignment(masked)
        if eq != -1:
            target = line[:eq].strip()
            value = line[eq + 1:].strip()
            if re.fullmatch(r"[\w$][\w$.\[\]\x00'\"]*", _mask(target)):
                # x = x + item  ->  Increase 'x' by item
                m_grow = re.match(
                    rf"^{re.escape(target)}\s*([+\-])\s*(.+)$", _mask(value)
                )
                if m_grow:
                    extra = value[m_grow.start(2):].strip()
                    verb = "Increase" if m_grow.group(1) == "+" else "Decrease"
                    return f"{verb} {self._target(target)} by {self._value(extra)}."
                m_this = re.match(r"^this\.([\w$]+)$", target)
                if m_this:
                    return (
                        f"Store {self._value(value)} inside this object, calling it "
                        f"its {quote(m_this.group(1))}."
                    )
                m_prop = re.match(r"^([\w$][\w$.]*)\.([\w$]+)$", target)
                if m_prop:
                    return (
                        f"Change the {quote(m_prop.group(2))} of "
                        f"{quote(m_prop.group(1))} to {self._value(value)}."
                    )
                return f"Change {quote(target)} to {self._value(value)}."

        # await ----------------------------------------------------------
        m = re.match(r"^await\s+(.+)$", masked)
        if m:
            rest = line[m.start(1):].strip()
            m_fetch = re.match(r"^fetch\s*\(", _mask(rest))
            if m_fetch:
                url = self._inner(rest, "(", ")")
                return (
                    f"Request data from {self._value(_split_top(url, ',')[0].strip())} "
                    "and wait for the reply."
                )
            return f"Do `{rest}` and wait for it to finish before moving on."

        # object literal entries: name: value ------------------------------
        m = re.match(r"^(['\"]?)([\w$ ]+)\1\s*:\s*(.+?),?$", masked)
        if m and m.group(2).strip() not in _KEYWORDS:
            key = m.group(2).strip()
            value = line[m.start(3):].rstrip(",").strip()
            return f"Its {quote(key)} is {self._value(value)}."

        # well-known list methods used as statements -----------------------
        m = re.match(r"^([\w$][\w$.]*)\.push\s*\(", masked)
        if m:
            args = self._inner(line, "(", ")")
            described = _join_words(
                [self._value(a.strip()) for a in _split_top(args, ",") if a.strip()]
            )
            return f"Add {described} to the end of the list {quote(m.group(1))}."
        m = re.match(r"^([\w$][\w$.]*)\.pop\s*\(\s*\)$", masked)
        if m:
            return f"Remove the last item from the list {quote(m.group(1))}."
        m = re.match(r"^([\w$][\w$.]*)\.shift\s*\(\s*\)$", masked)
        if m:
            return f"Remove the first item from the list {quote(m.group(1))}."
        m = re.match(
            r"^([\w$][\w$.]*)\.forEach\(\s*(?:\(([^)]*)\)|([\w$]+))\s*=>\s*(.+)\)$",
            masked,
        )
        if m:
            coll = m.group(1)
            item = (m.group(2) or m.group(3) or "each one").strip()
            body = line[m.start(4):line.rfind(")")].strip()
            inner = self._statement(body)
            inner = inner[0].lower() + inner[1:] if inner else f"do `{body}`"
            return (
                f"For each item in the list {quote(coll)} (calling it {quote(item)}), "
                f"{inner}"
            )

        # single-line if (with or without braces), possibly with an else ----
        m = re.match(r"^if\s*\(", masked)
        if m:
            cond = self._inner(line, "(", ")")
            close = self._matching_paren(line)
            rest = line[close + 1:].strip() if close != -1 else ""
            if rest:
                then_part, else_part = self._split_else(rest)
                then_text = self._inline_actions(then_part)
                sentence = f"If {self._condition(cond)}, then {then_text}"
                if else_part is not None:
                    sentence = sentence.rstrip(".")
                    sentence += (
                        f". Otherwise, {self._inline_actions(else_part)}"
                    )
                return sentence
            return f"If {self._condition(cond)}, then:"

        # bare function / method calls --------------------------------------
        m = re.fullmatch(r"([\w$]+)\s*\((.*)\)", masked)
        if m:
            name = m.group(1)
            args = self._inner(line, "(", ")")
            if name not in _KEYWORDS:
                return (
                    f"Run the set of instructions called {quote(name)}"
                    f"{self._giving(args)}."
                )
        m = re.fullmatch(r"([\w$][\w$.]*)\.([\w$]+)\s*\((.*)\)", masked)
        if m:
            obj, method = m.group(1), m.group(2)
            args = self._inner(line, "(", ")")
            return (
                f"Use the {quote(method)} ability of {quote(obj)}"
                f"{self._giving(args)}."
            )

        return f"Run this instruction: `{line}`."

    def _split_else(self, rest: str):
        """Split `{ a; } else { b; }` into (then_text, else_text_or_None)."""
        masked = _mask(rest)
        if masked.startswith("{"):
            close = self._matching_brace(rest)
            if close != -1:
                then_part = rest[1:close].strip()
                tail = rest[close + 1:].strip()
                m = re.match(r"^else\b\s*(.*)$", _mask(tail))
                if m:
                    else_part = tail[m.start(1):].strip()
                    if _mask(else_part).startswith("{"):
                        eclose = self._matching_brace(else_part)
                        if eclose != -1:
                            else_part = else_part[1:eclose].strip()
                    return then_part, else_part
                return then_part, None
        return rest, None

    def _inline_actions(self, block: str) -> str:
        """Describe one or more `;`-separated statements as running prose."""
        block = block.strip()
        if _mask(block).startswith("{") and self._matching_brace(block) == len(block) - 1:
            block = block[1:-1].strip()
        pieces = []
        for part in _split_top(block, ";"):
            part = part.strip()
            if not part:
                continue
            s = self._statement(part)
            if not s:
                continue
            pieces.append(s.rstrip(".").strip())
        if not pieces:
            return f"do `{block}`"
        text = "; after that, ".join(
            p[0].lower() + p[1:] if p else p for p in pieces
        )
        return text + "."

    def _matching_brace(self, line: str) -> int:
        masked = _mask(line)
        start = masked.find("{")
        if start == -1:
            return -1
        depth = 0
        for i in range(start, len(masked)):
            if masked[i] == "{":
                depth += 1
            elif masked[i] == "}":
                depth -= 1
                if depth == 0:
                    return i
        return -1

    def _declaration(self, kind: str, part: str) -> str:
        masked = _mask(part)
        eq = self._find_assignment(masked)
        if eq == -1:
            name = part.strip()
            if _IDENT_RE.fullmatch(name):
                return f"Create a value called {quote(name)} with nothing in it yet."
            return f"Run this instruction: `{kind} {part}`."
        name = part[:eq].strip()
        value = part[eq + 1:].strip()
        if not _IDENT_RE.fullmatch(name):
            unpacked = self._destructuring(name, value)
            if unpacked:
                return unpacked
            return f"Run this instruction: `{kind} {part}`."
        vmask = _mask(value)

        # one-line arrow function
        arrow = _find_top(value, "=>")
        if arrow != -1:
            params = value[:arrow].strip()
            if params.lower().startswith("async"):
                params = params[5:].strip()
            if params.startswith("(") and params.endswith(")"):
                params = params[1:-1]
            body = value[arrow + 2:].strip()
            names = self._param_names(params)
            given = (
                f"given {_join_words([quote(n) for n in names])}, "
                if names
                else "when used, "
            )
            return (
                f"Create a set of instructions called {quote(name)}: "
                f"{given}it works out and hands back {self._value(body)}."
            )

        # bring in a package
        m = re.match(r"^require\s*\(\s*(['\"])(.*)\1\s*\)$", value)
        if m:
            return (
                f'Bring in the outside package "{m.group(2)}" and call it '
                f"{quote(name)}."
            )

        # await fetch(...)
        m = re.match(r"^await\s+fetch\s*\(", vmask)
        if m:
            inner = self._inner(value, "(", ")")
            url = _split_top(inner, ",")[0].strip()
            return (
                f"Request data from {self._value(url)}, wait for the reply, and store "
                f"what comes back in a value called {quote(name)}."
            )
        m = re.match(r"^await\s+(.+)$", vmask)
        if m:
            rest = value[m.start(1):].strip()
            return (
                f"Do `{rest}`, wait for it to finish, and store the result in a value "
                f"called {quote(name)}."
            )

        # .map / .filter
        m = re.fullmatch(
            r"([\w$][\w$.]*)\.map\(\s*(?:\(([^)]*)\)|([\w$]+))\s*=>\s*(.+)\)",
            vmask,
        )
        if m:
            coll = m.group(1)
            item = (m.group(2) or m.group(3) or "each one").strip()
            body = value[m.start(4):value.rfind(")")].strip()
            return (
                f"Make a new list called {quote(name)} by going through each item in "
                f"{quote(coll)} (calling it {quote(item)}) and turning it into "
                f"{self._value(body)}."
            )
        m = re.fullmatch(
            r"([\w$][\w$.]*)\.filter\(\s*(?:\(([^)]*)\)|([\w$]+))\s*=>\s*(.+)\)",
            vmask,
        )
        if m:
            coll = m.group(1)
            item = (m.group(2) or m.group(3) or "each one").strip()
            body = value[m.start(4):value.rfind(")")].strip()
            return (
                f"Make a new list called {quote(name)} that keeps only the items in "
                f"{quote(coll)} (each one called {quote(item)}) where "
                f"{self._condition(body)}."
            )

        # new Something(...)
        m = re.match(r"^new\s+([\w$.]+)\s*\((.*)\)$", vmask)
        if m:
            cls = m.group(1)
            args = self._inner(value, "(", ")")
            return (
                f"Create a brand-new object from the {quote(cls)} blueprint"
                f"{self._giving(args)}, and call it {quote(name)}."
            )

        # array literal
        if value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            if not inner:
                return f"Create an empty list called {quote(name)}."
            items = _join_words(
                [self._value(i.strip()) for i in _split_top(inner, ",") if i.strip()]
            )
            return f"Create a list called {quote(name)} containing {items}."

        # object literal
        if value.startswith("{") and value.endswith("}"):
            inner = value[1:-1].strip()
            if not inner:
                return (
                    f"Create an empty collection of named details called {quote(name)}."
                )
            pairs = []
            for pair in _split_top(inner, ","):
                pair = pair.strip()
                if not pair:
                    continue
                bits = _split_top(pair, ":")
                if len(bits) == 2:
                    pairs.append(
                        f"its {quote(bits[0].strip())} is {self._value(bits[1].strip())}"
                    )
                else:
                    pairs.append(f"`{pair}`")
            return (
                f"Create a collection of named details called {quote(name)}: "
                f"{_join_words(pairs)}."
            )

        # ternary
        q = self._find_ternary(vmask)
        if q:
            cond, then_v, else_v = (
                value[: q[0]].strip(),
                value[q[0] + 1: q[1]].strip(),
                value[q[1] + 1:].strip(),
            )
            return (
                f"Create a value called {quote(name)}: if {self._condition(cond)}, "
                f"set it to {self._value(then_v)}; otherwise set it to "
                f"{self._value(else_v)}."
            )

        opening = (
            f"Create a value called {quote(name)}, permanently set to"
            if kind == "const"
            else f"Create a value called {quote(name)} and start it at"
        )
        return f"{opening} {self._value(value)}."

    def _destructuring(self, pattern: str, value: str):
        """`{ width, height = 10 } = thing` -> a take-apart sentence, or None."""
        pattern = pattern.strip()
        if not (
            (pattern.startswith("{") and pattern.endswith("}"))
            or (pattern.startswith("[") and pattern.endswith("]"))
        ):
            return None
        by_name = pattern.startswith("{")
        inner = pattern[1:-1].strip()
        described = []
        for piece in _split_top(inner, ","):
            piece = piece.strip()
            if not piece:
                continue
            eq = self._find_assignment(_mask(piece))
            if eq != -1:
                pname = piece[:eq].strip()
                default = piece[eq + 1:].strip()
                described.append(
                    f"{quote(pname)} (using {self._value(default)} if none "
                    "was given)"
                )
            elif _IDENT_RE.fullmatch(piece.lstrip(".")):
                if piece.startswith("..."):
                    described.append(
                        f"{quote(piece[3:])} (gathering up everything left over)"
                    )
                else:
                    described.append(quote(piece))
            else:
                described.append(f"`{piece}`")
        if not described:
            return None
        how = (
            "matching them up by name"
            if by_name
            else "taking the items in order"
        )
        return (
            f"From {self._value(value)}, take out {_join_words(described)}, "
            f"{how}."
        )

    # ------------------------------------------------------------------
    # expressions -> phrases
    # ------------------------------------------------------------------

    def _value(self, expr: str) -> str:
        """Describe an expression that produces a value."""
        expr = expr.strip().rstrip(";").strip()
        if not expr:
            return "nothing"
        masked = _mask(expr)

        if expr in ("null", "undefined"):
            return "nothing"
        if expr in ("true", "false"):
            return expr
        if _NUMBER_RE.fullmatch(expr):
            return expr
        if (
            len(expr) >= 2
            and expr[0] in "\"'"
            and expr[-1] == expr[0]
            and _STRING_RE.fullmatch(expr)
        ):
            content = expr[1:-1]
            return f'the text "{content}"' if content else "an empty text"
        if expr.startswith("`") and expr.endswith("`") and _STRING_RE.fullmatch(expr):
            return self._template(expr)

        if expr.startswith("..."):
            return f"all the items of {self._operand(expr[3:].strip())}"

        m = re.match(r"^await\s+(.+)$", masked)
        if m:
            rest = expr[m.start(1):].strip()
            return f"the result of `{rest}` (waiting for it to finish first)"

        m = re.match(r"^fetch\s*\(", masked)
        if m and masked.endswith(")"):
            inner = self._inner(expr, "(", ")")
            url = _split_top(inner, ",")[0].strip()
            return f"the data requested from {self._value(url)}"

        m = re.match(r"^new\s+([\w$.]+)\s*\((.*)\)$", masked)
        if m:
            cls = m.group(1)
            args = self._inner(expr, "(", ")")
            return (
                f"a brand-new object made from the {quote(cls)} blueprint"
                f"{self._giving(args)}"
            )

        # ternary
        q = self._find_ternary(masked)
        if q:
            cond = expr[: q[0]].strip()
            then_v = expr[q[0] + 1: q[1]].strip()
            else_v = expr[q[1] + 1:].strip()
            return (
                f"{self._value(then_v)} if {self._condition(cond)}, otherwise "
                f"{self._value(else_v)}"
            )

        if expr.startswith("[") and expr.endswith("]"):
            inner = expr[1:-1].strip()
            if not inner:
                return "an empty list"
            items = _join_words(
                [self._value(i.strip()) for i in _split_top(inner, ",") if i.strip()]
            )
            return f"a list containing {items}"

        if expr.startswith("{") and expr.endswith("}"):
            inner = expr[1:-1].strip()
            if not inner:
                return "an empty collection of named details"
            pairs = []
            for pair in _split_top(inner, ","):
                pair = pair.strip()
                if not pair:
                    continue
                bits = _split_top(pair, ":")
                if len(bits) == 2:
                    pairs.append(
                        f"{quote(bits[0].strip())} is {self._value(bits[1].strip())}"
                    )
                else:
                    pairs.append(f"`{pair}`")
            return f"a group of named details ({_join_words(pairs)})"

        m = re.fullmatch(r"([\w$][\w$.]*)\.length", expr)
        if m:
            return f"the number of items in {quote(m.group(1))}"

        # .length chained onto a call or lookup result
        m = re.fullmatch(r"(.+[\)\]])\.length", masked)
        if m and not self._has_top_operator(masked[: m.end(1)]):
            base = expr[: m.end(1)]
            return f"the number of items in {self._value(base)}"

        # .filter / .map with an old-style function callback
        m = re.fullmatch(
            r"([\w$][\w$.]*)\.filter\(\s*function\s*\(\s*([\w$]*)\s*\)\s*\{\s*"
            r"return\s+(.+?);?\s*\}\s*\)",
            masked,
        )
        if m:
            coll, item = m.group(1), m.group(2) or "each one"
            body = expr[m.start(3):m.end(3)].rstrip(";").strip()
            return (
                f"a list of only those items in {quote(coll)} (each called "
                f"{quote(item)}) where {self._condition(body)}"
            )
        m = re.fullmatch(
            r"([\w$][\w$.]*)\.map\(\s*function\s*\(\s*([\w$]*)\s*\)\s*\{\s*"
            r"return\s+(.+?);?\s*\}\s*\)",
            masked,
        )
        if m:
            coll, item = m.group(1), m.group(2) or "each one"
            body = expr[m.start(3):m.end(3)].rstrip(";").strip()
            return (
                f"a new list made by turning each item of {quote(coll)} "
                f"(called {quote(item)}) into {self._value(body)}"
            )

        m = re.fullmatch(r"(.+)\.toFixed\((\d+)\)", masked)
        if m:
            base = expr[: m.end(1)].strip()
            return f"{self._value(base)}, rounded to {m.group(2)} decimal places"

        # string joining with +
        plus_parts = _split_top(expr, "+") if "+" in masked else [expr]
        plus_parts = [p for p in plus_parts if p.strip()]
        if len(plus_parts) > 1 and any(
            p.strip()[:1] in "\"'`" for p in plus_parts
        ):
            return (
                _join_words([self._value(p.strip()) for p in plus_parts])
                + ", all joined together into one piece of text"
            )

        # simple arithmetic with one kind of operator
        for op, word in (("+", "plus"), ("-", "minus"), ("*", "times"), ("/", "divided by"), ("%", "— the remainder of dividing —")):
            parts = self._binary_parts(expr, masked, op)
            if parts:
                if op == "%" and len(parts) == 2:
                    return (
                        f"the remainder of dividing {self._operand(parts[0])} by "
                        f"{self._operand(parts[1])}"
                    )
                if op != "%":
                    return f" {word} ".join(self._operand(p) for p in parts)

        m = re.fullmatch(r"([\w$][\w$.]*)\.([\w$]+)\((.*)\)", masked)
        if m:
            obj, method = m.group(1), m.group(2)
            args = self._inner(expr, "(", ")")
            return (
                f"the result of using the {quote(method)} ability of {quote(obj)}"
                f"{self._giving(args)}"
            )
        m = re.fullmatch(r"([\w$]+)\((.*)\)", masked)
        if m and m.group(1) not in _KEYWORDS:
            args = self._inner(expr, "(", ")")
            return (
                f"the answer from running the instructions called {quote(m.group(1))}"
                f"{self._giving(args)}"
            )

        m = re.fullmatch(r"this\.([\w$]+)", expr)
        if m:
            return f"this object's {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$]+)\.([\w$]+)", expr)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$]+)\[(.+)\]", masked)
        if m:
            pos = expr[m.start(2):m.end(2)]
            return (
                f"the item at position {self._operand(pos)} in {quote(m.group(1))} "
                "(positions start at 0)"
            )
        if _IDENT_RE.fullmatch(expr):
            return f"the value of {quote(expr)}"

        return f"`{expr}`"

    def _operand(self, expr: str) -> str:
        """Compact description used inside conditions and arithmetic."""
        expr = expr.strip()
        if not expr:
            return "nothing"
        if _NUMBER_RE.fullmatch(expr):
            return expr
        if expr in ("true", "false"):
            return expr
        if expr in ("null", "undefined"):
            return "nothing"
        if _IDENT_RE.fullmatch(expr):
            return quote(expr)
        m = re.fullmatch(r"([\w$][\w$.]*)\.length", expr)
        if m:
            return f"the number of items in {quote(m.group(1))}"
        m = re.fullmatch(r"this\.([\w$]+)", expr)
        if m:
            return f"this object's {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$]+)\.([\w$]+)", expr)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))}"
        if expr[:1] in "\"'`":
            return self._value(expr)
        parts = self._binary_parts(expr, _mask(expr), "%")
        if parts and len(parts) == 2:
            return (
                f"the remainder of dividing {self._operand(parts[0])} by "
                f"{self._operand(parts[1])}"
            )
        return self._value(expr)

    def _condition(self, cond: str) -> str:
        """Turn a true/false test into words. Vague is OK; wrong is not."""
        cond = cond.strip()
        if not cond:
            return "`(nothing)`"
        # peel one pair of wrapping parentheses
        while (
            cond.startswith("(")
            and cond.endswith(")")
            and self._matching_paren(cond) == len(cond) - 1
        ):
            cond = cond[1:-1].strip()
        masked = _mask(cond)

        or_parts = self._split_token(cond, masked, "||")
        if len(or_parts) > 1:
            return " or ".join(self._condition(p) for p in or_parts)
        and_parts = self._split_token(cond, masked, "&&")
        if len(and_parts) > 1:
            return " and ".join(self._condition(p) for p in and_parts)

        if cond.startswith("!") and not cond.startswith("!="):
            inner = cond[1:].strip()
            if _IDENT_RE.fullmatch(inner):
                return f"{quote(inner)} is not true"
            m = re.fullmatch(
                r"([\w$][\w$.]*)\.includes\((.+)\)", _mask(inner)
            )
            if m:
                arg = inner[m.start(2):inner.rfind(")")]
                return (
                    f"the list {quote(m.group(1))} does not contain "
                    f"{self._value(arg)}"
                )
            return f"it is NOT the case that {self._condition(inner)}"

        m = re.fullmatch(r"([\w$][\w$.]*)\.includes\((.+)\)", masked)
        if m:
            arg = cond[m.start(2):cond.rfind(")")]
            return f"the list {quote(m.group(1))} contains {self._value(arg)}"

        # comparison operators, longest first
        for op, phrase in (
            ("===", "is exactly equal to"),
            ("!==", "is not"),
            ("==", "is equal to"),
            ("!=", "is not"),
            (">=", "is at least"),
            ("<=", "is at most"),
            (">", "is more than"),
            ("<", "is less than"),
        ):
            idx = self._find_comparison(masked, op)
            if idx != -1:
                left = cond[:idx].strip()
                right = cond[idx + len(op):].strip()
                r_desc = self._operand(right)
                if right in ("null", "undefined") or r_desc == "nothing":
                    if op in ("===", "=="):
                        return f"{self._operand(left)} is nothing"
                    if op in ("!==", "!="):
                        return f"{self._operand(left)} is not nothing"
                return f"{self._operand(left)} {phrase} {r_desc}"

        if _IDENT_RE.fullmatch(cond):
            return f"{quote(cond)} is true"
        m = re.fullmatch(r"([\w$][\w$.]*)\.length", cond)
        if m:
            return f"the list {quote(m.group(1))} is not empty"
        m = re.fullmatch(r"([\w$][\w$.]*)\.([\w$]+)", cond)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))} is true"
        return f"`{cond}` is true"

    def _template(self, lit: str) -> str:
        """Describe a `template ${literal}` as text with values filled in."""
        inner = lit[1:-1]
        if not re.search(r"\$\{[^{}]*\}", inner):
            return f'the text "{inner}"' if inner else "an empty text"
        fills: list[str] = []
        counter = [0]

        def repl(m: re.Match) -> str:
            e = m.group(1).strip()
            if _IDENT_RE.fullmatch(e):
                fills.append(f"[{e}] is filled in with the current value of {quote(e)}")
                return f"[{e}]"
            counter[0] += 1
            fills.append(f"[{counter[0]}] is filled in with {self._value(e)}")
            return f"[{counter[0]}]"

        shown = re.sub(r"\$\{([^{}]*)\}", repl, inner)
        return f'the text "{shown}", where {_join_words(fills)}'

    # ------------------------------------------------------------------
    # small utilities
    # ------------------------------------------------------------------

    def _note(self, text: str) -> str:
        return f'Note from the programmer: "{text.strip()}"'

    def _target(self, target: str) -> str:
        m = re.fullmatch(r"this\.([\w$]+)", target)
        if m:
            return f"this object's {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$]+)\.([\w$]+)", target)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))}"
        if _IDENT_RE.fullmatch(target):
            return quote(target)
        return f"`{target}`"

    def _giving(self, args: str) -> str:
        parts = [a.strip() for a in _split_top(args, ",") if a.strip()]
        if not parts:
            return ""
        return f", giving it {_join_words([self._value(a) for a in parts])}"

    def _inner(self, line: str, open_ch: str, close_ch: str) -> str:
        """Text between the first top-level open_ch and its matching close_ch."""
        masked = _mask(line)
        start = masked.find(open_ch)
        if start == -1:
            return ""
        depth = 0
        for i in range(start, len(masked)):
            if masked[i] == open_ch:
                depth += 1
            elif masked[i] == close_ch:
                depth -= 1
                if depth == 0:
                    return line[start + 1:i]
        return line[start + 1:]

    def _matching_paren(self, line: str) -> int:
        masked = _mask(line)
        start = masked.find("(")
        if start == -1:
            return -1
        depth = 0
        for i in range(start, len(masked)):
            if masked[i] == "(":
                depth += 1
            elif masked[i] == ")":
                depth -= 1
                if depth == 0:
                    return i
        return -1

    def _split_token(self, expr: str, masked: str, token: str) -> list[str]:
        parts, depth, start, i = [], 0, 0, 0
        while i < len(masked):
            ch = masked[i]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and masked.startswith(token, i):
                parts.append(expr[start:i].strip())
                start = i + len(token)
                i += len(token)
                continue
            i += 1
        parts.append(expr[start:].strip())
        return [p for p in parts if p]

    def _find_comparison(self, masked: str, op: str) -> int:
        """Position of a top-level comparison operator, or -1."""
        depth = 0
        i = 0
        while i < len(masked):
            ch = masked[i]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and masked.startswith(op, i):
                before = masked[i - 1] if i > 0 else ""
                after = masked[i + len(op)] if i + len(op) < len(masked) else ""
                if op in (">", "<") and (before in "=<>!" or after in "=<>"):
                    i += 1
                    continue
                if op in ("==", "!=") and (after == "=" or before in "=<>!"):
                    i += 1
                    continue
                return i
            i += 1
        return -1

    def _find_ternary(self, masked: str):
        """Top-level `? :` positions as a (q_index, c_index) pair, or None."""
        depth = 0
        q = -1
        for i, ch in enumerate(masked):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and ch == "?" and q == -1:
                nxt = masked[i + 1] if i + 1 < len(masked) else ""
                if nxt in ".?" or (i > 0 and masked[i - 1] == "?"):
                    continue  # optional chaining ?. or nullish ??
                q = i
            elif depth == 0 and ch == ":" and q != -1:
                return (q, i)
        return None

    def _has_top_operator(self, masked: str) -> bool:
        """True if a top-level arithmetic/comparison operator appears."""
        depth = 0
        for i, ch in enumerate(masked):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and ch in "+-*/%<>&|?":
                return True
        return False

    def _find_assignment(self, masked: str) -> int:
        """Index of a plain top-level '=' (not ==, =>, <=, >=, !=, +=...)."""
        depth = 0
        for i, ch in enumerate(masked):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and ch == "=":
                before = masked[i - 1] if i > 0 else ""
                after = masked[i + 1] if i + 1 < len(masked) else ""
                if before in "=!<>+-*/%&|^" or after in "=>":
                    continue
                return i
        return -1

    def _binary_parts(self, expr: str, masked: str, op: str):
        """Split a value expression on one arithmetic operator, if that is the
        ONLY kind of operator present at the top level; else None."""
        others = {"+", "-", "*", "/", "%"} - {op}
        depth = 0
        positions = []
        for i, ch in enumerate(masked):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and ch in "+-*/%":
                before = masked[i - 1] if i > 0 else ""
                after = masked[i + 1] if i + 1 < len(masked) else ""
                if before in "+-*/%=<>!&|(" or before == "" or after in "+-=":
                    return None  # unary sign, ++, +=, => and friends: too gnarly
                if ch in others:
                    return None  # mixed operators: quote verbatim instead
                positions.append(i)
        if not positions:
            return None
        parts, start = [], 0
        for p in positions:
            parts.append(expr[start:p].strip())
            start = p + 1
        parts.append(expr[start:].strip())
        return parts if all(parts) else None
