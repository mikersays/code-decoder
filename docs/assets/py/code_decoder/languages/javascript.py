"""Plain-English translator for JavaScript.

Line-based: uses :func:`code_decoder.core.iter_code_lines` for brace nesting
and a length-preserving string mask so operators and comment marks inside
string literals never confuse the parsing. Every unrecognized line falls back
to quoting the code verbatim — :meth:`translate` never raises.
"""

from __future__ import annotations

import contextlib
import re

from ..core import (
    Translator,
    register,
    iter_code_lines,
    join_wrapped_lines,
    join_multiline_strings,
    quote,
)

# A regular-expression literal (`/^ab+c$/gi`) can only appear where a value is
# allowed to start, so we require one of those positions before it; that keeps
# ordinary division (`total / 2`) from being mistaken for one. The prefix is
# captured separately so the substitution can hand it back untouched. The
# alternatives inside the literal start with different characters (`\`, `[`,
# anything else) and the repetition is capped, so matching stays linear even on
# a pathological line.
_REGEX_LITERAL = (
    r"(?P<pre>(?:^|\breturn|\btypeof|[=(,:\[!&|?{;>])\s*)"
    r"(?P<regex>/(?![*/])"
    r"(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\n\\\[]){1,300}"
    r"/[gimsuyd]*)"
)

# Same literal shapes core.mask_strings recognizes (plus the regex literals
# above), but we substitute with a length-preserving filler so character
# positions found in the masked line can be used to slice the original line.
_STRING_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
    r"|`(?:\\.|[^`\\])*`"
    r"|" + _REGEX_LITERAL
)

_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")
_IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*")

# Arithmetic spelled out as steps: how each operator reads, and which ones
# are worked out first (so a left-to-right retelling stays truthful).
_ARITH_WORDS = {
    "+": "adding",
    "-": "subtracting",
    "*": "multiplying by",
    "/": "dividing by",
}
_ARITH_ORDER = {"+": 1, "-": 1, "*": 2, "/": 2}
# A value plain enough to name in the middle of such a sequence.
_SIMPLE_OPERAND_RE = re.compile(r"[\w$]+(?:\.[\w$]+)*")

# Names we have watched being set to a list, so "the list X" is a fact and
# not a guess: `text.includes("=")` searches text, not a list.
_LIST_DECL_RE = re.compile(
    r"(?:const|let|var)\s+([\w$]+)\s*=\s*(?:\[|new\s+Array\b)"
    r"|(this\.[\w$]+)\s*=\s*(?:\[|new\s+Array\b)"
)

_KEYWORDS = {
    "if", "else", "for", "while", "do", "switch", "case", "default",
    "return", "function", "class", "new", "try", "catch", "finally",
    "throw", "break", "continue", "const", "let", "var", "typeof",
    "instanceof", "in", "of", "await", "async", "yield", "delete",
    "void", "this", "super", "import", "export", "extends", "static",
}


def _blank_inside(text: str) -> str:
    return text[0] + "\x00" * (len(text) - 2) + text[-1]


def _mask(line: str) -> str:
    """Blank out string (and regex) contents, keeping the length unchanged."""

    def repl(m: re.Match) -> str:
        literal = m.group("regex")
        if literal is None:
            return _blank_inside(m.group(0))
        return m.group("pre") + _blank_inside(literal)

    return _STRING_RE.sub(repl, line)


def _flatten_block_comments(code: str) -> str:
    """Turn /* ... */ comments into // lines so they become programmer notes."""

    def repl(m: re.Match) -> str:
        text = m.group(1)
        lines = [ln.strip().strip("*").strip() for ln in text.splitlines()]
        lines = [ln for ln in lines if ln]
        return "\n".join("// " + ln for ln in lines)

    if "*/" not in code:  # unterminated (or absent) comment: nothing to flatten
        return code
    try:
        # Anchor on the exact delimiters: `/\*+(.*?)\*+/` backtracks cubically on
        # a long unterminated run of stars. Any extra stars land in group(1) and
        # the per-line .strip("*") above throws them away, so output is unchanged.
        return re.sub(r"/\*(.*?)\*/", repl, code, flags=re.S)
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


_SELF_OP_VERBS = {
    "+": "Increase",
    "-": "Decrease",
    "*": "Multiply",
    "/": "Divide",
}


def _lone_operand(masked: str) -> bool:
    """True when the masked text is a single operand, doing no arithmetic of
    its own at the top level.

    `total = total * 3` really is "Multiply 'total' by 3", but multiplying and
    dividing bind tighter than the rest, so `total = total * 3 + 5` works out
    the times first and is *not* "Multiply 'total' by 3 + 5". Only a lone
    operand may be folded into the shorter wording.
    """
    rest = masked.strip()
    if rest[:1] in ("+", "-"):
        rest = rest[1:].lstrip()  # a sign in front of the operand, not a sum
    if not rest:
        return False
    depth = 0
    for ch in rest:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch in "+-*/%<>=!&|^?:,~":
            return False
    return True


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


# Phrases that open a trailing list of their own. A description carrying one of
# these cannot be dropped inside another such list: "giving it the result of
# using the 'min' ability of 'Math', giving it 'a' and 'b' and 'c'" reads as if
# the last three all went to 'min'.
_CLAUSE_OPENERS = (", giving it ", ", one after another: ")

# One more `.name(` step of a chain, matched in place (see _chain_parts).
_CHAIN_STEP_RE = re.compile(r"\.\s*([\w$]+)\s*\(")


def _opens_clause(desc: str) -> bool:
    """True when a description trails off into a list clause of its own.

    Only clauses at the top level count: anything already wrapped in brackets
    (an arrow function's "(given 'x', ...)", say) is fenced off and reads fine
    wherever it lands. Quoted code and quoted text are skipped whole.
    """
    depth = 0
    i = 0
    while i < len(desc):
        ch = desc[i]
        if ch in "`\"":
            end = desc.find(ch, i + 1)
            i = len(desc) if end == -1 else end + 1
            continue
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif depth == 0:
            for marker in _CLAUSE_OPENERS:
                if desc.startswith(marker, i):
                    return True
        i += 1
    return False


# Sentences that report a value a blueprint remembers, rather than an ability.
_FIELD_LEADS = (
    "Each new one starts with a value called",
    "The blueprint itself keeps a value called",
)


def _is_text(value: str) -> bool:
    """True when a value is plainly written-out text, so `+=` appends to it."""
    return value.strip()[:1] in ('"', "'", "`")


def _singular(name: str) -> str:
    """The everyday noun a blueprint name coins: Cart -> cart."""
    word = name.strip()
    return word[0].lower() + word[1:] if word else word


def _plural(name: str) -> str:
    """Naive plural of a class name, for 'a blueprint for making dogs'."""
    lowered = _singular(name)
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
        # Class-shaped files match none of the above, so without these an
        # ordinary ES6 class scores zero and is detected as another language.
        r"^\s*constructor\s*\([^)]*\)\s*\{",
        r"\bthis\.[\w$]+\s*[-+*/]?=[^=]",
        r"\bnew\s+[A-Z][\w$]*\s*\(",
    )

    # Walker state a few sentence builders need to reach: the noun the
    # innermost blueprint coined, and whether a `break` leaves a repeating
    # block or a set of cases. Reset at the top of every translate().
    _pending_class_noun: str | None = None
    _class_nouns: list[str] = []
    _break_context: str | None = None

    # ------------------------------------------------------------------
    # entry point
    # ------------------------------------------------------------------

    def translate(self, code: str):
        exp = self.new_explanation()
        try:
            source = _flatten_block_comments(join_multiline_strings(str(code)))
        except Exception:  # pragma: no cover - defensive
            source = str(code)
        try:
            # Put wrapped signatures and Allman braces back on one line, so a
            # formatting choice never changes what the program appears to do.
            source = join_wrapped_lines(source)
        except Exception:  # pragma: no cover - defensive
            pass
        try:
            self._list_names = frozenset(
                m.group(1) or m.group(2) for m in _LIST_DECL_RE.finditer(source)
            )
        except Exception:  # pragma: no cover - defensive
            self._list_names = frozenset()
        class_depths: list[int] = []
        # Everyday noun each open blueprint coins ('cart' from Cart), so its
        # abilities can be introduced as "Give every cart an ability ...".
        self._class_nouns: list[str] = []
        class_info: list[dict] = []  # header step + what the body listed
        switch_depths: list[int] = []
        loop_depths: list[int] = []  # so `break` knows what it actually leaves
        self._break_context = None
        object_depths: list[int] = []  # inside a multi-line { ... } object
        array_depth: int | None = None  # inside a multi-line [ ... ] literal
        last_label_idx: int | None = None  # step index of an empty case label
        for depth, line in iter_code_lines(source):
            try:
                # Leave class context once we are back at (or above) its level.
                while class_depths and depth <= class_depths[-1]:
                    class_depths.pop()
                    if self._class_nouns:
                        self._class_nouns.pop()
                    if class_info:
                        self._close_blueprint(exp, class_info.pop())
                while switch_depths and depth <= switch_depths[-1]:
                    switch_depths.pop()
                while loop_depths and depth <= loop_depths[-1]:
                    loop_depths.pop()
                while object_depths and depth <= object_depths[-1]:
                    object_depths.pop()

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

                # `break` inside a switch leaves the cases, not a loop — but
                # only when no loop was opened inside the case, because then
                # the break leaves that loop and the case carries on.
                in_switch = (
                    bool(switch_depths)
                    and depth > switch_depths[-1]
                    and not (loop_depths and loop_depths[-1] > switch_depths[-1])
                )
                if in_switch:
                    self._break_context = "switch"
                elif loop_depths and depth > loop_depths[-1]:
                    self._break_context = "loop"
                else:
                    self._break_context = None

                if in_switch and stripped.rstrip(";").strip() == "break":
                    exp.add(disp, "Stop here and leave this set of cases.")
                    if note:
                        exp.add(disp, self._note(note))
                    continue

                sentence, opens_array, is_class = self._line_sentence(
                    line, masked, depth, class_depths, object_depths
                )
                if opens_array:
                    array_depth = depth
                if is_class:
                    class_depths.append(depth)
                    self._class_nouns.append(self._pending_class_noun)
                    class_info.append(
                        {
                            "idx": len(exp._steps) if sentence else None,
                            "fields": False,
                            "only_fields": True,
                        }
                    )
                if re.match(r"^\}?\s*switch\s*\(", _mask(stripped)) and _mask(
                    stripped
                ).rstrip().endswith("{"):
                    switch_depths.append(depth)
                elif re.match(
                    r"^\}?\s*(?:for|while|do)\b", _mask(stripped)
                ) and _mask(stripped).rstrip().endswith("{"):
                    loop_depths.append(depth)
                # `const api = {` / `handlers: {` opens an object literal, whose
                # `name(args) {` lines define abilities rather than call them.
                elif not re.match(
                    r"^\}?\s*(?:case\b|default\b)", _mask(stripped)
                ) and re.search(
                    r"(?:[:=]|\breturn)\s*\{$",
                    _mask(stripped).rstrip().rstrip(";").rstrip(),
                ):
                    object_depths.append(depth)
                # A case label right after an empty case label falls through:
                # both labels share the same steps, so merge them into one
                # sentence instead of leaving a case that seems to do nothing.
                if (
                    sentence
                    and is_case_label
                    and last_label_idx is not None
                    and sentence.startswith("If it is ")
                    and sentence.endswith(":")
                ):
                    d0, t0 = exp._steps[last_label_idx]
                    if d0 == disp and t0.startswith("If it is ") and t0.endswith(":"):
                        exp._steps[last_label_idx] = (
                            d0,
                            t0[:-1] + " or " + sentence[len("If it is "):],
                        )
                        sentence = None
                if sentence:
                    exp.add(disp, sentence)
                    last_label_idx = (
                        len(exp._steps) - 1 if is_case_label else None
                    )
                    if class_info and class_depths and depth == class_depths[-1] + 1:
                        info = class_info[-1]
                        if sentence.startswith(_FIELD_LEADS):
                            info["fields"] = True
                        else:
                            info["only_fields"] = False
                if note:
                    exp.add(disp, self._note(note))
            except Exception:
                try:
                    exp.add(depth, f"Run this instruction: `{line}`.")
                except Exception:  # pragma: no cover - defensive
                    pass
        while class_info:  # code that never closed its braces
            try:
                self._close_blueprint(exp, class_info.pop())
            except Exception:  # pragma: no cover - defensive
                break
        return exp

    @staticmethod
    def _close_blueprint(exp, info: dict) -> None:
        """Say what a blueprint holds once its body has been read.

        A blueprint whose body listed only remembered values is a record, so
        it reads as "Each one keeps track of:"; one that also hands out
        abilities keeps the neutral "It works like this:".
        """
        idx = info.get("idx")
        if idx is None or not info.get("fields") or not info.get("only_fields"):
            return
        if idx >= len(exp._steps):  # pragma: no cover - defensive
            return
        depth, text = exp._steps[idx]
        old = "It works like this:"
        if text.endswith(old):
            exp._steps[idx] = (
                depth,
                text[: len(text) - len(old)] + "Each one keeps track of:",
            )

    # ------------------------------------------------------------------
    # one line -> one sentence
    # ------------------------------------------------------------------

    def _line_sentence(self, line, masked, depth, class_depths, object_depths=()):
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
            return self._header(head, depth, class_depths, object_depths)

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

        # Class fields: `count = 0;` / `static zero = 0;` in a class body.
        inside_class = bool(class_depths) and depth == class_depths[-1] + 1
        if inside_class:
            m = re.match(r"^(static\s+)?(#?[\w$]+)\s*=\s*(.+)$", _mask(stripped))
            if m and m.group(2).lstrip("#") not in _KEYWORDS:
                name = m.group(2)
                private = " (kept private)" if name.startswith("#") else ""
                name = name.lstrip("#")
                value = stripped[m.start(3):].strip()
                if m.group(1):
                    return (
                        f"The blueprint itself keeps a value called {quote(name)}"
                        f"{private}, set to {self._value(value)}.",
                        False,
                        False,
                    )
                return (
                    f"Each new one starts with a value called {quote(name)}"
                    f"{private}, set to {self._value(value)}.",
                    False,
                    False,
                )

        return (self._statement(stripped), False, False)

    # ------------------------------------------------------------------
    # block headers
    # ------------------------------------------------------------------

    def _header(self, head, depth, class_depths, object_depths=()):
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
            if cond.strip() == "true":
                return (
                    "Keep repeating the following over and over (only something "
                    "inside can stop it):" + suffix,
                    False,
                    False,
                )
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
            self._pending_class_noun = _singular(name)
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

        # const p = new Promise((resolve, reject) => {   /   const x = load(cb => {
        m = re.match(
            r"^(?:const|let|var)\s+([\w$]+)\s*=\s*(?:await\s+)?(new\s+)?"
            r"([\w$][\w$.]*)\s*\(\s*(?:async\s*)?(?:\(([^)]*)\)|([\w$]+))\s*=>\s*$",
            masked,
        )
        if m:
            name, is_new, fn = m.group(1), m.group(2), m.group(3)
            params = m.group(4) if m.group(4) is not None else (m.group(5) or "")
            names = self._param_names(params.strip())
            given = f" (it will be given {_join_words(names)})" if names else ""
            if is_new:
                return (
                    f"Create a value called {quote(name)}: make a brand-new object "
                    f"from the {quote(fn)} blueprint, handing it a smaller set of "
                    f"instructions{given}. That smaller set does the following:"
                    + suffix,
                    False,
                    False,
                )
            return (
                f"Run the set of instructions called {quote(fn)}, handing it a "
                f"smaller set of instructions{given}, and store the answer in a "
                f"value called {quote(name)}. That smaller set does the following:"
                + suffix,
                False,
                False,
            )

        # someList.forEach(item => {
        m = re.match(
            r"^([\w$][\w$.]*)\.forEach\(\s*(?:\(([^)]*)\)|([\w$]+))\s*=>$", masked
        )
        if m:
            return (
                self._go_through(
                    m.group(1), m.group(2) or m.group(3), "do the following:"
                )
                + suffix,
                False,
                False,
            )

        # A promise chain step opening a block: `.then(user => {`,
        # `}).catch(err => {`, or `getUser().then(user => {`.
        m = re.match(
            r"^(.*?)\s*\.(then|catch|finally)\s*\(\s*(?:async\s*)?"
            r"(?:function\s*\(([^)]*)\)|\(([^)]*)\)|([\w$]+))?\s*(?:=>)?\s*$",
            masked,
        )
        if m:
            base = head[m.start(1):m.end(1)].strip()
            if re.fullmatch(r"[\}\)\s]*", base):
                base = ""  # just closing a previous callback block
            params = (m.group(3) or m.group(4) or m.group(5) or "").strip()
            names = self._param_names(params)
            verb = m.group(2)
            if verb == "then":
                taking = (
                    f", take what it produced (calling it {_join_words(names)}),"
                    if names
                    else ""
                )
                sentence = f"When the step above finishes{taking} do the following:"
            elif verb == "catch":
                problem = (
                    f" (calling the problem {_join_words(names)})" if names else ""
                )
                sentence = (
                    f"If any of the steps above failed, do the following{problem}:"
                )
            else:
                sentence = (
                    "Afterwards, whether the steps above worked or failed, "
                    "do the following:"
                )
            if base:
                lead = self._statement(base).rstrip(".")
                sentence = f"{lead}. {sentence}"
            return (sentence + suffix, False, False)

        # Inside a class body (or an object literal, where the same shorthand
        # defines an ability rather than calling one): methods, getters, setters
        inside_class = bool(class_depths) and depth == class_depths[-1] + 1
        inside_object = bool(object_depths) and depth == object_depths[-1] + 1
        m = re.match(
            r"^((?:async\s+|static\s+|get\s+|set\s+)*)(#?[\w$]+)\s*\((.*)\)$", masked
        )
        if (
            m
            and (inside_class or inside_object)
            and m.group(2).lstrip("#") not in _KEYWORDS
        ):
            flags = set(m.group(1).split())
            name = m.group(2)
            private = " (kept private)" if name.startswith("#") else ""
            name = name.lstrip("#")
            params = self._inner(head, "(", ")")
            names = self._param_names(params)
            pause = (
                " It is allowed to pause and wait for slow tasks."
                if "async" in flags
                else ""
            )
            if name == "constructor" and inside_class:
                required, optional = self._param_groups(params)
                handed = _join_words(required + optional)
                given = f" it is given {handed} and" if handed else ""
                return (
                    f"Whenever a new one is created,{given} it does the following:",
                    False,
                    False,
                )
            if "get" in flags:
                return (
                    f"Give it a detail called {quote(name)}{private} that is worked "
                    "out fresh each time someone looks at it, like this:",
                    False,
                    False,
                )
            if "set" in flags:
                new_val = (
                    f" (the new value is called {_join_words(names)})"
                    if names
                    else ""
                )
                return (
                    f"Whenever someone changes its {quote(name)}{private}"
                    f"{new_val}, do the following:",
                    False,
                    False,
                )
            clause = self._given_clause(params)
            given = f" {clause}" if clause else ""
            if "static" in flags:
                return (
                    f"Give the blueprint itself an ability called {quote(name)}"
                    f"{private} (it can be used without creating one first)."
                    f"{given}{pause} Here is what it does:",
                    False,
                    False,
                )
            noun = self._class_nouns[-1] if inside_class and self._class_nouns else None
            owner = f"every {noun}" if noun else "it"
            return (
                f"Give {owner} an ability called {quote(name)}{private}."
                f"{given}{pause} Here is what it does:",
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
                f" It will be given {_join_words(names)}."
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

        # `return {` hands back an object literal; without this it would read
        # as "stop here and hand control back", followed by the object's parts.
        if re.fullmatch(r"return", head):
            return (
                "Hand back a collection of named details, made up of the following:",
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
        clause = self._given_clause(params)
        if name:
            sentence = f"Define a set of instructions called {quote(name)}."
        else:
            sentence = "Define a set of instructions (this one has no name)."
        if clause:
            sentence += f" {clause}"
        else:
            sentence += " It needs nothing to start."
        if is_async:
            sentence += " It is allowed to pause and wait for slow tasks."
        return sentence + " Here is what it does:"

    def _each_phrase(self, raw: str | None, lead: str = "calling it") -> str:
        """Name the item a list callback is handed, plus its extra values.

        `items.forEach((item, i) => ...)` hands the callback two things, so
        naming the pair 'item, i' would invent a value that does not exist.
        """
        names = self._param_names((raw or "").strip())
        if not names:
            return f"{lead} 'each one'"
        phrase = f"{lead} {names[0]}"
        if len(names) > 1:
            phrase += f", and its position called {names[1]}"
        if len(names) > 2:
            phrase += f", and the whole list called {names[2]}"
        return phrase

    def _each_naming(self, raw: str | None) -> str:
        """The 'call each one X' clause of a go-through sentence.

        Empty when the callback names nothing, so the sentence does not
        christen an item the code never named.
        """
        names = self._param_names((raw or "").strip())
        if not names:
            return ""
        phrase = f"call each one {names[0]}"
        extras = []
        if len(names) > 1:
            extras.append(f"its position called {names[1]}")
        if len(names) > 2:
            extras.append(f"the whole list called {names[2]}")
        if extras:
            phrase += f" (with {_join_words(extras)})"
        return phrase

    def _go_through(self, coll: str, raw: str | None, tail: str) -> str:
        """'Go through the list 'items' one item at a time; ... <tail>'."""
        naming = self._each_naming(raw)
        lead = f"Go through the list {quote(coll)} one item at a time"
        if naming:
            return f"{lead}; {naming} and {tail}"
        return f"{lead} and {tail}"

    def _param_names(self, params: str) -> list[str]:
        """Display-ready (already quoted) names for a parameter list."""
        names = []
        for part in _split_top(params, ","):
            part = part.strip()
            if not part:
                continue
            eq = self._find_assignment(_mask(part))
            if eq != -1:
                part = part[:eq].strip()  # drop the fallback value
            names.append(self._param_display(part))
        return names

    def _param_display(self, part: str) -> str:
        """Quote one input's name the way the reader will see it."""
        part = part.strip()
        if part.startswith("..."):
            rest = part[3:].strip()
            if _IDENT_RE.fullmatch(rest):
                return f"{quote(rest)} (gathering up all the values handed in)"
        m = _IDENT_RE.match(part)
        return quote(part) if m and m.group(0) == part else f"`{part}`"

    def _param_groups(self, params: str) -> tuple[list[str], list[str]]:
        """Split an input list into the required names and the optional ones.

        An input written as `priority = "normal"` may be left out at the call
        site, so listing it as needed would contradict the very next step the
        reader meets. The optional ones carry their fallback value with them.
        """
        required: list[str] = []
        optional: list[str] = []
        for part in _split_top(params, ","):
            part = part.strip()
            if not part:
                continue
            eq = self._find_assignment(_mask(part))
            if eq == -1:
                required.append(self._param_display(part))
                continue
            name = self._param_display(part[:eq].strip())
            fallback = self._value(part[eq + 1:].strip())
            optional.append(f"{name} (if left out, {fallback} is used)")
        return required, optional

    def _given_clause(self, params: str) -> str:
        """Sentences naming what a set of instructions is handed, if anything."""
        required, optional = self._param_groups(params)
        parts = []
        if required:
            parts.append(f"To use it, you give it {_join_words(required)}.")
        if optional:
            lead = "You can also give it" if required else "To use it, you can give it"
            parts.append(f"{lead} {_join_words(optional)}.")
        return " ".join(parts)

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
                f"Go through {self._operand(coll)} one item at a time; call each "
                f"one {quote(item)} and do the following:"
            )
        # for (const [key, value] of ...): take each item apart as you go
        m = re.match(r"^(?:const|let|var)\s+\[([^\]]*)\]\s+of\s+(.+)$", masked)
        if m:
            names = [
                quote(n.strip())
                for n in inner[m.start(1):m.end(1)].split(",")
                if n.strip()
            ]
            coll = inner[m.start(2):].strip()
            return (
                f"Go through {self._operand(coll)} one item at a time; split each "
                f"one into {_join_words(names)} and do the following:"
            )
        m = re.match(r"^(?:const|let|var)\s+([\w$]+)\s+in\s+(.+)$", masked)
        if m:
            key = m.group(1)
            coll = inner[m.start(2):].strip()
            return (
                f"Go through {self._operand(coll)} one name at a time; call each "
                f"one {quote(key)} and do the following:"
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
                            f"time (counting positions with {quote(var)}, starting at 0) "
                            "and do the following:"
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
        return f"Repeat the following (the repetition is set up as `for ({inner})`):"

    # ------------------------------------------------------------------
    # simple statements
    # ------------------------------------------------------------------

    def _statement(self, line: str) -> str:
        line = line.strip().rstrip(";").strip()
        if not line:
            return ""
        masked = _mask(line)

        if line == "break":
            if self._break_context == "switch":
                return "Stop here and leave this set of cases."
            if self._break_context == "loop":
                return (
                    "Stop repeating right here and move on to whatever comes "
                    "after this repeating block."
                )
            # Neither a loop nor a set of cases could be seen around it, so
            # say what is certain and claim nothing about which one it leaves.
            return (
                "Stop here and leave this repeating block (or this set of "
                "cases) right away."
            )
        if line == "continue":
            return "Skip the rest of this round and start the next round."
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
                self._values([a.strip() for a in _split_top(args, ",") if a.strip()])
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
            if m.group(2) == "+" and _is_text(value):
                return (
                    f"Add {self._value(value)} onto the end of "
                    f"{self._target(target)}."
                )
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
                # x = x * item  ->  Multiply 'x' by item
                m_grow = re.match(
                    rf"^{re.escape(target)}\s*([+\-*/])\s*(.+)$", _mask(value)
                )
                if m_grow:
                    op = m_grow.group(1)
                    extra = value[m_grow.start(2):].strip()
                    if op == "+" and _is_text(extra):
                        return (
                            f"Add {self._value(extra)} onto the end of "
                            f"{self._target(target)}."
                        )
                    # Adding may go on for ever (`total + a + b` increases it by
                    # both), but the others need the right-hand side to be one
                    # operand: `total - a - b` takes away both, so it is not a
                    # decrease by "a minus b".
                    if op == "+" or _lone_operand(_mask(extra)):
                        verb = _SELF_OP_VERBS[op]
                        return (
                            f"{verb} {self._target(target)} by {self._value(extra)}."
                        )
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
        if m and self._call_ends_value(line, masked, "forEach"):
            body = line[m.start(4):line.rfind(")")].strip()
            inner = self._statement(body)
            inner = inner[0].lower() + inner[1:] if inner else f"do `{body}`"
            return self._go_through(m.group(1), m.group(2) or m.group(3), inner)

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

        # a loop or function squeezed onto one line: `while (x) { ... }`
        bpos, depth = -1, 0
        for i, ch in enumerate(masked):
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
            elif ch == "{" and depth == 0:
                bpos = i
                break
        if bpos > 0 and masked.endswith("}") and self._matching_brace(line[bpos:]) == len(line) - 1 - bpos:
            head = line[:bpos].strip()
            hm = _mask(head)
            if re.match(r"^(?:async\s+)?function\b", hm) or re.match(
                r"^(?:while|for)\s*\(", hm
            ):
                body = line[bpos + 1:-1].strip()
                sent, _, _ = self._header(head, 0, [])
                outer, is_loop = self._break_context, re.match(
                    r"^(?:while|for)\s*\(", hm
                )
                if is_loop:
                    self._break_context = "loop"  # a `break` in here leaves it
                try:
                    doing = (
                        self._inline_actions(body)
                        if body
                        else "nothing (the body is empty)."
                    )
                finally:
                    self._break_context = outer
                return f"{sent} {doing}"

        # `delete obj.key` removes one named entry
        m = re.match(r"^delete\s+(.+)$", masked)
        if m:
            rest = line[m.start(1):].strip()
            m2 = re.fullmatch(r"([\w$][\w$.]*)\.([\w$]+)", rest)
            if m2:
                return (
                    f"Remove the entry called {quote(m2.group(2))} from "
                    f"{quote(m2.group(1))}."
                )
            return f"Remove `{rest}`."

        # setTimeout / setInterval with a delay in milliseconds
        m = re.fullmatch(r"(setTimeout|setInterval)\s*\((.*)\)", masked)
        if m and self._matching_paren(line) == len(line) - 1:
            args = self._inner(line, "(", ")")
            parts = _split_top(args, ",")
            if len(parts) == 2 and _NUMBER_RE.fullmatch(parts[1].strip()):
                delay = self._ms_phrase(parts[1].strip())
                act = self._callback_action(parts[0].strip(), None)
                if m.group(1) == "setTimeout":
                    return f"After waiting {delay}, {act}."
                return f"Every {delay}, {act}."

        # a continuation line of a promise chain: `.then(res => res.json())`
        m = re.match(r"^\.(then|catch|finally)\s*\((.*)\)$", masked)
        if m:
            cb = line[m.start(2):m.end(2)]
            if m.group(1) == "then":
                return f"When that finishes, {self._callback_action(cb, 'result')}."
            if m.group(1) == "catch":
                return (
                    "If anything went wrong along the way, "
                    f"{self._callback_action(cb, 'problem')}."
                )
            return f"Afterwards, no matter what, {self._callback_action(cb, None)}."

        # calls chained one after another: `fetchUser().then(f).catch(g)`
        chain = self._call_chain(line, masked)
        if chain:
            return chain

        # bare function / method calls --------------------------------------
        m = re.fullmatch(r"([\w$]+)\s*\((.*)\)", masked)
        if m and self._matching_paren(line) == len(line) - 1:
            name = m.group(1)
            args = self._inner(line, "(", ")")
            if name not in _KEYWORDS:
                return (
                    f"Run the set of instructions called {quote(name)}"
                    f"{self._giving(args)}."
                )
        m = re.fullmatch(r"([\w$][\w$.]*)\.([\w$]+)\s*\((.*)\)", masked)
        if m and self._matching_paren(line) == len(line) - 1:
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

    def _call_chain(self, line: str, masked: str):
        """`a().then(f).catch(g)` -> one sentence per chained step, or None."""
        if not masked.rstrip().endswith(")"):
            return None
        cuts, depth = [], 0
        for i, ch in enumerate(masked):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
                if depth == 0 and i + 1 < len(masked) and masked[i + 1] == ".":
                    cuts.append(i + 1)
        parts, start = [], 0
        for c in cuts:
            parts.append(line[start:c])
            start = c
        parts.append(line[start:])
        base, segs = parts[0].strip(), []
        for p in parts[1:]:
            pm = _mask(p)
            m = re.match(r"^\.([\w$]+)\s*\(", pm)
            if not (m and pm.rstrip().endswith(")")):
                return None
            segs.append((m.group(1), self._inner(p, "(", ")")))
        sentences = []
        # `p.then(cb)` with no call before the chain: peel off the object.
        peel = re.fullmatch(
            r"([\w$][\w$.]*)\.(then|catch|finally)\s*\((.*)\)", _mask(base)
        )
        if peel:
            obj = base[:peel.end(1)]
            verb = peel.group(2)
            role = "problem" if verb == "catch" else "result"
            act = self._callback_action(self._inner(base, "(", ")"), role)
            if verb == "then":
                sentences.append(f"When {quote(obj)} finishes its work, {act}")
            elif verb == "catch":
                sentences.append(f"If {quote(obj)} fails, {act}")
            else:
                sentences.append(
                    f"Once {quote(obj)} is done, whether it worked or not, {act}"
                )
        elif base and segs:
            sentences.append(self._statement(base).rstrip("."))
        if not segs and not sentences:
            return None
        for verb, args in segs:
            if verb == "then":
                sentences.append(
                    f"when that finishes, {self._callback_action(args, 'result')}"
                )
            elif verb == "catch":
                sentences.append(
                    "if anything goes wrong along the way, "
                    f"{self._callback_action(args, 'problem')}"
                )
            elif verb == "finally":
                sentences.append(
                    f"afterwards, no matter what, "
                    f"{self._callback_action(args, None)}"
                )
            else:
                sentences.append(
                    f"then, using what that gives, use its {quote(verb)} ability"
                    f"{self._giving(args)}"
                )
        if not sentences or (len(sentences) < 2 and not peel):
            return None
        out = []
        for s in sentences:
            s = s.strip().rstrip(".")
            out.append(s[0].upper() + s[1:] if s else s)
        return ". ".join(out) + "."

    def _callback_action(self, cb: str, role: str | None = "result") -> str:
        """An imperative clause (lowercase, no final period) for running a
        callback handed to something like .then() or setTimeout().

        ``role`` says what the callback receives: a "result", a "problem",
        or None (nothing is handed to it, e.g. a timer)."""
        cb = cb.strip()
        arrow = _find_top(cb, "=>")
        params = None
        body = None
        if arrow != -1:
            params = cb[:arrow].strip()
            if params.lower().startswith("async"):
                params = params[5:].strip()
            if params.startswith("(") and self._matching_paren(params) == len(params) - 1:
                params = params[1:-1]
            body = cb[arrow + 2:].strip()
        else:
            m = re.match(
                r"^(?:async\s+)?function\s*\*?\s*[\w$]*\s*\(([^)]*)\)\s*(\{.*\})$",
                _mask(cb),
            )
            if m:
                params = cb[m.start(1):m.end(1)]
                body = cb[m.start(2):].strip()
        if params is None:
            if _IDENT_RE.fullmatch(cb):
                handed = ""
                if role == "result":
                    handed = ", handing it what came back"
                elif role == "problem":
                    handed = ", handing it the problem"
                return f"run the set of instructions called {quote(cb)}{handed}"
            return f"run `{cb}`"
        names = self._param_names(params)
        thing = "the problem" if role == "problem" else "what came back"
        taking = (
            f"take {thing} (calling it {_join_words(names)}) and "
            if names and role
            else ""
        )
        if body.startswith("{") and self._matching_brace(body) == len(body) - 1:
            inner = body[1:-1].strip()
            if not inner:
                return taking + "do nothing"
            doing = self._inline_actions(inner).rstrip(".")
        else:
            s = self._statement(body)
            doing = (s[0].lower() + s[1:]).rstrip(".") if s else f"do `{body}`"
        return taking + doing

    def _ms_phrase(self, ms: str) -> str:
        try:
            n = float(ms)
        except ValueError:  # pragma: no cover - defensive
            return f"`{ms}` milliseconds"
        if n > 0 and n % 1000 == 0:
            secs = int(n // 1000)
            return f"{secs} second" + ("s" if secs != 1 else "")
        return f"{ms} thousandths of a second"

    def _arrow_value(self, expr: str):
        """Describe an arrow function used as a value, or None."""
        arrow = _find_top(expr, "=>")
        if arrow == -1:
            return None
        params = expr[:arrow].strip()
        if params.lower().startswith("async"):
            params = params[5:].strip()
        if params.startswith("("):
            if self._matching_paren(params) != len(params) - 1:
                return None
            params = params[1:-1]
        elif not _IDENT_RE.fullmatch(params):
            return None
        names = self._param_names(params)
        given = f"given {_join_words(names)}, it " if names else "it "
        body = expr[arrow + 2:].strip()
        # Everything below goes inside this description's own brackets, so it
        # is safe to spell out in full even when the arrow function itself is
        # one item of a longer list.
        with self._own_brackets():
            if body.startswith("{") and self._matching_brace(body) == len(body) - 1:
                inner = body[1:-1].strip()
                if not inner:
                    return "a small set of instructions that does nothing"
                return (
                    f"a small set of instructions ({given}does this: "
                    f"{self._inline_actions(inner).rstrip('.')})"
                )
            if body.startswith("(") and self._matching_paren(body) == len(body) - 1:
                body = body[1:-1].strip()
            return (
                f"a small set of instructions ({given}works out and hands back "
                f"{self._value(body)})"
            )

    def _pair_desc(self, pair: str, its: bool) -> str:
        """One entry of an object literal, e.g. `price: 3`, `...defaults`, `x`."""
        pair = pair.strip()
        if pair.startswith("..."):
            return f"everything copied in from {self._operand(pair[3:].strip())}"
        if _IDENT_RE.fullmatch(pair):
            lead = "its " if its else ""
            return f"{lead}{quote(pair)} is the current value of {quote(pair)}"
        bits = _split_top(pair, ":")
        if len(bits) >= 2:
            key = bits[0].strip().strip("'\"")
            val = pair[len(bits[0]) + 1:].strip()
            if re.fullmatch(r"[\w$ ]+", key) and key.strip() not in _KEYWORDS:
                lead = "its " if its else ""
                return f"{lead}{quote(key)} is {self._value(val)}"
        return f"`{pair}`"

    def _pair_list(self, inner: str, its: bool) -> list[str]:
        """Every entry of an object literal, read as one "and" list."""
        parts = [p for p in _split_top(inner, ",") if p.strip()]
        if len(parts) > 1:
            self._embedded += 1
            try:
                return [self._pair_desc(p, its=its) for p in parts]
            finally:
                self._embedded -= 1
        return [self._pair_desc(p, its=its) for p in parts]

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
                f"given {_join_words(names)}, "
                if names
                else "when used, "
            )
            # A `{ ... }` right after `=>` is a block of steps, not a value.
            if body.startswith("{") and self._matching_brace(body) == len(body) - 1:
                inner_body = body[1:-1].strip()
                if not inner_body:
                    return (
                        f"Create a set of instructions called {quote(name)}: "
                        f"{given}it does nothing (its body is empty)."
                    )
                return (
                    f"Create a set of instructions called {quote(name)}: "
                    f"{given}it does this — {self._inline_actions(inner_body)}"
                )
            # `({ ... })` is an object handed back, wrapped in parentheses.
            if body.startswith("(") and self._matching_paren(body) == len(body) - 1:
                body = body[1:-1].strip()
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
        if m and self._call_ends_value(value, vmask, "map"):
            coll = m.group(1)
            naming = self._each_phrase(m.group(2) or m.group(3))
            body = value[m.start(4):value.rfind(")")].strip()
            return (
                f"Make a new list called {quote(name)} by going through each item in "
                f"{quote(coll)} ({naming}) and turning it into "
                f"{self._value(body)}."
            )
        m = re.fullmatch(
            r"([\w$][\w$.]*)\.filter\(\s*(?:\(([^)]*)\)|([\w$]+))\s*=>\s*(.+)\)",
            vmask,
        )
        if m and self._call_ends_value(value, vmask, "filter"):
            coll = m.group(1)
            naming = self._each_phrase(m.group(2) or m.group(3), "each one called")
            body = value[m.start(4):value.rfind(")")].strip()
            return (
                f"Make a new list called {quote(name)} that keeps only the items in "
                f"{quote(coll)} ({naming}) where "
                f"{self._condition(body)}."
            )

        # .reduce with a starting value: boil a list down to one value
        m = re.fullmatch(r"([\w$][\w$.]*)\.reduce\s*\((.*)\)", vmask)
        if m and self._call_ends_value(value, vmask, "reduce"):
            args = self._inner(value, "(", ")")
            aparts = _split_top(args, ",")
            if len(aparts) == 2 and _find_top(aparts[0], "=>") != -1:
                cb, init = aparts[0].strip(), aparts[1].strip()
                arrow = _find_top(cb, "=>")
                params = cb[:arrow].strip().strip("()")
                pnames = [p.strip() for p in _split_top(params, ",") if p.strip()]
                body = cb[arrow + 2:].strip()
                if len(pnames) >= 2 and all(
                    _IDENT_RE.fullmatch(p) for p in pnames[:2]
                ):
                    acc, item = pnames[0], pnames[1]
                    return (
                        f"Combine all the items of {quote(m.group(1))} into one "
                        f"value called {quote(name)}: start a running total "
                        f"(called {quote(acc)}) at {self._value(init)}, then go "
                        f"through each item (calling it {quote(item)}) and update "
                        f"the running total to {self._value(body)}."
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
                self._values([i.strip() for i in _split_top(inner, ",") if i.strip()])
            )
            return f"Create a list called {quote(name)} containing {items}."

        # object literal
        if value.startswith("{") and value.endswith("}"):
            inner = value[1:-1].strip()
            if not inner:
                return (
                    f"Create an empty collection of named details called {quote(name)}."
                )
            pairs = self._pair_list(inner, its=True)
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

    _value_depth = 0  # recursion depth of _value, to cap pathological nesting
    # >0 while describing something that lands mid-sentence: one item of an
    # "and" list of several, or a phrase the sentence carries on past.
    _embedded = 0
    # >0 while describing whatever is handed to a call. Even the only thing
    # handed over must not open a second "giving it ..." list, or the reader
    # cannot tell which call is being handed what.
    _handed_over = 0
    _list_names: frozenset = frozenset()  # names seen holding a list

    def _value(self, expr: str) -> str:
        """Describe an expression that produces a value."""
        # Past a handful of layers, quote verbatim: vague is acceptable, and
        # the cap keeps absurdly nested code from re-scanning the whole
        # remainder once per layer.
        if self._value_depth > 8:
            expr = (expr or "").strip().rstrip(";").strip()
            return f"`{expr}`" if expr else "nothing"
        self._value_depth += 1
        try:
            desc = self._value_described(expr)
        finally:
            self._value_depth -= 1
        # Mid-sentence, a description that opens a list of its own would
        # swallow whatever follows it. Quote the code instead: vague but honest
        # beats a sentence that hands the wrong values to the wrong thing.
        if (self._embedded or self._handed_over) and _opens_clause(desc):
            bare = (expr or "").strip().rstrip(";").strip()
            if bare:
                return f"`{bare}`"
        return desc

    def _value_mid(self, expr: str) -> str:
        """Describe a value the sentence carries on past, so its wording has to
        stop cleanly instead of trailing off into a list of its own."""
        self._embedded += 1
        try:
            return self._value(expr)
        finally:
            self._embedded -= 1

    def _fenced(self, desc: str) -> str:
        """Bracket a description that runs on in two halves ("X if ...,
        otherwise Y") when it lands mid-sentence, so the second half cannot be
        read as part of whatever comes next."""
        return f"({desc})" if self._embedded else desc

    def _values(self, parts: list[str], handed_over: bool = False) -> list[str]:
        """Describe several expressions that will be read as one "and" list.

        Two or more items have to keep their own trailing clauses to
        themselves; a single item is safe to spell out in full, unless it is
        being handed to a call, where a nested "giving it ..." would leave the
        reader guessing which call got what.
        """
        if len([p for p in parts if p.strip()]) > 1:
            return [self._value_mid(p) for p in parts]
        if handed_over:
            self._handed_over += 1
            try:
                return [self._value(p) for p in parts]
            finally:
                self._handed_over -= 1
        return [self._value(p) for p in parts]

    @contextlib.contextmanager
    def _own_brackets(self):
        """Describe with the running-sentence guards lifted, for callers that
        wrap whatever they get in brackets of their own."""
        outer = self._embedded, self._handed_over
        self._embedded, self._handed_over = 0, 0
        try:
            yield
        finally:
            self._embedded, self._handed_over = outer

    def _value_described(self, expr: str) -> str:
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

        arrow_desc = self._arrow_value(expr)
        if arrow_desc:
            return arrow_desc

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

        # ternary. Both answers are read mid-sentence ("... if ..., otherwise
        # ..."), and mid-sentence the whole two-way choice needs brackets of
        # its own so the "otherwise" half cannot run on into whatever follows.
        q = self._find_ternary(masked)
        if q:
            cond = expr[: q[0]].strip()
            then_v = expr[q[0] + 1: q[1]].strip()
            else_v = expr[q[1] + 1:].strip()
            return self._fenced(
                f"{self._value_mid(then_v)} if {self._condition(cond)}, "
                f"otherwise {self._value_mid(else_v)}"
            )

        # `x ?? fallback`: use the fallback when x is missing
        nn = self._split_token(expr, masked, "??")
        if len(nn) == 2:
            # The dash is a hard break, so the first half can be spelled out in
            # full; the second half is followed by "if that is missing", which
            # a trailing "giving it ..." list would swallow.
            return self._fenced(
                f"{self._value(nn[0])} — or {self._value_mid(nn[1])} if that "
                "is missing"
            )

        if expr.startswith("[") and expr.endswith("]"):
            inner = expr[1:-1].strip()
            if not inner:
                return "an empty list"
            items = _join_words(
                self._values([i.strip() for i in _split_top(inner, ",") if i.strip()])
            )
            return self._fenced(f"a list containing {items}")

        if expr.startswith("{") and expr.endswith("}"):
            inner = expr[1:-1].strip()
            if not inner:
                return "an empty collection of named details"
            pairs = self._pair_list(inner, its=False)
            return f"a group of named details ({_join_words(pairs)})"

        m = re.fullmatch(r"([\w$][\w$.]*)\.length", expr)
        if m:
            return f"the number of items in {quote(m.group(1))}"

        m = re.fullmatch(r"Object\.(keys|values|entries)\((.+)\)", masked)
        if m:
            what = {
                "keys": "the list of names used in",
                "values": "the list of values stored in",
                "entries": "the list of name-and-value pairs in",
            }[m.group(1)]
            return f"{what} {self._operand(self._inner(expr, '(', ')'))}"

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
            return self._fenced(
                f"{self._value_mid(base)}, rounded to {m.group(2)} decimal places"
            )

        # string joining with +
        plus_parts = _split_top(expr, "+") if "+" in masked else [expr]
        plus_parts = [p for p in plus_parts if p.strip()]
        if len(plus_parts) > 1 and any(
            p.strip()[:1] in "\"'`" for p in plus_parts
        ):
            return self._fenced(
                _join_words(self._values([p.strip() for p in plus_parts]))
                + ", all joined together into some text"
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

        # arithmetic that mixes operators, e.g. `celsius * 9 / 5 + 32`
        steps = self._arith_steps(expr, masked)
        if steps:
            if len(steps) > 2:
                text = ", ".join(steps[:-1]) + ", then " + steps[-1]
            else:
                text = " and ".join(steps)
            return self._fenced(f"the result of {text}")

        # a run of calls, each working on what the one before handed back:
        # `names.map(f).join(", ")`. Told as a sequence — stacking "the result
        # of using ... of the result of using ..." is unreadable, and the
        # single-call rules below would quietly drop the later steps.
        chain = self._chain_parts(expr, masked)
        if chain and len(chain[1]) > 1:
            base, calls = chain
            steps_text = ", then ".join(
                f"`{name}({args.strip()})`" for name, args in calls
            )
            return (
                f"the result of taking {self._operand(base)} and running these "
                f"steps on it, one after another: {steps_text}"
            )

        m = re.fullmatch(r"([\w$][\w$.]*)\.([\w$]+)\((.*)\)", masked)
        if m and self._matching_paren(expr) == len(expr) - 1:
            obj, method = m.group(1), m.group(2)
            args = self._inner(expr, "(", ")")
            return (
                f"the result of using the {quote(method)} ability of {quote(obj)}"
                f"{self._giving(args)}"
            )
        m = re.fullmatch(r"([\w$]+)\((.*)\)", masked)
        if m and m.group(1) not in _KEYWORDS and self._matching_paren(expr) == len(expr) - 1:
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
        # longer dotted lookups, possibly with the "safe" `?.` question mark
        m = re.fullmatch(r"[\w$]+(?:(?:\?\.|\.)[\w$]+)+", expr)
        if m:
            names = re.split(r"\?\.|\.", expr)
            desc = "this object" if names[0] == "this" else quote(names[0])
            for n in names[1:]:
                desc = f"the {quote(n)} of {desc}"
            if "?." in expr:
                desc += " (or nothing, if any part along the way is missing)"
            return desc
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
        # A test or a sum always carries on after this phrase ("... is at least
        # 5"), so nothing here may trail off into a list of its own.
        return self._value_mid(expr)

    def _holder(self, name: str) -> str:
        """Name something that holds other things, calling it a list only when
        the program was actually seen putting a list in it."""
        if name in self._list_names:
            return f"the list {quote(name)}"
        return quote(name)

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
            m = re.fullmatch(
                r"([\w$][\w$.]*)\.includes\((.+)\)", _mask(inner)
            )
            if m:
                arg = inner[m.start(2):inner.rfind(")")]
                return (
                    f"{self._holder(m.group(1))} does not contain "
                    f"{self._value_mid(arg)}"
                )
            # `!items.length` says the list is empty; saying "NOT the case
            # that it is not empty" makes the reader unpick two negatives.
            m = re.fullmatch(r"([\w$][\w$.]*)\.length", inner)
            if m:
                return f"{self._holder(m.group(1))} is empty"
            # A plain name here is hardly ever a yes/no thing — `!title` asks
            # whether there is a title at all, so say that instead of the
            # meaningless "'title' is not true".
            if _IDENT_RE.fullmatch(inner) or re.fullmatch(
                r"[\w$]+(?:\.[\w$]+)+", inner
            ):
                return f"{self._operand(inner)} is missing or empty"
            return f"it is NOT the case that {self._condition(inner)}"

        m = re.fullmatch(r"([\w$][\w$.]*)\.includes\((.+)\)", masked)
        if m:
            arg = cond[m.start(2):cond.rfind(")")]
            return f"{self._holder(m.group(1))} contains {self._value_mid(arg)}"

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
                # typeof x === "string"  ->  'x' is some text
                m_t = re.fullmatch(r"typeof\s+([\w$][\w$.]*)", left)
                if m_t and op in ("===", "==", "!==", "!="):
                    kind = right.strip("'\"")
                    what = {
                        "string": "some text",
                        "number": "a number",
                        "boolean": "a true/false value",
                        "function": "a set of instructions",
                        "object": "a collection of named details",
                        "undefined": "missing",
                    }.get(kind)
                    if what:
                        no = "not " if op in ("!==", "!=") else ""
                        return f"{self._operand(m_t.group(1))} is {no}{what}"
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
            return f"{self._holder(m.group(1))} is not empty"
        m = re.fullmatch(r"([\w$][\w$.]*)\.([\w$]+)", cond)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))} is true"
        m = re.fullmatch(r"([\w$][\w$.]*)\s+instanceof\s+([\w$.]+)", cond)
        if m:
            return (
                f"{self._operand(m.group(1))} was made from the "
                f"{quote(m.group(2))} blueprint"
            )
        return f"`{cond}` is true"

    def _template(self, lit: str) -> str:
        """Describe a `template ${literal}` as text with values filled in."""
        inner = lit[1:-1]
        if not re.search(r"\$\{[^{}]*\}", inner):
            return f'the text "{inner}"' if inner else "an empty text"
        fills: list[str] = []
        counter = [0]
        # More than one gap makes the "where ..." tail an "and" list, so each
        # filled-in value has to keep any trailing clause of its own quiet.
        gaps = len(re.findall(r"\$\{[^{}]*\}", inner))

        def repl(m: re.Match) -> str:
            e = m.group(1).strip()
            if _IDENT_RE.fullmatch(e):
                fills.append(f"[{e}] is filled in with the current value of {quote(e)}")
                return f"[{e}]"
            counter[0] += 1
            fills.append(f"[{counter[0]}] is filled in with {self._value(e)}")
            return f"[{counter[0]}]"

        if gaps > 1:
            self._embedded += 1
        try:
            shown = re.sub(r"\$\{([^{}]*)\}", repl, inner)
        finally:
            if gaps > 1:
                self._embedded -= 1
        return self._fenced(f'the text "{shown}", where {_join_words(fills)}')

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
        return f", giving it {_join_words(self._values(parts, handed_over=True))}"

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

    def _call_ends_value(self, value: str, vmask: str, method: str) -> bool:
        """True if `.method(...)` runs all the way to the end of `value`.

        The single-call rules below use greedy `(.+)\\)` patterns, so a chained
        expression such as `users.map(u => u.name).filter(Boolean)` would still
        match and slice out an unbalanced fragment. Chained calls fail this
        check and fall through to the honest verbatim description instead.
        """
        m = re.search(r"\." + re.escape(method) + r"\s*\(", vmask)
        if not m:
            return False
        open_at = m.end() - 1
        close = self._matching_paren(value[open_at:])
        return close != -1 and open_at + close == len(value.rstrip()) - 1

    def _chain_parts(self, expr: str, masked: str | None = None):
        """Parse `base.m1(a).m2(b)` into (base, [(name, args), ...]).

        None when the expression is not one starting value with a run of calls
        on it — anything else (a call on a call's result, a bracket lookup in
        the middle, trailing text) is left to the honest verbatim fallback.
        One pass over the masked line, so a very long chain stays cheap.
        """
        if masked is None:
            masked = _mask(expr)
        m = re.match(r"^([\w$][\w$.]*)\.([\w$]+)\s*\(", masked)
        if not m:
            return None
        base, name = m.group(1), m.group(2)
        calls: list[tuple[str, str]] = []
        i = m.end() - 1  # sitting on the '('
        while True:
            depth, close = 0, -1
            for j in range(i, len(masked)):
                if masked[j] == "(":
                    depth += 1
                elif masked[j] == ")":
                    depth -= 1
                    if depth == 0:
                        close = j
                        break
            if close == -1:
                return None
            calls.append((name, expr[i + 1:close]))
            after = close + 1
            while after < len(masked) and masked[after].isspace():
                after += 1
            if after >= len(masked):
                return base, calls
            # Match from a position rather than on a slice: a chain thousands
            # of calls long would otherwise copy the tail once per step.
            m2 = _CHAIN_STEP_RE.match(masked, after)
            if not m2:
                return None
            name = m2.group(1)
            i = m2.end() - 1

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

    def _arith_split(self, expr: str, masked: str):
        """Split a sum/product into its operands and the operators between them.

        Anything that is not plain `+ - * /` arithmetic — a minus sign in
        front of a value, `+=`, `=>` and friends — gives up, so the caller
        falls back to quoting the code as it stands.
        """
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
                if ch == "%" or before in "+-*/%=<>!&|(" or before == "":
                    return None
                if after in "+-=":
                    return None
                positions.append(i)
        if not positions:
            return None
        ops = [masked[p] for p in positions]
        operands, start = [], 0
        for p in positions:
            operands.append(expr[start:p].strip())
            start = p + 1
        operands.append(expr[start:].strip())
        if not all(operands):
            return None
        return operands, ops

    def _arith_steps(self, expr: str, masked: str, depth: int = 0):
        """Spell out mixed arithmetic as the steps a person would follow.

        `celsius * 9 / 5 + 32` really is worked out left to right, so it can
        honestly be read as "take 'celsius', multiply by 9...". `a + b * c`
        is not (the multiplying happens first), so it gets no sequence and
        stays a verbatim quote: vague beats confidently wrong.
        """
        if depth > 3:
            return None
        split = self._arith_split(expr, masked)
        if not split:
            return None
        operands, ops = split
        if any(_ARITH_ORDER[b] > _ARITH_ORDER[a] for a, b in zip(ops, ops[1:])):
            return None
        steps: list[str] = []
        for i, operand in enumerate(operands):
            if i == 0:
                head = None
                if (
                    operand.startswith("(")
                    and operand.endswith(")")
                    and self._matching_paren(operand) == len(operand) - 1
                ):
                    inner = operand[1:-1].strip()
                    head = self._arith_steps(inner, _mask(inner), depth + 1)
                if head:
                    steps.extend(head)
                    continue
                if not _SIMPLE_OPERAND_RE.fullmatch(operand):
                    return None
                steps.append(f"taking {self._operand(operand)}")
                continue
            if not _SIMPLE_OPERAND_RE.fullmatch(operand):
                return None
            steps.append(f"{_ARITH_WORDS[ops[i - 1]]} {self._operand(operand)}")
        return steps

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
