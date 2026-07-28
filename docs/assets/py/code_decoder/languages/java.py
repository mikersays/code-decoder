"""Plain-English translator for Java.

Line-based: uses :func:`code_decoder.core.iter_code_lines` for brace nesting
and a length-preserving string mask so operators and comment marks inside
string literals never confuse the parsing. Every unrecognized line falls back
to quoting the code verbatim — :meth:`translate` never raises.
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

# Same literal shapes core.mask_strings recognizes (Java has no backticks, but
# masking them is harmless). We substitute a length-preserving filler so that
# positions found in the masked line can be used to slice the original line.
_STRING_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
)

_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?[LlFfDd]?")
_IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*")

_KEYWORDS = {
    "abstract", "assert", "boolean", "break", "byte", "case", "catch", "char",
    "class", "const", "continue", "default", "do", "double", "else", "enum",
    "extends", "final", "finally", "float", "for", "goto", "if", "implements",
    "import", "instanceof", "int", "interface", "long", "native", "new",
    "package", "private", "protected", "public", "return", "short", "static",
    "strictfp", "super", "switch", "synchronized", "this", "throw", "throws",
    "transient", "try", "void", "volatile", "while", "var", "record",
}

_MODIFIER_WORDS = (
    "public", "private", "protected", "static", "final", "abstract",
    "synchronized", "native", "transient", "volatile", "strictfp", "default",
)

_WHOLE_TYPES = {"int", "long", "short", "byte", "Integer", "Long", "Short",
                "Byte", "BigInteger"}
_DECIMAL_TYPES = {"double", "float", "Double", "Float", "BigDecimal"}
_TEXT_TYPES = {"String", "CharSequence", "StringBuilder", "StringBuffer"}
_BOOL_TYPES = {"boolean", "Boolean"}
_CHAR_TYPES = {"char", "Character"}
_LIST_TYPES = {"ArrayList", "List", "LinkedList", "Collection", "Iterable"}
_MAP_TYPES = {"HashMap", "Map", "TreeMap", "LinkedHashMap", "Hashtable"}

# Library types that appear constantly in signatures. Saying what they are
# for beats echoing the class name back at a reader who cannot read code.
_KNOWN_TYPES = {
    "InputStream": "a source of incoming data",
    "OutputStream": "a place to send outgoing data",
    "Reader": "a source of incoming text",
    "BufferedReader": "a source of incoming text",
    "Writer": "a place to send outgoing text",
    "PrintWriter": "a place to send outgoing text",
    "Duration": "a length of time",
    "Instant": "a moment in time",
    "LocalDate": "a calendar date",
    "LocalTime": "a time of day",
    "LocalDateTime": "a date and time",
    "Date": "a calendar date",
    "Path": "a file location",
    "File": "a file",
    "Scanner": "a reader for whatever is typed in",
    "Random": "a maker of random numbers",
    "Thread": "a separate line of work",
    "Runnable": "a set of instructions to run later",
    "Set": "a collection that keeps no repeats",
    "HashSet": "a collection that keeps no repeats",
    "LinkedHashSet": "a collection that keeps no repeats",
    "TreeSet": "a collection that keeps no repeats, held in order",
    "Queue": "a waiting line of items",
    "Deque": "a waiting line of items",
    "ArrayDeque": "a waiting line of items",
    "Stack": "a pile of items, newest on top",
    "Exception": "a report of something that went wrong",
    "RuntimeException": "a report of something that went wrong",
    "Throwable": "a report of something that went wrong",
    "Error": "a report of something that went wrong",
    "Map.Entry": "one label-and-value pair",
    "Entry": "one label-and-value pair",
    "Comparator": "a rule for putting things in order",
    "Predicate": "a yes/no test kept for later",
    "Supplier": "a set of instructions that produces a value",
    "Consumer": "a set of instructions that takes a value and does something "
                "with it",
}

# Caught exception kinds, said in words. Anything not listed keeps its name.
_EXCEPTION_WORDS = {
    "NumberFormatException": "the text could not be read as a number",
    "InputMismatchException": "what was typed was not the kind of value expected",
    "ArithmeticException": "a calculation failed (dividing by zero, for example)",
    "NullPointerException": "something expected to hold a value held nothing",
    "ArrayIndexOutOfBoundsException": "a position outside the list was used",
    "IndexOutOfBoundsException": "a position outside the list was used",
    "IllegalArgumentException": "a value was rejected as not allowed",
    "IllegalStateException": "the program was asked to do this at the wrong time",
    "FileNotFoundException": "the file could not be found",
    "NoSuchFileException": "the file could not be found",
    "IOException": "reading or writing failed",
    "UncheckedIOException": "reading or writing failed",
    "InterruptedException": "the waiting was cut short",
    "ClassCastException": "a value turned out to be the wrong kind of thing",
    "UnsupportedOperationException": "this action is not allowed here",
    "ParseException": "the text could not be understood",
    "ConcurrentModificationException": "the collection changed while it was "
                                       "being read through",
}
# Catch-alls: these really do mean "anything at all".
_ANY_EXCEPTIONS = {"Exception", "Throwable", "RuntimeException", "Error"}

_SCANNER_READS = {
    "nextInt": "a whole number",
    "nextLong": "a whole number",
    "nextDouble": "a number (decimals are allowed)",
    "nextFloat": "a number (decimals are allowed)",
    "nextBoolean": "either true or false",
    "nextLine": "a line of text",
    "next": "a single word",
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


def _split_args(expr: str) -> list[str]:
    """Split on commas at depth 0, treating <...> as nesting too (generics)."""
    masked = _mask(expr)
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(masked):
        if ch in "([{<":
            depth += 1
        elif ch in ")]}>":
            depth = max(depth - 1, 0)
        elif ch == "," and depth == 0:
            parts.append(expr[start:i])
            start = i + 1
    parts.append(expr[start:])
    return [p.strip() for p in parts if p.strip()]


def _is_exponent_sign(masked: str, i: int) -> bool:
    """True when masked[i] is the +/- inside a number like ``1.5e-3``.

    Walks backwards over the mantissa only, so it stays cheap on long lines
    (slicing the prefix here would make the callers quadratic).
    """
    j = i - 1
    if j < 0 or masked[j] not in "eE":
        return False
    j -= 1
    seen_digit = False
    while j >= 0 and (masked[j].isdigit() or masked[j] == "."):
        seen_digit = seen_digit or masked[j].isdigit()
        j -= 1
    if not seen_digit:
        return False
    # `x5e-3` is an identifier minus 3, not a number.
    return j < 0 or not (masked[j].isalpha() or masked[j] in "_$")


def _any_top_arith(masked: str) -> bool:
    """True if any arithmetic operator sits at the top level of this expression.

    Keeps "Multiply 'total' by ..." honest: it may only fold in a single value,
    because `total * a + b` and `total / a / b` do not regroup that way.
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
            if ch in "+-" and _is_exponent_sign(masked, i):
                continue
            if before in "+-*/%=<>!&|(" or before == "" or after in "+-=>":
                continue
            return True
    return False


def _addsub_positions(masked: str) -> list[tuple[int, str]]:
    """Positions of genuine top-level + / - operators in a masked expression.

    Skips unary signs, ``++``/``+=``/``->`` and the minus that belongs to the
    exponent of a scientific-notation number such as ``1.5e-3``.
    """
    depth = 0
    found: list[tuple[int, str]] = []
    for i, ch in enumerate(masked):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch in "+-":
            j = i - 1
            while j >= 0 and masked[j].isspace():
                j -= 1
            prev = masked[j] if j >= 0 else ""
            after = masked[i + 1] if i + 1 < len(masked) else ""
            if _is_exponent_sign(masked, i):
                continue  # the sign inside 1.5e-3, not an operator
            if not prev or prev in "+-*/%=<>!&|(,?:" or after in "+-=>":
                continue  # unary sign, ++, +=, -> and friends
            found.append((i, ch))
    return found


def _find_top(masked: str, token: str) -> int:
    """Index of a token at nesting depth 0 (outside strings), or -1."""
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


# One printf-style slot: %s, %d, %.2f, %n, %% ...
_FORMAT_SLOT_RE = re.compile(r"%(?:(\d+)\$)?([-#+ 0,(]*)(\d+)?(?:\.(\d+))?([a-zA-Z%])")
# Slots we can put into words with confidence. Anything else (hex, scientific
# notation) keeps the old wording rather than being described wrongly.
_SIMPLE_CONVERSIONS = set("sSdfbBcC")

_ARITH_JOIN_RE = re.compile(r" (?:plus|minus|times|divided by) ")


def _already_grouped(desc: str) -> bool:
    """True when the whole description is already inside one pair of ()."""
    if not (desc.startswith("(") and desc.endswith(")")):
        return False
    depth = 0
    for i, ch in enumerate(desc):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i == len(desc) - 1
    return False


def _group(desc: str) -> str:
    """Bracket a description that is itself a sum or a product.

    "'a' times ('b' minus 'c')" can then never be read the other way round.
    """
    if not _ARITH_JOIN_RE.search(desc) or _already_grouped(desc):
        return desc
    return f"({desc})"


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
    if word and not re.search(r"[aeiouyAEIOUY]", word):
        # no vowel to build a real word from ('Sw') — pluralize the name itself
        return quote(word) + "s"
    if re.search(r"[^aeiou]y$", lowered):
        return lowered[:-1] + "ies"
    if lowered.endswith("es"):
        return lowered  # already reads as a plural: Grades, Ages
    if lowered.endswith(("s", "x", "z", "ch", "sh")):
        return lowered + "es"
    return lowered + "s"


def _article(word: str) -> str:
    """'a' or 'an', judged by the first letter of the word as it is read."""
    # 'u' is left out on purpose: 'User', 'Unit' and 'UUID' all read as "a".
    first = word.strip().lstrip("'\"`").strip()[:1].lower()
    return "an" if first in "aeio" else "a"


# A type phrase that already carries a clause of its own ("a lookup table
# where names point to ages"): tacking "called 'x'" on the end of one of these
# reads as if the last noun in the clause were the thing being named.
_COMPOUND_TYPE_RE = re.compile(r"\b(?:that|where|which)\b|^either\b")


def _named(type_s: str, name: str) -> tuple[str, bool]:
    """Phrase naming a value of this type, plus whether it was reshaped."""
    if _COMPOUND_TYPE_RE.search(type_s):
        return f"{quote(name)}, which holds {type_s}", True
    return f"{type_s} called {quote(name)}", False


def _noun(name: str) -> str:
    """'Library' -> 'library', for prose like 'a new library'."""
    word = name.strip()
    return (word[0].lower() + word[1:]) if word else word


def _parse_type(t: str):
    """Return (base_name, generic_args, array_dims) for a Java type."""
    t = t.strip()
    dims = 0
    while t.endswith("[]"):
        t = t[:-2].strip()
        dims += 1
    if t.endswith("..."):
        t = t[:-3].strip()
        dims += 1
    base, args = t, []
    lt = t.find("<")
    if lt != -1 and t.endswith(">"):
        base = t[:lt].strip()
        inner = t[lt + 1:-1].strip()
        if inner:
            args = _split_args(inner)
    return base, args, dims


def _type_plural(t: str) -> str:
    base, args, dims = _parse_type(t)
    if dims:
        return "lists"
    if base in _WHOLE_TYPES:
        return "whole numbers"
    if base in _DECIMAL_TYPES:
        return "numbers with decimals"
    if base in _TEXT_TYPES:
        return "pieces of text"
    if base in _BOOL_TYPES:
        return "true/false values"
    if base in _CHAR_TYPES:
        return "single characters"
    if base in _LIST_TYPES:
        return "lists"
    if base in _MAP_TYPES:
        return "lookup tables"
    if base in ("Object", "var", "T", "E", "K", "V"):
        return "values"
    if base and base[0].isupper():
        return _plural(base)
    return "values"


def _type_singular(t: str) -> str:
    """Describe a Java type in plain words: 'int' -> 'a whole number'."""
    base, args, dims = _parse_type(t)
    if dims >= 2:
        plural = _type_plural(base + ("<" + ", ".join(args) + ">" if args else ""))
        return f"a grid (rows and columns) of {plural}"
    if dims:
        return "a list of " + _type_plural(base + ("<" + ", ".join(args) + ">" if args else ""))
    if base in _WHOLE_TYPES:
        return "a whole number"
    if base in _DECIMAL_TYPES:
        return "a number with decimals"
    if base in _TEXT_TYPES:
        return "some text"
    if base in _BOOL_TYPES:
        return "a true/false value"
    if base in _CHAR_TYPES:
        return "a single character"
    if base in _LIST_TYPES:
        extra = f" of {_type_plural(args[0])}" if args else ""
        return "a list" + extra
    if base in _MAP_TYPES:
        if len(args) == 2:
            return (
                f"a lookup table where {_type_plural(args[0])} point to "
                f"{_type_plural(args[1])}"
            )
        return "a lookup table"
    if base in ("Object", "var") or (len(base) == 1 and base.isupper()):
        return "a value (of any kind)"
    if base in ("Optional", "OptionalInt", "OptionalLong", "OptionalDouble"):
        inner = _type_singular(args[0]) if len(args) == 1 else "a value"
        return f"either {inner} or nothing at all"
    if base in ("Function", "BiFunction", "UnaryOperator") and len(args) >= 2:
        return (
            f"a set of instructions that turns {_type_singular(args[0])} into "
            f"{_type_singular(args[-1])}"
        )
    if base in ("Function", "BiFunction", "UnaryOperator"):
        return "a set of instructions kept for later"
    known = _KNOWN_TYPES.get(base) or _KNOWN_TYPES.get(base.split(".")[-1])
    if known:
        return known
    if base and base[0].isupper():
        return f"{_article(base)} {quote(base)} object"
    return "a value"


# Regexes for structure ------------------------------------------------------

# A balanced (up to three levels) optional <...> type-parameter list. The old
# `<[^{}]*>` was greedy enough to swallow a whole `extends`/`implements` tail.
_TYPE_ARGS = r"(?:\s*<(?:[^<>{}]|<(?:[^<>{}]|<[^<>{}]*>)*>)*>)?"

_CLASS_RE = re.compile(
    r"^(?:(?:public|private|protected|final|abstract|static)\s+)*class\s+"
    r"([A-Za-z_$][\w$]*)" + _TYPE_ARGS
    + r"(?:\s+extends\s+([\w$.]+" + _TYPE_ARGS + r"))?"
    r"(?:\s+implements\s+([\w$.,\s<>]+?))?$"
)
_INTERFACE_RE = re.compile(
    r"^(?:(?:public|private|protected|abstract|static)\s+)*interface\s+"
    r"([A-Za-z_$][\w$]*)(?:\s*<[^{}]*>)?(?:\s+extends\s+([\w$.,\s<>]+?))?$"
)
_ENUM_RE = re.compile(
    r"^(?:(?:public|private|protected|static)\s+)*enum\s+([A-Za-z_$][\w$]*)$"
)
_METHOD_RE = re.compile(
    r"^(?P<mods>(?:(?:public|private|protected|static|final|abstract|"
    r"synchronized|native|default|strictfp)\s+)*)"
    r"(?P<ret>[\w$.]+(?:\s*<[^{}()]*>)?(?:\s*\[\s*\])*)\s+"
    r"(?P<name>[\w$]+)\s*\((?P<params>.*)\)\s*(?:throws\s+(?P<throws>[\w$.,\s]+))?$"
)
_CTOR_RE = re.compile(
    r"^(?P<mods>(?:(?:public|private|protected)\s+)*)"
    r"(?P<name>[A-Z][\w$]*)\s*\((?P<params>.*)\)\s*(?:throws\s+[\w$.,\s]+)?$"
)
_DECL_RE = re.compile(
    r"^(?P<mods>(?:(?:public|private|protected|static|final|transient|volatile)\s+)*)"
    r"(?P<type>[A-Za-z_$][\w$]*(?:\s*<[^<>=;]*(?:<[^<>]*>[^<>=;]*)*>)?(?:\s*\[\s*\])*)"
    r"\s+(?P<name>[A-Za-z_$][\w$]*)\s*(?:=\s*(?P<value>.+))?$"
)
_RECORD_RE = re.compile(
    r"^(?:(?:public|private|protected|final|static)\s+)*record\s+"
    r"([A-Za-z_$][\w$]*)(?:\s*<[^{}]*>)?\s*\((?P<params>.*)\)"
    r"(?:\s+implements\s+[\w$.,\s<>]+)?$"
)
# A leading loop label, as in `outer: while (...) {`.
_LOOP_LABEL_RE = re.compile(r"^[A-Za-z_$][\w$]*\s*:\s*")


@register
class JavaTranslator(Translator):
    name = "java"
    display_name = "Java"
    aliases = ("jdk", "jvm")
    extensions = (".java",)
    signature_patterns = (
        r"\bSystem\.out\.print(?:ln|f)?\s*\(",
        r"\bSystem\.exit\s*\(",
        r"\bpublic\s+(?:final\s+|abstract\s+)?class\s+\w+",
        r"\bpublic\s+static\s+void\s+main\b",
        r"\bimport\s+java[a-z]*\.[\w.*]+\s*;",
        r"\bpackage\s+[a-z][\w.]*\s*;",
        r"\bprivate\s+(?:static\s+|final\s+)*\w+(?:<[^>]*>)?\s+\w+\s*[;=(]",
        r"\bpublic\s+\w+(?:<[^>]*>)?\s+\w+\s*\(",
        r"\bnew\s+\w+\s*<",
        r"@Override\b",
        r"\bString\s+\w+\s*[;=)]",
        r"\bboolean\s+\w+\b",
        r"\bnew\s+Scanner\s*\(",
        r"\bArrayList<",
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
        # Depths at which a `do` block is still waiting for its closing
        # `while (...);` — that line ends a loop, it does not start one.
        self._do_depths = set()
        try:
            lines = list(iter_code_lines(source))
        except Exception:  # pragma: no cover - defensive
            lines = []
        # Which block-opening lines directly declare values of their own, so a
        # blueprint can promise "Each one keeps track of:" only when it does.
        try:
            field_owners = self._field_owner_lines(lines)
        except Exception:  # pragma: no cover - defensive
            field_owners = set()
        # Innermost repeating block / set of cases, so `break` can say which
        # one it leaves. (kind, depth) with kind "loop" or "switch".
        blocks: list[tuple[str, int]] = []
        self._break_context = None
        self._body_has_fields = False
        contexts: list[tuple[str, str, int]] = []  # (kind, name, depth)
        braceless_at: int | None = None  # depth of a brace-less loop header
        label_depths: set[int] = set()  # depths of classic `case X:` labels
        # A bodyless `case X:` is held back for one line so that labels stacked
        # on separate lines merge into a single "If it is 1 or 2:" heading.
        pending: list[tuple[int, str]] = []

        def flush() -> None:
            while pending:
                exp.add(*pending.pop(0))

        for index, (depth, line) in enumerate(lines):
            try:
                while contexts and depth <= contexts[-1][2]:
                    contexts.pop()
                while blocks and depth <= blocks[-1][1]:
                    blocks.pop()
                kind = self._block_kind(line)
                if kind:
                    blocks.append((kind, depth))
                self._break_context = blocks[-1][0] if blocks else None
                self._body_has_fields = index in field_owners
                label_depths = {ld for ld in label_depths if depth >= ld}

                masked = _mask(line)

                # Comments ------------------------------------------------
                note = None
                ci = masked.find("//")
                if ci == 0:
                    flush()
                    exp.add(depth, self._note(line[2:]))
                    continue
                if ci > 0:
                    note = line[ci + 2:].strip()
                    line = line[:ci].rstrip()
                    masked = masked[:ci].rstrip()
                if not line:
                    if note:
                        flush()
                        exp.add(depth, self._note(note))
                    continue

                # Classic `case X:` labels do not open a brace, so bump the
                # display depth of everything under them by hand.
                is_label = bool(
                    re.match(r"^\s*(?:case\b[^:]*|default\s*):", masked)
                )
                bump = sum(
                    1
                    for ld in label_depths
                    if depth > ld or (depth == ld and not is_label)
                )

                # The one statement after a brace-less `for (...)` header is
                # its body: show it indented under the loop sentence.
                disp = depth + bump
                if braceless_at is not None:
                    if depth == braceless_at:
                        disp += 1
                    braceless_at = None

                sentence, ctx = self._line_sentence(line, masked, depth, contexts)
                if ctx:
                    contexts.append(ctx)
                if is_label:
                    label_depths.add(depth)
                stripped_line = line.strip().rstrip(";").strip()
                if (
                    re.match(r"^(?:for|while)\s*\(", _mask(stripped_line))
                    and _mask(stripped_line).rstrip().endswith(")")
                    and not line.rstrip().endswith(";")
                ):
                    braceless_at = depth
                if sentence:
                    bare = bool(
                        is_label
                        and not note
                        and re.fullmatch(r"If it is .+:", sentence)
                    )
                    if bare and pending and pending[0][0] == disp:
                        merged = (
                            pending[0][1][:-1]
                            + " or "
                            + sentence[len("If it is "):]
                        )
                        pending[0] = (disp, merged)
                        continue
                    flush()
                    if bare:
                        pending.append((disp, sentence))
                        continue
                    exp.add(disp, sentence)
                if note:
                    flush()
                    exp.add(disp, self._note(note))
            except Exception:
                try:
                    flush()
                    exp.add(depth, f"Run this instruction: `{line}`.")
                except Exception:  # pragma: no cover - defensive
                    pass
        flush()
        return exp

    # ------------------------------------------------------------------
    # cheap whole-file pre-passes
    # ------------------------------------------------------------------

    def _block_kind(self, line: str):
        """Kind of block this line opens: "loop", "switch", or None."""
        text = line.strip()
        if not text:
            return None
        masked = _mask(text)
        if "{" not in masked and masked.endswith(";"):
            # `while (n > 0);` closing a do-block, or a brace-less body on the
            # same line: neither opens a block of its own.
            return None
        # `case 1: while (...) {` opens the loop, not another set of cases.
        masked = re.sub(r"^(?:case\b[^:]*|default\s*):\s*", "", masked, count=1)
        masked = _LOOP_LABEL_RE.sub("", masked, count=1)
        if re.match(r"^(?:for|while)\s*\(", masked):
            return "loop"
        if re.match(r"^do\s*\{", masked) or re.fullmatch(r"do", masked):
            return "loop"
        if re.match(r"^switch\s*\(", masked):
            return "switch"
        return None

    def _field_owner_lines(self, lines) -> set[int]:
        """Indices of block-opening lines whose block keeps values of its own.

        One pass, no lookahead: for a line one level deep, the block that holds
        it is simply the most recent line one level shallower.
        """
        owners: set[int] = set()
        opener_at: dict[int, int] = {}
        for i, (depth, line) in enumerate(lines):
            outer = opener_at.get(depth - 1)
            if outer is not None and outer not in owners and self._is_decl_line(line):
                owners.add(outer)
            opener_at[depth] = i
        return owners

    def _is_decl_line(self, line: str) -> bool:
        """True for `private double balance = 0;` and friends."""
        text = line.strip().rstrip(";").strip()
        if not text or text.endswith(("{", "}")) or text.startswith(("}", "@", "/")):
            return False
        m = _DECL_RE.match(_mask(text))
        if not m or m.group("name") in _KEYWORDS:
            return False
        return self._looks_like_type(m.group("type"))

    # ------------------------------------------------------------------
    # one line -> one sentence
    # ------------------------------------------------------------------

    def _line_sentence(self, line, masked, depth, contexts):
        """Return (sentence_or_None, new_context_or_None)."""
        stripped = line.strip().rstrip(";").strip()
        smasked = _mask(stripped)

        m = re.match(r"^\}?\s*else\s+if\s*\(", smasked)
        if m and smasked.rstrip().endswith(("{", ")")):
            cond = self._inner(stripped, "(", ")")
            return (f"Otherwise, if {self._condition(cond)}, then:", None)
        if re.fullmatch(r"\}?\s*else\s*\{?", stripped):
            return ("Otherwise:", None)
        m = re.match(
            r"^\}?\s*catch\s*\(\s*([\w$.|\s]+?)\s+([\w$]+)\s*\)\s*\{?$", stripped
        )
        if m:
            return (
                f"If {self._caught_phrase(m.group(1))}, do the following "
                f"instead (the problem is called {quote(m.group(2))}):",
                None,
            )
        m = re.fullmatch(r"\}?\s*catch\s*\(([^)]*)\)\s*\{?", smasked)
        if m:
            return (
                f"If {self._caught_phrase(m.group(1))}, do the following "
                "instead:",
                None,
            )
        if re.fullmatch(r"\}?\s*finally\s*\{?", stripped):
            return (
                "Afterwards, whether or not something went wrong, do the following:",
                None,
            )
        # The tail of a do-loop: `} while (c);`, or `while (c);` on its own
        # line under an Allman-style closing brace.
        tail_of_do = bool(re.match(r"^\}\s*while\s*\(", smasked))
        if not tail_of_do and depth in self._do_depths:
            tail_of_do = bool(re.fullmatch(r"while\s*\([^;]*\)\s*;", _mask(line.strip())))
        m = re.match(r"^\}?\s*while\s*\((.*)\)$", smasked) if tail_of_do else None
        if m:
            self._do_depths.discard(depth)
            cond = self._inner(stripped, "(", ")")
            if cond.strip() == "true":
                return (
                    "Repeat all of the steps above forever (a step inside "
                    "must stop it).",
                    None,
                )
            return (
                f"Repeat all of the steps above as long as {self._condition(cond)}.",
                None,
            )

        # Pure structural punctuation carries no meaning of its own.
        if re.fullmatch(r"[{}\[\]();,]+", stripped or line.strip()):
            return (None, None)

        # Annotations ------------------------------------------------------
        if stripped.startswith("@"):
            if stripped == "@Override":
                return (
                    "The next ability is this blueprint's own version, replacing "
                    "the one it inherited.",
                    None,
                )
            return (f"Mark the next item with the special label `{stripped}`.", None)

        # One-line definitions with an inline body, like
        # `public int getX() { return x; }` or `record Point(int x, int y) {}`.
        bi = smasked.find("{")
        if bi > 0 and self._matching_brace(stripped) == len(stripped) - 1:
            head = stripped[:bi].strip()
            body = stripped[bi + 1:-1].strip()
            hm = _mask(head)
            mm = _METHOD_RE.match(hm)
            is_method = bool(
                mm
                and mm.group("name") not in _KEYWORDS
                and mm.group("ret") not in ("new", "return", "record")
                and not re.match(r"^(?:if|for|while|switch|catch|do|else|try)\b", hm)
            )
            cm = _CTOR_RE.match(hm)
            is_ctor = bool(
                cm
                and contexts
                and contexts[-1][0] in ("class", "enum")
                and cm.group("name") == contexts[-1][1]
            )
            if is_method or is_ctor or _RECORD_RE.match(hm):
                head_sentence, _ctx = self._header(head, depth, contexts)
                if body:
                    return (
                        f"{head_sentence} "
                        f"{self._inline_actions(body, depth, contexts)}",
                        None,
                    )
                return (head_sentence, None)

        # Header lines (end with an opening brace).
        if masked.rstrip().rstrip(";").endswith("{"):
            head = line.strip().rstrip(";").strip()
            head = head[:-1].strip() if head.endswith("{") else head
            return self._header(head, depth, contexts)

        return (self._statement(stripped, depth, contexts), None)

    # ------------------------------------------------------------------
    # block headers
    # ------------------------------------------------------------------

    def _header(self, head, depth, contexts):
        """Sentence for a line that opens a `{ ... }` block."""
        masked = _mask(head)

        m = re.match(r"^if\s*\(", masked)
        if m:
            cond = self._inner(head, "(", ")")
            return (f"If {self._condition(cond)}, then:", None)

        m = re.match(r"^for\s*\(", masked)
        if m:
            return (self._for_header(self._inner(head, "(", ")")), None)

        m = re.match(r"^while\s*\(", masked)
        if m:
            cond = self._inner(head, "(", ")")
            if cond.strip() == "true":
                return (
                    "Keep repeating the following forever (a step inside "
                    "must stop it):",
                    None,
                )
            return (
                f"As long as {self._condition(cond)}, keep repeating the following:",
                None,
            )

        if re.fullmatch(r"do", head):
            self._do_depths.add(depth)
            return (
                "Do the following at least once (a check at the end decides "
                "whether to repeat):",
                None,
            )

        # `case A, B -> {` and `default -> {` inside a switch.
        if re.match(r"^(?:case\b|default\b)", masked) and masked.rstrip().endswith("->"):
            left = head[: head.rfind("->")].strip()
            if left == "default":
                return ("If none of the cases above matched, do the following:", None)
            labels = _split_args(left[4:].strip())
            listed = " or ".join(self._operand(l) for l in labels)
            return (f"If it is {listed}, do the following:", None)

        m = re.match(r"^switch\s*\(", masked)
        if m:
            subject = self._inner(head, "(", ")")
            return (
                f"Look at {self._operand(subject)} and jump to whichever case "
                "below matches:",
                None,
            )

        # `return switch (x) {` and `label = switch (x) {`: the cases below
        # each produce an answer.
        m = re.match(r"^return\s+switch\s*\(", masked)
        if m:
            subject = self._inner(head, "(", ")")
            return (
                f"Look at {self._operand(subject)}, find the matching case "
                "below, and hand back its answer:",
                None,
            )
        eq = self._find_assignment(masked)
        if eq != -1 and re.match(r"^switch\s*\(", masked[eq + 1:].lstrip()):
            lhs = head[:eq].strip()
            m2 = re.match(r"^(?:.*[\s.])?([A-Za-z_$][\w$]*)$", lhs)
            target = quote(m2.group(1)) if m2 else f"`{lhs}`"
            subject = self._inner(head[eq:], "(", ")")
            return (
                f"Look at {self._operand(subject)}, find the matching case "
                f"below, and store its answer in {target}:",
                None,
            )

        if re.fullmatch(r"try", masked):
            return (
                "Try the following steps, keeping watch in case something goes wrong:",
                None,
            )
        m = re.match(r"^try\s*\(", masked)
        if m:
            setups = []
            for res in _split_top(self._inner(head, "(", ")"), ";"):
                res = res.strip()
                if not res:
                    continue
                s = self._statement(res, depth, contexts)
                setups.append(s if s.endswith(".") else s + ".")
            opening = " ".join(setups)
            tail = (
                "Then try the following steps, keeping watch in case "
                "something goes wrong (what was opened here is closed "
                "automatically at the end):"
            )
            return ((opening + " " + tail).strip(), None)

        m = _CLASS_RE.match(head)
        if m:
            name, base, impl = m.group(1), m.group(2), m.group(3)
            sentence = (
                f"Define a blueprint called {quote(name)} for making {_plural(name)}"
            )
            if base:
                sentence += f", building on the {quote(base.split('<')[0].strip())} blueprint"
            sentence += "."
            if impl:
                promises = _join_words(
                    [quote(p.split("<")[0].strip()) for p in impl.split(",") if p.strip()]
                )
                sentence += (
                    f" It promises to provide every ability listed in the "
                    f"{promises} contract."
                )
            ending = (
                " Each one keeps track of:"
                if self._body_has_fields
                else " It works like this:"
            )
            return (sentence + ending, ("class", name, depth))

        m = _INTERFACE_RE.match(head)
        if m:
            name = m.group(1)
            return (
                f"Define a contract called {quote(name)}: a list of abilities "
                "that any blueprint following it promises to provide. "
                "The abilities are:",
                ("interface", name, depth),
            )

        m = _ENUM_RE.match(head)
        if m:
            name = m.group(1)
            return (
                f"Define a fixed set of allowed choices called {quote(name)}. "
                "The choices are:",
                ("enum", name, depth),
            )

        m = _RECORD_RE.match(masked)
        if m:
            name = m.group(1)
            plist = self._param_list(self._inner(head, "(", ")"))
            sentence = (
                f"Define a simple blueprint called {quote(name)} for making "
                f"{_plural(name)}"
            )
            sentence += "."
            if plist:
                described = _join_words([f"{quote(n)} ({t})" for n, t in plist])
                sentence += f" Each one keeps track of {described}."
            return (sentence, ("class", name, depth))

        # The main method: where the program starts.
        if re.search(r"\bvoid\s+main\s*\(", masked) and "static" in masked:
            return (
                "This is where the program starts running. When it runs, it "
                "does the following:",
                None,
            )

        # Generic helpers like `public <T> T max(List<T> items)`: drop the
        # leading <...> so the ordinary method matching can see the rest.
        gm = re.match(
            r"^(?:(?:public|private|protected|static|final|abstract|"
            r"synchronized|native|default|strictfp)\s+)*<",
            masked,
        )
        if gm:
            lt = gm.end() - 1
            d = 0
            for i in range(lt, len(masked)):
                if masked[i] == "<":
                    d += 1
                elif masked[i] == ">":
                    d -= 1
                    if d == 0:
                        head = (head[:lt] + head[i + 1:]).strip()
                        masked = _mask(head)
                        break

        inside_type = bool(contexts) and contexts[-1][0] in (
            "class", "interface", "enum",
        )
        type_name = contexts[-1][1] if contexts else ""
        # Only a blueprint coins a noun for the things made from it ("cart");
        # a contract or a set of choices does not.
        owner_noun = (
            _noun(type_name)
            if contexts and contexts[-1][0] == "class" and type_name
            else ""
        )

        # Constructor: same name as the class, no return type.
        m = _CTOR_RE.match(masked)
        if (
            m
            and bool(contexts)
            and contexts[-1][0] in ("class", "enum")
            and m.group("name") == type_name
        ):
            params = self._param_list(self._inner(head, "(", ")"))
            given = (
                f"it is given {_join_words([f'{quote(n)} ({t})' for n, t in params])}, and "
                if params
                else ""
            )
            return (
                f"Whenever a new {_noun(type_name)} is created, {given}"
                "it does the following to set itself up:",
                None,
            )

        # Ordinary method definitions.
        m = _METHOD_RE.match(masked)
        if m and m.group("name") not in _KEYWORDS and m.group("ret") not in (
            "new", "return", "record",
        ):
            return (
                self._method_sentence(
                    m.group("mods"),
                    m.group("ret").strip(),
                    m.group("name"),
                    self._inner(head, "(", ")"),
                    inside_type,
                    bool(m.group("throws")),
                    owner_noun,
                ),
                None,
            )

        # A static { ... } setup block.
        if re.fullmatch(r"static", head):
            return (
                "Before anything else uses this blueprint, do the following "
                "one-time setup:",
                None,
            )

        sentence = self._statement(head, depth, contexts)
        if sentence.startswith("Run this instruction"):
            return (f"Under the instruction `{head}`, do the following:", None)
        return (sentence + " In detail:", None)

    def _method_sentence(
        self, mods, ret, name, params, inside_class, has_throws=False, owner=""
    ):
        param_list = self._param_list(params)
        if inside_class:
            who = f"every {owner}" if owner else "it"
            sentence = f"Give {who} an ability called {quote(name)}."
        else:
            sentence = f"Define a set of instructions called {quote(name)}."
        if param_list:
            described = _join_words([f"{quote(n)} ({t})" for n, t in param_list])
            sentence += f" To use it, you give it {described}."
        else:
            sentence += " It needs nothing to start."
        if ret == "void":
            sentence += " It hands nothing back."
        else:
            sentence += f" When it finishes, it hands back {_type_singular(ret)}."
        if "static" in mods.split():
            sentence += (
                " It belongs to the blueprint itself, not to any one object "
                "made from it."
            )
        if has_throws:
            sentence += (
                " If it runs into a problem it cannot handle, it stops and "
                "reports the problem instead of finishing."
            )
        return sentence + " Here is what it does:"

    def _param_list(self, params: str) -> list[tuple[str, str]]:
        """[(name, plain-English type), ...] for a parameter list."""
        out = []
        for part in _split_args(params):
            part = re.sub(r"^final\s+", "", part.strip())
            part = re.sub(r"@[\w$]+\s+", "", part)
            m = re.match(r"^(.*?)\s*([A-Za-z_$][\w$]*)$", part)
            if m and m.group(1).strip():
                out.append((m.group(2), _type_singular(m.group(1).strip())))
            elif part:
                out.append((part, "a value"))
        return out

    # ------------------------------------------------------------------
    # for-loop headers
    # ------------------------------------------------------------------

    def _for_header(self, inner: str) -> str:
        masked = _mask(inner)

        # Enhanced for: for (String name : names)
        colon = _find_top(masked, ":")
        if colon != -1 and _find_top(masked, ";") == -1:
            left = inner[:colon].strip()
            coll = inner[colon + 1:].strip()
            m = re.match(r"^(.*?)\s*([A-Za-z_$][\w$]*)$", left)
            if m and m.group(1).strip():
                item, item_type = m.group(2), m.group(1).strip()
                what = (
                    quote(coll)
                    if _IDENT_RE.fullmatch(coll)
                    else self._operand(coll)
                )
                return (
                    f"Go through {what} one item at a time; call each one "
                    f"{quote(item)} ({_type_singular(item_type)}) and do the "
                    "following:"
                )

        parts = [p.strip() for p in _split_top(inner, ";")]
        if len(parts) == 3:
            init, cond, update = parts
            m_init = re.match(
                r"^(?:(?:int|long|short|byte|var)\s+)?([\w$]+)\s*=\s*(.+)$", init
            )
            if m_init:
                var, start = m_init.group(1), m_init.group(2).strip()
                m_dcond = re.match(rf"^{re.escape(var)}\s*(>=|>)\s*(.+)$", cond)
                m_down = re.fullmatch(
                    rf"(?:{re.escape(var)}--|--{re.escape(var)}|{re.escape(var)}-=1)",
                    update.replace(" ", ""),
                )
                if m_dcond and m_down:
                    limit = m_dcond.group(2).strip()
                    lower = (
                        f"down to {self._operand(limit)}"
                        if m_dcond.group(1) == ">="
                        else f"down to just above {self._operand(limit)}"
                    )
                    return (
                        f"Counting {quote(var)} backwards from "
                        f"{self._operand(start)} {lower}, repeat the following:"
                    )
                m_cond = re.match(rf"^{re.escape(var)}\s*(<=|<)\s*(.+)$", cond)
                m_up = re.fullmatch(
                    rf"(?:{re.escape(var)}\+\+|\+\+{re.escape(var)}|{re.escape(var)}\+=1)",
                    update.replace(" ", ""),
                )
                if m_cond and m_up:
                    limit = m_cond.group(2).strip()
                    op = m_cond.group(1)
                    m_len = re.fullmatch(
                        r"([\w$][\w$.]*)\.(?:length|size\(\))", limit
                    )
                    if start == "0" and m_len and op == "<":
                        return (
                            f"Go through {quote(m_len.group(1))} one position "
                            f"at a time (counting positions with {quote(var)}, "
                            "starting at 0) and do the following:"
                        )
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
                        f"Counting {quote(var)} from {self._operand(start)} "
                        f"{upper}, repeat the following:"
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

    def _statement(self, line: str, depth: int = 0, contexts=None) -> str:
        contexts = contexts or []
        line = line.strip().rstrip(";").strip()
        if not line:
            return ""
        masked = _mask(line)

        # package / import ---------------------------------------------
        m = re.match(r"^package\s+([\w$.]+)$", line)
        if m:
            return (
                f"This file belongs to a group of program files (a package) "
                f"called {quote(m.group(1))}."
            )
        m = re.match(r"^import\s+(static\s+)?([\w$.]+)\.\*$", line)
        if m:
            return (
                f"Bring in all the ready-made tools from the {quote(m.group(2))} "
                "toolbox so this file can use them."
            )
        m = re.match(r"^import\s+(static\s+)?([\w$.]+)\.([\w$]+)$", line)
        if m:
            where = m.group(2)
            source = (
                "Java's built-in toolbox"
                if where.startswith(("java", "javax"))
                else f"the {quote(where)} package"
            )
            return (
                f"Bring in a ready-made tool called {quote(m.group(3))} from "
                f"{source} so this file can use it."
            )

        # flow control ----------------------------------------------------
        if line == "break":
            leaving = getattr(self, "_break_context", None)
            if leaving == "switch":
                return "Stop here and leave this set of cases."
            if leaving == "loop":
                return (
                    "Stop repeating right here and move on to whatever comes "
                    "after this repeating block."
                )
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
            if self._is_boolean_expr(_mask(value)):
                return (
                    f"Hand back true if {self._condition(value)}, and false "
                    "otherwise."
                )
            return f"Hand back {self._value(value)} as the answer."
        m = re.match(r"^throw\s+(.+)$", masked)
        if m:
            value = line[m.start(1):].strip()
            m_err = re.match(r"^new\s+[\w$.]*(?:Exception|Error)\s*\((.*)\)$", _mask(value))
            if m_err:
                msg = self._inner(value, "(", ")")
                if msg.strip():
                    return (
                        "Stop everything here and report a problem, saying: "
                        f"{self._value(msg)}."
                    )
                return "Stop everything here and report a problem."
            return f"Stop everything here and report a problem: {self._value(value)}."
        m = re.match(r"^System\.exit\s*\(", masked)
        if m:
            return "Stop the entire program right here."
        m = re.match(r"^yield\s+(.+)$", masked)
        if m:
            value = line[m.start(1):].strip()
            return f"The answer for this case is {self._value(value)}."

        # printing ----------------------------------------------------------
        m = re.match(r"^System\.(?:out|err)\.(println|print|printf)\s*\(", masked)
        if m:
            kind = m.group(1)
            args = self._inner(line, "(", ")")
            if kind == "printf":
                parts = _split_args(args)
                if parts:
                    pieces = self._describe_format(parts[0], parts[1:])
                    if pieces and len(pieces) == 1:
                        return f"Display {pieces[0]} on the screen."
                    if pieces:
                        return (
                            f"Join together {_join_words(pieces)} into one "
                            "message, and display it on the screen."
                        )
                fmt = self._value(parts[0]) if parts else "nothing"
                rest = _join_words([self._value(a) for a in parts[1:]])
                if rest:
                    return (
                        f"Display {fmt} on the screen, filling its % slots "
                        f"with {rest}."
                    )
                return f"Display {fmt} on the screen."
            if not args.strip():
                return "Display a blank line on the screen."
            arg_list = _split_args(args)
            tail = (
                " (without moving to the next line afterwards)"
                if kind == "print"
                else ""
            )
            if len(arg_list) == 1:
                only = arg_list[0]
                plus_parts = [p.strip() for p in _split_top(only, "+") if p.strip()]
                if len(plus_parts) > 1 and any(p[:1] == '"' for p in plus_parts):
                    described = _join_words([self._value(p) for p in plus_parts])
                    return (
                        f"Join together {described} into one message, and "
                        f"display it on the screen{tail}."
                    )
            described = _join_words([self._value(a) for a in arg_list])
            return f"Display {described} on the screen{tail}."

        # switch labels ------------------------------------------------
        if re.match(r"^(?:case\b|default\b)", masked):
            arrow = _find_top(masked, "->")
            if arrow != -1:
                left = line[:arrow].strip()
                body = line[arrow + 2:].strip()
                if left == "default":
                    intro = "If none of the cases above matched"
                else:
                    labels = _split_args(left[4:].strip())
                    listed = " or ".join(self._operand(l) for l in labels)
                    intro = f"If it is {listed}"
                action = self._statement(body, depth, contexts) if body else ""
                if not action or action.startswith("Run this instruction"):
                    return f"{intro}, the answer is {self._value(body)}."
                return f"{intro}: {action[0].lower() + action[1:]}"
            m2 = re.match(r"^case\s+([^:]+):(.*)$", masked)
            if m2:
                # Collect stacked labels like `case 2: case 3:` as one choice.
                values = [line[m2.start(1):m2.end(1)].strip()]
                rest = line[m2.start(2):].strip()
                while True:
                    rm = re.match(r"^case\s+([^:]+):(.*)$", _mask(rest))
                    if not rm:
                        break
                    values.append(rest[rm.start(1):rm.end(1)].strip())
                    rest = rest[rm.start(2):].strip()
                listed = " or ".join(self._operand(v) for v in values)
                intro = f"If it is {listed}"
                if rest:
                    return f"{intro}: {self._inline_actions(rest, depth, contexts)}"
                return intro + ":"
            m2 = re.match(r"^case\s+(.+?)$", masked)
            if m2:
                value = line[m2.start(1):].rstrip(":").strip()
                return f"If it is {self._operand(value)}:"
            m2 = re.match(r"^default\s*:(.*)$", masked)
            if m2:
                rest = line[m2.start(1):].strip()
                if rest:
                    return (
                        "If none of the cases above matched: "
                        f"{self._inline_actions(rest, depth, contexts)}"
                    )
                return "If none of the cases above matched:"
            if line.rstrip(":").strip() == "default":
                return "If none of the cases above matched:"

        # enum options -------------------------------------------------
        if contexts and contexts[-1][0] == "enum" and depth == contexts[-1][2] + 1:
            entry_re = r"[A-Z_][\w$]*(?:\s*\([^()]*(?:\([^()]*\)[^()]*)*\))?"
            if re.fullmatch(rf"{entry_re}(?:\s*,\s*{entry_re})*\s*,?", masked):
                names = []
                for part in _split_top(line.rstrip(","), ","):
                    part = part.strip()
                    pm = re.match(r"^([A-Z_][\w$]*)\s*\((.*)\)$", _mask(part))
                    if pm:
                        args = self._inner(part, "(", ")")
                        described = _join_words(
                            [self._value(a) for a in _split_args(args)]
                        )
                        names.append(
                            f"{quote(pm.group(1))} (set up with {described})"
                            if described
                            else quote(pm.group(1))
                        )
                    else:
                        names.append(quote(part))
                return (
                    f"One of the choices: {names[0]}."
                    if len(names) == 1
                    else f"The choices include {_join_words(names)}."
                )

        # a promised ability: an interface member, or a body-less `abstract`
        # method inside an abstract class ---------------------------------
        if contexts and depth == contexts[-1][2] + 1 and (
            contexts[-1][0] == "interface" or "abstract" in masked.split()
        ):
            m = _METHOD_RE.match(masked)
            if (
                m
                and m.group("name") not in _KEYWORDS
                and (
                    contexts[-1][0] == "interface"
                    or "abstract" in m.group("mods").split()
                )
            ):
                params = self._param_list(self._inner(line, "(", ")"))
                given = (
                    f", given {_join_words([f'{quote(n)} ({t})' for n, t in params])}"
                    if params
                    else ""
                )
                gives = (
                    "gives nothing back"
                    if m.group("ret").strip() == "void"
                    else f"hands back {_type_singular(m.group('ret').strip())}"
                )
                promise = (
                    ""
                    if contexts[-1][0] == "interface"
                    else " Every blueprint built on this one must supply it."
                )
                return (
                    f"An ability called {quote(m.group('name'))}{given}, "
                    f"which {gives}.{promise}"
                )

        # typed declarations (locals and fields) ------------------------
        m = _DECL_RE.match(masked)
        if m and self._looks_like_type(m.group("type")):
            name = m.group("name")
            if name not in _KEYWORDS:
                mods = m.group("mods").split()
                value = (
                    line[m.start("value"):].strip()
                    if m.group("value") is not None
                    else None
                )
                type_text = m.group("type").strip()
                is_field = bool(
                    contexts
                    and contexts[-1][0] in ("class", "interface", "enum")
                    and depth == contexts[-1][2] + 1
                )
                if is_field:
                    return self._field_sentence(mods, type_text, name, value)
                return self._declaration_sentence(type_text, name, value)

        # ++ / -- ------------------------------------------------------
        m = re.fullmatch(r"([\w$][\w$.]*)\s*\+\+|\+\+\s*([\w$][\w$.]*)", line)
        if m:
            return f"Increase {self._target(m.group(1) or m.group(2))} by 1."
        m = re.fullmatch(r"([\w$][\w$.]*)\s*--|--\s*([\w$][\w$.]*)", line)
        if m:
            return f"Decrease {self._target(m.group(1) or m.group(2))} by 1."

        # compound assignment -------------------------------------------
        m = re.match(r"^([\w$][\w$.\[\]\x00'\"]*)\s*([+\-*/%])=\s*(.+)$", masked)
        if m and "==" not in masked:
            target = line[m.start(1):m.end(1)]
            value = line[m.start(3):].strip()
            verb = {
                "+": "Increase {t} by {v}.",
                "-": "Decrease {t} by {v}.",
                "*": "Multiply {t} by {v}.",
                "/": "Divide {t} by {v}.",
                "%": "Replace {t} with the remainder of dividing it by {v}.",
            }[m.group(2)]
            return verb.format(t=self._target(target), v=self._value(value))

        # plain assignment ----------------------------------------------
        eq = self._find_assignment(masked)
        if eq != -1:
            target = line[:eq].strip()
            value = line[eq + 1:].strip()
            if re.fullmatch(r"[\w$][\w$.\[\]\x00'\"]*", _mask(target)):
                read = self._scanner_read(value)
                if read:
                    return (
                        f"Ask the person at the keyboard to type {read}, and "
                        f"store it in {self._target(target)}."
                    )
                m_grow = re.match(
                    rf"^{re.escape(target)}\s*([+\-*/])\s*(.+)$", _mask(value)
                )
                if m_grow:
                    extra = value[m_grow.start(2):].strip()
                    op = m_grow.group(1)
                    # `total = total - discount + shipping` is NOT "decrease
                    # total by (discount plus shipping)" — only take the
                    # shortcut when regrouping cannot change the arithmetic.
                    # Times and divided-by bind tighter still, so they may only
                    # fold in a single value: `total * a + b`, `total / a / b`.
                    if op in "*/":
                        safe = not _any_top_arith(_mask(extra))
                    elif op == "+":
                        safe = True
                    else:
                        safe = not _addsub_positions(_mask(extra))
                    if safe:
                        verb = {
                            "+": "Increase",
                            "-": "Decrease",
                            "*": "Multiply",
                            "/": "Divide",
                        }[op]
                        return (
                            f"{verb} {self._target(target)} by "
                            f"{self._value(extra)}."
                        )
                m_this = re.match(r"^this\.([\w$]+)$", target)
                if m_this:
                    return (
                        f"Store {self._value(value)} inside this object, calling "
                        f"it its {quote(m_this.group(1))}."
                    )
                m_prop = re.match(r"^([\w$][\w$.]*)\.([\w$]+)$", target)
                if m_prop:
                    return (
                        f"Change the {quote(m_prop.group(2))} of "
                        f"{quote(m_prop.group(1))} to {self._value(value)}."
                    )
                m_grid = re.match(
                    r"^([\w$]+)((?:\[[^\[\]]+\])+)$", _mask(target)
                )
                if m_grid:
                    indices = re.findall(
                        r"\[([^\[\]]+)\]", target[m_grid.start(2):m_grid.end(2)]
                    )
                    if len(indices) == 2:
                        return (
                            f"Replace the item in row {self._operand(indices[0])}, "
                            f"column {self._operand(indices[1])} of "
                            f"{quote(m_grid.group(1))} with {self._value(value)} "
                            "(rows and columns start at 0)."
                        )
                m_pos = re.match(r"^([\w$]+)\[(.+)\]$", _mask(target))
                if m_pos:
                    pos = target[m_pos.start(2):m_pos.end(2)]
                    return (
                        f"Replace the item at position {self._operand(pos)} in "
                        f"{quote(m_pos.group(1))} with {self._value(value)} "
                        "(positions start at 0)."
                    )
                return f"Change {quote(target)} to {self._value(value)}."

        # well-known list / lookup-table actions --------------------------
        m = re.match(r"^([\w$][\w$.]*)\.add\s*\(", masked)
        if m and masked.endswith(")"):
            args = self._inner(line, "(", ")")
            parts = _split_args(args)
            # List.add(where, what) inserts rather than appends. Only treat it
            # that way when the first value could be a position (not text).
            if len(parts) == 2 and '"' not in _mask(parts[0]):
                return (
                    f"Insert {self._value(parts[1])} into the list "
                    f"{quote(m.group(1))} at position {self._operand(parts[0])} "
                    "(positions start at 0), pushing the later items along."
                )
            described = _join_words([self._value(a) for a in parts])
            return f"Add {described} to the end of the list {quote(m.group(1))}."
        m = re.match(r"^([\w$][\w$.]*)\.put\s*\(", masked)
        if m and masked.endswith(")"):
            args = _split_args(self._inner(line, "(", ")"))
            if len(args) == 2:
                return (
                    f"In the lookup table {quote(m.group(1))}, make "
                    f"{self._value(args[0])} point to {self._value(args[1])}."
                )
        m = re.match(r"^([\w$][\w$.]*)\.remove\s*\(", masked)
        if m and masked.endswith(")"):
            args = self._inner(line, "(", ")")
            return f"Remove {self._value(args)} from {quote(m.group(1))}."
        m = re.fullmatch(r"([\w$][\w$.]*)\.clear\s*\(\s*\)", masked)
        if m:
            return f"Empty out {quote(m.group(1))} so it holds nothing."
        m = re.fullmatch(r"([\w$][\w$.]*)\.close\s*\(\s*\)", masked)
        if m:
            return f"Close {quote(m.group(1))} now that it is no longer needed."

        # a one-line enum: enum Mood { HAPPY, SAD, UNKNOWN } ----------------
        m = re.match(
            r"^(?:(?:public|private|protected|static|final)\s+)*enum\s+"
            r"([\w$]+)\s*\{([^{}]*)\}$",
            masked,
        )
        if m:
            choices = [quote(c.strip()) for c in m.group(2).split(",") if c.strip()]
            if len(choices) > 1:
                listed = ", ".join(choices[:-1]) + " or " + choices[-1]
            else:
                listed = choices[0] if choices else "nothing"
            return (
                f"Define a fixed set of allowed choices called "
                f"{quote(m.group(1))} — each one must be {listed}."
            )

        # a brace-less or one-line for loop ----------------------------------
        m = re.match(r"^for\s*\(", masked)
        if m:
            close = self._matching_paren(line)
            inner_text = self._inner(line, "(", ")")
            rest = line[close + 1:].strip() if close != -1 else ""
            header = self._for_header(inner_text)
            if not rest:
                return header
            body = self._inline_actions(rest, depth, contexts)
            return f"{header} {body}"

        # a brace-less or one-line while loop -------------------------------
        m = re.match(r"^while\s*\(", masked)
        if m:
            close = self._matching_paren(line)
            cond = self._inner(line, "(", ")")
            rest = line[close + 1:].strip() if close != -1 else ""
            if cond.strip() == "true":
                header = (
                    "Keep repeating the following forever (a step inside "
                    "must stop it):"
                )
            else:
                header = (
                    f"As long as {self._condition(cond)}, keep repeating the "
                    "following:"
                )
            if not rest:
                return header
            return f"{header} {self._inline_actions(rest, depth, contexts)}"

        # a one-line do { ... } while (...) loop ------------------------------
        if re.match(r"^do\b", masked):
            close = self._matching_brace(line)
            tail = line[close + 1:].strip() if close != -1 else ""
            wm = re.match(r"^while\s*\(.*\)$", _mask(tail))
            if close != -1 and wm:
                body = line[_mask(line).find("{"):close + 1]
                cond = self._inner(tail, "(", ")")
                actions = self._inline_actions(body, depth, contexts)
                if cond.strip() == "true":
                    return (
                        "Keep repeating the following forever (a step inside "
                        f"must stop it): {actions}"
                    )
                return (
                    "Do the following at least once, and then keep repeating "
                    f"it as long as {self._condition(cond)}: {actions}"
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
                    f"{self._inline_actions(then_part, depth, contexts)}"
                )
                if else_part is not None:
                    sentence = sentence.rstrip(".") + (
                        ". Otherwise, "
                        f"{self._inline_actions(else_part, depth, contexts)}"
                    )
                return sentence
            return f"If {self._condition(cond)}, then:"
        m = re.match(r"^else\s+(.+)$", masked)
        if m:
            rest = line[m.start(1):].strip()
            inner = self._statement(rest, depth, contexts)
            inner = inner[0].lower() + inner[1:] if inner else f"do `{rest}`"
            return f"Otherwise, {inner}"

        # bare calls ---------------------------------------------------------
        m = re.fullmatch(r"([\w$]+)\s*\((.*)\)", masked)
        if m and m.group(1) not in _KEYWORDS:
            args = self._inner(line, "(", ")")
            return (
                f"Run the set of instructions called {quote(m.group(1))}"
                f"{self._giving(args)}."
            )
        m = re.fullmatch(r"(this|super)\s*\((.*)\)", masked)
        if m:
            args = self._inner(line, "(", ")")
            if m.group(1) == "super":
                return (
                    "First run the setup steps of the blueprint this one "
                    f"builds on{self._giving(args)}."
                )
            return f"First run this blueprint's own setup steps{self._giving(args)}."
        m = re.fullmatch(r"([\w$][\w$.]*)\.([\w$]+)\s*\((.*)\)", masked)
        if m:
            obj, method = m.group(1), m.group(2)
            if self._matching_paren(line) == len(line) - 1:
                args = self._inner(line, "(", ")")
                if method == "forEach":
                    fe = self._foreach_sentence(obj, args, depth, contexts)
                    if fe:
                        return fe
                return (
                    f"Use the {quote(method)} ability of {self._target(obj)[0].lower() + self._target(obj)[1:]}"
                    f"{self._giving(args)}."
                )
            # A chain like `sb.append("a").append("b")` or a stream recipe:
            # never silently drop the later steps.
            chain = self._chain_parts(line)
            if chain:
                base, calls = chain
                if len(calls) > 1 and all(n == "append" for n, _ in calls):
                    added = ", then ".join(
                        self._value(a.strip()) for _, a in calls
                    )
                    return (
                        f"Add {added} onto the end of the text being built "
                        f"in {quote(base)}."
                    )
                steps = ", then ".join(f"`{n}({a.strip()})`" for n, a in calls)
                return (
                    f"Starting from {quote(base)}, run these steps one "
                    f"after another: {steps}."
                )

        return f"Run this instruction: `{line}`."

    # ------------------------------------------------------------------
    # inline bodies: `{ a; b; }` on one line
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

    def _inline_actions(self, block: str, depth: int, contexts) -> str:
        """Describe one or more `;`-separated statements as running prose."""
        block = block.strip()
        if _mask(block).startswith("{") and self._matching_brace(block) == len(block) - 1:
            block = block[1:-1].strip()
        pieces = []
        for part in _split_top(block, ";"):
            part = part.strip()
            if not part:
                continue
            s = self._statement(part, depth, contexts)
            if s:
                pieces.append(s.rstrip(".").strip())
        if not pieces:
            return f"do `{block}`"
        text = "; after that, ".join(
            p[0].lower() + p[1:] if p else p for p in pieces
        )
        return text + "."

    # ------------------------------------------------------------------
    # chained calls: `base.m1(a).m2(b)...`
    # ------------------------------------------------------------------

    def _chain_parts(self, expr):
        """Parse `base.m1(a).m2(b)` into (base, [(name, args), ...]).

        Returns None when the expression is not a plain chain of calls."""
        masked = _mask(expr)
        m = re.match(r"^([\w$][\w$.]*)\.([\w$]+)\s*\(", masked)
        if not m:
            return None
        base = m.group(1)
        name = m.group(2)
        calls = []
        i = m.end() - 1  # at the '('
        while True:
            d = 0
            close = -1
            for j in range(i, len(masked)):
                if masked[j] == "(":
                    d += 1
                elif masked[j] == ")":
                    d -= 1
                    if d == 0:
                        close = j
                        break
            if close == -1:
                return None
            calls.append((name, expr[i + 1:close]))
            rest = masked[close + 1:]
            if not rest.strip():
                break
            m2 = re.match(r"^\s*\.\s*([\w$]+)\s*\(", rest)
            if not m2:
                return None
            name = m2.group(1)
            i = close + 1 + m2.end() - 1
        return base, calls

    def _foreach_sentence(self, obj, args, depth, contexts):
        """`names.forEach(n -> ...)` -> a go-through-each-item sentence."""
        marg = _mask(args)
        arrow = _find_top(marg, "->")
        if arrow == -1:
            return None
        pname = args[:arrow].strip()
        if pname.startswith("(") and pname.endswith(")"):
            pname = pname[1:-1].strip()
        bits = pname.split()
        pname = bits[-1] if bits else pname
        body = args[arrow + 2:].strip()
        if not pname or not _IDENT_RE.fullmatch(pname) or body.startswith("{"):
            return None
        action = self._statement(body, depth, contexts)
        if not action or action.startswith("Run this instruction"):
            return None
        return (
            f"Go through {quote(obj)} one item at a time; call each one "
            f"{quote(pname)} and do the following: "
            + action[0].lower() + action[1:]
        )

    # ------------------------------------------------------------------
    # declarations and fields
    # ------------------------------------------------------------------

    def _looks_like_type(self, type_text: str) -> bool:
        base, _args, _dims = _parse_type(type_text)
        if base in _KEYWORDS and base not in (
            "int", "long", "short", "byte", "double", "float", "boolean",
            "char", "var",
        ):
            return False
        return (
            base in _WHOLE_TYPES
            or base in _DECIMAL_TYPES
            or base in _TEXT_TYPES
            or base in _BOOL_TYPES
            or base in _CHAR_TYPES
            or base == "var"
            or (bool(base) and base[0].isupper())
        )

    def _declaration_sentence(self, type_text, name, value):
        type_s = _type_singular(type_text)
        named, reshaped = _named(type_s, name)
        if value is None:
            return f"Set aside {named}; it has nothing in it yet."
        vmask = _mask(value)

        # new Scanner(System.in): get ready to read the keyboard
        if re.fullmatch(r"new\s+Scanner\s*\(\s*System\.in\s*\)", vmask):
            return (
                "Get ready to read what the person types at the keyboard, "
                f"calling this reader {quote(name)}."
            )

        # keyboard input
        read = self._scanner_read(value)
        if read:
            return (
                f"Ask the person at the keyboard to type {read}, and store it "
                f"in a value called {quote(name)}."
            )

        # new ArrayList<>() / new HashMap<>()
        m = re.match(r"^new\s+([\w$]+)\s*(?:<[^(]*>)?\s*\((.*)\)$", vmask)
        if m:
            cls = m.group(1)
            args = self._inner(value, "(", ")")
            if cls in ("StringBuilder", "StringBuffer") and not args.strip():
                return (
                    "Get ready to build up some text bit by bit, "
                    f"calling it {quote(name)}."
                )
            if cls in _LIST_TYPES and not args.strip():
                base, gen, _dims = _parse_type(type_text)
                holds = f" It will hold {_type_plural(gen[0])}." if gen else ""
                return f"Create an empty list called {quote(name)}.{holds}"
            if cls in _MAP_TYPES and not args.strip():
                base, gen, _dims = _parse_type(type_text)
                holds = (
                    f" In it, each of the {_type_plural(gen[0])} will point to "
                    f"one of the {_type_plural(gen[1])}."
                    if len(gen) == 2
                    else ""
                )
                return (
                    f"Create an empty lookup table called {quote(name)}.{holds}"
                )
            return (
                f"Using the {quote(cls)} blueprint, create a brand-new "
                f"{_noun(cls)}{self._giving(args)}, and call it {quote(name)}."
            )

        return (
            f"Create {named}{',' if reshaped else ''} and set it to "
            f"{self._value(value)}."
        )

    def _field_sentence(self, mods, type_text, name, value):
        type_s = _type_singular(type_text)
        named, _reshaped = _named(type_s, name)
        static = "static" in mods
        final = "final" in mods
        if static:
            sentence = (
                f"The blueprint itself keeps {named} "
                "(one shared copy for everything made from it)"
            )
        else:
            sentence = f"Each one keeps {named}"
        if value is not None:
            sentence += f", starting as {self._value(value)}"
        sentence += "."
        if final:
            sentence += " Once set, it never changes."
        if "private" in mods:
            sentence += " Only this blueprint can see it."
        elif "public" in mods:
            sentence += " Anything in the program can see it."
        elif "protected" in mods:
            sentence += " Only this blueprint, and blueprints built on it, can see it."
        return sentence

    def _scanner_read(self, value: str):
        """If value reads from a Scanner, say what kind of thing is typed."""
        m = re.fullmatch(r"([\w$][\w$.]*)\.(\w+)\s*\(\s*\)", _mask(value))
        if m and m.group(2) in _SCANNER_READS:
            return _SCANNER_READS[m.group(2)]
        return None

    # ------------------------------------------------------------------
    # expressions -> phrases
    # ------------------------------------------------------------------

    _value_depth = 0  # recursion depth of _value, to cap pathological nesting
    _do_depths: set = set()  # replaced with a fresh set on every translate()

    def _value(self, expr: str) -> str:
        """Describe an expression that produces a value."""
        # Past a handful of layers, quote verbatim: vague is acceptable, and
        # the cap keeps absurdly nested code from re-scanning the whole
        # remainder once per layer.
        if self._value_depth > 6:
            expr = (expr or "").strip().rstrip(";").strip()
            return f"`{expr}`" if expr else "nothing"
        self._value_depth += 1
        try:
            return self._value_described(expr)
        finally:
            self._value_depth -= 1

    def _value_described(self, expr: str) -> str:
        expr = expr.strip().rstrip(";").strip()
        if not expr:
            return "nothing"

        # `(a + b)` — brackets that only group. Peel a few layers off (a cap,
        # so a line of three thousand brackets cannot turn this into a crawl).
        expr = self._unwrap_parens(expr)
        masked = _mask(expr)

        if expr == "null":
            return "nothing"
        if expr in ("true", "false"):
            return expr
        if _NUMBER_RE.fullmatch(expr):
            return expr.rstrip("LlFfDd")
        if (
            len(expr) >= 2
            and expr[0] == '"'
            and expr[-1] == '"'
            and _STRING_RE.fullmatch(expr)
        ):
            content = expr[1:-1]
            return f'the text "{content}"' if content else "an empty piece of text"
        if (
            len(expr) >= 3
            and expr[0] == "'"
            and expr[-1] == "'"
            and _STRING_RE.fullmatch(expr)
        ):
            return f'the single character "{expr[1:-1]}"'

        # {1, 2, 3} — a list spelled out in the code
        if (
            masked.startswith("{")
            and masked.endswith("}")
            and self._matching_brace(expr) == len(expr) - 1
        ):
            items = _split_args(expr[1:-1])
            if not items:
                return "an empty list"
            if len(items) <= 8:
                return "a list holding " + _join_words(
                    [self._value(i) for i in items]
                )
            return f"a list of {len(items)} values spelled out in the code"
        m = re.match(r"^new\s+([\w$.]+)\s*\[\s*\]\s*\{(.*)\}$", masked)
        if m:
            inner = expr[expr.find("{") + 1: expr.rfind("}")]
            items = _split_args(inner)
            if not items:
                return "an empty list"
            return (
                f"a list of {_type_plural(m.group(1))} holding "
                + _join_words([self._value(i) for i in items])
            )

        # (int) x style casts — only when the cast covers one simple value,
        # so we never mis-describe what the cast applies to.
        m = re.match(r"^\((int|long|short|byte|double|float|char|boolean)\)\s*(.+)$", masked)
        if m:
            rest = expr[m.start(2):].strip()
            if re.fullmatch(r"[\w$.]+", _mask(rest)):
                return (
                    f"{self._value(rest)} (converted into "
                    f"{_type_singular(m.group(1))})"
                )

        # lambda expressions: name -> body   /   (a, b) -> body
        arrow = _find_top(masked, "->")
        if arrow != -1:
            params = expr[:arrow].strip()
            body = expr[arrow + 2:].strip()
            if params.startswith("(") and params.endswith(")"):
                params = params[1:-1]
            names = []
            for p in _split_args(params):
                bits = p.split()
                names.append(bits[-1] if bits else p)
            given = (
                f"given {_join_words([quote(n) for n in names])}, "
                if names
                else "when used, "
            )
            if body.startswith("{"):
                return (
                    f"a small set of instructions kept for later: {given}it "
                    f"runs the steps `{body}`"
                )
            return (
                f"a small set of instructions kept for later: {given}it "
                f"hands back {self._value(body)}"
            )

        # new Something(...)
        m = re.match(r"^new\s+([\w$.]+)\s*(?:<[^(]*>)?\s*\((.*)\)$", masked)
        if m:
            cls = m.group(1)
            args = self._inner(expr, "(", ")")
            if cls in _LIST_TYPES and not args.strip():
                return "an empty list"
            if cls in _MAP_TYPES and not args.strip():
                return "an empty lookup table"
            return (
                f"a brand-new {_noun(cls)} made from the {quote(cls)} blueprint"
                f"{self._giving(args, parenthetical=True)}"
            )
        m = re.match(r"^new\s+([\w$.]+)\s*((?:\[[^\]]*\])+)$", masked)
        if m:
            dims = re.findall(r"\[([^\]]*)\]", expr[m.start(2):m.end(2)])
            if len(dims) == 2 and all(d.strip() for d in dims):
                return (
                    f"a new {dims[0].strip()}-by-{dims[1].strip()} grid "
                    f"(rows and columns) of {_type_plural(m.group(1))}"
                )
            size = dims[0].strip() if dims else ""
            return (
                f"a new list with room for {self._operand(size)} "
                f"{_type_plural(m.group(1))}"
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

        # a chain like `names.stream().map(...).collect(...)`: never let a
        # single-call pattern below silently swallow the later steps.
        if re.fullmatch(r"[\w$][\w$.]*\.[\w$]+\(.*\)", masked):
            chain = self._chain_parts(expr)
            if chain and len(chain[1]) > 1:
                base, calls = chain
                steps = ", then ".join(f"`{n}({a.strip()})`" for n, a in calls)
                return (
                    f"the result of taking {self._operand(base)} and running "
                    f"these steps on it, one after another: {steps}"
                )

        # sizes and lengths
        m = re.fullmatch(r"([\w$][\w$.]*)\.size\(\)", masked)
        if m:
            return f"the number of items in {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$][\w$.]*)\.length\(\)", masked)
        if m:
            return f"the number of characters in the text {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$][\w$.]*)\.length", expr)
        if m:
            return f"the number of items in the list {quote(m.group(1))}"

        # turning text into numbers and back
        m = re.fullmatch(r"Integer\.parseInt\((.+)\)", masked)
        if m:
            arg = expr[m.start(1):expr.rfind(")")]
            return f"{self._value(arg)}, read as a whole number"
        m = re.fullmatch(r"Double\.parseDouble\((.+)\)", masked)
        if m:
            arg = expr[m.start(1):expr.rfind(")")]
            return f"{self._value(arg)}, read as a number with decimals"
        m = re.fullmatch(r"String\.valueOf\((.+)\)", masked)
        if m:
            arg = expr[m.start(1):expr.rfind(")")]
            return f"{self._value(arg)}, turned into text"
        m = re.fullmatch(r"([\w$][\w$.]*)\.toString\(\s*\)", masked)
        if m:
            return f"the value of {quote(m.group(1))}, turned into text"

        # String.format("...", a, b): a fill-in-the-blanks message
        m = re.fullmatch(r"String\.format\((.+)\)", masked)
        if m:
            parts = _split_args(self._inner(expr, "(", ")"))
            if len(parts) > 1:
                pieces = self._describe_format(parts[0], parts[1:])
                if pieces and len(pieces) == 1:
                    return pieces[0]
                if pieces:
                    return (
                        "a message made by joining together "
                        + _join_words(pieces)
                    )
            if parts:
                fmt = self._value(parts[0])
                rest = _join_words([self._value(a) for a in parts[1:]])
                if rest:
                    return f"{fmt}, with its % slots filled in with {rest}"
                return fmt

        # ready-made lists: List.of(...), Arrays.asList(...)
        m = re.fullmatch(r"(?:List\.of|Arrays\.asList|Set\.of)\((.*)\)", masked)
        if m:
            items = _split_args(self._inner(expr, "(", ")"))
            if not items:
                return "an empty list"
            return "a list holding " + _join_words(
                [self._value(i) for i in items]
            )
        if re.fullmatch(r"Map\.of\(\s*\)", masked):
            return "an empty lookup table"

        # a few friendly Math helpers
        m = re.fullmatch(r"Math\.(\w+)\((.+)\)", masked)
        if m:
            inner = expr[m.start(2):expr.rfind(")")]
            args = _split_args(inner)
            word = {
                "sqrt": "the square root of {0}",
                "abs": "{0}, made positive if it was negative",
                "max": "the larger of {0} and {1}",
                "min": "the smaller of {0} and {1}",
                "round": "{0}, rounded to the nearest whole number",
                "pow": "{0} raised to the power of {1}",
            }.get(m.group(1))
            if word:
                try:
                    return word.format(*[self._value(a) for a in args])
                except (IndexError, KeyError):
                    pass

        # keyboard input used directly as a value
        read = self._scanner_read(expr)
        if read:
            return f"whatever the person at the keyboard types next ({read})"

        # joining text with +
        plus_parts = _split_top(expr, "+") if "+" in masked else [expr]
        plus_parts = [p for p in plus_parts if p.strip()]
        if len(plus_parts) > 1 and any(p.strip()[:1] == '"' for p in plus_parts):
            return (
                _join_words([self._value(p.strip()) for p in plus_parts])
                + ", all joined together into one piece of text"
            )

        # a true/false test used as a value: `a > b`, `x != null && ok`
        if self._is_boolean_expr(masked):
            return f"true if {self._condition(expr)}, otherwise false"

        # simple arithmetic with one kind of operator
        for op, word in (
            ("+", "plus"),
            ("-", "minus"),
            ("*", "times"),
            ("/", "divided by"),
            ("%", "remainder"),
        ):
            parts = self._binary_parts(expr, masked, op)
            if parts:
                if op == "%" and len(parts) == 2:
                    return (
                        f"the remainder of dividing {self._operand(parts[0])} "
                        f"by {self._operand(parts[1])}"
                    )
                if op != "%":
                    return f" {word} ".join(self._operand(p) for p in parts)

        # `a * b / c` — one product worked through from left to right
        chain = self._muldiv_chain(expr, masked)
        if chain:
            return chain

        # mixed arithmetic like `subtotal + subtotal*TAX`
        mixed = self._mixed_arith(expr, masked)
        if mixed:
            return mixed

        # list.get(3) / map.get(key)
        m = re.fullmatch(r"([\w$][\w$.]*)\.get\((.+)\)", masked)
        if m:
            arg = expr[m.start(2):expr.rfind(")")].strip()
            if _NUMBER_RE.fullmatch(arg):
                return (
                    f"the item at position {arg} in the list {quote(m.group(1))} "
                    "(positions start at 0)"
                )
            return f"the entry for {self._value(arg)} in {quote(m.group(1))}"

        m = re.fullmatch(r"([\w$][\w$.]*)\.([\w$]+)\((.*)\)", masked)
        if m:
            obj, method = m.group(1), m.group(2)
            args = self._inner(expr, "(", ")")
            return (
                f"the result of using the {quote(method)} ability of "
                f"{quote(obj)}{self._giving(args, parenthetical=True)}"
            )
        m = re.fullmatch(r"([\w$]+)\((.*)\)", masked)
        if m and m.group(1) not in _KEYWORDS:
            args = self._inner(expr, "(", ")")
            return (
                f"the answer from running the instructions called "
                f"{quote(m.group(1))}{self._giving(args, parenthetical=True)}"
            )

        m = re.fullmatch(r"this\.([\w$]+)", expr)
        if m:
            return f"this object's {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$]+)\.([\w$]+)", expr)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$]+)((?:\[[^\[\]]+\])+)", masked)
        if m:
            indices = re.findall(r"\[([^\[\]]+)\]", expr[m.start(2):m.end(2)])
            if len(indices) == 2:
                return (
                    f"the item in row {self._operand(indices[0])}, column "
                    f"{self._operand(indices[1])} of {quote(m.group(1))} "
                    "(rows and columns start at 0)"
                )
            if len(indices) == 1:
                return (
                    f"the item at position {self._operand(indices[0])} in "
                    f"{quote(m.group(1))} (positions start at 0)"
                )
        m = re.fullmatch(r"([\w$]+)\[(.+)\]", masked)
        if m:
            pos = expr[m.start(2):m.end(2)]
            return (
                f"the item at position {self._operand(pos)} in "
                f"{quote(m.group(1))} (positions start at 0)"
            )
        if _IDENT_RE.fullmatch(expr) and expr not in _KEYWORDS:
            return f"the value of {quote(expr)}"

        return f"`{expr}`"

    def _operand(self, expr: str) -> str:
        """Compact description used inside conditions and arithmetic."""
        expr = expr.strip()
        if not expr:
            return "nothing"
        inner = self._unwrap_parens(expr)
        if inner != expr:
            # Keep the brackets visible in the prose when they matter.
            return _group(self._operand(inner))
        if _NUMBER_RE.fullmatch(expr):
            return expr.rstrip("LlFfDd")
        if expr in ("true", "false"):
            return expr
        if expr == "null":
            return "nothing"
        if _IDENT_RE.fullmatch(expr) and expr not in _KEYWORDS:
            return quote(expr)
        m = re.fullmatch(r"([\w$][\w$.]*)\.size\(\)", _mask(expr))
        if m:
            return f"the number of items in {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$][\w$.]*)\.length\(\)", _mask(expr))
        if m:
            return f"the number of characters in the text {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$][\w$.]*)\.length", expr)
        if m:
            return f"the number of items in the list {quote(m.group(1))}"
        m = re.fullmatch(r"this\.([\w$]+)", expr)
        if m:
            return f"this object's {quote(m.group(1))}"
        m = re.fullmatch(r"([\w$]+)\.([\w$]+)", expr)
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
                return f"{quote(inner)} is not true"
            m = re.fullmatch(r"([\w$][\w$.]*)\.isEmpty\(\s*\)", _mask(inner))
            if m:
                return f"{quote(m.group(1))} is not empty"
            m = re.fullmatch(r"([\w$][\w$.]*)\.contains\((.+)\)", _mask(inner))
            if m:
                arg = inner[m.start(2):inner.rfind(")")]
                return f"{quote(m.group(1))} does not contain {self._value(arg)}"
            m = re.fullmatch(r"([\w$][\w$.]*)\.equals\((.+)\)", _mask(inner))
            if m:
                arg = inner[m.start(2):inner.rfind(")")]
                return (
                    f"{self._operand(m.group(1))} is not the same as "
                    f"{self._value(arg)}"
                )
            called = self._call_condition(inner)
            if called:
                return f"{called} is not true"
            return f"it is NOT the case that {self._condition(inner)}"

        m = re.fullmatch(r"([\w$][\w$.]*)\.equals\((.+)\)", masked)
        if m:
            arg = cond[m.start(2):cond.rfind(")")]
            return (
                f"{self._operand(m.group(1))} is exactly the same as "
                f"{self._value(arg)}"
            )
        m = re.fullmatch(r"([\w$][\w$.]*)\.equalsIgnoreCase\((.+)\)", masked)
        if m:
            arg = cond[m.start(2):cond.rfind(")")]
            return (
                f"{self._operand(m.group(1))} matches {self._value(arg)} "
                "(ignoring capital letters)"
            )
        m = re.fullmatch(r"([\w$][\w$.]*)\.isEmpty\(\s*\)", masked)
        if m:
            return f"{quote(m.group(1))} is empty"
        m = re.fullmatch(r"([\w$][\w$.]*)\.contains\((.+)\)", masked)
        if m:
            arg = cond[m.start(2):cond.rfind(")")]
            return f"{quote(m.group(1))} contains {self._value(arg)}"
        m = re.fullmatch(r"([\w$][\w$.]*)\.containsKey\((.+)\)", masked)
        if m:
            arg = cond[m.start(2):cond.rfind(")")]
            return (
                f"the lookup table {quote(m.group(1))} has an entry for "
                f"{self._value(arg)}"
            )
        m = re.fullmatch(r"([\w$][\w$.]*)\.startsWith\((.+)\)", masked)
        if m:
            arg = cond[m.start(2):cond.rfind(")")]
            return f"{self._operand(m.group(1))} begins with {self._value(arg)}"
        m = re.fullmatch(r"([\w$][\w$.]*)\.endsWith\((.+)\)", masked)
        if m:
            arg = cond[m.start(2):cond.rfind(")")]
            return f"{self._operand(m.group(1))} ends with {self._value(arg)}"

        m = re.fullmatch(
            r"([\w$][\w$.]*)\s+instanceof\s+(?:final\s+)?([\w$.]+(?:<[^<>]*>)?)"
            r"(?:\s+([A-Za-z_$][\w$]*))?",
            masked,
        )
        if m:
            base = m.group(2).split("<")[0].split(".")[-1]
            s = (
                f"{self._operand(m.group(1))} was made from the "
                f"{quote(base)} blueprint"
            )
            if m.group(3):
                s += f" (calling it {quote(m.group(3))} from here on)"
            return s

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
                r_desc = self._operand(right)
                if right == "null":
                    if op == "==":
                        return f"{self._operand(left)} is nothing"
                    if op == "!=":
                        return f"{self._operand(left)} is not nothing"
                return f"{self._operand(left)} {phrase} {r_desc}"

        if _IDENT_RE.fullmatch(cond) and cond not in _KEYWORDS:
            return f"{quote(cond)} is true"
        m = re.fullmatch(r"([\w$][\w$.]*)\.hasNext\w*\(\s*\)", masked)
        if m:
            return "there is still more input to read"
        called = self._call_condition(cond)
        if called:
            return f"{called} is true"
        return f"`{cond}` is true"

    def _call_condition(self, cond: str):
        """Describe a lone call used as a yes/no test, or None.

        `if (done.get(i))` deserves the same words as `x = done.get(i)`; a
        reader should never meet the same call translated one way in one
        sentence and dumped as code in the next.
        """
        cond = cond.strip()
        m = re.fullmatch(r"([\w$][\w$.]*)\s*\((.*)\)", _mask(cond))
        if not m or m.group(1).split(".")[0] in _KEYWORDS:
            return None
        desc = self._value(cond)
        return None if desc.startswith("`") else desc

    # ------------------------------------------------------------------
    # small utilities
    # ------------------------------------------------------------------

    def _is_boolean_expr(self, masked: str) -> bool:
        """Does this (masked) expression clearly produce true or false?"""
        if self._find_ternary(masked):
            return False
        if _find_top(masked, "&&") != -1 or _find_top(masked, "||") != -1:
            return True
        if re.search(r"\binstanceof\b", masked):
            return True
        if any(
            self._find_comparison(masked, op) != -1
            for op in ("==", "!=", "<=", ">=")
        ):
            return True
        if not re.search(r"<[^ =<>][^<>]*>", masked):
            # No generics in sight, so a bare < or > is a comparison.
            return any(
                self._find_comparison(masked, op) != -1 for op in ("<", ">")
            )
        return False

    def _describe_format(self, fmt_expr: str, args: list[str]):
        """Fill a printf-style text in with its values, in plain words.

        Returns the pieces of the finished message, or None when the text
        holds anything we cannot place with certainty — `%d. %s %s%n` means
        nothing to the reader, but a wrong guess would be worse.
        """
        fmt_expr = fmt_expr.strip()
        if not (
            len(fmt_expr) >= 2
            and fmt_expr[0] == '"'
            and fmt_expr[-1] == '"'
            and _STRING_RE.fullmatch(fmt_expr)
        ):
            return None
        text = fmt_expr[1:-1]
        tokens: list[list] = []

        def push_text(chunk: str) -> None:
            for k, piece in enumerate(chunk.split("\\n")):
                if k:
                    tokens.append(["break", None])
                if piece:
                    tokens.append(["text", piece])

        pos = 0
        used = 0
        for m in _FORMAT_SLOT_RE.finditer(text):
            conv = m.group(5)
            if m.group(1):
                return None  # `%1$s` reuses values out of order
            if conv == "%":
                push_text(text[pos:m.start()] + "%")
                pos = m.end()
                continue
            if conv == "n":
                push_text(text[pos:m.start()])
                tokens.append(["break", None])
                pos = m.end()
                continue
            if conv not in _SIMPLE_CONVERSIONS or used >= len(args):
                return None
            push_text(text[pos:m.start()])
            desc = self._value(args[used])
            if conv == "f" and m.group(4):
                digits = m.group(4)
                plural = "" if digits == "1" else "s"
                desc += (
                    f" (shown with {digits} digit{plural} after the decimal "
                    "point)"
                )
            tokens.append(["slot", desc])
            used += 1
            pos = m.end()
        push_text(text[pos:])
        if used != len(args):
            return None
        while tokens and tokens[-1][0] == "break":
            tokens.pop()
        merged: list[list] = []
        for tok in tokens:
            if tok[0] == "text" and merged and merged[-1][0] == "text":
                merged[-1][1] += tok[1]
            else:
                merged.append(list(tok))
        pieces = []
        for kind, val in merged:
            if kind == "break":
                pieces.append("a new line")
            elif kind == "slot":
                pieces.append(val)
            elif val.strip() == "":
                pieces.append("a space" if len(val) == 1 else f"{len(val)} spaces")
            else:
                pieces.append(f'the text "{val}"')
        return pieces or None

    def _caught_phrase(self, types: str) -> str:
        """What a `catch (...)` clause actually guards against, in words.

        Only the broad catch-alls really mean "anything went wrong"; saying
        that about `catch (NumberFormatException e)` would promise the reader
        a protection the program does not have.
        """
        names = [
            t.strip().split("<")[0].split(".")[-1].strip()
            for t in types.split("|")
        ]
        names = [n for n in names if re.fullmatch(r"[A-Za-z_$][\w$]*", n)]
        if not names or any(n in _ANY_EXCEPTIONS for n in names):
            return "anything went wrong above"
        phrases = []
        for n in names:
            phrases.append(
                _EXCEPTION_WORDS.get(n)
                or f"something went wrong of the kind called {quote(n)}"
            )
        if len(phrases) == 1:
            return phrases[0]
        return ", ".join(phrases[:-1]) + " or " + phrases[-1]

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

    def _giving(self, args: str, parenthetical: bool = False) -> str:
        parts = _split_args(args)
        if not parts:
            return ""
        text = f"giving it {_join_words([self._value(a) for a in parts])}"
        return f" ({text})" if parenthetical else f", {text}"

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

    def _unwrap_parens(self, expr: str, limit: int = 4) -> str:
        """Drop brackets that wrap the whole expression, up to `limit` layers."""
        for _ in range(limit):
            if not (expr.startswith("(") and expr.endswith(")")):
                return expr
            if self._matching_paren(expr) != len(expr) - 1:
                return expr
            inner = expr[1:-1].strip()
            if not inner:
                return expr
            expr = inner
        return expr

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
                if op in (">", "<") and (before in "=<>!-" or after in "=<>"):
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
                q = i
            elif depth == 0 and ch == ":" and q != -1:
                return (q, i)
        return None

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
                if ch in "+-" and _is_exponent_sign(masked, i):
                    continue  # the sign inside 1.5e-3, not an operator
                if before in "+-*/%=<>!&|(" or before == "" or after in "+-=>":
                    return None  # unary sign, ++, +=, -> and friends: too gnarly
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

    def _muldiv_chain(self, expr: str, masked: str):
        """`c * 9 / 5` -> "('c' times 9) divided by 5".

        Only for a top level made of `*` and `/` mixed together — a run of one
        operator is already handled by :meth:`_binary_parts`, and `%` keeps its
        own "the remainder of dividing" wording.
        """
        depth = 0
        positions: list[tuple[int, str]] = []
        for i, ch in enumerate(masked):
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            elif depth == 0 and ch in "+-*/%":
                before = masked[i - 1] if i > 0 else ""
                after = masked[i + 1] if i + 1 < len(masked) else ""
                if ch in "+-" and _is_exponent_sign(masked, i):
                    continue
                if before in "+-*/%=<>!&|(" or before == "" or after in "+-=>":
                    return None  # unary sign, ++, +=, -> and friends
                if ch not in "*/":
                    return None  # a sum or a remainder: not our shape
                positions.append((i, ch))
        if len(positions) < 2 or not any(ch == "/" for _i, ch in positions):
            return None
        parts, ops, start = [], [], 0
        for i, ch in positions:
            parts.append(expr[start:i].strip())
            ops.append(ch)
            start = i + 1
        parts.append(expr[start:].strip())
        if not all(parts):
            return None
        out = self._operand(parts[0])
        for ch, part in zip(ops, parts[1:]):
            word = "times" if ch == "*" else "divided by"
            out = f"{_group(out)} {word} {self._operand(part)}"
        return out

    def _mixed_arith(self, expr: str, masked: str):
        """`a + b*c` -> "'a' plus 'b' times 'c'": split on the loosest-binding
        top-level + and - and describe each piece on its own."""
        positions = _addsub_positions(masked)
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
        # Each piece is bracketed if it is a calculation of its own; the
        # running sum is not, because "a minus b plus c" already reads
        # correctly from left to right.
        out = _group(self._value(parts[0]))
        for ch, part in zip(ops, parts[1:]):
            word = " plus " if ch == "+" else " minus "
            out += word + _group(self._value(part))
        return out
