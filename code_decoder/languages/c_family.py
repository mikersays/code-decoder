"""Plain-English translators for C and C++.

Both translators are line-based: they use :func:`code_decoder.core.iter_code_lines`
for brace nesting and a length-preserving string mask so operators and comment
marks inside string literals never confuse the parsing. Every unrecognized line
falls back to quoting the code verbatim — :meth:`translate` never raises.

:class:`CppTranslator` subclasses :class:`CTranslator` and layers C++-specific
handling (``cout``/``cin`` chains, classes, ``new``/``delete``, ``std::string``,
``std::vector``) on top of the shared C machinery.
"""

from __future__ import annotations

import re

from ..core import (
    Translator,
    register,
    iter_code_lines,
    join_wrapped_lines,
    quote,
)

# Same literal shapes core.mask_strings recognizes, but we substitute with a
# length-preserving filler so character positions found in the masked line can
# be used to slice the original line.
_STRING_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
)

_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?[fFlLuU]*")
_IDENT_RE = re.compile(r"[A-Za-z_]\w*")

# Sentences every language in the project shares word for word, so a reader who
# has learned one file's wording never has to learn a second one.
_BODY_LEAD_IN = "Here is what it does:"
_LOOP_BREAK = (
    "Stop repeating right here and move on to whatever comes after this "
    "repeating block."
)
_CASE_BREAK = "Stop here and leave this set of cases."
_NEXT_ROUND = "Skip the rest of this round and start the next round."

_KEYWORDS = {
    "if", "else", "for", "while", "do", "switch", "case", "default",
    "return", "break", "continue", "goto", "sizeof", "struct", "union",
    "enum", "typedef", "static", "const", "extern", "register", "volatile",
    "inline", "signed", "unsigned", "int", "long", "short", "float",
    "double", "char", "void", "bool", "class", "public", "private",
    "protected", "new", "delete", "this", "namespace", "using", "template",
    "virtual", "override", "try", "catch", "throw", "auto",
}

# What each basic type means to someone who has never programmed.
_TYPE_WORDS = {
    "int": "a whole number",
    "short": "a whole number",
    "long": "a whole number",
    "long long": "a whole number",
    "long int": "a whole number",
    "long long int": "a whole number",
    "short int": "a whole number",
    "size_t": "a whole number (never negative)",
    "float": "a number with decimals",
    "double": "a number with decimals",
    "long double": "a number with decimals",
    "char": "a single letter",
    "bool": "a true/false value",
    "auto": "a value",
    "string": "some text",
    "std::string": "some text",
}

_TYPE_PLURALS = {
    "int": "whole numbers",
    "short": "whole numbers",
    "long": "whole numbers",
    "long long": "whole numbers",
    "long int": "whole numbers",
    "long long int": "whole numbers",
    "short int": "whole numbers",
    "size_t": "whole numbers",
    "float": "numbers with decimals",
    "double": "numbers with decimals",
    "long double": "numbers with decimals",
    "char": "letters",
    "bool": "true/false values",
    "string": "pieces of text",
    "std::string": "pieces of text",
}

# Friendly one-liners for the most common toolboxes (#include files).
_HEADER_HINTS = {
    "stdio.h": "tools for reading input and printing output",
    "stdlib.h": "general-purpose tools (memory, conversions, random numbers)",
    "string.h": "tools for working with text",
    "math.h": "math tools",
    "time.h": "tools for dates and times",
    "ctype.h": "tools for checking letters and digits",
    "stdbool.h": "true/false values",
    "limits.h": "the largest and smallest numbers the computer can hold",
    "iostream": "tools for reading from the keyboard and writing to the screen",
    "string": "tools for working with text",
    "vector": "growable lists",
    "cmath": "math tools",
    "cstdlib": "general-purpose tools (memory, conversions, random numbers)",
    "algorithm": "ready-made helpers for sorting and searching",
    "map": "look-up tables",
    "fstream": "tools for reading and writing files",
}

# C++ stream settings. These change how later values look; they print nothing
# of their own, so `cout << fixed` must never read as "display 'fixed'".
_MANIPULATORS = {
    "fixed": (
        "show numbers with decimals in plain form rather than scientific shorthand"
    ),
    "scientific": "show numbers with decimals in scientific shorthand",
    "defaultfloat": "go back to the usual way of showing numbers with decimals",
    "boolalpha": "show true/false values as the words true and false",
    "noboolalpha": "show true/false values as 1 and 0",
    "showpoint": "always show the decimal point",
    "noshowpoint": "leave off the decimal point when there is nothing after it",
    "showpos": "put a plus sign in front of positive numbers",
    "noshowpos": "leave the plus sign off positive numbers",
}

# Settings whose bare names are also perfectly ordinary variable names, so
# guessing wrong would put words in the program's mouth. Only read as a setting
# when written `std::left`, or when the same chain already holds a real setting.
_AMBIGUOUS_MANIPULATORS = {
    "left": "line values up on the left",
    "right": "line values up on the right",
    "internal": "pad between the sign and the digits",
    "uppercase": "use capital letters in number shorthand",
    "nouppercase": "use small letters in number shorthand",
}

# Standard-toolbox kinds that deserve better than a raw code dump, as
# (short noun, trailing explanation).
_STD_OBJECT_WORDS = {
    "ifstream": ("a file to read from", ""),
    "ofstream": ("a file to write to", ""),
    "fstream": ("a file to read from and write to", ""),
    "stringstream": (
        "a text workspace",
        "text can be written into it and read back out",
    ),
    "ostringstream": ("a text workspace", "some text is built up in it"),
    "istringstream": ("a text workspace", "some text is read apart from it"),
}

# printf/scanf conversion letters -> plain words.
_FMT_RE = re.compile(
    r"%[-+ #0]*\*?\d*(?:\.\d+|\.\*)?(?:hh|h|ll|l|L|z|j|t)?([diouxXeEfFgGaAcspn%])"
)
_CONV_WORDS = {
    **{c: "a whole number" for c in "diouxX"},
    **{c: "a number with decimals" for c in "eEfFgGaA"},
    "s": "some text",
    "c": "a letter",
    "p": "a location in memory",
}


def _mask(line: str) -> str:
    """Blank out string/character-literal contents, keeping the length."""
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

    if "*/" not in code:  # unterminated (or absent) comment: nothing to flatten
        return code
    try:
        # Anchor on the exact delimiters: `/\*+(.*?)\*+/` backtracks cubically on
        # a long unterminated star run. Any extra stars land in group(1) and the
        # per-line .strip("*") above throws them away, so output is unchanged.
        return re.sub(r"/\*(.*?)\*/", repl, code, flags=re.S)
    except re.error:  # pragma: no cover - defensive
        return code


_STREAM_CONT_RE = re.compile(r"^\s*(?:<<|>>)")


def _join_stream_continuations(code: str) -> str:
    """Fold a `cout << … << …` chain wrapped over several lines onto one line.

    Splitting one print across two lines is ordinary formatting; left alone it
    would read as two steps, the first claiming the message ends early and the
    second a dump of raw punctuation. Linear in the size of the input.
    """
    if "<<" not in code and ">>" not in code:
        return code
    out: list[str] = []
    for raw in code.splitlines():
        if out and _STREAM_CONT_RE.match(raw):
            prev = out[-1]
            pm = _mask(prev)
            # A `//` note on the previous line is lifted off and re-attached at
            # the end, so joining never swallows the rest of the chain.
            ci = pm.find("//")
            head = prev[:ci].rstrip() if ci != -1 else prev
            note = prev[ci + 2:].strip() if ci != -1 else ""
            hm = _mask(head)
            if (
                head.strip()
                and "/*" not in hm
                and not hm.rstrip().endswith((";", "{", "}", ",", ":"))
                and ("<<" in hm or ">>" in hm)
            ):
                joined = head + " " + raw.strip()
                if note:
                    ji = _mask(joined).find("//")
                    if ji == -1:
                        joined = f"{joined}  // {note}"
                    else:
                        joined = (
                            f"{joined[:ji].rstrip()}  // {note}; "
                            f"{joined[ji + 2:].strip()}"
                        )
                out[-1] = joined
                continue
        out.append(raw)
    return "\n".join(out)


def _split_top_arith(masked: str) -> bool:
    """True if any arithmetic operator sits at the top level of this expression.

    Used to keep "Multiply 'total' by ..." honest: it may only fold in a single
    value, because `total * a + b` and `total / a / b` do not regroup.
    """
    depth = 0
    for i, ch in enumerate(masked):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch in "+-*/%":
            before = masked[i - 1] if i else ""
            after = masked[i + 1] if i + 1 < len(masked) else ""
            if before in "+-*/%=<>!&|(" or before == "" or after in "+-=>":
                continue  # a sign, ++, +=, -> and friends, not an operator here
            return True
    return False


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


def _join_words(items: list[str]) -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _a_an(word: str) -> str:
    """Prefix a noun with 'a' or 'an' as English wants."""
    return ("an " if word[:1].lower() in "aeiou" else "a ") + word


def _lower_first(name: str) -> str:
    """'Circle' -> 'circle', but leave an all-caps run alone ('HTTPServer')."""
    word = name.strip()
    if not word or (len(word) > 1 and word[0].isupper() and word[1].isupper()):
        return word
    return word[0].lower() + word[1:]


def _plural(name: str) -> str:
    """Naive plural of a class name, for 'a blueprint for making circles'."""
    lowered = _lower_first(name)
    if re.search(r"[^aeiou]y$", lowered):
        return lowered[:-1] + "ies"
    if lowered.endswith(("s", "x", "z", "ch", "sh")):
        return lowered + "es"
    return lowered + "s"


def _one_of(class_name: str) -> str:
    """Everyday word for a single object of a class: 'Circle' -> 'circle'.

    Never round-trip through :func:`_plural`: chopping one "s" off "inventories"
    or "boxes" invents the non-words "inventorie" and "boxe".
    """
    return _lower_first(class_name) or "one"


def _type_word(type_str: str) -> str | None:
    t = " ".join(type_str.replace("std::", "").split())
    for junk in ("static", "const", "extern", "register", "volatile", "inline"):
        t = re.sub(rf"\b{junk}\b", "", t).strip()
    t = " ".join(t.split())
    never_negative = t.startswith("unsigned")
    t = re.sub(r"^(?:unsigned|signed)\s*", "", t).strip() or "int"
    word = _TYPE_WORDS.get(t)
    if word and never_negative and "(never negative)" not in word:
        word += " (never negative)"
    return word


def _type_plural(type_str: str) -> str:
    t = " ".join(type_str.replace("std::", "").split())
    t = re.sub(r"^(?:unsigned|signed)\s*", "", t).strip() or "int"
    return _TYPE_PLURALS.get(t, f"{quote(t)} values")


# A declaration that starts with a recognizable basic type.
_DECL_TYPE_RE = re.compile(
    r"^(?:(?:static|const|register|volatile|extern)\s+)*"
    r"((?:unsigned\s+|signed\s+)?"
    r"(?:long\s+long\s+int|long\s+long|long\s+int|long\s+double|short\s+int"
    r"|long|short|int|float|double|char|bool|size_t|auto)"
    r"|unsigned|signed|struct\s+\w+)"
    r"(?:\s+|(?=\s*[*&]))\s*(.+)$"
)

# One declarator: optional stars, a name, optional [size], optional = value.
_DECLARATOR_RE = re.compile(r"^(\**)\s*(\w+)\s*(?:\[([^\]]*)\])?\s*(?:=\s*(.+))?$")


# ----------------------------------------------------------------------
# What is this name?  A look-up table keyed by anything, or a numbered list?
#
# `totals[name] += 1` only reads correctly once we know whether the brackets
# hold a key or a position, and that is decided by the declaration, not by the
# line itself.  These helpers do one cheap sweep over the file up front.
# ----------------------------------------------------------------------

# std::map / unordered_map / multimap / flat_map — anything keyed.
_MAP_TYPE_RE = re.compile(r"\b(?:std\s*::\s*)?(?:unordered_|flat_)?(?:multi)?map\s*<")

# Containers held in a numbered order, and the kind of thing they hold.
_LIST_TYPE_RE = re.compile(r"\b(?:std\s*::\s*)?(vector|deque|list|array)\s*<")

# `using Ages = ` in front of a type.
_USING_ALIAS_RE = re.compile(r"^using\s+(\w+)\s*=$")
# `auto ages = ` / `Ages ages = ` in front of a type.
_ASSIGNED_NAME_RE = re.compile(r"^(?:\w+\s+)?(\w+)\s*=$")

# How far a template's `<` is allowed to look for its matching `>`, and how
# many types one line may declare. Real code stays far inside both; the caps
# keep a pathological 100k-character line from turning the sweep into a crawl.
_ANGLE_WINDOW = 400
_MATCHES_PER_LINE = 40


def _angle_end(masked: str, start: int) -> int:
    """Position of the `>` that closes the `<` at *start*, or -1 if there is none."""
    depth = 0
    for i in range(start, min(len(masked), start + _ANGLE_WINDOW)):
        ch = masked[i]
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _declared_name(tail: str, allow_call: bool = False) -> str:
    """The name being declared right after a type: `& totals) ...` -> `totals`.

    Empty when the type is not followed by a name at all, or — unless
    *allow_call* says otherwise — when the name is followed by `(`, which is
    either a set of instructions handing the type back or a set-up call.
    """
    m = re.match(r"^[\s&*]*([A-Za-z_]\w*)", tail)
    if not m or m.group(1) in _KEYWORDS:
        return ""
    if not allow_call and tail[m.end():].lstrip()[:1] == "(":
        return ""
    return m.group(1)


def _strip_comment(masked: str) -> str:
    cut = masked.find("//")
    return masked if cut == -1 else masked[:cut]


@register
class CTranslator(Translator):
    name = "c"
    display_name = "C"
    aliases = ()
    extensions = (".c", ".h")
    signature_patterns = (
        r"#include\s*<[^>]+\.h>",
        r"\bprintf\s*\(",
        r"\bscanf\s*\(",
        r"\bmalloc\s*\(",
        r"\bfree\s*\(",
        r"\bint\s+main\s*\(",
        r"\bstruct\s+\w+\s*\{",
        r"\bchar\s+\w+\s*\[",
        r"\btypedef\s+struct\b",
        r"\bNULL\b",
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
        try:
            # Put wrapped signatures and Allman braces back on one line, so a
            # formatting choice never changes what the program appears to do.
            source = join_wrapped_lines(source)
        except Exception:  # pragma: no cover - defensive
            pass
        try:
            source = _join_stream_continuations(source)
        except Exception:  # pragma: no cover - defensive
            pass
        # Per-run parsing state (translators are singletons, calls sequential).
        self._structs: list[int] = []       # depths of open struct/union bodies
        self._enums: list[int] = []         # depths of open enum bodies
        self._classes: list[tuple[int, str]] = []  # (depth, name) of open classes
        self._array_depth: int | None = None       # inside a multi-line { ... }
        self._current_fn = ""               # name of the depth-0 function we are in
        self._switches: list[dict] = []     # open switch blocks, innermost last
        self._loops: list[int] = []         # depths of open repeating blocks
        # `if (x)` / `while (c)` with no brace: how many headers above are still
        # waiting for the single statement that forms their body, and at which
        # brace depth those headers sat.
        self._pending_bodies = 0
        self._pending_depth = -1
        # The lines are kept so a block header can peek at its own body (only
        # used to tell a type that keeps values from one that does not).
        try:
            self._lines = list(iter_code_lines(source))
        except Exception:  # pragma: no cover - defensive
            self._lines = []
        # One sweep over the declarations before translating a single line, so
        # `totals[name]` can say "entry" and `arr[i]` can say "position".
        try:
            self._scan_declarations()
        except Exception:  # pragma: no cover - defensive
            self._lookup_names = set()
            self._list_item_types = {}
            self._blueprint_fields = {}
        for self._index, (depth, line) in enumerate(self._lines):
            try:
                self._handle_line(exp, depth, line)
            except Exception:
                try:
                    exp.add(depth, f"Run this instruction: `{line.strip()}`.")
                except Exception:  # pragma: no cover - defensive
                    pass
        return exp

    # ------------------------------------------------------------------
    # what the declarations say about each name
    # ------------------------------------------------------------------

    # Safe defaults, so a helper called on its own never trips over missing
    # state. Every run of translate() replaces all three.
    _lookup_names: set = frozenset()
    _list_item_types: dict = {}
    _blueprint_fields: dict = {}

    # A file with more declarations than this is not being read by a human
    # anyway; the cap keeps the sweep quick on generated input.
    _MAX_DECL_SCAN = 5000
    # How far into one blueprint body the sweep will read looking for its
    # pieces. No blueprint a person can follow lists more than this, and the cap
    # keeps thousands of blueprints inside each other from becoming a crawl.
    _MAX_FIELD_PEEK = 500

    def _scan_declarations(self) -> None:
        """Note which names hold a look-up table, which hold a numbered list of
        what, and which blueprints can be filled in by position."""
        lines = [
            _strip_comment(_mask(raw))[:4000]
            for _d, raw in self._lines[: self._MAX_DECL_SCAN]
        ]
        names: set[str] = set()
        aliases: set[str] = set()
        item_types: dict[str, str] = {}
        for masked in lines:
            for count, m in enumerate(_MAP_TYPE_RE.finditer(masked)):
                if count >= _MATCHES_PER_LINE:
                    break
                end = _angle_end(masked, m.end() - 1)
                if end == -1:
                    continue
                head = masked[: m.start()].strip()
                alias = _USING_ALIAS_RE.match(head)
                if alias:                      # using Ages = std::map<...>;
                    aliases.add(alias.group(1))
                    continue
                name = _declared_name(masked[end + 1:])
                if not name:
                    # auto ages = std::map<...>{};
                    assigned = _ASSIGNED_NAME_RE.match(head)
                    if assigned and assigned.group(1) not in _KEYWORDS:
                        names.add(assigned.group(1))
                    continue
                if head.startswith("typedef"):  # typedef std::map<...> Ages;
                    aliases.add(name)
                else:
                    names.add(name)
            for count, m in enumerate(_LIST_TYPE_RE.finditer(masked)):
                if count >= _MATCHES_PER_LINE:
                    break
                end = _angle_end(masked, m.end() - 1)
                if end == -1:
                    continue
                # `std::vector<Task> tasks(3);` sets a list up with a call, and
                # naming a set of instructions here can do no harm: nothing is
                # ever added to the end of a set of instructions.
                name = _declared_name(masked[end + 1:], allow_call=True)
                if not name:
                    continue
                inner = masked[m.end():end].strip()
                if m.group(1) == "array":       # array<Task, 3>: the kind first
                    inner = _split_top(inner, ",")[0].strip()
                item_types[name] = inner
        # A name declared with an alias for a look-up table is one too.
        for alias in sorted(aliases):
            pat = re.compile(rf"\b{re.escape(alias)}\s*[&*]?\s*(\w+)\s*(?=[;,=)])")
            for masked in lines:
                for m in pat.finditer(masked):
                    if m.group(1) not in _KEYWORDS:
                        names.add(m.group(1))
        self._lookup_names = names
        self._list_item_types = item_types
        self._blueprint_fields = self._scan_blueprint_fields(lines)

    def _scan_blueprint_fields(self, lines: list[str]) -> dict:
        """For each blueprint that is only a bundle of values, the names of
        those values in the order braces would fill them in.

        A blueprint with set-up steps of its own, or one built on another
        blueprint, is left out: there the order of the values in braces is the
        order that set-up step asks for, which nobody can read off the list of
        pieces. Better vague than wrong.
        """
        fields: dict[str, list[str]] = {}
        depths = [d for d, _raw in self._lines[: self._MAX_DECL_SCAN]]
        for i, masked in enumerate(lines):
            m = re.match(r"^(struct|class)\s+(\w+)\s*(:[^{]*)?\{", masked.strip())
            if not m:
                continue
            name = m.group(2)
            if m.group(3):        # built on another blueprint: leave it alone
                fields[name] = []
                continue
            # A `class` keeps its pieces to itself until it says `public:`, and
            # pieces out of reach are never the ones braces fill in.
            visible = m.group(1) == "struct"
            fields[name] = self._blueprint_body_fields(
                lines, depths, i, name, visible
            )
        return {k: v for k, v in fields.items() if v}

    def _blueprint_body_fields(
        self,
        lines: list[str],
        depths: list[int],
        start: int,
        name: str,
        visible: bool,
    ) -> list[str]:
        """The pieces listed straight inside one blueprint body, or [] if the
        body holds anything that makes filling in by position unreadable."""
        body_depth = depths[start] + 1
        found: list[str] = []
        ended = False
        for i in range(start + 1, min(len(lines), start + self._MAX_FIELD_PEEK)):
            if depths[i] < body_depth:
                ended = True
                break
            if depths[i] > body_depth:
                continue
            piece = lines[i].strip().rstrip(";").strip()
            if not piece or piece.startswith("#"):
                continue
            if re.fullmatch(r"public\s*:", piece):
                visible = True
                continue
            if re.fullmatch(r"(?:private|protected)\s*:", piece):
                return []       # pieces kept out of reach: not filled in by braces
            if re.match(r"^(?:typedef|using|enum|template|friend|static)\b", piece):
                continue
            if re.match(r"^(?:struct|class|union)\b", piece):
                return []       # a blueprint inside a blueprint: too tangled
            if "(" in piece:
                # Set-up steps decide their own order of values, so a blueprint
                # that has any cannot be filled in by position.
                if re.match(rf"^(?:explicit\s+)?~?{re.escape(name)}\s*\(", piece):
                    return []
                if "virtual" in piece or "= 0" in piece:
                    return []
                continue        # an ability, not a value the object keeps
            if "," in piece:
                return []       # `int x, y;` — too easy to miscount
            field = re.search(r"([A-Za-z_]\w*)\s*(?:\[[^\]]*\])*$", piece.split("=")[0])
            if not field or field.group(1) in _KEYWORDS:
                return []
            if not piece[: field.start(1)].strip():
                return []       # no type in front of it: not a piece after all
            if not visible:
                return []
            found.append(field.group(1))
        # A body we never saw the end of might have more pieces than we counted,
        # and a miscount would put the wrong value against the wrong piece.
        return found if ended else []

    def _is_lookup_key(self, base: str, idx: str) -> bool:
        """True when `base[idx]` picks out an entry rather than a position.

        Text in the brackets is a key whatever holds it, and a name declared as
        a look-up table is keyed even when the brackets hold a plain name or a
        number. Everything else keeps reading as a numbered position.
        """
        idx = idx.strip()
        if idx[:1] in "\"'":
            return True
        return base.split(".")[-1].strip() in self._lookup_names

    def _entry_in(self, where: str, idx: str) -> str:
        """One entry of a look-up table, given words for the table itself."""
        key = self._operand(idx.strip())
        if " in " in key or len(key.split()) > 6:
            # A long key leaves "in 'totals'" stranded so far from "the entry"
            # that the sentence reads as a garden path; name the table first.
            return f"the entry in {where} for {key}"
        return f"the entry for {key} in {where}"

    def _entry_phrase(self, base: str, idx: str) -> str:
        return self._entry_in(quote(base), idx)

    # ------------------------------------------------------------------
    # one line at a time
    # ------------------------------------------------------------------

    def _handle_line(self, exp, depth: int, line: str) -> None:
        # Leave struct/enum/class context once back at (or above) its level.
        while self._structs and depth <= self._structs[-1]:
            self._structs.pop()
        while self._enums and depth <= self._enums[-1]:
            self._enums.pop()
        while self._classes and depth <= self._classes[-1][0]:
            self._classes.pop()
        if self._array_depth is not None and depth <= self._array_depth:
            self._array_depth = None
        while self._switches and depth <= self._switches[-1]["d"]:
            sw = self._switches.pop()
            self._flush_cases(exp, sw)
        while self._loops and depth <= self._loops[-1]:
            self._loops.pop()

        masked = _mask(line)

        # Display depth: steps inside a switch's cases indent one extra
        # level, so each case's actions sit under their case label.
        is_case = bool(re.match(r"^(case\b|default\s*:)", line.strip()))
        bonus = sum(1 for s in self._switches if depth > s["d"])
        if is_case and self._switches and depth > self._switches[-1]["d"]:
            bonus -= 1
        disp = depth + bonus

        # A brace-less body belongs under the header line above it.
        pending = self._pending_bodies
        if pending and (depth != self._pending_depth or masked.lstrip().startswith("{")):
            # A real `{` block was opened after all: brace nesting handles it.
            pending = self._pending_bodies = 0
        outer_disp = disp
        disp += pending

        # Comments --------------------------------------------------------
        note = None
        ci = masked.find("//")
        if ci == 0:
            exp.add(disp, self._note(line[2:]))
            return
        if ci > 0:
            note = line[ci + 2:].strip()
            line = line[:ci].rstrip()
            masked = masked[:ci].rstrip()
        if not line:
            if note:
                exp.add(disp, self._note(note))
            return

        # Items of a multi-line { ... } list ------------------------------
        if self._array_depth is not None and depth > self._array_depth:
            for item in _split_top(line.rstrip(",").strip(), ","):
                item = item.strip()
                if item and item not in "{}":
                    exp.add(disp, f"One item: {self._value(item)}.")
            if note:
                exp.add(disp, self._note(note))
            return

        # Items of an enum body --------------------------------------------
        if self._enums and depth > self._enums[-1]:
            if not re.fullmatch(r"[{}\[\]();,]+", line.strip()):
                for item in _split_top(line.rstrip(",").strip(), ","):
                    item = item.strip()
                    if not item:
                        continue
                    m = re.fullmatch(r"(\w+)\s*=\s*(.+)", item)
                    if m:
                        exp.add(
                            disp,
                            f"One choice: {quote(m.group(1))} "
                            f"(standing for {self._value(m.group(2))}).",
                        )
                    else:
                        exp.add(disp, f"One choice: {quote(item)}.")
                if note:
                    exp.add(disp, self._note(note))
                return

        # Case labels inside a switch ---------------------------------------
        in_switch = bool(self._switches) and depth > self._switches[-1]["d"]
        if in_switch and is_case:
            rest = self._collect_case_labels(line.strip(), disp)
            if rest:
                sw = self._switches[-1]
                self._flush_cases(exp, sw)
                self._emit_parts(exp, rest, _mask(rest), depth, disp + 1, note)
                self._note_case_progress(rest)
            elif note:
                exp.add(disp + 1, self._note(note))
            return
        if in_switch:
            self._flush_cases(exp, self._switches[-1])
            if line.strip().rstrip(";").strip() == "break":
                self._switches[-1]["had_stmts"] = True
                if self._breaks_a_switch():
                    self._switches[-1]["broke"] = True
                    exp.add(disp, _CASE_BREAK)
                else:
                    # A repeating block was opened inside this case, so the
                    # `break` leaves that, and the case carries on.
                    exp.add(disp, _LOOP_BREAK)
                if note:
                    exp.add(disp, self._note(note))
                return
            self._note_case_progress(line)

        # `if (x)` / `while (c)` / `for (...)` / `else` with the body on the
        # next line instead of inside braces.
        braceless = self._braceless_header(line, depth)
        if braceless:
            exp.add(disp, braceless)
            if note:
                exp.add(disp, self._note(note))
            self._pending_bodies = pending + 1
            self._pending_depth = depth
            return

        self._pending_bodies = 0
        self._emit_parts(exp, line, masked, depth, disp, note, outer_disp)

    _BRACELESS_RE = re.compile(r"^(?:\}\s*)?(?:else\s+if|else|if|for|while)\b")

    def _braceless_header(self, line: str, depth: int):
        """Sentence for a block header whose body is the single statement on
        the NEXT line. Returns None when this is not such a header.

        A trailing `;` (`while (waiting);`) means the body really is empty, so
        those lines keep going through :meth:`_statement`.
        """
        head = line.strip()
        masked = _mask(head)
        if "{" in masked or not self._BRACELESS_RE.match(masked):
            return None
        if re.fullmatch(r"(?:\}\s*)?else", head):
            return "Otherwise:"
        if not masked.endswith(")") or self._matching_paren(head) != len(head) - 1:
            return None
        if re.match(r"^(?:\}\s*)?else\s+if\s*\(", masked):
            return f"Otherwise, if {self._condition(self._inner(head, '(', ')'))}, then:"
        return self._header(head, depth)

    def _emit_parts(self, exp, line, masked, depth, disp, note, outer_disp=None) -> None:
        """Emit one line, splitting `a; b;` written on a single line."""
        if outer_disp is None:
            outer_disp = disp
        if not masked.rstrip().endswith("{"):
            parts = [p.strip() for p in _split_top(line, ";") if p.strip()]
            if len(parts) > 1:
                # Only the first statement is the brace-less body above; the
                # rest run whatever happens, so they go back to the outer level.
                for i, part in enumerate(parts):
                    sentence = self._line_sentence(part, _mask(part), depth)
                    if sentence:
                        exp.add(disp if i == 0 else outer_disp, sentence)
                if note:
                    exp.add(outer_disp, self._note(note))
                return
        sentence = self._line_sentence(line, masked, depth)
        if sentence:
            exp.add(disp, sentence)
        if note:
            exp.add(disp, self._note(note))

    # -- switch bookkeeping -------------------------------------------------

    def _collect_case_labels(self, stripped: str, disp: int) -> str:
        """Absorb `case X:` labels at the start of a line; return the rest."""
        sw = self._switches[-1]
        while True:
            m = re.match(r"^case\s+(.+?)\s*:\s*(.*)$", _mask(stripped))
            if m:
                label = stripped[m.start(1):m.end(1)]
                fell = bool(sw["had_stmts"] and not sw["broke"])
                sw["labels"].append((f"it is {self._value(label)}", fell))
                sw["had_stmts"] = False
                sw["broke"] = False
                sw["disp"] = disp
                stripped = stripped[m.start(2):].strip()
                continue
            m = re.match(r"^default\s*:\s*(.*)$", stripped)
            if m:
                fell = bool(sw["had_stmts"] and not sw["broke"])
                sw["labels"].append(("none of the cases above matched", fell))
                sw["had_stmts"] = False
                sw["broke"] = False
                sw["disp"] = disp
                stripped = stripped[m.start(1):].strip()
                continue
            return stripped

    def _flush_cases(self, exp, sw) -> None:
        """Emit any case labels waiting for their first action."""
        if not sw["labels"]:
            return
        descs = [d for d, _ in sw["labels"]]
        fell = any(f for _, f in sw["labels"])
        if len(descs) == 1:
            text = f"If {descs[0]}"
        else:
            text = "If " + " — or if ".join(descs)
        if fell:
            text += (
                " — and also carrying straight on from the case above, "
                "because it does not stop with a break"
            )
        exp.add(sw["disp"], text + ":")
        sw["labels"] = []

    def _note_case_progress(self, stmt_line: str) -> None:
        """Track whether the current case body ends by leaving the switch."""
        if not self._switches:
            return
        sw = self._switches[-1]
        sw["had_stmts"] = True
        last = [p.strip() for p in _split_top(stmt_line, ";") if p.strip()]
        tail = last[-1] if last else ""
        sw["broke"] = bool(
            re.match(r"^(break$|return\b|goto\b|continue$|exit\s*\()", tail)
        )

    def _line_sentence(self, line: str, masked: str, depth: int):
        stripped = line.strip().rstrip(";").strip()

        # Preprocessor lines ----------------------------------------------
        if stripped.startswith("#"):
            return self._preprocessor(line.strip())

        # else-if / else / do-while tails ----------------------------------
        m = re.match(r"^\}?\s*else\s+if\s*\((.*)\)\s*\{?$", _mask(stripped))
        if m:
            cond = self._inner(stripped, "(", ")")
            return f"Otherwise, if {self._condition(cond)}, then:"
        # one-line `else if (...) { ... }` with the body on the same line
        m = re.match(r"^\}?\s*else\s+if\s*\(", _mask(stripped))
        if m:
            cond = self._inner(stripped, "(", ")")
            close = self._matching_paren(stripped)
            rest = stripped[close + 1:].strip() if close != -1 else ""
            if rest:
                then_part, else_part = self._split_else(rest)
                sentence = (
                    f"Otherwise, if {self._condition(cond)}, then "
                    f"{self._inline_actions(then_part, depth)}"
                )
                if else_part is not None:
                    sentence = sentence.rstrip(".") + (
                        f". Otherwise, {self._inline_actions(else_part, depth)}"
                    )
                return sentence
            return f"Otherwise, if {self._condition(cond)}, then:"
        if re.fullmatch(r"\}?\s*else\s*\{?", stripped):
            return "Otherwise:"
        m = re.match(r"^\}?\s*else\s*\{(.*)\}$", _mask(stripped))
        if m:
            body = stripped[m.start(1):m.end(1)].strip()
            return f"Otherwise, {self._inline_actions(body, depth)}"
        m = re.match(r"^\}\s*while\s*\((.*)\)$", _mask(stripped))
        if m:
            cond = self._inner(stripped, "(", ")")
            return (
                "Go back and repeat the indented steps of that block as long "
                f"as {self._condition(cond)}."
            )

        # `} Name;` — the closing line of a typedef struct ------------------
        m = re.fullmatch(r"\}\s*(\w+)", stripped)
        if m:
            return f"From now on this blueprint is known as {quote(m.group(1))}."

        # Pure structural punctuation carries no meaning of its own.
        if re.fullmatch(r"[{}\[\]();,]+", stripped or line.strip()):
            return None

        # Header lines (end with an opening brace).
        if masked.rstrip().rstrip(";").endswith("{"):
            head = line.strip().rstrip(";").strip()
            head = head[:-1].strip() if head.endswith("{") else head
            return self._header(head, depth)

        # A whole function written on one line: `int square(int n) { … }`.
        # Without this it would read as an instruction that runs right here.
        m = re.match(r"^([^{}]+)\{(.*)\}$", _mask(stripped), re.S)
        if m:
            head = stripped[: m.end(1)].strip()
            body = stripped[m.start(2) : m.end(2)].strip()
            sentence = self._function_header(head, _mask(head), depth)
            if sentence:
                # Drop the "… does the following:" lead-in, however it was
                # phrased, since the body is spelled out right here.
                empty_tail, body_tail = " Nothing else happens.", " All it does: "
                m_tail = re.search(
                    r"(,)?\s*(?:Here is what it does:"
                    r"|(?:Then it|It|it) does the following:)$",
                    sentence,
                )
                if m_tail:
                    sentence = sentence[: m_tail.start()].strip()
                    if m_tail.group(1) == ",":
                        # the part left over is only half a sentence
                        empty_tail, body_tail = ", nothing else happens.", ", it does this: "
                    elif not sentence.endswith("."):
                        sentence += "."
                if not body:
                    return f"{sentence}{empty_tail}"
                return f"{sentence}{body_tail}{self._inline_actions(body, depth)}"

        return self._statement(stripped, depth)

    # ------------------------------------------------------------------
    # preprocessor
    # ------------------------------------------------------------------

    def _preprocessor(self, line: str) -> str:
        m = re.match(r'^#\s*include\s*<([^>]+)>', line)
        if m:
            header = m.group(1).strip()
            hint = _HEADER_HINTS.get(header)
            extra = f" — it provides {hint}" if hint else ""
            return (
                f"Borrow a ready-made toolbox called {quote(header)} that comes "
                f"with the language{extra}."
            )
        m = re.match(r'^#\s*include\s*"([^"]+)"', line)
        if m:
            return (
                f'Borrow the toolbox from the file "{m.group(1)}" that is part '
                "of this project."
            )
        m = re.match(r"^#\s*define\s+(\w+)\(([^)]*)\)\s+(.+)$", line)
        if m:
            name, params, body = m.group(1), m.group(2).strip(), m.group(3).strip()
            given = f" that takes {quote(params)}" if params else ""
            return (
                f"Set up a shortcut called {quote(name)}{given}: wherever it "
                f"appears, it is replaced by `{body}`."
            )
        m = re.match(r"^#\s*define\s+(\w+)\s+(.+)$", line)
        if m:
            return (
                f"From here on, wherever the name {quote(m.group(1))} appears "
                f"in this file, use {self._value(m.group(2).strip())} instead."
            )
        m = re.match(r"^#\s*define\s+(\w+)\s*$", line)
        if m:
            return f"Switch on a setting called {quote(m.group(1))} for the rest of the file."
        m = re.match(r"^#\s*ifndef\s+(\w+)", line)
        if m:
            return (
                f"Only use the next part if the setting {quote(m.group(1))} "
                "has NOT been switched on:"
            )
        m = re.match(r"^#\s*ifdef\s+(\w+)", line)
        if m:
            return (
                f"Only use the next part if the setting {quote(m.group(1))} "
                "has been switched on:"
            )
        if re.match(r"^#\s*endif", line):
            return "End of the optional part."
        if re.match(r"^#\s*else", line):
            return "Otherwise (for the optional part above):"
        return f"A special instruction for the program's build step: `{line}`."

    # ------------------------------------------------------------------
    # block headers
    # ------------------------------------------------------------------

    def _header(self, head: str, depth: int):
        masked = _mask(head)

        if re.match(r"^if\s*\(", masked):
            cond = self._inner(head, "(", ")")
            return f"If {self._condition(cond)}, then:"

        if re.match(r"^for\s*\(", masked):
            self._loops.append(depth)
            return self._for_header(self._inner(head, "(", ")"))

        if re.match(r"^while\s*\(", masked):
            cond = self._inner(head, "(", ")")
            self._loops.append(depth)
            if cond.strip() in ("1", "true"):
                return (
                    "Keep repeating the following forever (a step inside must "
                    "stop it):"
                )
            return f"As long as {self._condition(cond)}, keep repeating the following:"

        if re.fullmatch(r"do", head):
            self._loops.append(depth)
            return (
                "Do the following at least once (a check at the end decides "
                "whether to repeat):"
            )

        if re.match(r"^switch\s*\(", masked):
            subject = self._inner(head, "(", ")")
            self._switches.append(
                {"d": depth, "labels": [], "had_stmts": False, "broke": False,
                 "disp": depth + 1}
            )
            return (
                f"Look at {self._operand(subject)} and jump to whichever of the "
                "cases below matches:"
            )

        # struct / union / enum -------------------------------------------
        m = re.match(r"^(?:typedef\s+)?(struct|union)(?:\s+(\w+))?$", head)
        if m:
            self._structs.append(depth)
            kind, name = m.group(1), m.group(2)
            if name:
                opening = (
                    f"Define a blueprint called {quote(name)} for making "
                    f"{_plural(name)}"
                )
            else:
                opening = (
                    "Define a blueprint for making bundles of related values "
                    "(its name is given at the end)"
                )
            note = " (its pieces all share one spot in memory)" if kind == "union" else ""
            return f"{opening}{note}. {self._fields_lead_in(depth)}"

        m = re.match(r"^(?:typedef\s+)?enum(?:\s+(\w+))?$", head)
        if m:
            self._enums.append(depth)
            name = m.group(1)
            called = f" called {quote(name)}" if name else ""
            return f"Define a fixed set of named choices{called}:"

        # A declaration that opens a multi-line { ... } list ----------------
        m = _DECL_TYPE_RE.match(head)
        if m and masked.rstrip().endswith("="):
            decl = _DECLARATOR_RE.match(m.group(2).rstrip("=").strip())
            if decl and decl.group(3) is not None:
                self._array_depth = depth
                return (
                    f"Create a list called {quote(decl.group(2))} of "
                    f"{_type_plural(m.group(1))}, containing the following items:"
                )

        # function definitions ----------------------------------------------
        sentence = self._function_header(head, masked, depth)
        if sentence:
            return sentence

        # anything else that opens a block
        inner = self._statement(head, depth)
        if inner.startswith("Run this instruction"):
            return f"Under the instruction `{head}`, do the following:"
        return inner + " In detail:"

    def _function_header(self, head: str, masked: str, depth: int):
        """Sentence for `type name(params)` opening a function body, or None."""
        paren = masked.find("(")
        if paren <= 0:
            return None
        close = self._matching_paren(head)
        # `const`, `override`, `noexcept`, `final` and any combination of them
        # may follow the parentheses; anything else is not a plain header.
        trailing = head[close + 1:].strip() if close != -1 else ""
        if trailing and not all(
            t in ("const", "override", "noexcept", "final") for t in trailing.split()
        ):
            return None
        before = head[:paren].strip()
        tokens = before.replace("*", " * ").split()
        if len(tokens) < 2:
            return None
        name = tokens[-1]
        if name in _KEYWORDS or not _IDENT_RE.fullmatch(name):
            return None
        ret_type = " ".join(t for t in tokens[:-1] if t not in ("static", "inline", "extern"))
        params = head[paren + 1:close] if close != -1 else self._inner(head, "(", ")")

        if depth == 0:
            self._current_fn = name

        if name == "main":
            return f"The program starts here. {_BODY_LEAD_IN}"

        sentence = f"Define a set of instructions called {quote(name)}."
        described = self._describe_params(params)
        if described:
            sentence += f" To use it, you give it {_join_words(described)}."
        else:
            sentence += " It needs nothing to start."
        ret = ret_type.replace(" * ", "*").strip()
        if "*" in ret:
            sentence += (
                " When it finishes, it hands back a location in the computer's memory."
            )
        elif ret.endswith("void") or ret == "void":
            sentence += " It hands nothing back."
        else:
            word = _type_word(ret)
            if word:
                sentence += f" When it finishes, it hands back {word}."
        return f"{sentence} {_BODY_LEAD_IN}"

    def _describe_params(self, params: str) -> list[str]:
        described = []
        for part in _split_top(params, ","):
            part = part.strip()
            if not part or part == "void":
                continue
            part = _split_top(part, "=")[0].strip()  # drop default values
            names = re.findall(r"[A-Za-z_]\w*", part)
            if not names:
                described.append(f"`{part}`")
                continue
            pname = names[-1]
            type_part = part[: part.rfind(pname)].strip()
            is_pointer = "*" in type_part or part.rstrip().endswith("]")
            base = type_part.replace("*", " ").replace("&", " ").strip()
            word = _type_word(base) if base else None
            if is_pointer and base.endswith("char"):
                described.append(f"{quote(pname)} (some text)")
            elif is_pointer and word:
                described.append(f"{quote(pname)} (the location of {word})")
            elif word:
                described.append(f"{quote(pname)} ({word})")
            else:
                described.append(quote(pname))
        return described

    # ------------------------------------------------------------------
    # for-loop headers
    # ------------------------------------------------------------------

    def _for_header(self, inner: str) -> str:
        parts = [p.strip() for p in _split_top(inner, ";")]
        if len(parts) == 1:
            # range-based for: for (char ch : label)
            m = re.match(r"^(.+?)\s+([&*]*\w+)\s*:\s*(.+)$", inner)
            if m and "?" not in _mask(inner):
                var = m.group(2).lstrip("&*")
                coll = m.group(3).strip()
                word = _type_word(m.group(1).strip().rstrip("&*").strip())
                described = f" ({word})" if word else ""
                return (
                    f"Go through {self._operand(coll)} one item at a time; call "
                    f"each one {quote(var)}{described} and do the following:"
                )
        if len(parts) == 3:
            init, cond, update = parts
            if not (init or cond or update):
                return (
                    "Repeat the following forever (a step inside must stop it):"
                )
            m_init = re.match(r"^(?:[\w\s]+?\s+)?(\w+)\s*=\s*(.+)$", init)
            if m_init:
                var, start = m_init.group(1), m_init.group(2).strip()
                m_cond = re.match(rf"^{re.escape(var)}\s*(<=|<)\s*(.+)$", cond)
                m_up = re.fullmatch(
                    rf"(?:{re.escape(var)}\+\+|\+\+{re.escape(var)}|{re.escape(var)}\+=1)",
                    update.replace(" ", ""),
                )
                if m_cond and m_up:
                    limit = m_cond.group(2).strip()
                    op = m_cond.group(1)
                    if start == "0" and _NUMBER_RE.fullmatch(limit) and op == "<":
                        return (
                            f"Repeat the following {limit} times, counting "
                            f"{quote(var)} up from 0:"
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
                pieces.append("to start, " + self._comma_actions(init))
            if cond:
                pieces.append(
                    f"keep repeating the following as long as {self._condition(cond)}"
                )
            if update:
                pieces.append("after each round, " + self._comma_actions(update))
            if pieces:
                text = "; ".join(pieces)
                return (text[0].upper() + text[1:]) + ":"
        return f"Repeat the following (the repetition is set up as `for ({inner})`):"

    def _comma_actions(self, text: str) -> str:
        """Describe comma-separated mini-statements: `i = 0, j = 10`."""
        pieces = []
        for part in _split_top(text, ","):
            part = part.strip()
            if not part:
                continue
            s = self._statement(part, 0)
            if s and not s.startswith("Run this instruction"):
                pieces.append(s.rstrip(".").strip())
            else:
                pieces.append(f"do `{part}`")
        joined = " and ".join(p[0].lower() + p[1:] if p else p for p in pieces)
        return joined or f"do `{text}`"

    # ------------------------------------------------------------------
    # simple statements
    # ------------------------------------------------------------------

    def _statement(self, line: str, depth: int = 0) -> str:
        line = line.strip().rstrip(";").strip()
        if not line:
            return ""
        masked = _mask(line)

        if line == "break":
            # A `break` leaves the nearest repeating block OR the nearest set of
            # cases, whichever was opened last — two different things, so the
            # walker tracks both and never guesses.
            return _CASE_BREAK if self._breaks_a_switch() else _LOOP_BREAK
        if line == "continue":
            return _NEXT_ROUND
        if line == "return":
            return "Stop here and hand control back to whoever used these instructions."

        m = re.match(r"^return\s+(.+)$", masked)
        if m:
            value = line[m.start(1):].strip()
            if value.strip("()") == "0" and self._current_fn == "main":
                return (
                    "Tell the computer that everything finished fine, and stop "
                    "the program."
                )
            return f"Hand back {self._value(value)} as the answer."

        # switch labels ------------------------------------------------
        m = re.match(r"^case\s+(.+):$", masked)
        if m:
            value = line[m.start(1):].rstrip(":").strip()
            return f"If it is {self._value(value)}:"
        if line == "default:":
            return "If none of the cases above matched:"

        # goto and its labels ---------------------------------------------
        m = re.fullmatch(r"goto\s+(\w+)", line)
        if m:
            return f"Jump straight to the spot marked {quote(m.group(1))}."
        m = re.fullmatch(r"(\w+)\s*:", line)
        if m and m.group(1) not in _KEYWORDS:
            return (
                f"Mark this spot with the name {quote(m.group(1))}, so other "
                "steps can jump straight here."
            )

        # printing -------------------------------------------------------
        m = re.match(r"^printf\s*\(", masked)
        if m:
            return self._printf(self._inner(line, "(", ")"))
        m = re.match(r"^fprintf\s*\(\s*stderr\s*,", masked)
        if m:
            inner = self._inner(line, "(", ")")
            rest = ",".join(_split_top(inner, ",")[1:]).strip()
            return "Show an error message: " + self._printf(rest)[0].lower() + self._printf(rest)[1:]
        m = re.match(r"^puts\s*\(", masked)
        if m:
            arg = self._inner(line, "(", ")")
            return (
                f"Display {self._value(arg)} on the screen, then move to a new line."
            )
        m = re.match(r"^putchar\s*\(", masked)
        if m:
            arg = self._inner(line, "(", ")")
            return f"Display {self._value(arg)} on the screen."

        # reading from the keyboard ---------------------------------------
        m = re.match(r"^scanf\s*\(", masked)
        if m:
            return self._scanf(self._inner(line, "(", ")"))

        # memory ------------------------------------------------------------
        m = re.match(r"^free\s*\((.+)\)$", masked)
        if m:
            what = self._inner(line, "(", ")")
            return (
                f"Give the memory that {quote(what)} points to back to the "
                "computer — it is no longer needed."
            )

        # string copies ------------------------------------------------------
        m = re.match(r"^strcpy\s*\(", masked)
        if m:
            args = _split_top(self._inner(line, "(", ")"), ",")
            if len(args) == 2:
                return (
                    f"Copy {self._value(args[1].strip())} into "
                    f"{quote(args[0].strip())}."
                )

        # a one-line enum: enum Color { RED, GREEN = 5, BLUE } ---------------
        m = re.fullmatch(
            r"(?:typedef\s+)?enum(?:\s+(\w+))?\s*\{(.*)\}\s*(\w+)?", masked
        )
        if m:
            inner = line[m.start(2):m.end(2)]
            choices = []
            for item in _split_top(inner, ","):
                item = item.strip()
                if not item:
                    continue
                m2 = re.fullmatch(r"(\w+)\s*=\s*(.+)", item)
                if m2:
                    choices.append(
                        f"{quote(m2.group(1))} (standing for "
                        f"{self._value(m2.group(2))})"
                    )
                else:
                    choices.append(quote(item))
            name = m.group(1) or m.group(3)
            called = f" called {quote(name)}" if name else ""
            if choices:
                return (
                    f"Define a fixed set of named choices{called}: "
                    f"{_join_words(choices)}."
                )
            return f"Define a fixed set of named choices{called}."

        # function prototype --------------------------------------------------
        proto = self._prototype(line, masked, depth)
        if proto:
            return proto

        # declarations -------------------------------------------------------
        decl = self._declaration_sentence(line, masked, depth)
        if decl:
            return decl

        # ++ / -- ------------------------------------------------------
        m = re.fullmatch(r"([\w.\[\]>*-]+)\s*\+\+|\+\+\s*([\w.\[\]>*-]+)", masked)
        if m:
            return f"Increase {self._target((m.group(1) or m.group(2)).strip())} by 1."
        m = re.fullmatch(r"([\w.\[\]>*-]+)\s*--|--\s*([\w.\[\]>*-]+)", masked)
        if m:
            return f"Decrease {self._target((m.group(1) or m.group(2)).strip())} by 1."

        # compound assignment -------------------------------------------
        m = re.match(r"^([\w.\[\]\x00>*'\"-]+?)\s*([+\-*/%|&^])=\s*(.+)$", masked)
        if m and "==" not in masked:
            target = line[m.start(1):m.end(1)]
            value = line[m.start(3):].strip()
            if m.group(2) == "+" and value[:1] == '"':
                # adding text glues it on the end; it is not arithmetic
                return (
                    f"Add {self._value(value)} onto the end of "
                    f"{self._target(target)}."
                )
            verb = {
                "+": "Increase {t} by {v}.",
                "-": "Decrease {t} by {v}.",
                "*": "Multiply {t} by {v}.",
                "/": "Divide {t} by {v}.",
                "%": "Replace {t} with the remainder of dividing it by {v}.",
                "|": (
                    "Switch on, inside {t}, the on/off switches (bits) marked "
                    "by {v}."
                ),
                "&": (
                    "Keep only the on/off switches (bits) of {t} that are also "
                    "switched on in {v}."
                ),
                "^": (
                    "Flip, inside {t}, the on/off switches (bits) marked by "
                    "{v}."
                ),
            }[m.group(2)]
            # "Increase 'total' by 'price'" is the project's wording for a value
            # that grows into itself, so a plain name stays a plain name here.
            described = (
                self._operand(value)
                if m.group(2) in "+-"
                else self._value(value)
            )
            return verb.format(t=self._target(target), v=described)

        # plain assignment ----------------------------------------------
        eq = self._find_assignment(masked)
        if eq != -1:
            target = line[:eq].strip()
            value = line[eq + 1:].strip()
            if re.fullmatch(r"[\w.\[\]\x00>*'\"-]+", _mask(target).replace("->", "--")):
                sentence = self._assignment(target, value)
                if sentence:
                    return sentence

        # a `for (...)` used as a statement (empty or same-line body) --------
        m = re.match(r"^for\s*\(", masked)
        if m:
            close = self._matching_paren(line)
            inner_text = self._inner(line, "(", ")")
            rest = line[close + 1:].strip() if close != -1 else ""
            header = self._for_header(inner_text)
            if not rest:
                return (
                    header.rstrip(":")
                    + ". (There are no separate steps to repeat — each round "
                    "only does the counting written in the `for (...)` part.)"
                )
            return f"{header} {self._inline_actions(rest, depth)}"

        # a `while (...)` written on one line (body inline, or no body) ------
        m = re.match(r"^while\s*\(", masked)
        if m:
            cond = self._inner(line, "(", ")")
            close = self._matching_paren(line)
            rest = line[close + 1:].strip() if close != -1 else ""
            forever = cond.strip() in ("1", "true")
            if rest:
                head = (
                    "Keep repeating this forever (a step inside must stop it)"
                    if forever
                    else f"As long as {self._condition(cond)}, keep repeating this"
                )
                return f"{head}: {self._inline_actions(rest, depth)}"
            return (
                f"Wait here, doing nothing over and over, as long as "
                f"{self._condition(cond)}."
            )

        # single-line if (with or without braces), possibly with an else ----
        m = re.match(r"^if\s*\(", masked)
        if m:
            cond = self._inner(line, "(", ")")
            close = self._matching_paren(line)
            rest = line[close + 1:].strip() if close != -1 else ""
            if rest:
                then_part, else_part = self._split_else(rest)
                sentence = (
                    f"If {self._condition(cond)}, then "
                    f"{self._inline_actions(then_part, depth)}"
                )
                if else_part is not None:
                    sentence = sentence.rstrip(".") + (
                        f". Otherwise, {self._inline_actions(else_part, depth)}"
                    )
                return sentence
            return f"If {self._condition(cond)}, then:"

        # bare function / ability calls --------------------------------------
        m = re.fullmatch(r"(\w+)\s*\((.*)\)", masked)
        if m and m.group(1) not in _KEYWORDS:
            args = self._inner(line, "(", ")")
            return (
                f"Run the set of instructions called {quote(m.group(1))}"
                f"{self._giving(args)}."
            )
        m = re.fullmatch(r"([\w.]+)\.(\w+)\s*\((.*)\)", masked)
        if m:
            args = self._inner(line, "(", ")")
            return (
                f"Use the {quote(m.group(2))} ability of {quote(m.group(1))}"
                f"{self._giving(args)}."
            )
        m = re.fullmatch(r"([\w]+)->(\w+)\s*\((.*)\)", masked)
        if m:
            args = self._inner(line, "(", ")")
            return (
                f"Use the {quote(m.group(2))} ability of the bundle that "
                f"{quote(m.group(1))} points to{self._giving(args)}."
            )

        # a value of a named (capitalized) kind: `Point p;`, `Node *n = ...` --
        member = (self._structs and depth == self._structs[-1] + 1) or (
            self._classes and depth == self._classes[-1][0] + 1
        )
        m = re.fullmatch(r"([A-Z]\w*)\s+(\w+)\s*=\s*\{(.*)\}", masked)
        if m and m.group(1) not in _KEYWORDS:
            inner = line[m.start(3):m.end(3)]
            items = _join_words(
                [self._value(i.strip()) for i in _split_top(inner, ",") if i.strip()]
            )
            filled = f", filled in with {items}" if items else ""
            return (
                f"Create a value called {quote(m.group(2))} of the "
                f"{quote(m.group(1))} kind{filled}."
            )
        m = re.fullmatch(r"([A-Z]\w*)\s+(\w+)", line)
        if m and m.group(1) not in _KEYWORDS:
            if member:
                return (
                    f"One piece: a value called {quote(m.group(2))} of the "
                    f"{quote(m.group(1))} kind."
                )
            return (
                f"Create a value called {quote(m.group(2))} of the "
                f"{quote(m.group(1))} kind (it will be filled in later)."
            )
        m = re.fullmatch(r"([A-Z]\w*)\s*\*+\s*(\w+)(?:\s*=\s*(.+))?", masked)
        if m and m.group(1) not in _KEYWORDS:
            name = m.group(2)
            init = line[m.start(3):].strip() if m.group(3) else ""
            if member or not init:
                lead = "One piece:" if member else "Create"
                return (
                    f"{lead} a value called {quote(name)} that will hold the "
                    f"location of a {quote(m.group(1))} value in memory."
                )
            if init in ("NULL", "nullptr", "0"):
                return (
                    f"Create a value called {quote(name)} that will hold a "
                    "location in memory — for now it points at nothing."
                )
            malloc = self._malloc_sentence(init, name)
            if malloc:
                return malloc
            return (
                f"Create a value called {quote(name)}, set to "
                f"{self._value(init)} (it holds a location in the computer's "
                "memory)."
            )

        return f"Run this instruction: `{line}`."

    # ------------------------------------------------------------------
    # inline bodies: `{ a; b; }` written on one line
    # ------------------------------------------------------------------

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

    def _inline_actions(self, block: str, depth: int = 0) -> str:
        """Describe one or more `;`-separated statements as running prose."""
        block = block.strip()
        if _mask(block).startswith("{") and self._matching_brace(block) == len(block) - 1:
            block = block[1:-1].strip()
        pieces = []
        for part in _split_top(block, ";"):
            part = part.strip()
            if not part:
                continue
            s = self._statement(part, depth)
            if s:
                pieces.append(s.rstrip(".").strip())
        if not pieces:
            return f"do `{block}`"
        text = "; after that, ".join(
            p[0].lower() + p[1:] if p else p for p in pieces
        )
        return text + "."

    def _prototype(self, line: str, masked: str, depth: int = 0):
        """`int add(int a, int b)` as a statement — a promise, not a definition."""
        m = re.fullmatch(r"((?:\w+\s+)+\**)(\w+)\s*\(([^()]*)\)", masked)
        if not m:
            return None
        name = m.group(2)
        ret = m.group(1).strip()
        if name in _KEYWORDS:
            return None
        first = ret.split()[0] if ret.split() else ""
        if first not in (
            "void", "int", "long", "short", "float", "double", "char", "bool",
            "unsigned", "signed", "static", "size_t", "struct", "extern", "inline",
        ):
            return None
        params = line[line.find("(") + 1: line.rfind(")")]
        # A parameter list full of types (or empty/void) marks a prototype.
        if not self._looks_like_types(params):
            return None
        if self._in_member_body(depth):
            # Announced inside a blueprint, this is one of its abilities, never
            # a set of instructions standing on its own.
            return (
                f"{self._ability_lead()} called {quote(name)} — its full steps "
                "are written elsewhere."
            )
        return (
            f"Announce ahead of time that a set of instructions called "
            f"{quote(name)} exists — its full steps are written elsewhere."
        )

    def _looks_like_types(self, params: str) -> bool:
        params = params.strip()
        if not params or params == "void":
            return True
        for part in _split_top(params, ","):
            tokens = part.replace("*", " ").split()
            if not tokens:
                return False
            if tokens[0] not in (
                "int", "long", "short", "float", "double", "char", "bool",
                "unsigned", "signed", "const", "struct", "void", "size_t",
            ):
                return False
        return True

    _TYPE_HEADS = {
        "int", "long", "short", "float", "double", "char", "bool", "unsigned",
        "signed", "const", "struct", "void", "size_t", "string", "std::string",
        "auto", "wchar_t",
    }

    def _args_are_declarations(self, args: str) -> bool:
        """True when every argument reads as `type name`.

        That is the mark of a set of instructions being announced
        (``Point make_point(int x, int y);``) rather than values being handed
        over (``Point p(x, y);``). An empty list stays ambiguous, so it is
        answered with False and left to the caller's usual wording.
        """
        args = args.strip()
        if not args:
            return False
        for part in _split_top(args, ","):
            part = part.strip()
            if part == "void":
                continue
            # `int *p` / `const string &prefix`: the star or ampersand hangs
            # off a word. A spaced-out `rows * cols` is arithmetic instead.
            part = re.sub(r"(?<! )[*&]|[*&](?! )", " ", part)
            tokens = part.split()
            if len(tokens) < 2:
                return False
            if not all(re.fullmatch(r"(?:\w+::)*[A-Za-z_]\w*", t) for t in tokens):
                return False
            head = tokens[0]
            if not (
                head in self._TYPE_HEADS
                or head[:1].isupper()
                or head.endswith("_t")
                or head.startswith("std::")
            ):
                return False
        return True

    # ------------------------------------------------------------------
    # declarations
    # ------------------------------------------------------------------

    def _declaration_sentence(self, line: str, masked: str, depth: int):
        m = _DECL_TYPE_RE.match(line)
        if not m:
            return None
        type_str, rest = m.group(1), m.group(2)
        if re.match(r"^\**\s*\w+\s*\(", _mask(rest)):
            return None  # function definition/prototype, not a variable
        if re.search(r"\boperator\b", _mask(line)):
            return None  # C++ operator overload, not a variable
        member = (self._structs and depth == self._structs[-1] + 1) or (
            self._classes and depth == self._classes[-1][0] + 1
        )
        sentences = []
        for part in _split_top(rest, ","):
            part = part.strip()
            if not part:
                continue
            # a C++ reference: `int &r = x` — another name for something
            mref = re.match(r"^&\s*(\w+)\s*=\s*(.+)$", part)
            if mref:
                sentences.append(
                    f"From now on, {quote(mref.group(1))} is another name for "
                    f"{self._target(mref.group(2).strip())} — changing one "
                    "changes the other."
                )
                continue
            # a 2-D array: `int grid[3][4]` — a grid of rows and columns
            m2d = re.match(r"^(\w+)\s*\[([^\]]+)\]\s*\[([^\]]+)\]\s*$", part)
            if m2d:
                what = (
                    f"a grid called {quote(m2d.group(1))} with "
                    f"{self._operand(m2d.group(2).strip())} rows and "
                    f"{self._operand(m2d.group(3).strip())} columns of "
                    f"{_type_plural(type_str)}"
                )
                sentences.append(
                    f"One piece: {what}." if member else f"Set aside {what}."
                )
                continue
            d = _DECLARATOR_RE.match(part)
            if not d:
                sentences.append(f"Run this instruction: `{type_str} {part}`.")
                continue
            stars, name, size, init = d.groups()
            sentences.append(
                self._one_declarator(type_str, stars or "", name, size, init, member)
            )
        return " ".join(s for s in sentences if s) or None

    def _one_declarator(self, type_str, stars, name, size, init, member) -> str:
        base = type_str.replace("std::", "").strip()
        word = _type_word(type_str) or "a value"
        is_char = base.split()[-1] == "char" if base.split() else False

        # arrays ------------------------------------------------------------
        if size is not None:
            if init and init.strip().startswith("{"):
                items = _join_words(
                    [
                        self._value(i.strip())
                        for i in _split_top(init.strip().strip("{}"), ",")
                        if i.strip()
                    ]
                )
                if is_char:
                    return f"Create some text called {quote(name)} containing {items}."
                return (
                    f"Create a list called {quote(name)} of "
                    f"{_type_plural(type_str)}, containing {items}."
                )
            if init and is_char:
                return (
                    f"Create some text called {quote(name)} set to "
                    f"{self._value(init)}."
                )
            room = size.strip()
            if is_char:
                what = f"some text called {quote(name)}"
                if room.isdigit():
                    held = (
                        f"room for up to {int(room) - 1} letters "
                        "(one extra spot marks where the text ends)"
                    )
                elif room:
                    held = f"room for {self._operand(room)} letters"
                else:
                    held = "room for text"
            else:
                what = f"a list called {quote(name)}"
                held = f"room for {self._operand(room)} {_type_plural(type_str)}" if room else f"{_type_plural(type_str)}"
            lead = "One piece:" if member else "Set aside"
            if member:
                return f"One piece: {what} with {held}."
            return f"Set aside {what} with {held}."

        # pointers ------------------------------------------------------------
        if stars:
            if init:
                init = init.strip()
                if is_char and init.startswith('"'):
                    return (
                        f"Create some text called {quote(name)} set to "
                        f"{self._value(init)}."
                    )
                malloc = self._malloc_sentence(init, name)
                if malloc:
                    return malloc
                m = re.fullmatch(r"&\s*([\w.\[\]]+)", init)
                if m:
                    return (
                        f"Create a value called {quote(name)} that remembers the "
                        f"location where {quote(m.group(1))} is stored."
                    )
                if init in ("NULL", "nullptr", "0"):
                    return (
                        f"Create a value called {quote(name)} that will hold a "
                        "location in memory — for now it points at nothing."
                    )
                return (
                    f"Create a value called {quote(name)}, set to {self._value(init)} "
                    "(it holds a location in the computer's memory)."
                )
            if member:
                return (
                    f"One piece: a value called {quote(name)} that holds a "
                    "location in memory."
                )
            return (
                f"Create a value called {quote(name)} that will hold a location "
                f"in the computer's memory (the whereabouts of {word})."
            )

        # plain values ---------------------------------------------------------
        if member:
            return f"One piece: {word} called {quote(name)}."
        if init:
            malloc = self._malloc_sentence(init.strip(), name)
            if malloc:
                return malloc
            return (
                f"Create {word} called {quote(name)} and start it at "
                f"{self._value(init.strip())}."
            )
        return f"Create {word} called {quote(name)} (it will be filled in later)."

    def _malloc_sentence(self, init: str, name: str):
        init = re.sub(r"^\(\s*[\w\s*]+\s*\)\s*", "", init.strip())  # drop a cast
        m = re.match(r"^(malloc|calloc)\s*\(", _mask(init))
        if not m:
            return None
        inner = self._inner(init, "(", ")")
        if m.group(1) == "calloc":
            # calloc(count, size) takes two arguments, not one byte count.
            args = _split_top(inner, ",")
            if len(args) == 2:
                count = args[0].strip()
                m2 = re.fullmatch(r"sizeof\s*\(([\w\s]+)\)", args[1].strip())
                if m2:
                    return (
                        f"Ask the computer to set aside fresh memory, all cleared "
                        f"to zero, with room for {self._operand(count)} "
                        f"{_type_plural(m2.group(1).strip())}, and remember where "
                        f"it is in {quote(name)}."
                    )
            return (
                f"Ask the computer to set aside a fresh block of memory, all "
                f"cleared to zero (`calloc({inner})`), and remember where it is "
                f"in {quote(name)}."
            )
        m2 = re.fullmatch(
            r"(.+?)\s*\*\s*sizeof\s*\(([\w\s]+)\)|sizeof\s*\(([\w\s]+)\)\s*\*\s*(.+?)",
            _mask(inner),
        )
        if m2:
            count = (m2.group(1) or m2.group(4)).strip()
            typ = (m2.group(2) or m2.group(3)).strip()
            return (
                f"Ask the computer to set aside fresh memory with room for "
                f"{self._operand(count)} {_type_plural(typ)}, and remember where "
                f"it is in {quote(name)}."
            )
        m2 = re.fullmatch(r"sizeof\s*\(([\w\s]+)\)", inner.strip())
        if m2:
            return (
                f"Ask the computer to set aside fresh memory with room for one "
                f"{quote(m2.group(1).strip())}, and remember where it is in {quote(name)}."
            )
        return (
            f"Ask the computer to set aside a fresh block of memory (`{inner}` "
            f"bytes) and remember where it is in {quote(name)}."
        )

    # ------------------------------------------------------------------
    # assignments
    # ------------------------------------------------------------------

    def _assignment(self, target: str, value: str):
        malloc = self._malloc_sentence(value, target)
        if malloc:
            return malloc
        # x = x + item  ->  Increase 'x' by item
        m_grow = re.match(rf"^{re.escape(target)}\s*([+\-*/])\s*(.+)$", _mask(value))
        if m_grow:
            extra = value[m_grow.start(2):].strip()
            op = m_grow.group(1)
            verb = {"+": "Increase", "-": "Decrease", "*": "Multiply", "/": "Divide"}[op]
            # `total = total - discount + tax` takes tax away too if we say
            # "decrease total by discount plus tax", so only use the shortcut
            # when nothing further is added or taken away. (After a leading
            # `+` the rest is safe: t + (a - b) really is (t + a) - b.)
            # Times and divided-by bind tighter still: `total * a + b` and
            # `total / a / b` only work out if the rest is a single value.
            if op in "*/":
                safe = not _split_top_arith(_mask(extra))
            elif op == "+":
                safe = True
            else:
                safe = not self._addsub_positions(_mask(extra))
            if safe:
                return f"{verb} {self._target(target)} by {self._operand(extra)}."
        m = re.fullmatch(r"\*\s*(\w+)", target)
        if m:
            return (
                f"Store {self._value(value)} at the location that "
                f"{quote(m.group(1))} points to."
            )
        m = re.fullmatch(r"(\w+)->(\w+)", target)
        if m:
            return (
                f"Change the {quote(m.group(2))} of the bundle that "
                f"{quote(m.group(1))} points to, making it {self._value(value)}."
            )
        m = re.fullmatch(r"([\w.]+)\.(\w+)", target)
        if m:
            return (
                f"Change the {quote(m.group(2))} of {quote(m.group(1))} to "
                f"{self._value(value)}."
            )
        m = re.fullmatch(r"(\w+)\s*\[(.+)\]", _mask(target))
        if m and "][" not in _mask(target):
            pos = target[m.start(2):m.end(2)]
            if self._is_lookup_key(m.group(1), pos):
                # a look-up table reached by key, not a numbered position
                return (
                    f"Change {self._entry_phrase(m.group(1), pos)} to "
                    f"{self._value(value)}."
                )
            value_desc = self._value(value)
            note = "" if "(positions start at 0)" in value_desc else " (positions start at 0)"
            return (
                f"Change the item at position {self._operand(pos)} in "
                f"{quote(m.group(1))} to {value_desc}{note}."
            )
        if _IDENT_RE.fullmatch(target):
            return f"Change {quote(target)} to {self._value(value)}."
        chain = self._member_chain(target)
        if chain:
            return f"Change {chain} to {self._value(value)}."
        return None

    # ------------------------------------------------------------------
    # printf / scanf
    # ------------------------------------------------------------------

    def _printf(self, args: str) -> str:
        parts = _split_top(args, ",")
        fmt = parts[0].strip() if parts else ""
        rest = [p.strip() for p in parts[1:] if p.strip()]
        if not (len(fmt) >= 2 and fmt[0] == '"' and fmt[-1] == '"'):
            return f"Display the contents of {self._value(fmt)} on the screen."
        shown, convs, newline = self._decode_format(fmt[1:-1])
        fills = []
        for i, conv in enumerate(convs):
            word = _CONV_WORDS.get(conv, "a value")
            if i < len(rest):
                fills.append(
                    f"[{i + 1}] is {self._filled_with(rest[i])} ({word})"
                )
            else:
                fills.append(f"[{i + 1}] is filled in with {word}")
        tail = ", then move to a new line" if newline else ""
        if not shown and not fills:
            if newline:
                return "Move to a new line on the screen."
            return "Display nothing on the screen."
        if fills:
            return (
                f'Display "{shown}" on the screen, where '
                f"{_join_words(fills)}{tail}."
            )
        return f'Display the message "{shown}" on the screen{tail}.'

    def _filled_with(self, arg: str) -> str:
        if _IDENT_RE.fullmatch(arg):
            return f"the current value of {quote(arg)}"
        return self._value(arg)

    def _decode_format(self, fmt: str):
        """Return (display_text, conversion_letters, ends_with_newline)."""
        newline = False
        while fmt.endswith("\\n"):
            fmt = fmt[:-2]
            newline = True
        convs: list[str] = []

        def repl(m: re.Match) -> str:
            c = m.group(1)
            if c == "%":
                return "%"
            if c == "n":
                return ""
            convs.append(c)
            return f"[{len(convs)}]"

        shown = _FMT_RE.sub(repl, fmt)
        shown = (
            shown.replace("\\n", " [new line] ")
            .replace("\\t", " [tab] ")
            .replace('\\"', '"')
            .replace("\\\\", "\\")
        )
        return " ".join(shown.split()) if shown.strip() else shown, convs, newline

    def _scanf(self, args: str) -> str:
        parts = _split_top(args, ",")
        fmt = parts[0].strip() if parts else ""
        rest = [p.strip().lstrip("&").strip() for p in parts[1:] if p.strip()]
        words = []
        if len(fmt) >= 2 and fmt[0] == '"' and fmt[-1] == '"':
            for m in _FMT_RE.finditer(fmt[1:-1]):
                if m.group(1) not in ("%", "n"):
                    words.append(_CONV_WORDS.get(m.group(1), "a value"))
        if not rest:
            return f"Ask the person at the keyboard to type something (`scanf({args})`)."
        if len(rest) == 1:
            what = words[0] if words else "something"
            return (
                f"Ask the person at the keyboard to type {what}, and store it "
                f"in {quote(rest[0])}."
            )
        what = _join_words(words) if len(words) == len(rest) else "some values"
        names = _join_words([quote(r) for r in rest])
        return (
            f"Ask the person at the keyboard to type {what}, storing them in {names}."
        )

    # ------------------------------------------------------------------
    # expressions -> phrases
    # ------------------------------------------------------------------

    # How many nested `(...)` layers _value will peel before quoting verbatim.
    _MAX_UNWRAP = 24
    _unwrap_depth = 0

    def _value(self, expr: str) -> str:
        """Describe an expression that produces a value."""
        expr = expr.strip().rstrip(";").strip()
        if not expr:
            return "nothing"
        masked = _mask(expr)

        if expr in ("NULL", "nullptr"):
            return "nothing"
        if expr in ("true", "false"):
            return expr
        if _NUMBER_RE.fullmatch(expr):
            return expr.rstrip("fFlLuU")
        if len(expr) >= 2 and expr[0] == '"' and expr[-1] == '"' and _STRING_RE.fullmatch(expr):
            content = expr[1:-1].replace("\\n", "").replace('\\"', '"')
            return f'the text "{content}"' if content else "an empty text"
        if len(expr) >= 2 and expr[0] == "'" and expr[-1] == "'":
            inner = expr[1:-1]
            if inner == "\\n":
                return "the new-line character"
            if inner == "\\t":
                return "the tab character"
            if inner in ("\\0", "\\x00"):
                return "the end-of-text marker"
            if inner == " ":
                return "a space character"
            if inner == "":
                return "an empty character"
            return f"the letter {quote(inner)}"

        # a fully parenthesized group: describe the inside, keeping the
        # grouping visible so the reader knows it is worked out first
        if masked.startswith("(") and self._matching_paren(expr) == len(expr) - 1:
            # Real code never stacks brackets this deep; capping keeps
            # pathological input (thousands of nested pairs) fast, at the cost
            # of an honest verbatim quote.
            if self._unwrap_depth >= self._MAX_UNWRAP:
                return f"`{expr}`"
            self._unwrap_depth += 1
            try:
                inner_desc = self._value(expr[1:-1].strip())
            finally:
                self._unwrap_depth -= 1
            if not inner_desc.startswith("`"):
                if re.search(r"\s(plus|minus|times|divided by|doubled|halved)\s", inner_desc):
                    return f"({inner_desc} — worked out first)"
                return inner_desc
            return f"`{expr}`"

        # ternary: a ? b : c
        q = self._find_ternary(masked)
        if q:
            cond = expr[: q[0]].strip()
            then_v = expr[q[0] + 1: q[1]].strip()
            else_v = expr[q[1] + 1:].strip()
            return (
                f"{self._value(then_v)} if {self._condition(cond)}, otherwise "
                f"{self._value(else_v)}"
            )

        # bit shifts: 1 << 3
        m = re.fullmatch(r"(\d+)\s*<<\s*(\d+)", expr)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            return f"the number {a << b} (that is, {a} doubled {b} times)"
        m = re.fullmatch(r"(.+?)\s*<<\s*(\d+)", masked)
        if m:
            base = expr[: m.end(1)].strip()
            return f"{self._operand(base)} doubled {m.group(2)} times"
        m = re.fullmatch(r"(.+?)\s*>>\s*(\d+)", masked)
        if m:
            base = expr[: m.end(1)].strip()
            return (
                f"{self._operand(base)} halved {m.group(2)} times "
                "(dropping any remainders)"
            )

        m = re.fullmatch(r"&\s*([\w.\[\]]+)", expr)
        if m:
            return f"the location where {quote(m.group(1))} is stored"
        m = re.fullmatch(r"\*\s*(\w+)", expr)
        if m:
            return f"the value stored at the location {quote(m.group(1))} points to"
        m = re.fullmatch(r"sizeof\s*\(([^()]+)\)", expr)
        if m:
            inner = m.group(1).strip()
            word = _type_word(inner)
            if word:
                return f"the amount of memory {word} takes up"
            return f"the amount of memory {quote(inner)} takes up"
        m = re.fullmatch(r"strlen\s*\((.+)\)", masked)
        if m:
            return f"the number of letters in {self._operand(expr[m.start(1):expr.rfind(')')])}"

        # A comparison used as a value (`return n % 2 == 0;`). This must come
        # before the arithmetic split below, or `n % 2 == 0` gets read as
        # `n % (2 == 0)`. Two or more comparison signs in a row (`a == b == c`)
        # are left to the verbatim fallback: guessing the grouping would risk
        # saying something untrue.
        if self._comparison_count(masked) == 1:
            return f"whether {self._condition(expr)}"

        # simple arithmetic with one kind of operator
        for op, word in (
            ("+", "plus"),
            ("-", "minus"),
            ("*", "times"),
            ("/", "divided by"),
            ("%", "mod"),
        ):
            parts = self._binary_parts(expr, masked, op)
            if parts:
                if op == "%" and len(parts) == 2:
                    return (
                        f"the remainder of dividing {self._operand(parts[0])} by "
                        f"{self._operand(parts[1])}"
                    )
                if op != "%":
                    return f" {word} ".join(self._operand(p) for p in parts)

        # mixed arithmetic like `3 * n + 1`
        mixed = self._mixed_arith(expr, masked)
        if mixed:
            return mixed

        m = re.fullmatch(r"([\w.]+)\.(\w+)\((.*)\)", masked)
        if m:
            args = self._inner(expr, "(", ")")
            return (
                f"the result of using the {quote(m.group(2))} ability of "
                f"{quote(m.group(1))}{self._giving(args)}"
            )
        m = re.fullmatch(r"(\w+)\((.*)\)", masked)
        if m and m.group(1) not in _KEYWORDS:
            args = self._inner(expr, "(", ")")
            return (
                f"the answer from running the instructions called "
                f"{quote(m.group(1))}{self._giving(args)}"
            )

        m = re.fullmatch(r"(\w+)->(\w+)", expr)
        if m:
            return (
                f"the {quote(m.group(2))} of the bundle that {quote(m.group(1))} "
                "points to"
            )
        m = re.fullmatch(r"([\w.]+)\.(\w+)", expr)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))}"
        m = re.fullmatch(r"(\w+)\[(.+)\]", masked)
        if m and "][" not in masked:
            pos = expr[m.start(2):m.end(2)]
            if self._is_lookup_key(m.group(1), pos):
                return self._entry_phrase(m.group(1), pos)
            return (
                f"the item at position {self._operand(pos)} in {quote(m.group(1))} "
                "(positions start at 0)"
            )
        if _IDENT_RE.fullmatch(expr):
            return f"the value of {quote(expr)}"

        chain = self._member_chain(expr)
        if chain:
            return chain

        return f"`{expr}`"

    def _operand(self, expr: str) -> str:
        """Compact description used inside conditions and arithmetic."""
        expr = expr.strip()
        if not expr:
            return "nothing"
        if _NUMBER_RE.fullmatch(expr):
            return expr.rstrip("fFlLuU")
        if expr in ("true", "false"):
            return expr
        if expr in ("NULL", "nullptr"):
            return "nothing"
        if _IDENT_RE.fullmatch(expr):
            return quote(expr)
        m = re.fullmatch(r"&\s*([\w.\[\]]+)", expr)
        if m:
            return f"the location where {quote(m.group(1))} is stored"
        m = re.fullmatch(r"\*\s*(\w+)", expr)
        if m:
            return f"the value stored at the location {quote(m.group(1))} points to"
        m = re.fullmatch(r"(\w+)->(\w+)", expr)
        if m:
            return (
                f"the {quote(m.group(2))} of the bundle that {quote(m.group(1))} "
                "points to"
            )
        m = re.fullmatch(r"([\w.]+)\.(\w+)", expr)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))}"
        if expr[:1] in "\"'":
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
                return f"{quote(inner)} is zero or empty (nothing there)"
            spelled = self._spelled_out_target(inner)
            if spelled:
                return f"{spelled} is not true"
            return f"it is NOT the case that {self._condition(inner)}"

        # a bitwise test: flags & (1 << 3)
        m = re.fullmatch(r"([\w.\[\]]+)\s*&\s*([^&].*)", masked)
        if m:
            left = cond[m.start(1):m.end(1)]
            right = cond[m.start(2):].strip()
            while right.startswith("(") and right.endswith(")"):
                inner_r, j = right[1:-1].strip(), self._matching_paren(right)
                if j == len(right) - 1:
                    right = inner_r
                else:
                    break
            return (
                f"the on/off switch (bit) for {self._value(right)} is "
                f"switched on in {self._operand(left)}"
            )

        # comparison operators, longest first
        for op, phrase in (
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
                # strcmp(a, b) == 0 means the two texts match
                m = re.fullmatch(r"strcmp\s*\((.+)\)", _mask(left))
                if m and right == "0":
                    args = _split_top(self._inner(left, "(", ")"), ",")
                    if len(args) == 2:
                        a = self._operand(args[0].strip())
                        b = self._operand(args[1].strip())
                        if op == "==":
                            return f"the text in {a} is the same as {b}"
                        if op == "!=":
                            return f"the text in {a} differs from {b}"
                r_desc = self._operand(right)
                if r_desc == "nothing":
                    if op == "==":
                        return f"{self._operand(left)} points at nothing"
                    if op == "!=":
                        return f"{self._operand(left)} points at something"
                return f"{self._operand(left)} {phrase} {r_desc}"

        if _IDENT_RE.fullmatch(cond):
            return f"{quote(cond)} is not 0"
        spelled = self._spelled_out_target(cond)
        if spelled:
            return f"{spelled} is true"
        return f"`{cond}` is true"

    def _spelled_out_target(self, expr: str) -> str | None:
        """`tasks[i].done` -> "the 'done' of the item at position 'i' in
        'tasks'", or None when there is no plain-English wording for it. Keeps
        a plain field or list test out of raw code punctuation."""
        expr = expr.strip()
        if not expr or _IDENT_RE.fullmatch(expr):
            return None
        if not re.fullmatch(r"[\w.\[\]>-]+", _mask(expr)):
            return None
        described = self._target(expr)
        return None if described.startswith("`") else described

    # ------------------------------------------------------------------
    # small utilities
    # ------------------------------------------------------------------

    def _note(self, text: str) -> str:
        return f'Note from the programmer: "{text.strip()}"'

    def _ability_lead(self) -> str:
        """Lead-in naming the blueprint an ability belongs to, e.g. "Give every
        cart an ability" — or a plain "Give it an ability" with no name to use."""
        if self._classes:
            return f"Give every {_one_of(self._classes[-1][1])} an ability"
        return "Give it an ability"

    def _in_member_body(self, depth: int) -> bool:
        """Is this line directly inside a blueprint (class/struct/union) body?"""
        return bool(
            (self._structs and depth == self._structs[-1] + 1)
            or (self._classes and depth == self._classes[-1][0] + 1)
        )

    def _breaks_a_switch(self) -> bool:
        """True when a bare `break` leaves a set of cases rather than a loop.

        Both kinds of block are tracked with the brace depth they opened at, so
        the innermost one — the one the `break` actually belongs to — wins.
        """
        if not self._switches:
            return False
        if not self._loops:
            return True
        return self._loops[-1] < self._switches[-1]["d"]

    def _fields_lead_in(self, depth: int) -> str:
        """Lead-in for a blueprint: does its body list values to keep track of?"""
        return (
            "Each one keeps track of:"
            if self._body_has_fields(depth)
            else "It works like this:"
        )

    # How far the peek below will read. Real blueprints are far shorter, and the
    # cap keeps a pathological file (thousands of blueprints inside each other)
    # from turning one peek per line into a slow crawl.
    _MAX_PEEK = 4000

    def _body_has_fields(self, depth: int) -> bool:
        """Peek inside the block opened on the current line: does it hold any
        values of its own (as opposed to only abilities and labels)?"""
        lines = getattr(self, "_lines", None) or []
        start = getattr(self, "_index", 0) + 1
        for d, raw in lines[start:start + self._MAX_PEEK]:
            if d <= depth:
                break
            if d != depth + 1:
                continue
            piece = _mask(raw).strip()
            cut = piece.find("//")
            if cut != -1:
                piece = piece[:cut].strip()
            if not piece.endswith(";") or piece.startswith("#"):
                continue
            if "(" in piece:
                continue  # an ability, not a value the object keeps
            if re.match(
                r"^(?:typedef|using|friend|static|enum|struct|class|template)\b", piece
            ):
                continue
            if re.fullmatch(r"(?:public|private|protected)\s*:;?", piece):
                continue
            return True
        return False

    def _target(self, target: str) -> str:
        target = target.strip()
        m = re.fullmatch(r"\*\s*(\w+)", target)
        if m:
            return f"the value stored at the location {quote(m.group(1))} points to"
        m = re.fullmatch(r"(\w+)->(\w+)", target)
        if m:
            return (
                f"the {quote(m.group(2))} of the bundle that {quote(m.group(1))} "
                "points to"
            )
        m = re.fullmatch(r"([\w.]+)\.(\w+)", target)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))}"
        m = re.fullmatch(r"(\w+)\s*\[(.+)\]", _mask(target))
        if m and "][" not in _mask(target):
            pos = target[m.start(2):m.end(2)]
            if self._is_lookup_key(m.group(1), pos):
                return self._entry_phrase(m.group(1), pos)
            return f"the item at position {self._operand(pos)} in {quote(m.group(1))}"
        if _IDENT_RE.fullmatch(target):
            return quote(target)
        chain = self._member_chain(target)
        if chain:
            return chain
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

    _CMP_OPS = ("==", "!=", ">=", "<=", ">", "<")

    def _comparison_count(self, masked: str, limit: int = 2) -> int:
        """How many top-level comparison signs there are, counting no further
        than ``limit`` so pathological input stays linear."""
        total = 0
        for op in self._CMP_OPS:
            pos = 0
            while True:
                idx = self._find_comparison(masked, op, pos)
                if idx == -1:
                    break
                total += 1
                if total >= limit:
                    return total
                pos = idx + len(op)
        return total

    def _find_comparison(self, masked: str, op: str, start: int = 0) -> int:
        depth = 0
        i = 0
        while i < len(masked):
            ch = masked[i]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and i >= start and masked.startswith(op, i):
                before = masked[i - 1] if i > 0 else ""
                after = masked[i + len(op)] if i + len(op) < len(masked) else ""
                if op in (">", "<") and (before in "=<>!-" or after in "=<>"):
                    i += 1
                    continue
                if op in ("==", "!=") and (after == "=" or before in "=<>!"):
                    i += 1
                    continue
                return i
            i += 1
        return -1

    def _find_assignment(self, masked: str) -> int:
        """Index of a plain top-level '=' (not ==, <=, >=, !=, +=...)."""
        depth = 0
        for i, ch in enumerate(masked):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and ch == "=":
                before = masked[i - 1] if i > 0 else ""
                after = masked[i + 1] if i + 1 < len(masked) else ""
                if before in "=!<>+-*/%&|^" or after == "=":
                    continue
                return i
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
                q = i
            elif depth == 0 and ch == ":" and q != -1:
                return (q, i)
        return None

    def _member_chain(self, expr: str):
        """`rooms[0].top_left.x` / `r->size.w` -> plain English, or None."""
        masked = _mask(expr)
        m = re.match(r"^(\w+)", masked)
        if not m:
            return None
        base = expr[: m.end(1)]
        if base in _KEYWORDS:
            return None
        desc = quote(base)
        i = m.end(1)
        hops = 0
        # Which name the next pair of brackets belongs to, so `stock.totals[k]`
        # can tell a keyed look-up from a numbered position.
        holder = base
        # special-case a 2-D index: grid[r][c]
        m2 = re.fullmatch(r"\w+\[([^\][]+)\]\[([^\][]+)\]", masked)
        if m2:
            r = expr[m2.start(1):m2.end(1)]
            c = expr[m2.start(2):m2.end(2)]
            return (
                f"the item in row {self._operand(r)}, column {self._operand(c)} "
                f"of {desc} (rows and columns start at 0)"
            )
        while i < len(masked):
            m2 = re.match(r"\.(\w+)", masked[i:])
            if m2:
                desc = f"the {quote(m2.group(1))} of {desc}"
                holder = m2.group(1)
                i += m2.end()
                hops += 1
                continue
            m2 = re.match(r"->(\w+)", masked[i:])
            if m2:
                desc = f"the {quote(m2.group(1))} of the bundle {desc} points to"
                holder = m2.group(1)
                i += m2.end()
                hops += 1
                continue
            if masked[i] == "[":
                depth = 0
                j = i
                while j < len(masked):
                    if masked[j] == "[":
                        depth += 1
                    elif masked[j] == "]":
                        depth -= 1
                        if depth == 0:
                            break
                    j += 1
                if j >= len(masked):
                    return None
                idx = expr[i + 1:j]
                if self._is_lookup_key(holder, idx):
                    desc = self._entry_in(desc, idx)
                else:
                    desc = f"the item at position {self._operand(idx)} in {desc}"
                i = j + 1
                hops += 1
                continue
            return None
        return desc if hops else None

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
                if ch == "-" and after == ">":
                    continue  # an arrow (a->b): part of an operand, not math
                if before == ">" and masked[i - 2:i - 1] == "-":
                    continue  # right after an arrow
                if before in "+-*/%=<>!&|(" or before == "" or after in "+-=":
                    return None  # unary sign, ++, += and friends: too gnarly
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

    def _addsub_positions(self, masked: str) -> list[tuple[int, str]]:
        """Positions of the top-level + and - signs that really are additions
        or subtractions (not arrows, unary signs, ++ or +=)."""
        depth = 0
        positions = []
        for i, ch in enumerate(masked):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and ch in "+-":
                before = masked[:i].rstrip()
                prev = before[-1:] if before else ""
                after = masked[i + 1] if i + 1 < len(masked) else ""
                if ch == "-" and after == ">":
                    continue  # an arrow
                if prev == ">" and before[-2:-1] == "-":
                    continue  # right after an arrow
                if not prev or prev in "+-*/%=<>!&|(,?:" or after in "+-=":
                    continue  # unary sign, ++, += and friends
                positions.append((i, ch))
        return positions

    def _mixed_arith(self, expr: str, masked: str):
        """`3 * n + 1` -> "3 times 'n', plus 1": split on the loosest-binding
        top-level + and - and describe each piece on its own."""
        positions = self._addsub_positions(masked)
        if not positions:
            return None
        parts, ops, start = [], [], 0
        for i, ch in positions:
            parts.append(expr[start:i].strip())
            ops.append(ch)
            start = i + 1
        parts.append(expr[start:].strip())
        if not all(parts):
            return None
        out = self._value(parts[0])
        for ch, part in zip(ops, parts[1:]):
            out += (" plus " if ch == "+" else " minus ") + self._value(part)
        return out


@register
class CppTranslator(CTranslator):
    name = "cpp"
    display_name = "C++"
    aliases = ("c++", "cxx")
    extensions = (".cpp", ".cc", ".hpp")
    signature_patterns = (
        r"#include\s*<(?:iostream|vector|string|map|algorithm|cmath|memory|sstream|fstream)>",
        r"\bstd::\w+",
        r"\bcout\s*<<",
        r"\bcin\s*>>",
        r"\bendl\b",
        r"\busing\s+namespace\s+std\b",
        r"^\s*(?:public|private|protected)\s*:\s*$",
        r"\bnullptr\b",
        r"\bpush_back\s*\(",
        r"\bint\s+main\s*\(",
    )

    # ------------------------------------------------------------------
    # headers: classes, constructors, methods
    # ------------------------------------------------------------------

    def _header(self, head: str, depth: int):
        masked = _mask(head)

        # error handling ---------------------------------------------------
        if re.fullmatch(r"try", head.strip()):
            return "Try the following steps, keeping watch in case something goes wrong:"
        m = re.fullmatch(r"\}?\s*catch\s*\((.*)\)", masked)
        if m:
            return self._catch_sentence(head[m.start(1):m.end(1)])

        m = re.match(
            r"^class\s+(\w+)(?:\s*:\s*(?:public|protected|private)?\s*(\w+))?$", head
        )
        if m:
            name, base = m.group(1), m.group(2)
            self._classes.append((depth, name))
            sentence = (
                f"Define a blueprint called {quote(name)} for making {_plural(name)}"
            )
            if base:
                sentence += f", building on the {quote(base)} blueprint"
            return f"{sentence}. {self._fields_lead_in(depth)}"

        inside_class = self._classes and depth == self._classes[-1][0] + 1
        if inside_class:
            cls_name = self._classes[-1][1]

            # constructor: ClassName(params) [: member(init), ...]
            paren = masked.find("(")
            if paren > 0:
                before = head[:paren].strip()
                if before == cls_name or before == "explicit " + cls_name:
                    close = self._matching_paren(head)
                    params = head[paren + 1:close] if close != -1 else ""
                    tail = head[close + 1:].strip() if close != -1 else ""
                    return self._constructor_sentence(cls_name, params, tail)
                if before in ("~" + cls_name, "virtual ~" + cls_name):
                    return (
                        f"When {_a_an(_one_of(cls_name))} is thrown away, do the "
                        "following first:"
                    )

        # operator overloading: teach objects what a sign like + means -------
        m = re.search(r"\boperator\s*([^\s(]+)\s*\(", masked)
        if m:
            op = head[m.start(1):m.end(1)]
            return (
                f"Teach these objects what the {quote(op)} sign means when it "
                "is used with them. It works like this:"
            )

        m = re.match(r"^namespace(?:\s+(\w+))?$", head)
        if m:
            called = f" called {quote(m.group(1))}" if m.group(1) else ""
            return f"Group the following under a shared family name{called}:"

        # Function definitions inside a class are handled by _function_header.
        return super()._header(head, depth)

    def _catch_sentence(self, caught: str) -> str:
        """Wording for a `catch (…)` clause; `caught` is the text in the ()."""
        caught = caught.strip()
        if not caught or caught == "...":
            return "If anything at all went wrong above, do the following instead:"
        cleaned = re.sub(r"\b(?:const|volatile)\b", " ", caught)
        names = cleaned.replace("&", " ").replace("*", " ").split()
        if len(names) > 1 and _IDENT_RE.fullmatch(names[-1]) and names[-1] not in _KEYWORDS:
            return (
                "If anything went wrong above, do the following instead "
                f"(the problem is called {quote(names[-1])}):"
            )
        return "If anything went wrong above, do the following instead:"

    def _constructor_sentence(self, cls_name: str, params: str, tail: str) -> str:
        """Wording for the set-up steps that run when an object is created."""
        described = self._describe_params(params)
        sentence = f"Whenever a new {_one_of(cls_name)} is created"
        if described:
            sentence += f", it is given {_join_words(described)}"
        inits = self._member_inits(tail)
        if inits:
            # A semicolon only earns its keep once the "it is given …" clause
            # above has already used up the commas.
            sentence += f"; it {_join_words(inits)}" if described else f", it {_join_words(inits)}"
        if not described and not inits:
            return sentence + ", it does the following:"
        return sentence + ". Then it does the following:"

    def _function_header(self, head: str, masked: str, depth: int):
        """Also handles definitions written outside the class body, such as
        `void Logger::write(const string &m)` or `Logger::Logger(int n)`."""
        paren = masked.find("(")
        if paren <= 0:
            return super()._function_header(head, masked, depth)
        close = self._matching_paren(head)
        params = head[paren + 1:close] if close != -1 else ""
        tail = head[close + 1:].strip() if close != -1 else ""
        before = head[:paren].strip()

        # A constructor written on one line inside its own class body.
        if self._classes and depth == self._classes[-1][0] + 1:
            cls_name = self._classes[-1][1]
            bare = re.sub(r"^explicit\s+", "", before)
            if bare == cls_name:
                return self._constructor_sentence(cls_name, params, tail)

        m = re.search(r"(\w+)\s*::\s*(~?\w+)$", before)
        if m:
            cls_name, name = m.group(1), m.group(2)
            if name == "~" + cls_name:
                return (
                    f"When {_a_an(_one_of(cls_name))} is thrown away, do the "
                    "following first:"
                )
            if name == cls_name:
                return self._constructor_sentence(cls_name, params, tail)
            # An ordinary ability whose steps live outside the blueprint.
            rest = before[:m.start(1)] + name + head[paren:]
            sentence = super()._function_header(rest, _mask(rest), depth)
            if isinstance(sentence, str) and sentence.startswith(
                "Define a set of instructions called"
            ):
                sentence = sentence.replace(
                    "Define a set of instructions called",
                    f"Give every {_one_of(cls_name)} an ability called",
                    1,
                )
                # Where the steps are written is worth saying, but it is a
                # separate fact, so it gets a sentence of its own.
                return sentence.replace(
                    _BODY_LEAD_IN,
                    f"These steps are written here, outside the {quote(cls_name)} "
                    f"blueprint itself. {_BODY_LEAD_IN}",
                )
            return sentence

        sentence = super()._function_header(head, masked, depth)
        # Inside a class, a function definition is an ability of the blueprint.
        if (
            self._classes
            and depth == self._classes[-1][0] + 1
            and isinstance(sentence, str)
            and sentence.startswith("Define a set of instructions called")
        ):
            sentence = sentence.replace(
                "Define a set of instructions called",
                f"Give every {_one_of(self._classes[-1][1])} an ability called",
                1,
            )
        return sentence

    def _member_inits(self, tail: str) -> list[str]:
        """Describe a constructor's `: member(value), ...` starting list."""
        tail = tail.strip()
        if not tail.startswith(":"):
            return []
        inits = []
        for part in _split_top(tail[1:], ","):
            part = part.strip()
            m = re.fullmatch(r"(\w+)\s*\((.*)\)", _mask(part))
            if m:
                value = self._inner(part, "(", ")")
                inits.append(
                    f"stores {self._value(value)} as its {quote(m.group(1))}"
                )
            elif part:
                inits.append(f"starts with `{part}`")
        return inits

    # ------------------------------------------------------------------
    # statements: cout/cin, strings, vectors, new/delete
    # ------------------------------------------------------------------

    def _statement(self, line: str, depth: int = 0) -> str:
        line = line.strip().rstrip(";").strip()
        if not line:
            return ""
        masked = _mask(line)

        if re.fullmatch(r"using\s+namespace\s+std", line):
            return (
                "Use the standard C++ toolbox, so its tools can be called by "
                "their short names."
            )
        m = re.fullmatch(r"using\s+namespace\s+([\w:]+)", line)
        if m:
            return (
                f"Use the tools from the {quote(m.group(1))} family by their "
                "short names."
            )
        m = re.fullmatch(r"using\s+std::(\w+)", line)
        if m:
            return (
                f"Allow the tool {quote(m.group(1))} from the standard toolbox "
                "to be used by its short name."
            )
        m = re.fullmatch(r"using\s+(\w+)\s*=\s*(.+)", line)
        if m:
            return (
                f"From now on, {quote(m.group(1))} is a short name for "
                f"`{m.group(2).strip()}`."
            )

        # a template line: the next definition works for any kind of value ---
        m = re.fullmatch(r"template\s*<(.*)>", line)
        if m:
            names = re.findall(r"\b(?:typename|class)\s+(\w+)", m.group(1))
            if names:
                stand = _join_words([quote(n) for n in names])
                verb = "stand" if len(names) > 1 else "stands"
                return (
                    f"The next definition is a general recipe: it works for any "
                    f"kind of value, and {stand} {verb} for whichever kind is used."
                )
            return (
                "The next definition is a general recipe that works for any "
                "kind of value."
            )

        # visibility labels inside a class ---------------------------------
        if re.fullmatch(r"(public|private|protected)\s*:", line):
            kind = line.split(":")[0].strip()
            if kind == "public":
                return (
                    "The parts below are public — any part of the program may "
                    "use them:"
                )
            if kind == "private":
                return (
                    "The parts below are private — only the blueprint's own "
                    "instructions may touch them:"
                )
            return (
                "The parts below are protected — only this blueprint and "
                "blueprints built on it may touch them:"
            )

        # error handling -------------------------------------------------
        if line == "throw":
            return "Pass this problem on to whoever used these instructions."
        m = re.match(r"^throw\s+(.+)$", masked)
        if m:
            value = line[m.start(1):].strip()
            if re.fullmatch(r"(?:new\s+)?[\w:]+\s*\(.*\)", _mask(value), re.S):
                msg = self._inner(value, "(", ")")
                if msg.strip():
                    return (
                        "Stop everything here and report a problem, saying: "
                        f"{self._value(msg)}."
                    )
                return "Stop everything here and report a problem."
            return f"Stop everything here and report a problem: {self._value(value)}."
        m = re.match(r"^try\s*\{", masked)
        if m:
            close = self._matching_brace(line)
            sentence = (
                "Try the following steps, keeping watch in case something goes "
                f"wrong: {self._inline_actions(self._inner(line, '{', '}'), depth)}"
            )
            rest = line[close + 1:].strip() if close != -1 else ""
            tail = self._statement(rest, depth) if rest else ""
            return f"{sentence} {tail}".strip()
        m = re.match(r"^\}?\s*catch\s*\(", masked)
        if m:
            close = self._matching_paren(line)
            sentence = self._catch_sentence(self._inner(line, "(", ")"))
            rest = line[close + 1:].strip() if close != -1 else ""
            if rest.startswith("{") and rest.endswith("}"):
                return f"{sentence} {self._inline_actions(rest[1:-1].strip(), depth)}"
            return sentence

        # cout / cerr chains -------------------------------------------------
        m = re.match(r"^(?:std::)?(cout|cerr)\s*<<", masked)
        if m:
            return self._cout(line[line.find("<<") + 2:], m.group(1) == "cerr")

        # cin chains ----------------------------------------------------------
        m = re.match(r"^(?:std::)?cin\s*>>", masked)
        if m:
            names = [
                self._target(p.strip())
                for p in self._split_token(line, masked, ">>")[1:]
                if p.strip()
            ]
            if len(names) == 1:
                return (
                    f"Ask the person at the keyboard to type something, and "
                    f"store it in {names[0]}."
                )
            return (
                f"Ask the person at the keyboard to type values, storing them "
                f"(in order) in {_join_words(names)}."
            )

        m = re.match(r"^(?:std::)?getline\s*\(", masked)
        if m:
            args = _split_top(self._inner(line, "(", ")"), ",")
            if len(args) >= 2:
                return (
                    f"Ask the person at the keyboard to type a full line of "
                    f"text, and store it in {quote(args[1].strip())}."
                )

        in_class = bool(self._classes) and depth == self._classes[-1][0] + 1
        # A `struct` body lists pieces just like a class body does, so both
        # count as member context — otherwise `string title;` inside a struct
        # reads as an action ("Create some text …") in the middle of
        # a list of what the bundle holds.
        member = in_class or (bool(self._structs) and depth == self._structs[-1] + 1)

        # std::string / std::vector declarations ------------------------------
        m = re.match(
            r"^(?:std::)?string\s+(\w+)\s*(?:=\s*(.+)|\((.+)\))?$", masked
        )
        if m:
            name = m.group(1)
            init = m.group(2) or m.group(3)
            if member and not init:
                return f"One piece: some text called {quote(name)}."
            if init:
                init_text = line[m.start(2):] if m.group(2) else self._inner(line, "(", ")")
                return (
                    f"Create some text called {quote(name)} set to "
                    f"{self._value(init_text.strip())}."
                )
            return f"Create some text called {quote(name)}, empty to begin with."

        m = re.match(r"^(?:std::)?vector\s*<(.+)>\s+(\w+)\s*(?:=\s*)?(.*)$", masked)
        if m:
            item_type, name = m.group(1).strip(), m.group(2)
            init = line[m.start(3):].strip() if m.group(3) else ""
            plural = self._item_plural(item_type)
            if member and not init:
                return (
                    f"One piece: a growable list called {quote(name)} that "
                    f"holds {plural}."
                )
            if init.startswith("{") and init.endswith("}"):
                items = _join_words(
                    [
                        self._value(i.strip())
                        for i in _split_top(init.strip("{}"), ",")
                        if i.strip()
                    ]
                )
                if items:
                    return (
                        f"Create a growable list called {quote(name)} holding "
                        f"the {plural} {items}."
                    )
            if not init:
                return (
                    f"Create an empty growable list called {quote(name)} that "
                    f"will hold {plural}."
                )
            return (
                f"Create a growable list of {plural} called {quote(name)}, set "
                f"up as `{init}`."
            )

        # std::map declarations: a look-up table ------------------------------
        m = re.match(
            r"^(?:std::)?(?:unordered_)?map\s*<(.+)>\s+(\w+)\s*$", masked
        )
        if m:
            name = m.group(2)
            kv = _split_top(m.group(1), ",")
            detail = ""
            if len(kv) == 2:
                kw = _type_word(kv[0].strip()) or f"a {quote(kv[0].strip())} value"
                vw = _type_word(kv[1].strip()) or f"a {quote(kv[1].strip())} value"
                detail = f", where {kw} leads to {vw}"
            if member:
                return f"One piece: a look-up table called {quote(name)}{detail}."
            return f"Create an empty look-up table called {quote(name)}{detail}."

        # a blueprint object set up with braces: Point p = {10, 20};
        m = re.fullmatch(r"([A-Z]\w*)\s+(\w+)\s*=\s*\{(.*)\}", masked)
        if m and m.group(1) not in _KEYWORDS:
            inner = line[m.start(3):m.end(3)]
            items = _join_words(
                [self._value(i.strip()) for i in _split_top(inner, ",") if i.strip()]
            )
            filled = f", filled in with {items}" if items else ""
            return (
                f"Create a new object called {quote(m.group(2))} from the "
                f"{quote(m.group(1))} blueprint{filled}."
            )

        # push_back ------------------------------------------------------------
        m = re.match(r"^([\w.]+)\.push_back\s*\(", masked)
        if m:
            built = self._braced_item(m.group(1), self._inner(line, "(", ")"))
            if built:
                head, tail = built
                return (
                    f"Add {head} to the end of the list {quote(m.group(1))}{tail}."
                )
            what = self._value(self._inner(line, "(", ")"))
            # A long description would push "to the end of the list …" so far
            # from "Add" that the sentence reads as a garden path, so name the
            # destination first instead.
            if "giving it" in what or len(what.split()) > 8:
                return f"Add this to the end of the list {quote(m.group(1))}: {what}."
            return f"Add {what} to the end of the list {quote(m.group(1))}."
        m = re.fullmatch(r"([\w.]+)\.pop_back\s*\(\s*\)", masked)
        if m:
            return f"Remove the last item from the list {quote(m.group(1))}."
        m = re.fullmatch(r"([\w.]+)\.clear\s*\(\s*\)", masked)
        if m:
            return f"Empty out {quote(m.group(1))}, removing everything in it."

        # sort a whole list ----------------------------------------------------
        m = re.fullmatch(
            r"(?:std::)?sort\s*\(\s*(\w+)\.begin\s*\(\s*\)\s*,\s*"
            r"(\w+)\.end\s*\(\s*\)\s*\)",
            masked,
        )
        if m and m.group(1) == m.group(2):
            return f"Sort the list {quote(m.group(1))} from smallest to largest."

        # new / delete ----------------------------------------------------------
        m = re.match(r"^delete\s*\[\]\s*(\w+)$", line)
        if m:
            return (
                f"Throw away the whole batch that {quote(m.group(1))} points to "
                "and give its memory back to the computer."
            )
        m = re.match(r"^delete\s+(\w+)$", line)
        if m:
            return (
                f"Throw away the object that {quote(m.group(1))} points to and "
                "give its memory back to the computer."
            )
        m = re.match(r"^([A-Z]\w*)\s*\*\s*(\w+)\s*=\s*new\s+(\w+)\s*\((.*)\)$", masked)
        if m:
            args = self._inner(line[m.start(3):], "(", ")")
            return (
                f"Create a brand-new object from the {quote(m.group(3))} "
                f"blueprint{self._giving(args)}, and remember where it lives "
                f"in {quote(m.group(2))}."
            )

        # empty constructor/destructor bodies written inline -------------------
        if in_class:
            cls_name = self._classes[-1][1]
            one = _one_of(cls_name)
            m = re.fullmatch(r"(?:virtual\s+)?~(\w+)\s*\(\s*\)\s*\{\s*\}", line)
            if m:
                return (
                    f"When {_a_an(one)} is thrown away, nothing special needs "
                    "to happen."
                )
            m = re.fullmatch(r"(\w+)\s*\(\s*\)\s*\{\s*\}", line)
            if m and m.group(1) == cls_name:
                return f"Creating a new {one} needs no special set-up steps."

        # a pure virtual method: every child blueprint must provide it ---------
        m = re.fullmatch(
            r"virtual\s+[\w:<>&*\s]+?(\w+)\s*\(([^()]*)\)\s*(?:const\s*)?=\s*0",
            masked,
        )
        if m:
            return (
                f"Promise an ability called {quote(m.group(1))} — every "
                "blueprint built on this one must spell out its own steps for it."
            )

        # A tidy-up step announced inside its own class body: `~Logger();`
        m = re.fullmatch(r"(?:virtual\s+)?~\s*(\w+)\s*\(\s*\)", masked)
        if m and in_class and m.group(1) == self._classes[-1][1]:
            return (
                f"When {_a_an(_one_of(m.group(1)))} is thrown away, some "
                "tidying-up happens — the steps for it are written elsewhere."
            )

        # A set-up step announced inside its own class body, with the steps
        # themselves written elsewhere: `class Logger { Logger(int n); };`
        m = re.fullmatch(r"(?:explicit\s+)?(\w+)\s*\((.*)\)", masked)
        if m and in_class and m.group(1) == self._classes[-1][1]:
            args = self._inner(line, "(", ")")
            # At class scope its own name can only be the set-up step, so an
            # empty list is safe here (unlike `Point p();` inside a function).
            if not args.strip() or self._args_are_declarations(args):
                described = self._describe_params(args)
                given = f", it is given {_join_words(described)}" if described else ""
                return (
                    f"Whenever a new {_one_of(m.group(1))} is created{given} — "
                    "the set-up steps are written elsewhere."
                )

        # Object made from a blueprint: `Circle c(5.0);` or `Circle c;` ---------
        m = re.fullmatch(r"([A-Z]\w*)\s+(\w+)\s*\((.*)\)", masked)
        if m:
            args = self._inner(line, "(", ")")
            if member:
                # inside a class body this is a method announcement
                return (
                    f"{self._ability_lead()} called {quote(m.group(2))} — "
                    "its full steps are written elsewhere."
                )
            if self._args_are_declarations(args):
                # `Point make_point(int x, int y);` announces instructions;
                # nothing is created and nothing runs here.
                return (
                    f"Announce ahead of time that a set of instructions called "
                    f"{quote(m.group(2))} exists and hands back an object made "
                    f"from the {quote(m.group(1))} blueprint — its full steps "
                    "are written elsewhere."
                )
            return (
                f"Create a new object called {quote(m.group(2))} from the "
                f"{quote(m.group(1))} blueprint{self._giving(args)}."
            )
        m = re.fullmatch(r"([A-Z]\w*)\s+(\w+)", line)
        if m and m.group(1) not in _KEYWORDS:
            if member:
                return (
                    f"One piece: an object called {quote(m.group(2))} made from "
                    f"the {quote(m.group(1))} blueprint."
                )
            return (
                f"Create a new object called {quote(m.group(2))} from the "
                f"{quote(m.group(1))} blueprint."
            )

        # a call to a tool from the standard toolbox: std::something(...) -----
        m = re.fullmatch(r"std::(\w+)\s*\((.*)\)", masked)
        if m:
            args = self._inner(line, "(", ")")
            return (
                f"Run the standard tool called {quote(m.group(1))}"
                f"{self._giving(args)}."
            )

        # something built from a standard toolbox kind: std::ifstream in(path)
        m = re.fullmatch(r"(?:std::)?(\w+)(?:\s*<[^<>]*>)?\s+(\w+)\s*(?:\((.*)\))?", masked)
        if m and (line.startswith("std::") or m.group(1) in _STD_OBJECT_WORDS):
            kind, name = m.group(1), m.group(2)
            args = self._inner(line, "(", ")") if m.group(3) is not None else ""
            known = _STD_OBJECT_WORDS.get(kind)
            if known:
                noun, extra = known
                if member:
                    return f"One piece: {noun}, called {quote(name)}."
                if kind.endswith("fstream"):
                    doing = noun[len("a file "):]
                    if args.strip():
                        return (
                            f"Open the file named by {self._value(args.strip())} "
                            f"{doing}, calling it {quote(name)}."
                        )
                    return f"Get ready {doing} a file, calling it {quote(name)}."
                started = (
                    f", starting with {self._value(args.strip())}"
                    if args.strip()
                    else ""
                )
                tail = f" — {extra}" if extra else ""
                return f"Create {noun} called {quote(name)}{started}{tail}."
            if member:
                return (
                    f"One piece: a value called {quote(name)} of the "
                    f"{quote(kind)} kind from the standard toolbox."
                )
            return (
                f"Create a value called {quote(name)} of the {quote(kind)} kind "
                f"from the standard toolbox{self._giving(args)}."
            )

        return super()._statement(line, depth)

    def _setting(self, part: str, loose: bool = False) -> str | None:
        """Plain wording for a stream setting like `fixed` or `setprecision(2)`,
        or None when this part of the chain really is something to display.

        `loose` allows the names that double as everyday variable names.
        """
        qualified = part.startswith("std::")
        bare = part[5:] if qualified else part
        word = _MANIPULATORS.get(bare)
        if word:
            return word
        if qualified or loose:
            word = _AMBIGUOUS_MANIPULATORS.get(bare)
            if word:
                return word
        m = re.fullmatch(r"(setprecision|setw|setfill|setbase)\s*\((.*)\)", _mask(bare))
        if not m:
            return None
        arg = bare[m.start(2):m.end(2)].strip()
        kind = m.group(1)
        if kind == "setprecision":
            digit = "digit" if arg.strip() == "1" else "digits"
            return f"show {self._operand(arg)} {digit} after the decimal point"
        if kind == "setw":
            return f"make the next value at least {self._operand(arg)} characters wide"
        if kind == "setbase":
            return f"write numbers in base {self._operand(arg)}"
        return f"pad short values with {self._value(arg)}"

    def _cout(self, rest: str, is_error: bool) -> str:
        pieces = []
        settings: list[str] = []
        flushed = False
        trailing_newline = False
        parts = [p.strip() for p in self._split_token(rest, _mask(rest), "<<") if p.strip()]
        # `cout << setw(8) << left` settles what that bare `left` means.
        loose = any(self._setting(p) for p in parts)
        for i, part in enumerate(parts):
            if part in ("flush", "std::flush"):
                flushed = True
                continue
            setting = self._setting(part, loose)
            if setting:
                settings.append(setting)
                continue
            if part in ("endl", "std::endl") or part == '"\\n"':
                if i == len(parts) - 1:
                    trailing_newline = True
                else:
                    pieces.append("a new line")
                continue
            if len(part) >= 2 and part[0] == '"' and part[-1] == '"':
                content = part[1:-1]
                if content.endswith("\\n") and i == len(parts) - 1:
                    content = content[:-2]
                    trailing_newline = True
                content = content.replace("\\n", " [new line] ").replace('\\"', '"')
                pieces.append(f'the text "{content}"' if content else None)
                continue
            pieces.append(self._value(part))
        pieces = [p for p in pieces if p]
        verb = "Show this error message" if is_error else "Display the following"
        tail = ", then move to a new line" if trailing_newline else ""
        if flushed:
            tail += ", making sure it appears right away"
        setup = (
            f"Set up how values are printed: {_join_words(settings)}."
            if settings
            else ""
        )
        if not pieces:
            if trailing_newline:
                body = "Move to a new line on the screen."
            elif setup:
                return setup
            else:
                body = "Display nothing on the screen."
        elif len(pieces) == 1:
            single = pieces[0]
            if is_error:
                body = f"Show this error message on the screen: {single}{tail}."
            else:
                body = f"Display {single} on the screen{tail}."
        else:
            listed = ", then ".join(pieces)
            body = f"{verb} on the screen, one after another: {listed}{tail}."
        if setup:
            return f"{setup} Then {body[0].lower()}{body[1:]}"
        return body

    # ------------------------------------------------------------------
    # expressions
    # ------------------------------------------------------------------

    def _value(self, expr: str) -> str:
        expr = expr.strip().rstrip(";").strip()
        masked = _mask(expr)

        m = re.match(r"^new\s+(\w+)\s*\((.*)\)$", masked)
        if m:
            args = self._inner(expr, "(", ")")
            word = _type_word(m.group(1))
            if word:
                started = f", started at {self._value(args.strip())}" if args.strip() else ""
                return f"a fresh spot in memory holding {word}{started}"
            return (
                f"a brand-new object made from the {quote(m.group(1))} "
                f"blueprint{self._giving(args)}"
            )
        m = re.fullmatch(r"new\s+((?:std::)?\w+(?:\s+\w+)*)", masked)
        if m:
            word = _type_word(m.group(1))
            if word:
                return f"a fresh spot in memory holding {word}"
            return (
                f"a brand-new object made from the {quote(m.group(1))} blueprint"
            )
        m = re.match(r"^new\s+(\w+)\s*\[(.+)\]$", masked)
        if m:
            count = expr[m.start(2):m.end(2)]
            return (
                f"a fresh batch of memory with room for {self._operand(count)} "
                f"{_type_plural(m.group(1))}"
            )
        m = re.fullmatch(r"([\w.]+)\.size\(\)", expr)
        if m:
            return f"the number of items in {quote(m.group(1))}"
        m = re.fullmatch(r"([\w.]+)\.length\(\)", expr)
        if m:
            return f"the number of letters in {quote(m.group(1))}"
        m = re.fullmatch(r"([\w.\[\]]+)\.size\(\)", masked)
        if m:
            base = expr[m.start(1):m.end(1)]
            return f"the number of items in {self._target(base)}"
        m = re.fullmatch(r"([\w.\[\]]+)\.length\(\)", masked)
        if m:
            base = expr[m.start(1):m.end(1)]
            return f"the number of letters in {self._target(base)}"

        # a lambda kept for later: [](int v) { return v * 2; }
        m = re.fullmatch(
            r"\[[^\]]*\]\s*\(([^)]*)\)\s*(?:->\s*[\w:<>]+\s*)?\{(.*)\}", masked
        )
        if m:
            params = expr[m.start(1):m.end(1)]
            body = expr[m.start(2):m.end(2)].strip()
            described = self._describe_params(params)
            given = (
                f"given {_join_words(described)}, " if described else "when used, "
            )
            mret = re.fullmatch(r"return\s+(.+?);?", _mask(body).strip())
            if mret:
                answer = body.strip().rstrip(";")[len("return"):].strip()
                does = f"it hands back {self._value(answer)}"
            else:
                does = f"it runs the steps `{body}`"
            return (
                f"a small set of instructions kept for later: {given}{does}"
            )

        if expr.startswith("std::"):
            bare = expr[len("std::"):]
            if bare != expr:
                return super()._value(bare)
        return super()._value(expr)

    def _condition(self, cond: str) -> str:
        cond = cond.strip()
        masked = _mask(cond)
        m = re.fullmatch(r"!\s*([\w.\[\]]+)\.empty\(\s*\)", masked)
        if m:
            base = cond[m.start(1):m.end(1)]
            return f"{self._target(base)} is not empty"
        m = re.fullmatch(r"([\w.\[\]]+)\.empty\(\s*\)", masked)
        if m:
            base = cond[m.start(1):m.end(1)]
            return f"{self._target(base)} is empty"
        return super()._condition(cond)

    def _item_plural(self, item_type: str) -> str:
        m = re.fullmatch(r"(?:std::)?vector\s*<(.+)>", item_type.strip())
        if m:
            return "growable lists of " + self._item_plural(m.group(1).strip())
        return _type_plural(item_type)

    def _braced_item(self, list_name: str, raw: str):
        """Describe `{"Buy milk", false, 1}` added to a list of known things.

        Hands back the two halves of the sentence — what is being added, and any
        clause that has to come after the name of the list — or None when the
        values in braces cannot be explained without guessing, in which case the
        caller quotes them as they were written.
        """
        raw = raw.strip()
        if not (raw.startswith("{") and raw.endswith("}")):
            return None
        item_type = self._list_item_types.get(list_name.split(".")[-1], "")
        if not item_type:
            return None                     # nothing says what the list holds
        parts = [p.strip() for p in _split_top(raw[1:-1], ",") if p.strip()]
        if not parts:
            return None
        if any(p.startswith(".") for p in parts):
            # `{.title = "x"}` names the pieces itself and may skip some, so
            # position tells us nothing: quote it as written.
            return None
        m = re.fullmatch(r"(?:std::)?vector\s*<.+>", item_type)
        if m:
            values = _join_words([self._value(p) for p in parts])
            return (f"a new growable list holding {values}", "")
        if _type_word(item_type) is not None:
            # A list of plain numbers or letters: `{7}` is simply 7.
            if len(parts) == 1:
                return (self._value(parts[0]), "")
            return None
        blueprint = re.sub(r"^(?:const\s+)?(?:std::)?", "", item_type).strip()
        if not re.fullmatch(r"[A-Za-z_]\w*", blueprint):
            return None                     # a kind we cannot name in words
        one = _one_of(blueprint)
        pieces = self._blueprint_fields.get(blueprint) or []
        if len(pieces) == len(parts):
            filled = _join_words(
                [
                    f"its {quote(name)} set to {self._value(value)}"
                    for name, value in zip(pieces, parts)
                ]
            )
            return (f"a new {one}", f", with {filled}")
        # We know what kind of thing is being built but not which value fills
        # which piece, so say only what is certain.
        values = _join_words([self._value(p) for p in parts])
        return (f"a new {one}", f", built from {values}")
