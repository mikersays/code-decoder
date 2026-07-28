"""Plain-English translator for Ruby.

Line-based: a small stack tracks ``def``/``class``/``if``/``do`` … ``end``
nesting so every step lands at the right depth. One-line modifier forms
(``puts x if y``) are recognized and folded into a single sentence. Every
unrecognized line falls back to quoting the code verbatim —
:meth:`translate` never raises.
"""

from __future__ import annotations

import re

from ..core import Explanation, Translator, quote, register

# ---------------------------------------------------------------------------
# tiny prose helpers
# ---------------------------------------------------------------------------


def _join(items):
    """Join phrases like a human: 'a', 'a and b', 'a, b and c'."""
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _join_or(items):
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " or " + items[-1]


def _humanize_class(name: str) -> str:
    """CamelCase class name -> lowercase noun, e.g. ShoppingCart -> shopping cart."""
    name = name.rsplit("::", 1)[-1]
    words = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", name)
    return " ".join(w.lower() for w in words) or name.lower()


# Built-in classes whose bare name is jargon ("string", "array", "hash").
# (phrase for an empty one, phrase for a filled-in one).
_BUILTIN_NEW = {
    "String": ("empty text value", "text value"),
    "Hash": ("empty lookup table", "lookup table"),
    "Array": ("empty list", "list"),
    "Set": ("empty collection that ignores duplicates",
            "collection that ignores duplicates"),
    "Integer": ("number", "number"),
    "Float": ("number", "number"),
    "Struct": ("group of named details", "group of named details"),
    "Time": ("moment in time", "moment in time"),
}


_ATTR_LINE = re.compile(r"^attr_(?:accessor|reader|writer)\b")
_IVAR_STORE = re.compile(r"^@\w+\s*(?:\|\||[-+*/%]|)=[^=]")
_CLASS_HEAD = re.compile(r"^class\s+([A-Z][\w:]*)")


def _classes_with_details(text: str) -> set:
    """Names of the classes whose bodies keep track of details of their own —
    an `attr_…` line, or a value stored on the object itself. Only used to pick
    between two wordings for the blueprint sentence, so a rough answer (from
    the file's own indentation) is good enough, and it stays one cheap pass."""
    found, open_classes = set(), []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        indent = len(raw) - len(raw.rstrip("\n").lstrip())
        head = _CLASS_HEAD.match(line)
        if head:
            if not re.search(r";\s*end\s*$", line):
                open_classes.append((indent, head.group(1)))
            continue
        if not open_classes:
            continue
        if line.startswith("end") and indent <= open_classes[-1][0]:
            open_classes.pop()
            continue
        if _ATTR_LINE.match(line) or _IVAR_STORE.match(line):
            found.add(open_classes[-1][1])
    return found


def _pluralize(noun: str) -> str:
    if re.search(r"(s|x|z|ch|sh)$", noun):
        return noun + "es"
    if re.search(r"[^aeiou]y$", noun):
        return noun[:-1] + "ies"
    return noun + "s"


def _a(noun: str) -> str:
    """Prefix a noun with 'a' or 'an' as English wants."""
    return ("an " if noun[:1].lower() in "aeiou" else "a ") + noun


_IDENT = r"[A-Za-z_]\w*[?!]?"


def _mask(line: str) -> str:
    """Length-preserving mask: string contents become '~' so keywords and
    operators inside text never confuse the structural parsing."""
    out, in_str, i = [], "", 0
    while i < len(line):
        ch = line[i]
        if in_str:
            if ch == "\\":
                chunk = line[i : i + 2]
                out.append("~" * len(chunk))
                i += len(chunk)
                continue
            if ch == in_str:
                in_str = ""
                out.append(ch)
            else:
                out.append("~")
            i += 1
            continue
        if ch in "\"'":
            in_str = ch
        out.append(ch)
        i += 1
    return "".join(out)


def _scan(text: str):
    """Yield (position, char) for characters at the top nesting level,
    skipping over string literals and anything inside (), [] or {}."""
    depth = 0
    in_str = ""
    i = 0
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = ""
        elif ch in "\"'":
            in_str = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(depth - 1, 0)
        elif depth == 0:
            yield i, ch
        i += 1


def _find_top(text: str, token: str):
    """Position of the first top-level occurrence of ``token``, or -1."""
    for i, ch in _scan(text):
        if ch == token[0] and text[i : i + len(token)] == token:
            return i
    return -1


def _split_top(text: str, sep: str = ","):
    """Split on a top-level separator character, trimming each piece."""
    parts, last = [], 0
    for i, ch in _scan(text):
        if ch == sep:
            parts.append(text[last:i].strip())
            last = i + 1
    parts.append(text[last:].strip())
    return [p for p in parts if p != ""]


def _strip_comment(line: str):
    """Split a line into (code, comment) honoring quotes; '#' inside a string
    (including #{...} interpolation) is never treated as a comment mark."""
    in_str = ""
    i = 0
    while i < len(line):
        ch = line[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = ""
        elif ch in "\"'":
            in_str = ch
        elif ch == "#":
            return line[:i].rstrip(), line[i + 1 :].strip()
        i += 1
    return line, None


def _bracket_balance(masked: str) -> int:
    """Net count of unclosed (, [ and { in an already string-masked line."""
    balance = 0
    for ch in masked:
        if ch in "([{":
            balance += 1
        elif ch in ")]}":
            balance -= 1
    return balance


def _self_contained(masked: str) -> bool:
    """True if brackets in an already-masked chunk open and close within it.

    A chunk that dips below zero — like `"apple").add("pear"` sliced out of
    `cart.add("apple").add("pear")` — is a mis-slice, not a real argument
    list, so callers fall back to quoting the line verbatim."""
    depth = 0
    for ch in masked:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _close_brace(masked: str, open_at: int) -> int:
    """Position of the '}' matching the '{' at open_at, or -1."""
    depth = 0
    for i in range(open_at, len(masked)):
        ch = masked[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _whole_wrapped(masked: str, open_ch: str, close_ch: str) -> bool:
    """True if the first open_ch closes exactly at the final character."""
    masked = masked.strip()
    if not masked.startswith(open_ch) or not masked.endswith(close_ch):
        return False
    depth = 0
    for i, ch in enumerate(masked):
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i == len(masked) - 1
    return False


def _strip_outer_parens(s: str) -> str:
    """Drop redundant wrapping parentheses — all layers in one scan, so
    even absurdly deep nesting like '((((…))))' never costs a pass per
    layer. A layer is redundant when its ')' sits at the very end."""
    s = s.strip()
    while s.startswith("(") and s.endswith(")"):
        masked = _mask(s)
        i, opens = 0, []          # leading run of '(' (spaces allowed)
        while i < len(masked) and (masked[i] == "(" or masked[i].isspace()):
            if masked[i] == "(":
                opens.append(i)
            i += 1
        j, closes = len(masked) - 1, []  # trailing run of ')'
        while j >= 0 and (masked[j] == ")" or masked[j].isspace()):
            if masked[j] == ")":
                closes.append(j)
            j -= 1
        layers = min(len(opens), len(closes))
        depth = len(opens)
        for ch in masked[i : j + 1]:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                layers = min(layers, depth)
        if depth != len(closes) or layers <= 0:
            break
        s = s[opens[layers - 1] + 1 : closes[layers - 1]].strip()
    return s


# ---------------------------------------------------------------------------
# shared regexes and vocabulary
# ---------------------------------------------------------------------------

_OPENER_RE = re.compile(
    r"^(def|class|module|if|unless|while|until|case|begin|for|loop)\b"
)
_BLOCK_TAIL_RE = re.compile(r"\bdo(\s*\|[^|]*\|)?\s*$")
_MODIFIER_RE = re.compile(r"\s(if|unless|while|until)\s")

_STR_LIT = re.compile(r"""^("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')$""")
_NUMBER = re.compile(r"^-?\d[\d_]*(?:\.\d+)?$")
_SYMBOL = re.compile(r"^:%s$" % _IDENT)
_RANGE = re.compile(r"^\(?\s*([\w.'\"-]+?)\s*(\.\.\.?)\s*([\w.'\"-]+)\s*\)?$")

# suffix methods we can explain when chained onto a value (no arguments)
_SUFFIXES = {
    "upcase": "{0} converted to ALL CAPITAL letters",
    "downcase": "{0} converted to all lowercase letters",
    "capitalize": "{0} with its first letter made a capital",
    "reverse": "{0} written backwards",
    "strip": "{0} with any extra spaces trimmed off its ends",
    "chomp": "{0} with the line break removed from its end",
    "length": "the length of {0} (how many characters or items it holds)",
    "size": "the length of {0} (how many characters or items it holds)",
    "count": "how many items {0} holds",
    "to_s": "{0} turned into text",
    "to_i": "{0} turned into a whole number",
    "to_f": "{0} turned into a number with decimals",
    "first": "the first item of {0}",
    "last": "the last item of {0}",
    "min": "the smallest item in {0}",
    "max": "the largest item in {0}",
    "sum": "all the numbers in {0} added together",
    "sort": "{0} arranged in order",
    "uniq": "{0} with any duplicates removed",
    "split": "{0} chopped into a list of separate words",
    "keys": "the list of labels in {0}",
    "values": "the list of values in {0}",
    "abs": "{0} with any minus sign dropped",
    "round": "{0} rounded to the nearest whole number",
    "floor": "{0} rounded down",
    "ceil": "{0} rounded up",
    "even?": "whether {0} is an even number",
    "odd?": "whether {0} is an odd number",
    "nil?": "whether {0} has no value at all",
    "empty?": "whether {0} is empty",
}

def _suffix_phrase(meth: str, base_expr: str, base_desc: str) -> str:
    """Format a suffix method's template. When the base is itself a chain
    (words.join("-").upcase), add ', then' so the tail clearly applies to
    the whole thing — not to the last word of the base's description."""
    tmpl = _SUFFIXES[meth]
    if tmpl.startswith("{0} ") and re.search(r"\.\w", _mask(base_expr)):
        return tmpl.replace("{0} ", "{0}, then ", 1).format(base_desc)
    return tmpl.format(base_desc)


# yes/no checks used in conditions
_PREDICATES = {
    "nil?": "{0} has no value at all",
    "empty?": "{0} is empty (holds nothing)",
    "even?": "{0} is an even number",
    "odd?": "{0} is an odd number",
    "zero?": "{0} is exactly 0",
    "positive?": "{0} is above zero",
    "negative?": "{0} is below zero",
    "any?": "{0} has at least one item",
    "none?": "{0} has no items",
}

# `things.reject(&:done)` — Ruby's everyday shorthand for "check each item's
# 'done'". One variable-length run only, so it stays cheap on long lines.
_AMP_CALL = re.compile(r"^(.+)\.(\w+[?!]?)\(\s*&:(\w+[?!]?)\s*\)$")

_COMPARES = (
    ("==", "is equal to"),
    ("!=", "is not"),
    (">=", "is at least"),
    ("<=", "is at most"),
    (">", "is greater than"),
    ("<", "is less than"),
)


@register
class RubyTranslator(Translator):
    name = "ruby"
    display_name = "Ruby"
    aliases = ("rb",)
    extensions = (".rb",)
    signature_patterns = (
        r"^\s*end\s*$",                                  # bare 'end' lines
        r"\bputs\s+[\"'@\w:\[(]",                        # puts something
        r"#\{[^}\n]*\}",                                  # string interpolation
        r"^\s*def\s+[\w.]+[?!]?\s*(?:\([^)]*\))?\s*$",   # def with NO trailing colon
        r"^\s*elsif\b",
        r"\battr_(?:accessor|reader|writer)\b",
        r"\bdo\s*\|[^|\n]*\|",
        r"^\s*require(?:_relative)?\s+['\"]",
        r"\bgets\.chomp\b",
        r"\.each\s+do\b",
        r"\.times\s+(?:do\b|\{)",
        r"^\s*@\w+\s*=[^=]",
        r"^\s*(?:unless|until)\b",
        r"^\s*puts\s*$",
        r"=>\s*[\"'\w:]",                                # hash rockets
    )

    def translate(self, code) -> Explanation:
        exp = self.new_explanation()
        try:
            text = code if isinstance(code, str) else str(code)
            walker = _Walker(exp, _classes_with_details(text))
            # Lines collected while a (, [ or { literal is still open. The
            # balance is carried along rather than recomputed over the whole
            # buffer each line, which would be quadratic on a long list; the
            # line cap stops one unclosed bracket swallowing a whole file.
            pending, pending_bal = [], 0
            for raw in text.splitlines():
                try:
                    if walker.heredoc is not None:
                        # inside a <<~WORD text block: lines are prose, not code
                        walker.feed(raw)
                        continue
                    line = raw.strip()
                    if pending:
                        piece, _ = _strip_comment(line)
                        pending.append(piece.strip())
                        pending_bal += _bracket_balance(_mask(piece))
                        if pending_bal > 0 and len(pending) < 5000:
                            continue
                        joined = " ".join(p for p in pending if p)
                        pending, pending_bal = [], 0
                        walker.feed(joined)
                        continue
                    piece, comment = _strip_comment(line)
                    balance = _bracket_balance(_mask(piece))
                    if comment is None and balance > 0:
                        pending, pending_bal = [piece.strip()], balance
                        continue
                    walker.feed(raw)
                except Exception:
                    stripped = raw.strip()
                    pending, pending_bal = [], 0
                    if stripped:
                        exp.add(walker.depth, f"Run this instruction: `{stripped}`.")
            if pending:
                joined = " ".join(p for p in pending if p)
                try:
                    walker.feed(joined)
                except Exception:
                    exp.add(walker.depth, f"Run this instruction: `{joined}`.")
        except Exception:
            pass
        return exp


class _Walker:
    """Consumes Ruby lines one at a time, tracking nesting with a stack."""

    def __init__(self, exp, detailed_classes=()):
        self.exp = exp
        # classes that keep track of details of their own, so the blueprint
        # sentence can promise "Each one keeps track of:" only when true
        self.detailed_classes = set(detailed_classes)
        self.stack = []  # frames: (kind, data) — kind in def/class/if/do/case/when/…
        self.known = set()  # variable names already introduced
        # names we have already described as a list / a lookup table, so
        # `thing.each do |a, b|` can tell pairs-in-a-list from real entries
        self.kinds = {}
        self.heredoc = None  # closing word of an open <<~/<<- text block
        # open `x = if …` / `x = case …` value blocks: (stack length, described
        # target). Lets bodies say "use this as the value for 'x'" instead of
        # mistaking them for the surrounding method's answer.
        self.value_blocks = []

    @property
    def depth(self):
        return len(self.stack)

    def _class_noun(self):
        for kind, data in reversed(self.stack):
            if kind == "class":
                return _humanize_class(data)
        return None

    def _method_owner(self):
        """Name of the blueprint whose body this line sits directly inside, so
        a `def` there is an ability of that blueprint rather than a standalone
        set of instructions. None when it is not written straight in a class."""
        if self.stack:
            kind, data = self.stack[-1]
            if kind == "class" and data:
                return data
        return None

    def _in_def(self):
        return any(kind == "def" for kind, _ in self.stack)

    def _value_block_target(self):
        """Description of the value a `x = if …` block is being worked out for."""
        return self.value_blocks[-1][1] if self.value_blocks else None

    def _emit_handler(self, sentence) -> None:
        """Place a `rescue`/`ensure` clause. After a `begin` it is a sibling of
        'Try the following steps:'. Written straight inside a `def` (or a
        `do` block) there is no `begin` frame to be a sibling of, so it has to
        stay a step *of that method* — otherwise it escapes to the level above
        and reads as a rule about the whole program."""
        if self.stack and self.stack[-1][0] != "begin":
            if self.stack[-1][0] == "rescue":
                self.stack.pop()  # a second clause replaces the first
            self.exp.add(self.depth, sentence)
            self.stack.append(("rescue", None))
            return
        self.exp.add(max(self.depth - 1, 0), sentence)

    # ------------------------------------------------------------------

    def feed(self, raw: str) -> None:
        line = raw.strip()
        if self.heredoc is not None:
            # inside a <<~WORD … WORD text block: the lines are prose, not code
            if line == self.heredoc:
                self.heredoc = None
            return
        if not line:
            return
        code, comment = _strip_comment(line)
        code = code.strip()
        if comment is not None and not code:
            self.exp.add(self.depth, f'Note from the programmer: "{comment}".')
            return
        if not code:
            return
        note = f' (the programmer notes: "{comment}")' if comment else ""
        masked = _mask(code)

        # ---- <<~WORD / <<-WORD text blocks -----------------------------
        hd = re.search(r"<<[~-](['\"]?)(\w+)\1", masked)
        if hd:
            self.heredoc = hd.group(2)
            block = (
                f"the whole block of text written on the lines just below "
                f"(down to the line that says {hd.group(2)})"
            )
            m = re.match(r"^([@$]?\w+)\s*=\s*<<[~-]", code)
            if m:
                if re.fullmatch(_IDENT, m.group(1)):
                    self.known.add(m.group(1))
                self.exp.add(
                    self.depth, f"Set {self._target(m.group(1))} to {block}.{note}"
                )
            elif re.match(r"^(puts|print)\b", code):
                self.exp.add(self.depth, f"Display {block} on the screen.{note}")
            else:
                self.exp.add(
                    self.depth,
                    f"Run this instruction, using {block}: `{code}`.{note}",
                )
            return

        # ---- closing / mid-block keywords -----------------------------
        if re.match(r"^end(\b|$)", masked) and not masked.startswith("end_"):
            if self.stack:
                kind, _ = self.stack.pop()
                if kind in ("when", "rescue") and self.stack:
                    # the enclosing 'case' / 'def' closes with this same end
                    self.stack.pop()
            while self.value_blocks and self.value_blocks[-1][0] >= len(self.stack):
                self.value_blocks.pop()
            return

        if re.match(r"^elsif\b", masked):
            cond = re.sub(r"\s+then$", "", code[len("elsif") :].strip())
            self.exp.add(
                max(self.depth - 1, 0),
                f"Otherwise, if {self._cond(cond)}, then:{note}",
            )
            return

        if re.match(r"^else\b", masked):
            body = code[len("else") :].strip()  # one-line `else <value>` form
            if self.stack and self.stack[-1][0] == "when":
                self.stack.pop()
                self.exp.add(self.depth, f"If it is none of those:{note}")
                self.stack.append(("when", None))
            else:
                self.exp.add(max(self.depth - 1, 0), f"Otherwise:{note}")
            if body:
                self.exp.add(
                    self.depth,
                    self._sentence(body) or f"Run this instruction: `{body}`.",
                )
            return

        if re.match(r"^when\b", masked):
            if self.stack and self.stack[-1][0] == "when":
                self.stack.pop()
            raw_vals = code[len("when") :].strip()
            tpos = _find_top(_mask(raw_vals), " then ")
            body = None
            if tpos > 0:
                body = raw_vals[tpos + 6 :].strip()
                raw_vals = raw_vals[:tpos].strip()
            else:
                raw_vals = re.sub(r"\s+then$", "", raw_vals)
            values = _split_top(raw_vals)
            described = _join_or([self._when_value(v) for v in values])
            self.exp.add(self.depth, f"If it is {described or 'the following'}:{note}")
            self.stack.append(("when", None))
            if body:
                self.exp.add(
                    self.depth,
                    self._sentence(body) or f"Run this instruction: `{body}`.",
                )
            return

        if re.match(r"^rescue\b", masked):
            rest = code[len("rescue") :].strip()
            m = re.search(r"=>\s*(\w+)\s*$", rest)
            saved = ""
            if m:
                saved = f", remembering the problem as {quote(m.group(1))}"
                rest = rest[: m.start()].strip().rstrip(",").strip()
            rest = re.sub(r"\s+then$", "", rest).strip()
            names = _split_top(rest) if rest else []
            kinds = [quote(n) for n in names if re.fullmatch(r"[A-Z][\w:]*", n)]
            if names and len(kinds) == len(names):
                lead = (
                    f"If the part above runs into a problem of the kind "
                    f"{_join_or(kinds)}{saved}, do this instead:"
                )
            else:
                lead = (
                    f"If anything goes wrong in the part above{saved}, "
                    f"do this instead:"
                )
            self._emit_handler(lead + note)
            return

        if masked == "ensure":
            self._emit_handler(f"Finally, no matter what happened above:{note}")
            return

        # ---- `x = if …` / `x = case …`: a whole block used as one value --
        vb = re.match(
            r"^(?P<t>@{0,2}[\w.\[\]]+)\s*(?P<op>\|\|=|=)\s*(?P<kw>if|unless|case|begin)\b",
            masked,
        )
        if vb and not re.search(r"\bend\s*$", masked):
            target = re.sub(
                r"\s*(?:\|\|)?=\s*$", "", code[: vb.start("kw")].rstrip()
            ).strip()
            if re.fullmatch(_IDENT, target):
                self.known.add(target)
            described = self._target(target)
            if vb.group("op") == "||=":
                lead = (
                    f"If {described} has no value yet, work one out and store "
                    f"it there, as follows:"
                )
            else:
                lead = f"Work out a value and store it as {described}, as follows:"
            self.exp.add(self.depth, lead + note)
            before = len(self.stack)
            self.value_blocks.append((before, described))
            self.feed(code[vb.start("kw") :])
            if len(self.stack) <= before:
                self.value_blocks.pop()  # nothing was opened after all
            return

        # ---- one-line modifier forms: `puts x if y` --------------------
        mod = self._modifier_split(code, masked)
        if mod:
            action, kw, cond = mod
            base = self._sentence(action) or f"Run this instruction: `{action}`."
            base = base.rstrip(".")
            phrase = self._cond(cond)
            if kw == "if":
                self.exp.add(self.depth, f"{base}, but only if {phrase}.{note}")
            elif kw == "unless":
                self.exp.add(
                    self.depth,
                    f"{base}, but only if it is NOT the case that {phrase}.{note}",
                )
            elif kw == "while":
                self.exp.add(
                    self.depth, f"{base}, over and over, as long as {phrase}.{note}"
                )
            else:  # until
                self.exp.add(
                    self.depth, f"{base}, over and over, until {phrase}.{note}"
                )
            return

        # ---- visibility markers: `private`, `private :pay`, `private def …` --
        vis = re.match(r"^(private|protected|public|module_function)\b\s*(.*)$", code)
        if vis and self._emit_visibility(vis.group(1), vis.group(2).strip(), note):
            return

        # ---- a whole block written on one line: `class E < X; end` -------
        # Without this the header opens a frame that the `end` on the very
        # same line never closes, so the rest of the file nests inside it.
        if _OPENER_RE.match(masked) and re.search(r";\s*end\s*$", masked):
            pieces = _split_top(code, ";")
            if len(pieces) >= 2 and pieces[-1] == "end":
                if len(pieces) == 2 and self._emit_empty_class(pieces[0], note):
                    return
                for piece in pieces:
                    self.feed(piece)
                return

        # ---- block openers ---------------------------------------------
        opener = _OPENER_RE.match(masked)
        if opener:
            kw = opener.group(1)
            if self._emit_opener(kw, code, masked, note):
                return
            if kw != "loop":
                # Unusual header (e.g. `class << self`): stay vague but keep
                # the nesting balanced, because a matching `end` will follow.
                self.exp.add(
                    self.depth, f"Start a block of code: `{code}`. Inside it:{note}"
                )
                self.stack.append((kw, None))
                return

        elif _BLOCK_TAIL_RE.search(masked):
            self._emit_do_block(code, masked, note)
            return

        # ---- ordinary statements ---------------------------------------
        if self._emit_inline_block_stmt(code, note):
            return
        sentence = self._sentence(code)
        if sentence is None:
            sentence = f"Run this instruction: `{code}`."
        self.exp.add(self.depth, sentence + note)

    # ------------------------------------------------------------------
    # modifier detection
    # ------------------------------------------------------------------

    def _modifier_split(self, code, masked):
        if _OPENER_RE.match(masked):
            return None
        best = None
        for m in re.finditer(_MODIFIER_RE, masked):
            best = m  # take the last one: `x = 1 if y` style
        if not best:
            return None
        pos = best.start(1)
        if pos not in {i for i, _ in _scan(masked)}:
            return None  # inside brackets — not a modifier
        action = code[: best.start()].strip()
        cond = code[best.end() :].strip()
        if not action or not cond:
            return None
        return action, best.group(1), cond

    # ------------------------------------------------------------------
    # block openers
    # ------------------------------------------------------------------

    def _emit_opener(self, kw, code, masked, note) -> bool:
        depth = self.depth
        if kw == "def":
            return self._emit_def(code, note)
        if kw in ("class", "module"):
            m = re.match(
                r"^(class|module)\s+([A-Z][\w:]*)(?:\s*<\s*([\w:]+))?\s*$", code
            )
            if not m:
                return False
            name, parent = m.group(2), m.group(3)
            if kw == "module":
                self.exp.add(
                    depth, f"Set up a group of related code called {quote(name)}:{note}"
                )
                self.stack.append(("module", name))
                return True
            noun = _humanize_class(name)
            text = f"Define a blueprint called {quote(name)} for making {_pluralize(noun)}"
            if parent:
                text += (
                    f" (each one is a special kind of {quote(parent)} and can do "
                    f"everything {_a(_humanize_class(parent))} can)"
                )
            lead = (
                "Each one keeps track of:"
                if name in self.detailed_classes
                else "It works like this:"
            )
            self.exp.add(depth, f"{text}. {lead}{note}")
            self.stack.append(("class", name))
            return True
        if kw in ("if", "unless"):
            rest = code[len(kw) :].strip()
            mrest = _mask(rest)
            tpos = _find_top(mrest, " then ")
            if tpos > 0 and mrest.rstrip().endswith(" end"):
                # whole thing on one line: `if cond then body end`
                cond, body = rest[:tpos], rest[tpos + 6 :].strip()[:-3].strip()
                phrase = self._cond(cond)
                lead = (
                    f"If {phrase}, then:"
                    if kw == "if"
                    else f"If it is NOT the case that {phrase}, then:"
                )
                self.exp.add(depth, lead + note)
                epos = _find_top(_mask(body), " else ")
                branches = (
                    [(body[:epos], "Otherwise:", body[epos + 6 :])]
                    if epos > 0
                    else [(body, None, None)]
                )
                for first, sep, other in branches:
                    first = first.strip()
                    self.exp.add(
                        depth + 1,
                        self._sentence(first) or f"Run this instruction: `{first}`.",
                    )
                    if sep:
                        other = other.strip()
                        self.exp.add(depth, sep)
                        self.exp.add(
                            depth + 1,
                            self._sentence(other)
                            or f"Run this instruction: `{other}`.",
                        )
                return True
            cond = re.sub(r"\s+then$", "", rest)
            phrase = self._cond(cond)
            if kw == "if":
                self.exp.add(depth, f"If {phrase}, then:{note}")
            else:
                self.exp.add(
                    depth, f"If it is NOT the case that {phrase}, then:{note}"
                )
            self.stack.append((kw, None))
            return True
        if kw in ("while", "until"):
            cond = re.sub(r"\s+do$", "", code[len(kw) :].strip())
            phrase = self._cond(cond)
            if kw == "while":
                self.exp.add(
                    depth,
                    f"Keep repeating the following as long as {phrase}:{note}",
                )
            else:
                self.exp.add(
                    depth, f"Keep repeating the following until {phrase}:{note}"
                )
            self.stack.append((kw, None))
            return True
        if kw == "case":
            subject = code[len("case") :].strip()
            if subject:
                self.exp.add(
                    depth,
                    f"Look at {self._expr(subject)} and pick the first case that matches:{note}",
                )
            else:
                self.exp.add(depth, f"Check the following possibilities in order:{note}")
            self.stack.append(("case", None))
            return True
        if kw == "begin":
            self.exp.add(depth, f"Try the following steps:{note}")
            self.stack.append(("begin", None))
            return True
        if kw == "for":
            m = re.match(r"^for\s+(\w+)\s+in\s+(.+?)(?:\s+do)?$", code)
            if not m:
                return False
            var, coll = m.group(1), m.group(2)
            rng = _RANGE.match(coll.strip())
            if rng:
                self.exp.add(
                    depth,
                    f"Count from {self._expr(rng.group(1))} to {self._expr(rng.group(3))}, "
                    f"calling the current number {quote(var)}, and each time:{note}",
                )
            else:
                self.exp.add(
                    depth,
                    f"Go through {self._expr(coll)} one item at a time; "
                    f"call each one {quote(var)} and do the following:{note}",
                )
            self.known.add(var)
            self.stack.append(("for", None))
            return True
        if kw == "loop":
            if re.match(r"^loop\s+do\s*$", masked):
                self.exp.add(
                    depth,
                    f"Repeat the following over and over, until something inside says to stop:{note}",
                )
                self.stack.append(("loop", None))
                return True
            return False
        return False

    def _emit_visibility(self, kw, rest, note) -> bool:
        """`private` on a line of its own is a section marker, not a call: it
        says everything below is off-limits from outside. Returns False for
        anything that only *looks* like one (`private_key = 1`)."""
        noun = self._class_noun()
        outside = f"outside {_a(noun)}" if noun else "outside"

        def clause(it):
            if kw == "private":
                return f"for internal use only — nothing {outside} can ask for {it}"
            if kw == "protected":
                plural = _pluralize(noun) if noun else "these"
                return (
                    f"for use between {plural} themselves — nothing {outside} "
                    f"can ask for {it}"
                )
            if kw == "public":
                return f"available to anything that wants to use {it}"
            return (
                "available on this group of code directly, without making "
                "anything first"
            )

        # inside a blueprint these are its abilities; a bare `module_function`
        # marker outside one is talking about plain sets of instructions
        many, one = (
            ("the abilities below are", "The next ability is")
            if noun
            else ("the sets of instructions below are", "The next set of instructions is")
        )
        if not rest:
            self.exp.add(
                self.depth,
                f"From here on, {many} {clause('them')}.{note}",
            )
            return True
        if rest.startswith("def "):
            self.exp.add(
                self.depth,
                f"{one} {clause('it')}.{note}",
            )
            self.feed(rest)
            return True
        names = _split_top(rest)
        if names and all(re.fullmatch(r":%s" % _IDENT, n) for n in names):
            listed = _join([quote(n[1:]) for n in names])
            many = len(names) > 1
            verb, it = ("these are", "them") if many else ("this one is", "it")
            if kw == "private":
                self.exp.add(self.depth, f"Keep {listed} {clause(it)}.{note}")
            else:
                self.exp.add(self.depth, f"{listed}: {verb} {clause(it)}.{note}")
            return True
        return False

    def _emit_empty_class(self, header, note) -> bool:
        """`class InsufficientFunds < StandardError; end` — a blueprint with no
        body of its own. Almost always a custom kind of error, so say that
        rather than opening (and never closing) a block."""
        m = re.match(
            r"^(class|module)\s+([A-Z][\w:]*)(?:\s*<\s*([\w:]+))?\s*$", header.strip()
        )
        if not m:
            return False
        kw, name, parent = m.group(1), m.group(2), m.group(3)
        if kw == "module":
            self.exp.add(
                self.depth,
                f"Set up a group of related code called {quote(name)}, "
                f"empty for now.{note}",
            )
            return True
        if parent and re.search(r"(Error|Exception)$", parent):
            self.exp.add(
                self.depth,
                f"Give a name to one kind of problem that can go wrong: "
                f"{quote(name)}. It counts as a special kind of {quote(parent)}, "
                f"and it has no details of its own.{note}",
            )
            return True
        text = f"Define a blueprint called {quote(name)} for making " + _pluralize(
            _humanize_class(name)
        )
        if parent:
            text += (
                f" (each one is a special kind of {quote(parent)} and can do "
                f"everything {_a(_humanize_class(parent))} can)"
            )
        self.exp.add(self.depth, text + f". It adds no steps of its own.{note}")
        return True

    def _def_lead(self, name, on_self) -> str:
        """The opening sentence for a `def`. A def written straight inside a
        blueprint is an ability of the things it makes; anywhere else it is a
        standalone set of instructions."""
        owner = self._method_owner()
        if owner is None:
            return f"Define a set of instructions called {quote(name)}"
        if on_self:
            return (
                f"Give the blueprint {quote(owner)} itself an ability "
                f"called {quote(name)}"
            )
        return (
            f"Give every {_humanize_class(owner)} an ability called {quote(name)}"
        )

    def _emit_def(self, code, note) -> bool:
        # endless method: def double(n) = n * 2
        m = re.match(
            r"^def\s+(self\.)?(%s)\s*(?:\(([^)]*)\))?\s*=\s*(.+)$" % _IDENT, code
        )
        if m:
            lead = self._def_lead(m.group(2), m.group(1))
            self.exp.add(
                self.depth,
                f"{lead} that simply hands back {self._expr(m.group(4))}.{note}",
            )
            return True
        m = re.match(
            r"^def\s+(self\.)?(%s)\s*(?:\(([^)]*)\)|\s+([^=(].*))?\s*$" % _IDENT, code
        )
        if not m:
            return False
        name = m.group(2)
        params_src = m.group(3) if m.group(3) is not None else (m.group(4) or "")
        params = _split_top(params_src) if params_src.strip() else []
        descs = []
        for p in params:
            pm = re.match(r"^[*&]?(\w+)\s*[:=]?\s*(.*)$", p.strip())
            if not pm:
                descs.append(f"`{p}`")
                continue
            pname, default = pm.group(1), pm.group(2).strip()
            self.known.add(pname)
            if default:
                descs.append(
                    f"{quote(pname)} (if it is not given, it is {self._expr(default)})"
                )
            else:
                descs.append(quote(pname))
        noun = self._class_noun()
        if name == "initialize" and noun is not None:
            text = f"Explain how each new {noun} is set up the moment it is created"
            if descs:
                text += f". Creating one needs {_join(descs)}"
            self.exp.add(self.depth, text + f". The setup steps are:{note}")
        else:
            text = self._def_lead(name, m.group(1)) + "."
            if descs:
                text += f" To use it, you give it {_join(descs)}."
            else:
                text += " It needs nothing to start."
            if name.endswith("?"):
                text += " These instructions answer a yes-or-no question."
            self.exp.add(self.depth, text + f" Here is what it does:{note}")
        self.stack.append(("def", name))
        return True

    # ------------------------------------------------------------------
    # do |x| ... end block headers and inline { |x| ... } statements
    # ------------------------------------------------------------------

    _BLOCK_HEAD = re.compile(
        r"^(?P<recv>.+?)\.(?P<meth>each_with_index|each_pair|each|map|collect"
        r"|select|filter|reject|times|upto|downto|find|detect|sort_by)"
        r"\s*(?:\(\s*(?P<marg>[^()]*?)\s*\))?\s+do\s*(?:\|(?P<vars>[^|]*)\|)?\s*$"
    )

    def _is_list(self, recv):
        """True when we have already described `recv` as a list (or it is a
        list written out right here). Unknown names stay unknown."""
        recv = recv.strip()
        masked = _mask(recv)
        if _whole_wrapped(masked, "[", "]"):
            return True
        return self.kinds.get(recv) == "list"

    def _block_header_sentence(self, recv, meth, vars_src, marg=None):
        vars_ = [v.strip() for v in (vars_src or "").split(",") if v.strip()]
        for v in vars_:
            self.known.add(v)
        recv = recv.strip()
        if meth in ("upto", "downto"):
            if not marg:
                return None
            start = recv if _NUMBER.match(recv) else self._expr(recv)
            stop = marg if _NUMBER.match(marg) else self._expr(marg)
            called = f", calling the current number {quote(vars_[0])}" if vars_ else ""
            if meth == "upto":
                return f"Count from {start} up to {stop}{called}, and each time:"
            return f"Count down from {start} to {stop}{called}, and each time:"
        if meth == "times":
            times = recv if _NUMBER.match(recv) else self._expr(recv)
            text = f"Repeat the following {times} times"
            if vars_:
                text += (
                    f" (each time, {quote(vars_[0])} holds the count so far, starting at 0)"
                )
            return text + ":"
        rng = _RANGE.match(recv)
        if meth in ("each", "each_pair", "each_with_index") and rng:
            if rng.group(2) == "...":
                text = (
                    f"Count from {self._expr(rng.group(1))} up to (but not including) "
                    f"{self._expr(rng.group(3))}"
                )
            else:
                text = f"Count from {self._expr(rng.group(1))} to {self._expr(rng.group(3))}"
            if vars_:
                text += f", calling the current number {quote(vars_[0])}"
            return text + ", and each time:"
        subject = self._expr(recv)
        if meth == "each_with_index" and len(vars_) == 2:
            return (
                f"Go through {subject} one item at a time; call each one {quote(vars_[0])} "
                f"and its position number {quote(vars_[1])} (counting from 0), "
                f"and do the following:"
            )
        if meth in ("each", "each_pair") and len(vars_) == 2:
            if meth == "each" and self._is_list(recv):
                # a list of pairs, not a lookup table: 'label'/'matched value'
                # would tell the reader these are named entries, which they
                # are not — they are just items that come two parts at a time
                return (
                    f"Go through {subject} one item at a time; each item is a pair "
                    f"— call its first part {quote(vars_[0])} and its second part "
                    f"{quote(vars_[1])} — and do the following:"
                )
            return (
                f"Go through {subject} one entry at a time; call each label "
                f"{quote(vars_[0])} and its matched value {quote(vars_[1])}, "
                f"and do the following:"
            )
        if meth in ("each", "each_pair"):
            if vars_:
                return (
                    f"Go through {subject} one item at a time; call each one "
                    f"{quote(vars_[0])} and do the following:"
                )
            return f"Go through {subject} one item at a time and do the following:"
        if meth in ("map", "collect"):
            called = f" (call it {quote(vars_[0])})" if vars_ else ""
            return (
                f"Build a new list: take each item of {subject}{called} and replace it "
                f"with the result of the following:"
            )
        if meth in ("select", "filter"):
            called = f" (call it {quote(vars_[0])})" if vars_ else ""
            return (
                f"Build a new list keeping only the items of {subject}{called} "
                f"that pass the following test:"
            )
        if meth == "reject":
            called = f" (call it {quote(vars_[0])})" if vars_ else ""
            return (
                f"Build a new list leaving out the items of {subject}{called} "
                f"that pass the following test:"
            )
        if meth in ("find", "detect"):
            called = f" (call it {quote(vars_[0])})" if vars_ else ""
            return (
                f"Search {subject} for the first item{called} "
                f"that passes the following test:"
            )
        if meth == "sort_by":
            called = f" (call it {quote(vars_[0])})" if vars_ else ""
            return (
                f"Arrange the items of {subject} in order, ranking each one"
                f"{called} by the following:"
            )
        return None

    def _emit_do_block(self, code, masked, note):
        m = self._BLOCK_HEAD.match(code)
        if m:
            sentence = self._block_header_sentence(
                m.group("recv"), m.group("meth"), m.group("vars"), m.group("marg")
            )
            if sentence:
                self.exp.add(self.depth, sentence + note)
                self.stack.append(("do", None))
                return
        tail = _BLOCK_TAIL_RE.search(masked)
        head = code[: tail.start()].strip()
        vm = re.search(r"\|([^|]*)\|\s*$", code)
        vars_ = [v.strip() for v in vm.group(1).split(",")] if vm else []
        called = (
            f", calling each thing it works with {_join([quote(v) for v in vars_])},"
            if vars_
            else ""
        )
        self.exp.add(
            self.depth,
            f"Run `{head}`{called} and have it carry out the following steps:{note}",
        )
        self.stack.append(("do", None))

    _INLINE_BLOCK = re.compile(
        r"\.(?P<meth>each_with_index|each|times|map|collect"
        r"|select|filter|reject|upto|downto|find|detect|sort_by)"
        r"\s*(?:\(\s*(?P<marg>[^()]*?)\s*\))?\s*(?P<brace>\{)\s*"
        r"(?:\|(?P<vars>[^|]*)\|)?"
    )

    def _emit_inline_block_stmt(self, code, note) -> bool:
        code = code.strip()
        masked = _mask(code)
        # Pick the block whose '}' closes the whole line. In a chain such as
        # `nums.select { … }.each { … }` the earlier block belongs to the
        # receiver; matching the first '{' would swallow the rest of the line
        # into its body and quietly drop the last step.
        for tries, m in enumerate(self._INLINE_BLOCK.finditer(masked)):
            if tries >= 12:  # a pathological line must not cost a scan each
                break
            if m.start() == 0 or _close_brace(masked, m.start("brace")) != len(code) - 1:
                continue
            recv = code[: m.start()]
            if not recv.strip() or _find_top(_mask(recv), "=") >= 0:
                continue
            body = code[m.end() : -1].strip()
            if not body:
                continue
            sentence = self._block_header_sentence(
                recv, m.group("meth"), m.group("vars"), m.group("marg")
            )
            if not sentence:
                return False
            self.exp.add(self.depth, sentence + note)
            body_sentence = self._sentence(body) or f"Run this instruction: `{body}`."
            self.exp.add(self.depth + 1, body_sentence)
            return True
        return False

    # ------------------------------------------------------------------
    # plain statements -> one sentence (or None for the caller's fallback)
    # ------------------------------------------------------------------

    def _sentence(self, code):
        code = code.strip()
        masked = _mask(code)

        m = re.match(r"^require(?:_relative)?\s+(['\"].+?['\"])\s*$", code)
        if m:
            return (
                f"Bring in extra ready-made tools from {m.group(1)} "
                f"so this program can use them."
            )

        if re.match(r"^gets(\.chomp)?$", code):
            return "Wait for the person at the keyboard to type something and press Enter."

        m = re.match(r"^(puts|print|pp|p)\b\s*(.*)$", code)
        if m and not m.group(2).lstrip().startswith("="):
            return self._output_sentence(m.group(1), m.group(2).strip())

        if masked == "return":
            return "Stop here and hand back nothing."
        m = re.match(r"^return\s+(.+)$", code)
        if m:
            return f"Hand back {self._expr(m.group(1))} as the answer."
        if masked == "break":
            return (
                "Stop repeating right here and move on to whatever comes after "
                "this repeating block."
            )
        if masked == "next":
            return "Skip the rest of this round and start the next round."
        if masked in ("exit", "exit!"):
            return "Stop the program right here."

        m = re.match(r"^super\s*(?:\((.*)\)|\s+(.+))?$", code)
        if m:
            args_src = m.group(1) if m.group(1) is not None else (m.group(2) or "")
            args = _split_top(args_src) if args_src.strip() else []
            giving = (
                f", giving it {_join([self._expr(a) for a in args])}" if args else ""
            )
            return (
                f"Do what the original version of these instructions "
                f"(from the blueprint this one builds on) would do{giving}."
            )

        m = re.match(r"^yield\s*(?:\((.*)\)|\s+(.+))?$", code)
        if m:
            args_src = m.group(1) if m.group(1) is not None else (m.group(2) or "")
            args = _split_top(args_src) if args_src.strip() else []
            giving = (
                f", handing them {_join([self._expr(a) for a in args])}"
                if args
                else ""
            )
            return (
                f"Pause here and run the extra steps that were handed to "
                f"these instructions{giving}."
            )

        m = re.match(
            r"^(include|extend|prepend)\s+([A-Z][\w:]*(?:\s*,\s*[A-Z][\w:]*)*)\s*$",
            code,
        )
        if m:
            names = _join([quote(n.strip()) for n in m.group(2).split(",")])
            group = f"the group of code called {names}"
            noun = self._class_noun()
            if m.group(1) == "extend" and noun is not None:
                return f"Give this blueprint itself all the abilities from {group}."
            if noun is not None:
                return f"Give every {noun} all the abilities from {group}."
            return f"Bring in all the abilities from {group}."

        m = re.match(r"^attr_(accessor|reader|writer)\s+(.+)$", code)
        if m:
            names = [re.sub(r"^:", "", s) for s in _split_top(m.group(2))]
            noun = self._class_noun() or "one of these"
            tail = {
                "accessor": " (these can be looked at and changed from outside)",
                "reader": " (these can be looked at from outside, but not changed)",
                "writer": " (these can be changed from outside)",
            }[m.group(1)]
            return (
                f"Every {noun} keeps track of its own "
                + _join([quote(n) for n in names])
                + tail
                + "."
            )

        assign = self._assignment_sentence(code, masked)
        if assign:
            return assign

        # obj << item
        pos = _find_top(masked, "<<")
        if pos > 0 and masked[pos + 2 : pos + 3] != "<":
            left, right = code[:pos].strip(), code[pos + 2 :].strip()
            if left and right:
                return f"Add {self._expr(right)} to the end of {self._expr(left)}."

        simple_value = (
            re.fullmatch(_IDENT, code)
            or re.fullmatch(r"@\w+", code)
            or _STR_LIT.match(masked)
            or _NUMBER.match(code)
        )
        # a lone value inside `x = if …`: that branch's answer becomes x
        held = self._value_block_target()
        if held is not None and simple_value:
            return f"Use {self._expr(code)} as the value for {held}."
        # implicit return of a simple value at the end of a method
        if self._in_def() and held is None and simple_value:
            return (
                f"The answer these instructions hand back is {self._expr(code)}."
            )
        # implicit return of a yes/no check: `@salary >= 100_000` in a method
        if self._in_def() and held is None and any(
            _find_top(masked, op) > 0 for op in ("==", "!=", ">=", "<=", ">", "<")
        ):
            described = self._cond(code)
            if "the check `" not in described:
                return (
                    f"The answer these instructions hand back is "
                    f"whether {described}."
                )

        # A worked-out sum on a line of its own changes nothing, so it can only
        # be the answer the surrounding method (or `x = if …` block) hands back.
        # Saying "run this instruction" would tell the reader it is thrown away.
        arith = self._arithmetic(code, masked)
        if arith:
            if held is not None:
                return f"Use {arith} as the value for {held}."
            if self._in_def():
                return f"The answer these instructions hand back is {arith}."

        # `[alice, bob].each(&:statement)` — the &:name shorthand on its own
        m = _AMP_CALL.match(code)
        if m:
            recv, meth, sym = m.group(1), m.group(2), m.group(3)
            if meth in ("each", "each_entry"):
                return (
                    f"Go through {self._expr(recv)} one item at a time and tell "
                    f"each one to carry out its {quote(sym)} instructions."
                )
            phrase = self._amp_phrase(recv, meth, sym)
            if phrase:
                if held is not None:
                    return f"Use {phrase} as the value for {held}."
                if self._in_def():
                    return f"The answer these instructions hand back is {phrase}."

        # a bare lowercase name on its own line is a call to those instructions
        if re.fullmatch(_IDENT, code) and code not in self.known and code[0].islower():
            return f"Run the set of instructions called {quote(code)}."

        return self._call_sentence(code)

    # ---- output -------------------------------------------------------

    def _output_sentence(self, cmd, arg):
        suffix = ""
        if cmd == "print":
            suffix = ", without moving to a new line afterwards"
        elif cmd in ("p", "pp"):
            suffix = ", shown exactly the way the computer stores it"
        arg = _strip_outer_parens(arg)
        if not arg:
            return "Display a blank line on the screen."
        parts = _split_top(arg)
        if len(parts) > 1:
            tail = ", each on its own line" if cmd == "puts" else ""
            return (
                f"Display {_join([self._expr(p) for p in parts])} "
                f"on the screen{tail}{suffix}."
            )
        if _STR_LIT.match(_mask(arg)):
            template, fills = self._string_parts(arg)
            if not fills:
                return f'Display the message "{template}" on the screen{suffix}.'
            if len(fills) == 1:
                return (
                    f'Display the message "{template}" on the screen, '
                    f"filling the blank in with {fills[0]}{suffix}."
                )
            return (
                f'Display the message "{template}" on the screen, '
                f"filling the blanks in with {_join(fills)} (in that order){suffix}."
            )
        m = re.match(r"^(%s)\s*\((.*)\)\s*$" % _IDENT, arg)
        if m and m.group(1) != "gets":
            args = _split_top(m.group(2))
            text = f"Run the set of instructions called {quote(m.group(1))}"
            if args:
                text += f", giving it {_join([self._expr(a) for a in args])},"
            return text + f" and display whatever it hands back on the screen{suffix}."
        return f"Display {self._expr(arg)} on the screen{suffix}."

    def _fill(self, code_part):
        c = code_part.strip()
        if re.fullmatch(_IDENT, c):
            return f"the value of {quote(c)}"
        if re.fullmatch(r"@\w+", c):
            return f"this object's own {quote(c[1:])}"
        return self._expr(c)

    def _string_parts(self, literal):
        """'"Hi #{name}!"' -> ('Hi ___!', ["the value of 'name'"])."""
        lit = literal.strip()
        body = lit[1:-1]
        if lit.startswith("'"):
            return body, []
        parts, fills, buf, i = [], [], "", 0
        while i < len(body):
            if body.startswith("#{", i):
                depth, j = 1, i + 2
                while j < len(body) and depth:
                    depth += (body[j] == "{") - (body[j] == "}")
                    j += 1
                parts.append(buf)
                buf = ""
                fills.append(self._fill(body[i + 2 : j - 1]))
                parts.append("___")
                i = j
                continue
            if body[i] == "\\" and i + 1 < len(body):
                buf += body[i + 1]
                i += 2
                continue
            buf += body[i]
            i += 1
        parts.append(buf)
        return "".join(parts), fills

    # ---- assignment -----------------------------------------------------

    _TARGET_PART = re.compile(r"^[@$]?[\w.]+[?!]?(\[[^\]]*\])?$")

    def _assignment_sentence(self, code, masked):
        for op, verb in (
            ("+=", "Increase {t} by {v}."),
            ("-=", "Decrease {t} by {v}."),
            ("*=", "Multiply {t} by {v}."),
            ("/=", "Divide {t} by {v}."),
            ("%=", "Replace {t} with the remainder of dividing it by {v}."),
        ):
            pos = _find_top(masked, op)
            if pos > 0:
                target = code[:pos].strip()
                value = code[pos + len(op) :].strip()
                if self._TARGET_PART.match(_mask(target)) and value:
                    if op in ("+=", "-=", "*=", "/="):
                        return self._grow_sentence(target, op[0], value)
                    return verb.format(t=self._target(target), v=self._expr(value))
        pos = _find_top(masked, "||=")
        if pos > 0:
            target = code[:pos].strip()
            value = code[pos + 3 :].strip()
            if self._TARGET_PART.match(_mask(target)) and value:
                return (
                    f"If {self._target(target)} has no value yet, "
                    f"set it to {self._expr(value)}."
                )
        # plain '=' (but not ==, !=, <=, >=, =>, =~, or compound forms)
        for i, ch in _scan(masked):
            if ch != "=":
                continue
            if i > 0 and masked[i - 1] in "=!<>+-*/%|&":
                continue
            if i + 1 < len(masked) and masked[i + 1] in "=>~":
                continue
            target = code[:i].strip()
            value = code[i + 1 :].strip()
            if not target or not value:
                return None
            parts = _split_top(target)
            if not parts:
                return None
            if len(parts) > 1:
                # a piece may be starred (`first, *rest = list`)
                if not all(
                    self._TARGET_PART.match(_mask(p.lstrip("*"))) for p in parts
                ):
                    return None
                values = _split_top(value)
                starred = any(p.startswith("*") for p in parts)
                for p in parts:
                    if re.fullmatch(_IDENT, p.lstrip("*")):
                        self.known.add(p.lstrip("*"))
                if len(values) == len(parts) and not starred:
                    clauses = [
                        f"set {self._target(a)} to {self._expr(b)}"
                        for a, b in zip(parts, values)
                    ]
                    return "At the same time, " + _join(clauses) + "."
                names = [
                    quote(p.lstrip("*"))
                    + (" (which collects everything left over)" if p.startswith("*") else "")
                    for p in parts
                ]
                return (
                    f"Split {self._expr(value)} into pieces called "
                    + _join(names)
                    + "."
                )
            if not self._TARGET_PART.match(_mask(target)):
                return None
            return self._plain_assignment(target, value)
        return None

    def _target(self, target):
        target = target.strip()
        if re.fullmatch(r"@\w+", target):
            return f"this object's own {quote(target[1:])}"
        m = re.fullmatch(r"([@\w]+)\[(.+)\]", target)
        if m:
            key, base = m.group(2).strip(), self._expr(m.group(1))
            if _NUMBER.match(key):
                return f"the item at position {key} (counting from 0) in {base}"
            if _SYMBOL.match(key):
                return f"the entry labeled {quote(key[1:])} in {base}"
            if re.fullmatch(_IDENT, key):
                return f"the entry that {quote(key)} picks out of {base}"
            return f"the entry labeled {self._expr(key)} in {base}"
        return quote(target)

    _SELF_OP_VERBS = {
        "+": "Increase",
        "-": "Decrease",
        "*": "Multiply",
        "/": "Divide",
    }

    def _grow_sentence(self, target, op, added):
        """One verb for a value that changes into itself, whichever way the code
        writes it (`total += x`, `total = total + x`). Text and lists are not
        'increased' — they get something stuck on the end."""
        added = added.strip()
        masked_a = _mask(added)
        tacked_on = _STR_LIT.match(masked_a) or (
            masked_a.startswith("[") and masked_a.endswith("]")
        )
        if op == "+" and (tacked_on or self.kinds.get(target.strip()) == "list"):
            return f"Add {self._expr(added)} onto the end of {self._target(target)}."
        return (
            f"{self._SELF_OP_VERBS[op]} {self._target(target)} by "
            f"{self._expr(added)}."
        )

    def _accumulation(self, target, value, masked_v):
        """`total = total + price` restates the code; what it *means* is
        'Increase total by price'. `total = total * 3` is 'Multiply total by 3'
        the same way. Only the very first top-level + - * or / can be read this
        way, and only a `+` may be followed by more of them: `total - a + b` is
        not 'decrease total by a plus b', and `total * 3 + 5` multiplies before
        it adds, so it is not 'multiply total by 3 + 5' either."""
        for i, ch in _scan(masked_v):
            if ch not in "+-*/":
                continue
            if masked_v[i + 1 : i + 2] in ("=", ">"):
                return None
            if ch == "*" and masked_v[i + 1 : i + 2] == "*":
                return None  # `total ** 2` raises to a power, a different sum
            left, added = value[:i].strip(), value[i + 1 :].strip()
            if left != target.strip() or not added:
                return None
            # A `-` must not swallow another sum; times and divided-by must not
            # swallow any further arithmetic at all.
            blockers = "+-" if ch == "-" else "+-*/%"
            if ch != "+" and any(c in blockers for _, c in _scan(_mask(added))):
                return None
            return self._grow_sentence(target, ch, added)
        return None

    def _plain_assignment(self, target, value):
        masked_v = _mask(value)
        is_ivar = re.fullmatch(r"@\w+", target) is not None
        is_new = re.fullmatch(_IDENT, target) is not None and target not in self.known
        if re.fullmatch(_IDENT, target):
            self.known.add(target)
        if not is_new:
            grew = self._accumulation(target, value, masked_v)
            if grew:
                return grew

        # keyboard input
        if re.match(r"^gets(\.chomp)?(\.to_[isf])?$", value):
            conv = ""
            if value.endswith(".to_i"):
                conv = ", turn what they type into a whole number,"
            elif value.endswith(".to_f"):
                conv = ", turn what they type into a number with decimals,"
            return (
                f"Ask the person at the keyboard to type something{conv} "
                f"and save it as a value called {quote(target)}."
            )
        # Klass.new(...)
        m = re.match(r"^([A-Z][\w:]*)\.new\s*(?:\((.*)\))?$", value)
        if m:
            args = _split_top(m.group(2)) if m.group(2) else []
            builtin = self._builtin_new_phrase(m.group(1), args)
            if builtin:
                base = m.group(1).rsplit("::", 1)[-1]
                if base in ("Array", "Hash"):
                    self.kinds[target] = "list" if base == "Array" else "table"
                sep = ", and call it" if "," in builtin else " and call it"
                return f"Create {builtin}{sep} {quote(target)}."
            noun = _humanize_class(m.group(1))
            using = (
                f", using {_join([self._expr(a) for a in args])}," if args else ""
            )
            return f"Create a brand-new {noun}{using} and call it {quote(target)}."
        # array literal
        if masked_v.startswith("[") and masked_v.endswith("]"):
            inner = value[1:-1].strip()
            self.kinds[target] = "list"
            if not inner:
                return (
                    f"Create an empty list called {quote(target)} "
                    f"(items can be added to it later)."
                )
            items = _split_top(inner)
            return (
                f"Create a list called {quote(target)} containing "
                + _join([self._expr(i) for i in items])
                + "."
            )
        # hash literal
        if masked_v.startswith("{") and masked_v.endswith("}"):
            described = self._hash_body(value[1:-1].strip())
            if described is not None:
                self.kinds[target] = "table"
                if not described:
                    return (
                        f"Create an empty lookup table called {quote(target)} "
                        f"(entries can be added to it later)."
                    )
                if any("lookup table" in d or "a list containing" in d for d in described):
                    # nested entries: separate them clearly
                    return (
                        f"Create a lookup table called {quote(target)}. In it: "
                        + "; ".join(described)
                        + "."
                    )
                return (
                    f"Create a lookup table called {quote(target)}, where "
                    + _join(described)
                    + "."
                )
        if is_ivar:
            if value.strip() == target[1:]:
                return (
                    f"Store the input {quote(value.strip())} as this object's own "
                    f"{quote(target[1:])}."
                )
            return f"Set this object's own {quote(target[1:])} to {self._expr(value)}."
        if is_new:
            return f"Create a value called {quote(target)} and set it to {self._expr(value)}."
        return f"Change {self._target(target)} to {self._expr(value)}."

    def _builtin_new_phrase(self, cls, args):
        """`Hash.new(0)` -> 'a new empty lookup table, where …'. None when the
        class is not one of Ruby's built-ins, so user blueprints keep their
        own wording."""
        entry = _BUILTIN_NEW.get(cls.rsplit("::", 1)[-1])
        if entry is None:
            return None
        empty, general = entry
        if not args:
            return f"a new {empty}"
        if cls == "Hash" and len(args) == 1:
            return (
                f"a new {empty}, where any label that has not been set yet "
                f"answers with {self._expr(args[0])}"
            )
        if cls == "Array" and len(args) == 2:
            return (
                f"a new list holding {self._expr(args[0])} copies of "
                f"{self._expr(args[1])}"
            )
        if cls == "Array" and len(args) == 1:
            return f"a new list with room for {self._expr(args[0])} items"
        return (
            f"a new {general}, set up using "
            + _join([self._expr(a) for a in args])
        )

    def _hash_body(self, inner):
        """Describe 'a => 1, b: 2' pairs, or None if it doesn't look like a hash."""
        if not inner:
            return []
        pairs = []
        for part in _split_top(inner):
            m = re.match(r"^(.+?)\s*=>\s*(.+)$", part)
            if m:
                pairs.append(
                    f"{self._expr(m.group(1))} is matched with {self._expr(m.group(2))}"
                )
                continue
            m = re.match(r"^(\w+):\s*(.+)$", part)
            if m:
                pairs.append(
                    f"the label {quote(m.group(1))} is matched with {self._expr(m.group(2))}"
                )
                continue
            return None
        return pairs

    # ---- bare calls -----------------------------------------------------

    _STMT_METHODS = {
        "push": "Add {a} to the end of {r}.",
        "append": "Add {a} to the end of {r}.",
        "unshift": "Add {a} to the front of {r}.",
        "pop": "Remove the last item from {r}.",
        "shift": "Remove the first item from {r}.",
        "delete": "Remove {a} from {r}.",
        "clear": "Empty out {r} completely.",
        "sort!": "Rearrange {r} into sorted order.",
        "upcase!": "Change {r} to ALL CAPITAL letters.",
        "downcase!": "Change {r} to all lowercase letters.",
        "reverse!": "Turn {r} around so it runs backwards.",
    }

    _SIMPLE_ARG = re.compile(
        r"^(%s|@\w+|:\w+|-?\d+(\.\d+)?|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')$"
        % _IDENT
    )

    def _recv_call(self, recv, meth, args):
        arg_desc = _join([self._expr(a) for a in args])
        if meth in self._STMT_METHODS and len(args) <= 1:
            return self._STMT_METHODS[meth].format(
                a=arg_desc or "an item", r=self._expr(recv)
            )
        text = f"Tell {self._expr(recv)} to carry out its {quote(meth)} instructions"
        if arg_desc:
            text += f", giving it {arg_desc}"
        return text + "."

    def _call_sentence(self, code):
        # receiver&.method(args) — only done if the receiver has a value
        m = re.match(
            r"^(?P<recv>[@\w.&\[\]\"']+)&\.(?P<meth>%s)\s*(?:\((?P<args>.*)\))?$"
            % _IDENT,
            code,
        )
        if m and _self_contained(_mask(m.group("args") or "")):
            args = _split_top(m.group("args")) if m.group("args") else []
            base = self._recv_call(m.group("recv"), m.group("meth"), args)
            base = base.rstrip(".")
            return (
                f"If {self._expr(m.group('recv'))} actually has a value, "
                f"{base[0].lower() + base[1:]}; if it has no value, skip this."
            )
        # receiver.method(args)  /  receiver.method
        m = re.match(
            r"^(?P<recv>[@\w.\[\]\"']+)\.(?P<meth>%s)\s*(?:\((?P<args>.*)\))?$"
            % _IDENT,
            code,
        )
        if m and _self_contained(_mask(m.group("args") or "")):
            args = _split_top(m.group("args")) if m.group("args") else []
            return self._recv_call(m.group("recv"), m.group("meth"), args)
        # receiver.method arg1, arg2 — the same call without parentheses
        m = re.match(
            r"^(?P<recv>[@\w.\[\]\"']+)\.(?P<meth>%s)[ \t]+(?P<args>.+)$" % _IDENT,
            code,
        )
        if m:
            args = _split_top(m.group("args"))
            if args and all(self._SIMPLE_ARG.match(_mask(a)) for a in args):
                return self._recv_call(m.group("recv"), m.group("meth"), args)
        m = re.match(r"^raise\b\s*(.*)$", code)
        if m:
            rest = m.group(1).strip()
            if not rest:
                return "Stop everything with an error."
            parts = _split_top(rest)
            if len(parts) == 2 and re.fullmatch(r"[A-Z][\w:]*", parts[0]):
                article = "an" if parts[0][:1].lower() in "aeiou" else "a"
                return (
                    f"Stop everything with {article} {quote(parts[0])} error and "
                    f"report {self._expr(parts[1])}."
                )
            return f"Stop everything with an error and report {self._expr(rest)}."
        skip = (
            "puts", "print", "p", "pp", "return", "yield", "require",
            "if", "unless", "else", "elsif", "then", "end", "when", "case",
            "while", "until", "do", "begin", "rescue", "ensure",
        )
        m = re.match(r"^(%s)\s*\((.*)\)$" % _IDENT, code)
        if m and m.group(1) not in skip and _self_contained(_mask(m.group(2))):
            args = _split_top(m.group(2)) if m.group(2).strip() else []
            text = f"Run the set of instructions called {quote(m.group(1))}"
            if args:
                text += f", giving it {_join([self._expr(a) for a in args])}"
            return text + "."
        # paren-free call like `greet "Amy"` — only when every piece is simple,
        # so free-form garbage never turns into a confident sentence
        m = re.match(r"^(%s)[ \t]+(.+)$" % _IDENT, code)
        if m and m.group(1) not in skip:
            args = _split_top(m.group(2))
            if args and all(self._SIMPLE_ARG.match(_mask(a)) for a in args):
                return (
                    f"Run the set of instructions called {quote(m.group(1))}, "
                    f"giving it {_join([self._expr(a) for a in args])}."
                )
        return None

    # ------------------------------------------------------------------
    # expressions
    # ------------------------------------------------------------------

    # Recursion depth of _expr/_cond. Splitting off one operator or method
    # at a time re-scans the whole remainder, so without a cap a single huge
    # expression line costs a full pass per split — minutes on big input.
    # Past the cap, quoting verbatim is fine: vague is OK, wrong is not.
    _depth = 0

    def _expr(self, text) -> str:
        t = str(text).strip()
        if self._depth > 6:
            return f"the result of `{t}`" if t else "nothing"
        self._depth += 1
        try:
            return self._expr_inner(t)
        except Exception:
            return f"the result of `{t}`"
        finally:
            self._depth -= 1

    def _expr_inner(self, t) -> str:  # noqa: C901 — a big but flat dispatch
        if not t:
            return "nothing"
        masked = _mask(t)
        if _STR_LIT.match(masked):
            template, fills = self._string_parts(t)
            if not fills:
                return f'the text "{template}"'
            if len(fills) == 1:
                return f'the text "{template}", with the blank filled in by {fills[0]}'
            return (
                f'the text "{template}", with the blanks filled in by '
                + _join(fills)
                + " (in that order)"
            )
        if _NUMBER.match(t):
            return t.replace("_", ",")  # 100_000 reads as 100,000
        if t in ("true", "false"):
            return t
        if t == "nil":
            return "nothing at all"
        if t == "self":
            return "this very object"
        if _SYMBOL.match(t):
            return f"the fixed label {quote(t[1:])}"
        m = re.match(r"^%([wWiI])[\[({<](.*)[\])}>]$", t)
        if m:
            words = m.group(2).split()
            if not words:
                return "an empty list"
            if m.group(1) in "iI":
                return "a list of the fixed labels " + _join(
                    [quote(w) for w in words]
                )
            return "a list of the words " + _join([f'"{w}"' for w in words])
        if re.match(r"^gets(\.chomp)?$", t):
            return "whatever the person at the keyboard types in"
        rng = _RANGE.match(t)
        if rng and _find_top(masked.strip("()"), "..") >= 0:
            a, dots, b = rng.group(1), rng.group(2), rng.group(3)
            if dots == "...":
                return (
                    f"the numbers from {self._expr(a)} up to (but not including) "
                    f"{self._expr(b)}"
                )
            return f"the numbers from {self._expr(a)} to {self._expr(b)}"
        # ternary:  check ? a : b
        q = _find_top(masked, " ? ")
        if q > 0:
            rest = masked[q + 3 :]
            c = _find_top(rest, " : ")
            if c > 0:
                return (
                    f"{self._expr(t[q + 3 : q + 3 + c])} if {self._cond(t[:q])}, "
                    f"and otherwise {self._expr(t[q + 3 + c + 3 :])}"
                )
        # pattern matching: str =~ /…/  (the pattern itself stays verbatim)
        pos = _find_top(masked, "=~")
        if pos > 0:
            return (
                f"whether {self._expr(t[:pos])} matches the "
                f"pattern `{t[pos + 2 :].strip()}`"
            )
        # a || b as a value: use a, or fall back to b
        pos = _find_top(masked, "||")
        if pos > 0 and masked[pos + 2 : pos + 3] != "=":
            boolish = any(
                _find_top(masked, op) > 0
                for op in ("==", "!=", ">=", "<=", ">", "<", "&&")
            )
            if boolish:
                described = self._cond(t)
                if "the check `" not in described:
                    return f"the true-or-false answer to whether {described}"
            return (
                f"{self._expr(t[:pos])} if it has a value, "
                f"and otherwise {self._expr(t[pos + 2 :])}"
            )
        arith = self._arithmetic(t, masked)
        if arith:
            return arith
        if _whole_wrapped(masked, "[", "]"):
            inner = t[1:-1].strip()
            if not inner:
                return "an empty list"
            return "a list containing " + _join(
                [self._expr(i) for i in _split_top(inner)]
            )
        if _whole_wrapped(masked, "{", "}"):
            described = self._hash_body(t[1:-1].strip())
            if described:
                return "a lookup table (in which " + "; ".join(described) + ")"
            if described == []:
                return "an empty lookup table"
        # reduce/inject with a block: @orders.reduce(0) { |sum, o| sum + o[:total] }
        m = re.match(
            r"^(.+?)\.(?:reduce|inject)\s*\(([^)]*)\)\s*\{\s*\|\s*(\w+)\s*,"
            r"\s*(\w+)\s*\|\s*(.+?)\s*\}\s*$",
            t,
        )
        if m:
            recv, init, acc, item, body = m.groups()
            init_desc = self._expr(init.strip()) if init.strip() else "nothing"
            m2 = re.match(rf"^{re.escape(acc)}\s*\+\s*(.+)$", body.strip())
            if m2:
                each = self._expr(m2.group(1).strip())
                return (
                    f"the total made by going through {self._expr(recv)} "
                    f"(calling each one {quote(item)}) and adding up {each}, "
                    f"starting from {init_desc}"
                )
            return (
                f"a single value built up from {self._expr(recv)}: starting "
                f"from {init_desc}, go through each item (the running result "
                f"is {quote(acc)}, the item is {quote(item)}) and work out "
                f"{self._expr(body.strip())}"
            )

        # inline map/select as a value. Take the block whose '}' closes the
        # whole expression, so in a chain like `nums.select { … }.map { … }`
        # the earlier block stays part of the receiver instead of being
        # swallowed into this one's body.
        m = None
        for tries, hm in enumerate(
            re.finditer(
                r"\.(map|collect|select|filter|reject|find|detect|sort_by|sum)"
                r"\s*(\{)\s*\|(\w+)\|",
                masked,
            )
        ):
            if tries >= 12:  # keep a pathological line from costing a scan each
                break
            if hm.start() > 0 and _close_brace(masked, hm.start(2)) == len(t) - 1:
                m = hm
                break
        if m:
            recv, meth, var = t[: m.start()], m.group(1), m.group(3)
            self.known.add(var)
            body = t[m.end() : -1].strip()
            # a block earlier in the chain: read the steps in order rather than
            # burying the first one inside the second's description
            chained = "{" in _mask(recv)
            if meth in ("map", "collect"):
                if chained:
                    return (
                        f"{self._expr(recv)}, and then with each of those items "
                        f"(call it {quote(var)}) replaced by {self._expr(body)}"
                    )
                return (
                    f"a new list made by taking each item of {self._expr(recv)} "
                    f"(call it {quote(var)}) and replacing it with {self._expr(body)}"
                )
            if meth in ("find", "detect"):
                return (
                    f"the first item of {self._expr(recv)} (call it {quote(var)}) "
                    f"where {self._cond(body)}"
                )
            if meth == "sort_by":
                return (
                    f"the items of {self._expr(recv)} arranged in order of "
                    f"{self._expr(body)} (each item is called {quote(var)})"
                )
            if meth == "sum":
                return (
                    f"the total made by going through {self._expr(recv)} "
                    f"(calling each one {quote(var)}) and adding up {self._expr(body)}"
                )
            keep = "keeping only" if meth in ("select", "filter") else "leaving out"
            if chained:
                return (
                    f"{self._expr(recv)}, and then {keep} the items "
                    f"(each called {quote(var)}) where {self._cond(body)}"
                )
            return (
                f"a new list made from {self._expr(recv)}, {keep} the items "
                f"(each called {quote(var)}) where {self._cond(body)}"
            )
        # symbol shorthand: names.map(&:upcase), tasks.reject(&:done), …
        m = _AMP_CALL.match(t)
        if m:
            phrase = self._amp_phrase(m.group(1), m.group(2), m.group(3))
            if phrase:
                return phrase
        # Klass.new(...)
        m = re.match(r"^([A-Z][\w:]*)\.new\s*(?:\((.*)\))?$", t)
        if m:
            args = _split_top(m.group(2)) if m.group(2) else []
            builtin = self._builtin_new_phrase(m.group(1), args)
            if builtin:
                return builtin
            using = (
                f" (set up using {_join([self._expr(a) for a in args])})"
                if args
                else ""
            )
            return f"a brand-new {_humanize_class(m.group(1))}{using}"
        # safe navigation: user&.name — ask only if there is a value to ask
        if "&." in masked:
            m = re.match(
                r"^(?P<base>.+)&\.(?P<meth>%s)\s*(?:\((?P<args>.*)\))?$" % _IDENT, t
            )
            if m:
                base_desc = self._expr(m.group("base"))
                meth = m.group("meth")
                args = _split_top(m.group("args")) if m.group("args") else []
                simple = re.fullmatch(r"@?\w+", m.group("base").strip())
                missing = (
                    f"if {base_desc} has no value"
                    if simple
                    else "if anything along the way has no value"
                )
                if not args and meth in _SUFFIXES:
                    return (
                        _SUFFIXES[meth].format(base_desc)
                        + f" — or nothing at all {missing}"
                    )
                text = f"the answer {base_desc} gives from its {quote(meth)} instructions"
                if args:
                    text += f" when given {_join([self._expr(a) for a in args])}"
                return text + f" (or nothing at all {missing})"
        # known suffix methods: value.upcase, list.length, chain.to_s …
        m = re.match(r"^(?P<base>.+)\.(?P<meth>\w+[?!]?)(?:\(\))?$", t)
        if m and m.group("meth") in _SUFFIXES:
            return _suffix_phrase(
                m.group("meth"), m.group("base"), self._expr(m.group("base"))
            )
        # bang variants change the value in place but read the same way
        if (
            m
            and m.group("meth").endswith("!")
            and m.group("meth")[:-1] in _SUFFIXES
        ):
            return _suffix_phrase(
                m.group("meth")[:-1], m.group("base"), self._expr(m.group("base"))
            )
        m = re.match(r"^(?P<base>.+)\.include\?\((?P<arg>.+)\)$", t)
        if m:
            return (
                f"whether {self._expr(m.group('base'))} contains "
                f"{self._expr(m.group('arg'))}"
            )
        m = re.match(r"^(?P<base>.+)\.join\((?P<arg>.+)\)$", t)
        if m:
            return (
                f"all the items of {self._expr(m.group('base'))} joined together "
                f"into one text, separated by {self._expr(m.group('arg'))}"
            )
        m = re.match(r"^(?P<base>.+)\.split\((?P<arg>.+)\)$", t)
        if m:
            return (
                f"{self._expr(m.group('base'))} chopped into a list of pieces, "
                f"cut wherever {self._expr(m.group('arg'))} appears"
            )
        m = re.match(r"^(?P<base>.+)\.(?P<meth>gsub|sub)\((?P<args>.+)\)$", t)
        if m:
            args = _split_top(m.group("args"))
            if len(args) == 2:
                which = "every appearance" if m.group("meth") == "gsub" else "the first appearance"
                return (
                    f"{self._expr(m.group('base'))} with {which} of "
                    f"{self._expr(args[0])} replaced by {self._expr(args[1])}"
                )
        # indexing: table[key], list[0], or a chain like orders[i][:name]
        m = re.match(r"^([@\w]+)\[(.+)\]$", t)
        if m and "][" in _mask(m.group(2)):
            m = re.match(r"^(.+)\[([^\][]+)\]$", t)
        if not m:
            m = re.match(r"^(.+)\[([^\][]+)\]$", t)
        if m:
            key = m.group(2).strip()
            base = self._expr(m.group(1))
            if _NUMBER.match(key):
                return f"the item at position {key} (counting from 0) in {base}"
            if _SYMBOL.match(key):
                return f"the entry labeled {quote(key[1:])} in {base}"
            if re.fullmatch(_IDENT, key):
                return f"the entry that {quote(key)} picks out of {base}"
            return f"the entry labeled {self._expr(key)} in {base}"
        # function call
        m = re.match(r"^(%s)\((.*)\)$" % _IDENT, t)
        if m:
            args = _split_top(m.group(2)) if m.group(2).strip() else []
            if args:
                return (
                    f"the answer from running {quote(m.group(1))} with "
                    + _join([self._expr(a) for a in args])
                )
            return f"the answer from running {quote(m.group(1))}"
        # method call with receiver
        m = re.match(r"^([@\w.\[\]]+)\.(%s)\s*(?:\((.*)\))?$" % _IDENT, t)
        if m:
            args = _split_top(m.group(3)) if m.group(3) else []
            text = (
                f"the answer {self._expr(m.group(1))} gives from its "
                f"{quote(m.group(2))} instructions"
            )
            if args:
                text += f" when given {_join([self._expr(a) for a in args])}"
            return text
        if re.fullmatch(r"@\w+", t):
            return f"this object's own {quote(t[1:])}"
        if re.fullmatch(_IDENT, t):
            return quote(t)
        if re.fullmatch(r"[A-Z][A-Z_0-9]*", t):
            return quote(t)
        stripped = _strip_outer_parens(t)
        if stripped != t:
            return self._expr(stripped)
        # a yes/no expression stored as a value: age >= 13 && age <= 19
        if (masked.startswith("!") and not masked.startswith("!=")) or any(
            _find_top(masked, op) > 0
            for op in ("&&", "||", "==", "!=", ">=", "<=", ">", "<")
        ):
            described = self._cond(t)
            if "the check `" not in described:
                return f"the true-or-false answer to whether {described}"
        return f"the result of `{t}`"

    def _amp_phrase(self, recv, meth, sym):
        """Describe `list.meth(&:sym)`. None when we have no wording for the
        method, so the caller can fall back to quoting the code."""
        subject = self._expr(recv)
        if sym in _SUFFIXES:
            value = _SUFFIXES[sym].format("it")
        else:
            value = f"the answer from its {quote(sym)} instructions"
        if sym in _PREDICATES:
            test = _PREDICATES[sym].format("it")
        elif sym.endswith("?"):
            test = f"it answers yes to {quote(sym)}"
        else:
            test = f"its {quote(sym)} is true"
        if meth in ("map", "collect", "flat_map"):
            return (
                f"a new list made by taking each item of {subject} and "
                f"replacing it with {value}"
            )
        if meth in ("select", "filter"):
            return f"a new list of only the items of {subject} where {test}"
        if meth == "reject":
            return (
                f"a new list of the items of {subject}, leaving out every one "
                f"where {test}"
            )
        if meth == "count":
            return f"how many items of {subject} there are where {test}"
        if meth == "sum":
            return (
                f"the total made by adding up the {quote(sym)} of every item "
                f"of {subject}"
            )
        if meth == "sort_by":
            return f"the items of {subject} arranged in order of their {quote(sym)}"
        if meth == "min_by":
            return f"the item of {subject} with the smallest {quote(sym)}"
        if meth == "max_by":
            return f"the item of {subject} with the largest {quote(sym)}"
        if meth == "group_by":
            return f"the items of {subject} sorted into groups by their {quote(sym)}"
        if meth in ("all?", "all"):
            return f"whether every item of {subject} is one where {test}"
        if meth in ("any?", "any"):
            return f"whether at least one item of {subject} is one where {test}"
        if meth in ("none?", "none"):
            return f"whether no item of {subject} is one where {test}"
        if meth in ("find", "detect"):
            return f"the first item of {subject} where {test}"
        return None

    _ARITH_WORDS = (
        ("**", "raised to the power of"),
        ("+", "plus"),
        ("-", "minus"),
        ("*", "times"),
        ("/", "divided by"),
        ("%", None),
    )

    def _arithmetic(self, t, masked):
        for op, word in self._ARITH_WORDS:
            for i, ch in _scan(masked):
                if ch != op[0] or masked[i : i + len(op)] != op:
                    continue
                after = masked[i + len(op) : i + len(op) + 1]
                before_text = masked[:i].rstrip()
                before = before_text[-1:] if before_text else ""
                if after == "=":
                    continue  # part of +=, ==, etc.
                if op == "*" and (after == "*" or masked[i - 1 : i] == "*"):
                    continue  # part of **
                if op in ("+", "-") and (not before or before in "=<>(,[{+-*/%"):
                    continue  # a sign on a number, not arithmetic
                left, right = t[:i].strip(), t[i + len(op) :].strip()
                if not left or not right:
                    continue
                ld, rd = self._grouped_expr(left), self._grouped_expr(right)
                if op == "%":
                    if _STR_LIT.match(_mask(left)):
                        return f"{ld}, with {rd} filled into its blank spots"
                    return f"the remainder of dividing {ld} by {rd}"
                if op == "+" and (
                    _STR_LIT.match(_mask(left)) or _STR_LIT.match(_mask(right))
                ):
                    return f"{ld} joined together with {rd}"
                return f"{ld} {word} {rd}"
        return None

    def _grouped_expr(self, t):
        """Describe an arithmetic operand, keeping (parentheses) visible so
        the reader knows that grouped part is worked out first."""
        s = t.strip()
        stripped = _strip_outer_parens(s)
        desc = self._expr(stripped)
        if stripped != s and re.search(
            r"\s(plus|minus|times|divided by|raised to)\s", desc
        ):
            return f"({desc} — worked out first)"
        return desc

    # ------------------------------------------------------------------
    # conditions
    # ------------------------------------------------------------------

    def _cond(self, text) -> str:
        t = str(text).strip()
        if self._depth > 6:
            return f"the check `{t}` passes"
        self._depth += 1
        try:
            return self._cond_inner(t)
        except Exception:
            return f"the check `{t}` passes"
        finally:
            self._depth -= 1

    def _cond_inner(self, t) -> str:
        if not t:
            return "the check passes"
        masked = _mask(t)
        for op, word in (("&&", "and"), ("||", "or"), (" and ", "and"), (" or ", "or")):
            pos = _find_top(masked, op)
            if pos > 0:
                return (
                    f"{self._cond(t[:pos])}, {word} {self._cond(t[pos + len(op):])}"
                )
        if masked.startswith("!") and not masked.startswith("!="):
            return f"it is NOT true that {self._cond(t[1:])}"
        if masked.startswith("not "):
            return f"it is NOT true that {self._cond(t[4:])}"
        stripped = _strip_outer_parens(t)
        if stripped != t:
            return self._cond(stripped)
        pos = _find_top(masked, "=~")
        if pos > 0:
            return (
                f"{self._expr(t[:pos])} matches the pattern `{t[pos + 2 :].strip()}`"
            )
        for op, phrase in _COMPARES:
            pos = _find_top(masked, op)
            if pos <= 0:
                continue
            if op in (">", "<") and masked[pos + 1 : pos + 2] in ("=", op):
                continue
            if op == "<=" and masked[pos + 2 : pos + 3] == ">":
                continue  # the <=> comparison operator, not "at most"
            if op == ">" and masked[pos - 1 : pos] in ("=", "-"):
                continue  # part of <=>, => or ->
            if op == "==" and masked[pos - 1 : pos] in ("!", "<", ">"):
                continue
            left, right = t[:pos].strip(), t[pos + len(op) :].strip()
            if not left or not right:
                continue
            if right == "nil":
                if op == "==":
                    return f"{self._expr(left)} has no value at all"
                if op == "!=":
                    return f"{self._expr(left)} does have a value"
            return f"{self._expr(left)} {phrase} {self._expr(right)}"
        m = re.match(r"^(.+)\.(?:is_a|kind_of)\?\(\s*([\w:]+)\s*\)$", t)
        if m:
            nouns = {
                "Array": "a list",
                "Hash": "a lookup table",
                "String": "some text",
                "Integer": "a whole number",
                "Float": "a number with decimals",
                "Numeric": "a number",
                "Symbol": "a fixed label",
            }
            noun = nouns.get(m.group(2), f"a {quote(m.group(2))}")
            return f"{self._expr(m.group(1))} is {noun}"
        m = re.match(r"^(?P<base>.+)&\.(?P<meth>\w+\?)$", t)
        if m and m.group("meth") in _PREDICATES:
            return _PREDICATES[m.group("meth")].format(self._expr(m.group("base")))
        m = re.match(r"^(?P<base>.+)\.(?P<meth>\w+\?)$", t)
        if m and m.group("meth") in _PREDICATES:
            return _PREDICATES[m.group("meth")].format(self._expr(m.group("base")))
        m = re.match(r"^(?P<base>.+)\.include\?\(?(?P<arg>[^)]*)\)?$", t)
        if m and m.group("arg"):
            return (
                f"{self._expr(m.group('base'))} contains {self._expr(m.group('arg'))}"
            )
        m = re.match(r"^(?P<base>.+)\.(start|end)_with\?\(?(?P<arg>[^)]*)\)?$", t)
        if m:
            which = "starts" if m.group(2) == "start" else "ends"
            return (
                f"{self._expr(m.group('base'))} {which} with "
                f"{self._expr(m.group('arg'))}"
            )
        m = re.match(r"^(?P<base>[@\w.\[\]]+)\.(?P<meth>\w+\?)$", t)
        if m:
            return (
                f"{self._expr(m.group('base'))} answers yes to "
                f"{quote(m.group('meth'))}"
            )
        if re.fullmatch(_IDENT, t) or re.fullmatch(r"@\w+", t):
            return f"{self._expr(t)} is true"
        return f"the check `{t}` passes"

    def _when_value(self, v) -> str:
        v = v.strip()
        rng = _RANGE.match(v)
        if rng and ".." in v:
            return f"between {self._expr(rng.group(1))} and {self._expr(rng.group(3))}"
        return self._expr(v)
