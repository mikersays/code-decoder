"""Plain-English translator for PHP.

Line-based: heredoc text blocks are collapsed and lines that leave a ``(`` or
``[`` open are joined first, then :func:`code_decoder.core.iter_code_lines`
tracks the brace nesting. The ``<?php`` open tag and the optional ``?>``
close tag are dropped silently. Every unrecognized line falls back to
quoting the code verbatim — :meth:`translate` never raises.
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

# ---------------------------------------------------------------------------
# low-level text helpers
# ---------------------------------------------------------------------------

# Same literal shapes core.mask_strings recognizes, substituted with a
# length-preserving filler so character positions found in the masked line
# can be used to slice the original line.
_STRING_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
)

_IDENT_RE = re.compile(r"^[A-Za-z_]\w*$")
_VAR_RE = re.compile(r"^\$[A-Za-z_]\w*$")
_NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
_STRING_LIT_RE = re.compile(r'^"(?:\\.|[^"\\])*"$' r"|^'(?:\\.|[^'\\])*'$")
_FMT_VERB_RE = re.compile(r"%(?:[-+ 0']*\d*(?:\.\d+)?[a-zA-Z]|%)")
_HEREDOC_MARK = "__HEREDOCTEXT__"


def _mask(line: str) -> str:
    """Blank out string contents but keep the line's length unchanged."""
    return _STRING_RE.sub(
        lambda m: m.group(0)[0] + "\x00" * (len(m.group(0)) - 2) + m.group(0)[-1],
        line,
    )


def _flatten_block_comments(code: str) -> str:
    """Turn /* ... */ comments into // lines so they become programmer notes."""

    def repl(m: re.Match) -> str:
        lines = [ln.strip().strip("*").strip() for ln in m.group(1).splitlines()]
        return "\n".join("// " + ln for ln in lines if ln)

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
    return [p.strip() for p in parts]


def _split_top2(expr: str, token: str) -> list[str]:
    """Split on a multi-character token at nesting depth 0."""
    masked = _mask(expr)
    parts, depth, start, i = [], 0, 0, 0
    while i < len(masked):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and masked.startswith(token, i):
            parts.append(expr[start:i])
            start = i + len(token)
            i += len(token) - 1
        i += 1
    parts.append(expr[start:])
    return [p.strip() for p in parts]


def _split_word_top(expr: str, word: str) -> list[str]:
    """Split on a word operator (``and`` / ``or``) at nesting depth 0."""
    masked = _mask(expr)
    parts, depth, start, i = [], 0, 0, 0
    token = word
    while i < len(masked):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif (
            depth == 0
            and masked.startswith(token, i)
            and (i == 0 or not (masked[i - 1].isalnum() or masked[i - 1] in "_$"))
            and (
                i + len(token) >= len(masked)
                or not (masked[i + len(token)].isalnum() or masked[i + len(token)] == "_")
            )
        ):
            parts.append(expr[start:i])
            start = i + len(token)
            i += len(token) - 1
        i += 1
    parts.append(expr[start:])
    return [p.strip() for p in parts]


def _find_top(expr: str, token: str) -> int:
    """Index of a token at nesting depth 0 (outside strings), or -1."""
    masked = _mask(expr)
    depth, i = 0, 0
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


def _find_ternary_colon(rest: str) -> int:
    """Index of the ':' dividing a choice's two answers, or -1.

    The '::' in ``Status::ACTIVE`` is stepped over, otherwise the two halves
    of a choice get cut in the wrong place.
    """
    pos = 0
    while pos < len(rest):
        c = _find_top(rest[pos:], ":")
        if c == -1:
            return -1
        at = pos + c
        if rest[at + 1 : at + 2] == ":" or (at and rest[at - 1] == ":"):
            pos = at + 2
            continue
        return at
    return -1


def _find_assign(code: str) -> int:
    """Index of a plain '=' (not ==, =>, <=, +=, .=, ...), or -1."""
    masked = _mask(code)
    depth = 0
    for i, ch in enumerate(masked):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "=" and depth == 0:
            before = masked[i - 1] if i else ""
            after = masked[i + 1] if i + 1 < len(masked) else ""
            if before not in "=!<>+-*/%.&|^?" and after not in "=>":
                return i
    return -1


def _extract_paren(s: str, i: int) -> tuple[str, int]:
    """Given s[i] == '(', return (inner text, index of the matching ')')."""
    masked = _mask(s)
    depth = 0
    for j in range(i, len(masked)):
        if masked[j] == "(":
            depth += 1
        elif masked[j] == ")":
            depth -= 1
            if depth == 0:
                return s[i + 1 : j], j
    return s[i + 1 :], len(s)


def _split_call(expr: str) -> tuple[str, str] | None:
    """Split ``target(args)`` into ``(target, args)``, or None.

    The first ``(`` has to be closed by the very last character. Matching
    ``(.*)`` to the final ``)`` instead would read ``$obj->one()->two()`` as
    a call to ``one`` handed ``)->two(`` — an input the code never passes.
    A chain like that returns None here and is quoted verbatim further up.
    """
    expr = expr.strip()
    masked = _mask(expr)
    if not masked.endswith(")"):
        return None
    i = masked.find("(")
    if i <= 0:
        return None
    inner, j = _extract_paren(expr, i)
    if j != len(expr) - 1:
        return None
    head = expr[:i].strip()
    return (head, inner) if head else None


# Past this much nesting the expression is quoted verbatim instead of being
# unwrapped layer by layer — the same give-up-and-quote cap the other
# translators use, and it keeps the work linear on pathological input.
_MAX_PAREN_LAYERS = 50


def _strip_parens(expr: str) -> str:
    """Remove redundant layers of wrapping parentheses, if present.

    One masking pass and one scan, so a deeply nested expression costs the
    same as a shallow one of equal length.
    """
    expr = expr.strip()
    if not (expr.startswith("(") and expr.endswith(")")):
        return expr
    masked = _mask(expr)
    n = len(masked)
    lead = 0
    i = 0
    while i < n and (masked[i] == "(" or masked[i].isspace()):
        lead += masked[i] == "("
        i += 1
    trail = 0
    j = n - 1
    while j >= i and (masked[j] == ")" or masked[j].isspace()):
        trail += masked[j] == ")"
        j -= 1
    layers = min(lead, trail)
    if layers > _MAX_PAREN_LAYERS:
        return expr
    depth = lead
    for k in range(i, j + 1):
        ch = masked[k]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < layers:
                layers = depth
                if layers <= 0:
                    return expr
    if layers <= 0 or depth != trail:
        return expr  # unbalanced: leave it exactly as written
    return _peel(expr, layers)


def _peel(expr: str, layers: int) -> str:
    """Drop ``layers`` wrapping parentheses from both ends of ``expr``."""
    start, end = 0, len(expr)
    left = right = layers
    while left:
        if expr[start] == "(":
            left -= 1
        start += 1
    while right:
        end -= 1
        if expr[end] == ")":
            right -= 1
    return expr[start:end].strip()


def _closes_early(inside: str) -> bool:
    """True if ``inside`` closes a brace it never opened.

    That means the line holds more than one block — ``{ a; } elseif (b) { c; }``
    — so the text between the outermost braces is not a single body.
    """
    masked = _mask(inside)
    depth = 0
    for ch in masked:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return True
    return False


def _lower_first(sentence: str) -> str:
    """Start a sentence in lower case when it is folded into another one."""
    if sentence[:1].isupper() and (len(sentence) < 2 or sentence[1].islower()):
        return sentence[0].lower() + sentence[1:]
    return sentence


def _join(items: list[str]) -> str:
    """Join descriptions like prose: a, b and c."""
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _join_or(items: list[str]) -> str:
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " or " + items[-1]


def _args_of(argstr: str) -> list[str]:
    return [a for a in _split_top(argstr, ",") if a]


def _humanize_class(name: str) -> str:
    """CamelCase class name -> lowercase noun, e.g. ShoppingCart -> shopping cart."""
    name = name.rsplit("\\", 1)[-1]
    words = re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+", name)
    return " ".join(w.lower() for w in words) or name.lower()


def _pluralize(noun: str) -> str:
    if re.search(r"(s|x|z|ch|sh)$", noun):
        return noun + "es"
    if re.search(r"[^aeiou]y$", noun):
        return noun[:-1] + "ies"
    return noun + "s"


def _a(noun: str) -> str:
    """Prefix a noun with 'a' or 'an' as English wants."""
    return ("an " if noun[:1].lower() in "aeiou" else "a ") + noun


# ---------------------------------------------------------------------------
# vocabulary
# ---------------------------------------------------------------------------

_TYPE_WORDS = {
    "int": "a whole number",
    "integer": "a whole number",
    "float": "a number with decimals",
    "double": "a number with decimals",
    "string": "some text",
    "bool": "a true/false value",
    "boolean": "a true/false value",
    # a PHP array is both at once, and the declaration never says which
    "array": "a list or lookup table",
    "void": "nothing",
    "mixed": "a value of any kind",
    "callable": "a set of instructions",
    "object": "an object",
}

# words that can sit where a value's kind sits without naming a kind of value
# (promoted properties: `function __construct(private $name)`)
_NOT_A_KIND = frozenset(
    {"public", "private", "protected", "readonly", "var", "static", "final"}
)

# well-known superglobals, described instead of quoted
_SUPERGLOBALS = {
    "$_GET": "the information sent along with the visitor's web request",
    "$_POST": "the information the visitor submitted in a form",
    "$_SESSION": "the notes kept about this visitor between pages",
    "$_SERVER": "details the web server knows about this request",
    "$_COOKIE": "the small notes saved in the visitor's browser",
    # The list starts with the program's own name, so saying "typed after the
    # program's name" here would shift every position by one.
    "$argv": (
        "the words typed on the command line (the first one is the program's "
        "own name)"
    ),
}


def _type_words(t: str | None) -> str:
    t = (t or "").strip().lstrip("?").lstrip("\\")
    if not t:
        return "a value"
    if "|" in t:
        return _join_or([_type_words(p) for p in t.split("|")])
    if t.lower() in _TYPE_WORDS:
        return _TYPE_WORDS[t.lower()]
    if _IDENT_RE.match(t):
        return f"{_a(_humanize_class(t))}"
    return f"`{t}`"


# ---------------------------------------------------------------------------
# string literals: "$name" and "{$name}" interpolation
# ---------------------------------------------------------------------------

def _fill(expr: str) -> str:
    """How one blank in a message gets filled in."""
    c = expr.strip()
    if c in _SUPERGLOBALS:
        return _SUPERGLOBALS[c]
    m = re.fullmatch(r"\$this->(\w+)", c)
    if m:
        return f"this object's own {quote(m.group(1))}"
    if _VAR_RE.match(c):
        return f"the value of {quote(c[1:])}"
    m = re.fullmatch(r"\$(\w+)->(\w+)", c)
    if m:
        return f"the {quote(m.group(2))} of {quote(m.group(1))}"
    chain = _split_subscripts(c)
    if chain and all(chain[1]):
        return _subscript_desc(chain[0], chain[1], 1)
    return _value(c, 1)


def _string_parts(literal: str, keep_spacing: bool = False) -> tuple[str, list[str]]:
    """'"Hi $name!"' -> ('Hi ___!', ["the value of 'name'"]).

    ``keep_spacing`` leaves the text exactly as written and turns ``\\n`` and
    friends into the real characters, for callers that must not lose a
    separator; without it the layout is tidied up for reading aloud.
    """
    lit = literal.strip()
    body = lit[1:-1]
    if lit.startswith("'"):
        text = body.replace("\\'", "'").replace("\\\\", "\\")
        return (text if keep_spacing else " ".join(text.split())), []
    parts: list[str] = []
    fills: list[str] = []
    buf, i = "", 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            if keep_spacing:
                buf += {"n": "\n", "t": "\t", "r": "\r"}.get(nxt, nxt)
            else:
                buf += " " if nxt in "ntr" else nxt
            i += 2
            continue
        if ch == "{" and body.startswith("{$", i):
            depth, j = 1, i + 1
            while j < len(body) and depth:
                depth += (body[j] == "{") - (body[j] == "}")
                j += 1
            parts.append(buf)
            buf = ""
            fills.append(_fill(body[i + 1 : j - 1]))
            parts.append("___")
            i = j
            continue
        if ch == "$" and i + 1 < len(body) and (body[i + 1].isalpha() or body[i + 1] == "_"):
            m = re.match(r"\$\w+(?:->\w+|\[[^\]\n]*\])?", body[i:])
            token = m.group(0)
            parts.append(buf)
            buf = ""
            fills.append(_fill(token))
            parts.append("___")
            i += len(token)
            continue
        buf += ch
        i += 1
    parts.append(buf)
    joined = "".join(parts)
    template = joined if keep_spacing else " ".join(joined.split())
    return template, fills


def _blank_desc(text: str) -> str:
    """Name a text made only of spaces, tabs or line breaks.

    Printed as "" — which is what collapsing its layout away produces — it
    reads as nothing at all, the opposite of what a separator does.
    """
    named = {" ": "a space", "\t": "a tab space", "\n": "a line break",
             "\r\n": "a line break", "\r": "a line break"}
    if text in named:
        return named[text]
    if text == " " * len(text):
        return f"{len(text)} spaces in a row"
    if text.strip("\n\r") == "" and "\t" not in text:
        return f"{text.count(chr(10))} line breaks"
    return "blank space"


def _show_controls(text: str) -> str:
    """Make line breaks and tabs inside a quoted text visible to the reader."""
    return (
        text.replace("\r\n", "[new line]")
        .replace("\n", "[new line]")
        .replace("\r", "[new line]")
        .replace("\t", "[tab]")
    )


def _string_desc(literal: str) -> str:
    """Terse description of one string literal, blanks explained."""
    template, fills = _string_parts(literal, keep_spacing=True)
    if not fills:
        if template and not template.strip():
            return _blank_desc(template)
        return f'"{_show_controls(template)}"'
    shown = _show_controls(template)
    if len(fills) == 1:
        return f'the text "{shown}", with the blank filled in by {fills[0]}'
    return (
        f'the text "{shown}", with the blanks filled in by '
        + _join(fills)
        + " (in that order)"
    )


def _is_blank_text(piece: str) -> bool:
    """True for text pieces that are only line breaks or spaces, like "\\n"."""
    piece = piece.strip()
    if not _STRING_LIT_RE.match(piece):
        return False
    body = piece[1:-1]
    for esc in ("\\n", "\\t", "\\r"):
        body = body.replace(esc, "")
    return body.strip() == ""


# ---------------------------------------------------------------------------
# expressions in plain words
# ---------------------------------------------------------------------------

def _split_concat(expr: str) -> list[str] | None:
    """Split 'a' . $b . 'c' on its top-level dots, or None if there are none."""
    masked = _mask(expr)
    parts, depth, start, i = [], 0, 0, 0
    while i < len(masked):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "." and depth == 0:
            prev = masked[i - 1] if i else ""
            nxt = masked[i + 1] if i + 1 < len(masked) else ""
            if not (prev.isdigit() and nxt.isdigit()) and nxt != "=" and prev != "=":
                parts.append(expr[start:i])
                start = i + 1
                i += 1
                continue
        i += 1
    parts.append(expr[start:])
    parts = [p.strip() for p in parts]
    if len(parts) < 2 or not all(parts):
        return None
    return parts


_SIMPLE_FILL_RE = re.compile(
    r"^\$\w+$|^\$this->\w+$|^\$\w+->\w+$|^\$\w+\[[^\]]*\]$|^-?\d+(\.\d+)?$"
)


def _template_of(pieces: list[str]) -> tuple[str, list[str]] | None:
    """Merge concatenated pieces into one message template with blanks."""
    parts: list[str] = []
    fills: list[str] = []
    for piece in pieces:
        piece = piece.strip()
        if _STRING_LIT_RE.match(_mask(piece)):
            template, pf = _string_parts(piece)
            # keep the literal's edge spaces: "Hello, " . $x . "!" must
            # read "Hello, ___!" — no invented space before the "!"
            body = piece[1:-1]
            if re.match(r"\\[ntr]|\s", body):
                template = " " + template
            if re.search(r"(?:\\[ntr]|\s)$", body):
                template = template + " "
            parts.append(template)
            fills.extend(pf)
        elif _SIMPLE_FILL_RE.match(piece):
            # keep back-to-back blanks visibly separate: "___ ___"
            parts.append(" ___" if parts and parts[-1].endswith("_") else "___")
            fills.append(_fill(piece))
        else:
            return None
    template = " ".join("".join(parts).split())
    return template, fills


def _split_subscripts(expr: str) -> tuple[str, list[str]] | None:
    """Split ``$grid[$r][$c]`` into ``("$grid", ["$r", "$c"])``, or None.

    Bracket-matched and scanned once left to right, so a table read is never
    cut at the first ``]`` — doing that turned ``$grid[$r][$c]`` into an entry
    labeled ``$r][$c``, a label no such table ever has.
    """
    masked = _mask(expr)
    n = len(masked)
    if not masked.endswith("]"):
        return None
    depth, start = 0, -1
    for i, ch in enumerate(masked):
        if ch in "({":
            depth += 1
        elif ch in ")}":
            depth -= 1
        elif ch == "[" and depth == 0:
            start = i
            break
    if start <= 0:
        return None
    base = expr[:start].strip()
    if not base:
        return None
    keys: list[str] = []
    i = start
    while i < n and masked[i] == "[":
        d, j = 0, i
        while j < n:
            if masked[j] == "[":
                d += 1
            elif masked[j] == "]":
                d -= 1
                if d == 0:
                    break
            j += 1
        if j >= n:
            return None
        keys.append(expr[i + 1 : j].strip())
        i = j + 1
    if i != n or not keys:
        return None
    return base, keys


_ORDINALS = (
    "first", "second", "third", "fourth", "fifth",
    "sixth", "seventh", "eighth", "ninth", "tenth",
)


def _argv_item(idx: str) -> str | None:
    """Name one command-line word, counting the way a person would.

    PHP keeps the program's own name in slot 0, so slot 1 is the *first* word
    the person typed — plain ordinals off the slot number would be off by one.
    """
    if not re.fullmatch(r"\d+", idx):
        return None
    n = int(idx)
    if n == 0:
        return "the name the program was started with"
    if n <= len(_ORDINALS):
        return f"the {_ORDINALS[n - 1]} word typed after the program's name"
    return f"word number {n} typed after the program's name"


def _subscript_desc(base: str, keys: list[str], d: int) -> str:
    """Describe a whole ``base[k1][k2]...`` read, one layer at a time."""
    if base == "$argv" and len(keys) == 1:
        named = _argv_item(keys[0])
        if named:
            return named
    if len(keys) > 6:  # absurdly deep: quote it rather than write a paragraph
        return f"`{base}{''.join('[' + k + ']' for k in keys)}`"
    desc = _value(base, d + 1)
    for key in keys:
        desc = _index_phrase(desc, key, d)
        d += 1
    return desc


def _index_phrase(base_desc: str, idx: str, d: int) -> str:
    idx = idx.strip()
    if _STRING_LIT_RE.match(_mask(idx)):
        return f"the entry labeled {_value(idx, d + 1)} in {base_desc}"
    ordinal = {"0": "first", "1": "second", "2": "third"}.get(idx)
    if ordinal:
        return f"the {ordinal} item in {base_desc}"
    if _NUMBER_RE.match(idx):
        return f"the item at position {idx} (counting from 0) in {base_desc}"
    if _VAR_RE.match(idx):
        return f"the entry that {quote(idx[1:])} picks out of {base_desc}"
    return f"the entry labeled {_value(idx, d + 1)} in {base_desc}"


# Characters that mark a real operator when they sit outside brackets and
# strings. ':' is left out on purpose so `Class::CONST` does not count.
_OP_CHARS = "+-*/%.<>=!?&|^"


def _has_top_operator(expr: str) -> bool:
    """True if a calculation happens at the top level of ``expr``.

    Used to decide whether a wrapping pair of parentheses is doing real
    grouping work (``($a + $b) * $c``) or is just decoration (``($x)``).
    """
    expr = expr.strip()
    if not expr or _NUMBER_RE.match(expr) or _VAR_RE.match(expr) or _IDENT_RE.match(expr):
        return False
    masked = _mask(expr)
    depth, prev, i = 0, "", 0
    while i < len(masked):
        ch = masked[i]
        nxt = masked[i + 1] if i + 1 < len(masked) else ""
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch in _OP_CHARS:
            if ch == "-" and nxt == ">":
                i += 2
                prev = ">"
                continue
            if ch == "." and prev.isdigit() and nxt.isdigit():
                pass  # the dot inside a number like 1.8
            elif ch in "+-" and (prev == "" or prev in "+-*/%(,[{<>=&|.?:"):
                pass  # a sign in front of a value, not a calculation
            else:
                return True
        if not ch.isspace():
            prev = ch
        i += 1
    return False


def _top_ops(expr: str) -> list[str]:
    """The calculation signs sitting outside brackets and strings."""
    masked = _mask(expr)
    found: list[str] = []
    depth, prev, i = 0, "", 0
    while i < len(masked):
        ch = masked[i]
        nxt = masked[i + 1] if i + 1 < len(masked) else ""
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch in _OP_CHARS:
            if ch == "-" and nxt == ">":
                i += 2
                prev = ">"
                continue
            if ch == "*" and nxt == "*":
                found.append("**")
                i += 2
                prev = "*"
                continue
            if ch == "." and prev.isdigit() and nxt.isdigit():
                pass  # the dot inside a number like 1.8
            elif ch in "+-" and (prev == "" or prev in "+-*/%(,[{<>=&|.?:"):
                pass  # a sign in front of a value, not a calculation
            else:
                found.append(ch)
        if not ch.isspace():
            prev = ch
        i += 1
    return found


# For `$x = $x <op> rest`, the "grow / shrink" wording treats the whole of
# `rest` as one amount. That is only faithful when everything left in `rest`
# binds more tightly than <op>; otherwise PHP works the sum out in a
# different order and the sentence would state the wrong number.
_ACCUMULATE_OK = {
    "+": set("+-*/%") | {"**"},
    "-": set("*/%") | {"**"},
    "*": {"*", "**"},
    "/": {"**"},
    ".": set("*/%.") | {"**"},
}


def _accumulates_safely(op: str, rest: str) -> bool:
    """True if `$x = $x <op> rest` really does mean "change x by rest"."""
    if not rest or rest[0] in "*/.%=&|^<>":
        return False
    allowed = _ACCUMULATE_OK.get(op, set())
    return all(o in allowed for o in _top_ops(rest))


def _accumulate_sentence(target: str, holder: str, right: str) -> str | None:
    """``$t = $t + 1`` said as growing or shrinking a value, not restating it.

    ``holder`` is the plain source text of the value on the left, so the same
    wording covers ``$total`` and ``$this->total``.
    """
    m = re.match(rf"^{re.escape(holder)}\s*([+\-*/.])\s*(.+)$", right.strip())
    if not m or not _accumulates_safely(m.group(1), m.group(2).strip()):
        return None
    v = _value_phrase(m.group(2))
    return {
        "+": f"Increase {target} by {v}.",
        "-": f"Decrease {target} by {v}.",
        "*": f"Multiply {target} by {v}.",
        "/": f"Divide {target} by {v}.",
        ".": f"Add {v} onto the end of the text in {target}.",
    }[m.group(1)]


def _grouped_value(piece: str, d: int) -> str:
    """Describe one part of a calculation, keeping any grouping visible.

    ``($a + $b) * $c`` must not read as "'a' plus 'b' times 'c'" — that says
    something the code never computes — so a wrapped calculation is spelled
    out as "the result of (...)".
    """
    text = piece.strip()
    if text.startswith("(") and _mask(text).endswith(")"):
        inner, j = _extract_paren(text, 0)
        inner = inner.strip()
        if j == len(text) - 1 and _has_top_operator(inner):
            desc = _value(inner, d)
            if not desc.startswith("`"):
                return f"the result of ({desc})"
    return _value(piece, d)


def _arith(expr: str, d: int) -> str | None:
    """Describe an expression joined by one kind of + - * / % ** operator."""
    masked = _mask(expr)
    ops: list[tuple[int, str]] = []
    depth, prev, i = 0, "", 0
    while i < len(masked):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch in "+-*/%":
            nxt = masked[i + 1] if i + 1 < len(masked) else ""
            if ch == "*" and nxt == "*":
                ops.append((i, "**"))
                i += 2
                prev = "*"
                continue
            if ch == "-" and nxt == ">":
                i += 2
                prev = ">"
                continue  # -> object access, not subtraction
            if nxt == "=" or nxt == ch:
                i += 2
                prev = ch
                continue  # += or ++ etc., not arithmetic
            if ch == "-" and (prev == "" or prev in "+-*/%(,[{<>=&|.?:"):
                pass  # unary minus
            else:
                ops.append((i, ch))
        if not ch.isspace():
            prev = ch
        i += 1
    if not ops:
        return None
    kinds = {c for _, c in ops}
    if len(kinds) != 1:
        return None
    op = kinds.pop()
    pieces, start = [], 0
    for i, tok in ops:
        pieces.append(expr[start:i])
        start = i + len(tok)
    pieces.append(expr[start:])
    descs = [_grouped_value(p, d + 1) for p in pieces]
    if op == "%" and len(pieces) == 2:
        return f"the remainder of dividing {descs[0]} by {descs[1]}"
    if op == "%":
        return None
    if op == "**" and len(pieces) == 2:
        return f"{descs[0]} raised to the power of {descs[1]}"
    if op == "**":
        return None
    word = {"+": " plus ", "-": " minus ", "*": " times ", "/": " divided by "}[op]
    return word.join(descs)


def _array_value(inner: str, d: int) -> str:
    """Describe [...] or array(...) contents: a list, or a lookup table."""
    items = _args_of(inner)
    if not items:
        return "an empty list"
    pairs = []
    plains = []
    for item in items:
        i = _find_top(item, "=>")
        if i == -1:
            plains.append(item)
        else:
            key, val = item[:i].strip(), item[i + 2 :].strip()
            pairs.append(f"{_value(key, d + 1)} is paired with {_value(val, d + 1)}")
    if pairs and not plains:
        return "a lookup table where " + _join(pairs)
    if plains and not pairs:
        return "a list containing " + _join([_value(p, d + 1) for p in plains])
    return f"a list built from `{inner}`"


def _new_value(cls: str, argstr: str | None, d: int) -> str:
    noun = _humanize_class(cls)
    args = _args_of(argstr) if argstr else []
    using = f", built using {_join([_value(a, d + 1) for a in args])}" if args else ""
    return f"a brand-new {noun}{using}"


def _sep_desc(arg: str, d: int) -> str:
    """Describe a joining/splitting separator, spelling out blank ones —
    a plain " " must read as 'a space', never as empty quotes."""
    lit = arg.strip()
    if _STRING_LIT_RE.match(_mask(lit)):
        body = lit[1:-1]
        if body == " ":
            return "a space"
        if body in ("\\n", "\\r\\n"):
            return "a line break"
        if body == "\\t":
            return "a tab space"
        if _is_blank_text(lit):
            return "blank space"
    return _value(arg, d + 1)


def _call_value(target: str, argstr: str, d: int) -> str:
    """A call used as a value: 'the answer from running ...'."""
    args = _args_of(argstr)
    n = len(args)

    def v(i: int) -> str:
        return _value(args[i], d + 1)

    if target in ("count", "sizeof") and n == 1:
        return f"the number of items in {v(0)}"
    if target == "strlen" and n == 1:
        return f"how many characters {v(0)} holds"
    if target == "str_replace" and n == 3:
        return f"{v(2)} with every {v(0)} swapped for {v(1)}"
    if target == "str_repeat" and n == 2:
        return f"{v(0)} repeated {v(1)} times"
    if target == "implode" and n == 2:
        return (
            f"all the items of {v(1)} joined into one piece of text, "
            f"with {_sep_desc(args[0], d)} between them"
        )
    if target == "implode" and n == 1:
        return f"all the items of {v(0)} joined into one piece of text"
    if target == "explode" and n >= 2:
        return (
            f"{v(1)} chopped into a list of pieces, split apart "
            f"wherever {_sep_desc(args[0], d)} appears"
        )
    if target == "strtoupper" and n == 1:
        return f"{v(0)} converted to ALL CAPITAL letters"
    if target == "strtolower" and n == 1:
        return f"{v(0)} converted to all lowercase letters"
    if target in ("ucfirst", "ucwords") and n == 1:
        return f"{v(0)} with its first letter{'s' if target == 'ucwords' else ''} made capital"
    if target == "trim" and n == 1:
        return f"{v(0)} with any extra spaces trimmed off its ends"
    if target == "round" and n == 1:
        return f"{v(0)} rounded to the nearest whole number"
    if target == "round" and n == 2:
        return f"{v(0)} rounded to {v(1)} decimal places"
    if target == "floor" and n == 1:
        return f"{v(0)} rounded down"
    if target == "ceil" and n == 1:
        return f"{v(0)} rounded up"
    if target == "abs" and n == 1:
        return f"{v(0)} with any minus sign dropped"
    if target == "sqrt" and n == 1:
        return f"the square root of {v(0)}"
    if target == "max" and n == 1:
        return f"the largest value in {v(0)}"
    if target == "min" and n == 1:
        return f"the smallest value in {v(0)}"
    if target == "max" and n > 1:
        return f"the largest of {_join([_value(a, d + 1) for a in args])}"
    if target == "min" and n > 1:
        return f"the smallest of {_join([_value(a, d + 1) for a in args])}"
    if target == "array_sum" and n == 1:
        return f"all the numbers in {v(0)} added together"
    if target == "array_keys" and n == 1:
        return f"the list of labels used in {v(0)}"
    if target == "array_values" and n == 1:
        return f"the list of values stored in {v(0)}"
    if target == "array_reverse" and n == 1:
        return f"{v(0)} written in reverse order"
    if target == "array_merge" and n > 1:
        return f"{_join([_value(a, d + 1) for a in args])} combined into one list"
    if target == "in_array" and n >= 2:
        return f"whether {v(0)} appears somewhere in {v(1)}"
    if target == "isset" and n >= 1:
        return f"whether {_join([_value(a, d + 1) for a in args])} has been given a value"
    if target == "empty" and n == 1:
        return f"whether {v(0)} is empty or has nothing in it"
    if target in ("rand", "mt_rand") and n == 2:
        return f"a random whole number between {v(0)} and {v(1)}"
    if target in ("rand", "mt_rand"):
        return "a random whole number"
    if target == "date" and n >= 1:
        return f"today's date and time, written in the pattern {v(0)}"
    if target == "number_format" and n >= 1:
        return f"{v(0)} written the way people usually write numbers"
    if target in ("intval",) and n == 1:
        return f"{v(0)} turned into a whole number"
    if target in ("floatval",) and n == 1:
        return f"{v(0)} turned into a number with decimals"
    if target in ("strval",) and n == 1:
        return f"{v(0)} turned into text"
    if target == "sprintf" and args:
        filled = _fill_format(args[0], args[1:])
        if filled is not None:
            return (
                f'some text that reads "{filled}", where each part in '
                "[square brackets] is filled in with that value"
            )
        return f"some text built from the pattern {_value(args[0], d + 1)}"
    if target == "readline" or target == "fgets":
        return "whatever the person at the keyboard types in"
    if target == "json_encode" and n >= 1:
        return f"{v(0)} written out as one piece of structured text"
    if target == "substr" and n >= 2:
        return _substr_desc(args, d)
    if target == "sort" and n == 1:
        return f"{v(0)} arranged in order"
    inputs = f" with {_join([_value(a, d + 1) for a in args])}" if args else ""
    if _IDENT_RE.match(target):
        return f"the answer from running {quote(target)}{inputs}"
    return f"the answer from running `{target}`{inputs}"


def _whole_number(text: str) -> int | None:
    return int(text) if re.fullmatch(r"-?\d+", text.strip()) else None


def _substr_desc(args: list[str], d: int) -> str:
    """Say which piece substr() cuts out — the positions are the whole point.

    ``substr($t, -1)`` and ``substr($t, 0, -1)`` are opposite halves of the
    same text; one sentence for both would leave the reader unable to tell
    them apart. Shapes that are not recognized keep the positions verbatim.
    """
    src = _value(args[0], d + 1)
    start = _whole_number(args[1])
    length = _whole_number(args[2]) if len(args) > 2 else None

    def chars(n: int) -> str:
        return "character" if n == 1 else f"{n} characters"

    if len(args) == 2 and start is not None:
        if start == 0:
            return f"the whole of {src}"
        if start < 0:
            return f"the last {chars(-start)} of {src}"
        return f"all of {src} after its first {chars(start)}"
    if len(args) == 3 and start is not None and length is not None:
        if start == 0 and length < 0:
            return f"all of {src} except its last {chars(-length)}"
        if start == 0 and length > 0:
            return f"the first {chars(length)} of {src}"
        if start > 0 and length > 0:
            return (
                f"the {length} {'character' if length == 1 else 'characters'} of "
                f"{src} that come after its first {chars(start)}"
            )
    detail = ", ".join(a.strip() for a in args[1:])
    return f"a piece cut out of {src} (the part marked by `{detail}`)"


def _fill_format(fmt_literal: str, args: list[str]) -> str | None:
    """Turn a printf pattern plus its values into "Day [i]: [temp]" text."""
    if not _STRING_LIT_RE.match(_mask(fmt_literal.strip())):
        return None
    body = fmt_literal.strip()[1:-1].replace("\\n", "\n").replace("\\t", " ")
    real_verbs = [x for x in _FMT_VERB_RE.findall(body) if x != "%%"]
    if len(real_verbs) != len(args):
        return None
    it = iter(args)

    def repl(m: re.Match) -> str:
        if m.group(0) == "%%":
            return "%"
        a = next(it).strip()
        if _VAR_RE.match(a):
            return "[" + a[1:] + "]"
        if re.match(r"^[\w.\s+\-*/$]+$", a):
            return "[" + a.replace("$", "") + "]"
        return "[" + _value(a) + "]"

    filled = _FMT_VERB_RE.sub(repl, body)
    return " ".join(filled.split())


def _value(expr: str, d: int = 0) -> str:
    """Best-effort plain-English description of an expression (terse form)."""
    expr = (expr or "").strip()
    if not expr:
        return "nothing"
    if d > 6:
        return f"`{expr}`"
    expr = _strip_parens(expr)
    if not expr:
        return "nothing"
    if expr == _HEREDOC_MARK:
        return "the whole block of text written just below in the code"
    if _NUMBER_RE.match(expr):
        return expr
    if _STRING_LIT_RE.match(_mask(expr)):
        return _string_desc(expr)
    if expr.lower() in ("true", "false"):
        return expr.lower()
    if expr.lower() == "null":
        return "nothing"
    if expr == "$this":
        return "this very object"
    if expr in _SUPERGLOBALS:
        return _SUPERGLOBALS[expr]
    if _VAR_RE.match(expr):
        return quote(expr[1:])
    m = re.fullmatch(r"\$this->(\w+)", expr)
    if m:
        return f"this object's own {quote(m.group(1))}"
    m = re.fullmatch(r"\$(\w+)->(\w+)", expr)
    if m:
        return f"the {quote(m.group(2))} of {quote(m.group(1))}"
    # a type cast: (int) $x
    m = re.match(r"^\(\s*(int|integer|float|double|string|bool|boolean|array)\s*\)\s*(.+)$", expr)
    if m:
        return f"{_value(m.group(2), d + 1)} turned into {_type_words(m.group(1))}"
    # new Class(...)
    m = re.match(r"^new\s+([\w\\]+)\s*(?:\((.*)\))?$", expr)
    if m and (m.group(2) is None or _mask(expr).endswith(")")):
        return _new_value(m.group(1), m.group(2), d)
    # array literals: [...] and array(...)
    if expr.startswith("[") and _mask(expr).endswith("]"):
        inner, j = expr[1:-1], None
        if _find_top(expr[1:-1] + " ", "]") == -1:
            return _array_value(inner, d)
    m = re.match(r"^array\s*\((.*)\)$", expr, re.S)
    if m and _mask(expr).endswith(")"):
        return _array_value(m.group(1), d)
    # text glued together with dots
    pieces = _split_concat(expr)
    if pieces:
        merged = _template_of(pieces)
        if merged:
            template, fills = merged
            if not fills:
                return f'"{template}"'
            if len(fills) == 1:
                return f'the text "{template}", with the blank filled in by {fills[0]}'
            return (
                f'the text "{template}", with the blanks filled in by '
                + _join(fills)
                + " (in that order)"
            )
        return " joined together with ".join(_value(p, d + 1) for p in pieces)
    arith = _arith(expr, d)
    if arith:
        return arith
    # $x ?? fallback
    parts = _split_top2(expr, "??")
    if len(parts) == 2 and not expr.startswith("?"):
        return (
            f"{_value(parts[0], d + 1)} if it has a value, and otherwise "
            f"{_value(parts[1], d + 1)}"
        )
    # ternary: check ? a : b   and the short form  check ?: b
    q = _find_top(expr, "?")
    if q > 0 and expr[q : q + 2] != "??":
        rest = expr[q + 1 :]
        if rest.startswith(":"):
            return (
                f"{_value(expr[:q], d + 1)} if it has a value, and otherwise "
                f"{_value(rest[1:], d + 1)}"
            )
        c = _find_ternary_colon(rest)
        if c > 0:
            return (
                f"{_value(rest[:c], d + 1)} if {_cond(expr[:q], d + 1)}, "
                f"and otherwise {_value(rest[c + 1 :], d + 1)}"
            )
    # indexing: $arr[...], $grid[$r][$c], $this->rows[$i]["done"]
    chain = _split_subscripts(expr)
    if chain and all(chain[1]):
        return _subscript_desc(chain[0], chain[1], d)
    # calls used as values — the head is only described when the very last
    # character closes the call, so a chain is quoted rather than mangled
    call = _split_call(expr)
    if call:
        head, argstr = call
        args = _args_of(argstr)
        inputs = f", giving it {_join([_value(a, d + 1) for a in args])}" if args else ""
        m = re.fullmatch(r"([\w\\]+)::(\w+)", head)
        if m:
            owner = (
                "this blueprint" if m.group(1) in ("self", "static")
                else quote(m.group(1))
            )
            return (
                f"the answer from running the {quote(m.group(2))} instructions "
                f"kept by {owner}{inputs}"
            )
        m = re.fullmatch(r"\$this->(\w+)", head)
        if m:
            return (
                f"the answer from this object's own {quote(m.group(1))} "
                f"instructions{inputs}"
            )
        m = re.fullmatch(r"\$(\w+)->(\w+)", head)
        if m:
            return (
                f"the answer from asking {quote(m.group(1))} to carry out its "
                f"{quote(m.group(2))} instructions{inputs}"
            )
        if _IDENT_RE.match(head):
            return _call_value(head, argstr, d)

    # Class::CONST, Class::$prop, self::..., parent::...
    m = re.fullmatch(r"([\w\\]+)::\$(\w+)", expr)
    if m:
        owner = "this blueprint" if m.group(1) in ("self", "static") else quote(m.group(1))
        return f"the shared value {quote(m.group(2))} kept by {owner}"
    m = re.fullmatch(r"([\w\\]+)::(\w+)", expr)
    if m:
        owner = "this blueprint" if m.group(1) in ("self", "static") else quote(m.group(1))
        return f"the fixed value {quote(m.group(2))} kept by {owner}"
    if _IDENT_RE.match(expr):
        return quote(expr)
    return f"`{expr}`"


def _value_phrase(expr: str) -> str:
    """Like _value, but reads well after 'set it to ...'."""
    expr = (expr or "").strip()
    if _VAR_RE.match(expr):
        return f"the value of {quote(expr[1:])}"
    v = _value(expr)
    if v.startswith("`"):
        return f"the result of {v}"
    return v


# ---------------------------------------------------------------------------
# conditions in plain words
# ---------------------------------------------------------------------------

_COMPARE_WORDS = {
    "===": "is exactly equal to",
    "!==": "is not exactly equal to",
    "==": "is equal to",
    "!=": "is not",
    "<>": "is not",
    ">=": "is at least",
    "<=": "is at most",
    ">": "is more than",
    "<": "is less than",
}


def _find_comparison(cond: str) -> tuple[int, str] | None:
    masked = _mask(cond)
    depth, i = 0, 0
    while i < len(masked):
        ch = masked[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0:
            three = masked[i : i + 3]
            if three in ("===", "!=="):
                return i, three
            two = masked[i : i + 2]
            if two in ("==", "!=", "<=", ">=", "<>"):
                return i, two
            if ch in "<>":
                prv = masked[i - 1] if i else ""
                nxt = masked[i + 1] if i + 1 < len(masked) else ""
                if prv not in "<>-=" and nxt not in "<>=?":
                    return i, ch
        i += 1
    return None


def _cond(cond: str, d: int = 0) -> str:
    cond = _strip_parens(cond)
    if not cond:
        return "the check passes"
    if d > 6:
        return f"the check `{cond}` passes"
    ors = _split_top2(cond, "||")
    if len(ors) == 1:
        ors = _split_word_top(cond, "or")
    if len(ors) > 1:
        return " or ".join(_cond(p, d + 1) for p in ors)
    ands = _split_top2(cond, "&&")
    if len(ands) == 1:
        ands = _split_word_top(cond, "and")
    if len(ands) > 1:
        return " and ".join(_cond(p, d + 1) for p in ands)
    if cond.startswith("!") and not cond.startswith("!="):
        inner = cond[1:].strip()
        m = re.match(r"^isset\s*\((.+)\)$", inner)
        if m and _mask(inner).endswith(")"):
            names = _join([_value(a, d + 1) for a in _args_of(m.group(1))])
            return f"{names} has not been given a value"
        m = re.match(r"^empty\s*\((.+)\)$", inner)
        if m and _mask(inner).endswith(")"):
            return f"{_value(m.group(1), d + 1)} actually has something in it"
        if _VAR_RE.match(inner):
            return f"{quote(inner[1:])} is not true"
        return f"it is NOT true that {_cond(inner, d + 1)}"
    m = re.match(r"^isset\s*\((.+)\)$", cond)
    if m and _mask(cond).endswith(")"):
        names = _join([_value(a, d + 1) for a in _args_of(m.group(1))])
        return f"{names} has been given a value"
    m = re.match(r"^empty\s*\((.+)\)$", cond)
    if m and _mask(cond).endswith(")"):
        return f"{_value(m.group(1), d + 1)} is empty or has nothing in it"
    m = re.match(r"^in_array\s*\((.+)\)$", cond)
    if m and _mask(cond).endswith(")"):
        args = _args_of(m.group(1))
        if len(args) >= 2:
            return (
                f"{_value(args[0], d + 1)} appears somewhere in "
                f"{_value(args[1], d + 1)}"
            )
    m = re.match(r"^array_key_exists\s*\((.+)\)$", cond)
    if m and _mask(cond).endswith(")"):
        args = _args_of(m.group(1))
        if len(args) == 2:
            return (
                f"there is an entry labeled {_value(args[0], d + 1)} in "
                f"{_value(args[1], d + 1)}"
            )
    m = re.match(r"^str_contains\s*\((.+)\)$", cond)
    if m and _mask(cond).endswith(")"):
        args = _args_of(m.group(1))
        if len(args) == 2:
            return f"{_value(args[0], d + 1)} contains {_value(args[1], d + 1)}"
    m = re.match(r"^is_numeric\s*\((.+)\)$", cond)
    if m and _mask(cond).endswith(")"):
        return f"{_value(m.group(1), d + 1)} looks like a number"
    found = _find_comparison(cond)
    if found:
        i, op = found
        left, right = cond[:i].strip(), cond[i + len(op) :].strip()
        lm = re.match(r"^count\s*\((.+)\)$", left)
        if lm and right in ("0", "1"):
            what = _value(lm.group(1), d + 1)
            if right == "0" and op in ("==", "==="):
                return f"{what} is empty"
            if (right == "0" and op in (">", "!=", "!==")) or (
                right == "1" and op == ">="
            ):
                return f"{what} has at least one item"
        if right.lower() == "null":
            if op in ("===", "=="):
                return f"{_value(left, d + 1)} has no value at all"
            if op in ("!==", "!="):
                return f"{_value(left, d + 1)} actually has a value"
        return f"{_value(left, d + 1)} {_COMPARE_WORDS[op]} {_value(right, d + 1)}"
    if _VAR_RE.match(cond):
        return f"{quote(cond[1:])} is true"
    v = _value(cond, d)
    if not v.startswith("`"):
        return f"{v} is true"
    return f"the check `{cond}` passes"


# ---------------------------------------------------------------------------
# source clean-up before line walking
# ---------------------------------------------------------------------------

_HEREDOC_OPEN_RE = re.compile(r"<<<\s*['\"]?(\w+)['\"]?\s*$")


def _collapse_heredocs(code: str) -> str:
    """Replace <<<WORD ... WORD text blocks with a single stand-in token."""
    out, term = [], None
    for raw in code.splitlines():
        if term is not None:
            if re.match(r"^\s*%s\s*;?\s*$" % re.escape(term), raw):
                term = None
            continue
        m = _HEREDOC_OPEN_RE.search(_mask(raw))
        if m:
            term = m.group(1)
            out.append(raw[: m.start()].rstrip() + " " + _HEREDOC_MARK + ";")
            continue
        out.append(raw)
    return "\n".join(out)


def _strip_tags(code: str) -> str:
    """Silently drop <?php and ?>; turn the <?= shorthand into an echo."""
    out = []
    for raw in code.splitlines():
        masked = _mask(raw)
        line = raw
        for tag, repl in (("<?php", ""), ("<?=", "echo "), ("?>", "")):
            while True:
                i = masked.find(tag)
                if i == -1:
                    break
                line = line[:i] + repl + line[i + len(tag) :]
                masked = masked[:i] + repl + masked[i + len(tag) :]
        out.append(line)
    return "\n".join(out)


def _bracket_balance(masked: str) -> int:
    """Net count of unclosed ( and [ (braces are structural, so excluded)."""
    balance = 0
    for ch in masked:
        if ch in "([":
            balance += 1
        elif ch in ")]":
            balance -= 1
    return balance


def _join_continuations(code: str) -> str:
    """Join lines while a ( or [ stays open, so literals read as one line."""
    out: list[str] = []
    pending = ""
    joined = 0
    for raw in code.splitlines():
        if pending:
            pending = (pending + " " + raw.strip()).strip()
            joined += 1
            if _bracket_balance(_mask(pending)) > 0 and joined < 80:
                continue
            out.append(pending)
            pending, joined = "", 0
            continue
        stripped = raw.strip()
        if (
            stripped
            and not stripped.startswith(("//", "#"))
            and _bracket_balance(_mask(stripped)) > 0
        ):
            pending = stripped
            continue
        out.append(raw)
    if pending:
        out.append(pending)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# blocks squeezed onto a single line
# ---------------------------------------------------------------------------

# Only lines that begin with a block-opening keyword are ever taken apart, so
# a `{` belonging to an expression — a `match (...) { ... }` answer table, an
# array, a set of instructions stored in a value — is left exactly as it was.
_BLOCK_HEAD_RE = re.compile(
    r"^\}?\s*"
    r"(?:(?:final|abstract|readonly|public|private|protected|static)\s+)*"
    r"(?:class|interface|trait|function|if|elseif|else|for|foreach|while"
    r"|do|try|catch|finally|switch)\b"
)
# `enum` is deliberately absent: nothing here reads a list of named choices
# yet, so one is left quoted whole rather than chopped into pieces that each
# say nothing.
_CLASS_HEAD_RE = re.compile(
    r"^(?:(?:final|abstract|readonly)\s+)*(?:class|interface|trait)\b"
)
# a closing brace that belongs with whatever follows it on the same line
_STICKS_TO_CLOSE_RE = re.compile(r"^(?:else\s+if|elseif|else|catch|finally)\b")
_DO_WHILE_TAIL_RE = re.compile(r"^while\s*\(.*\)\s*;?\s*$")
# Hand-written PHP never squeezes hundreds of blocks onto one line; beyond
# this the line is machine-made or scrambled, and taking it apart would only
# turn one unreadable line into thousands of them.
_MAX_INLINE_BLOCKS = 200


def _comment_start(masked: str) -> int:
    """Where a trailing ``//`` or ``#`` note begins, or -1 (``#[`` is not one)."""
    ci = masked.find("//")
    hm = re.search(r"#(?!\[)", masked)
    hi = hm.start() if hm else -1
    if ci == -1:
        return hi
    if hi == -1:
        return ci
    return min(ci, hi)


def _block_shape(masked: str) -> tuple[bool, bool]:
    """Report ``(has a block inside a block, opens a block that also closes)``.

    Braces sitting inside ``(`` or ``[`` are not blocks at all, so they are
    stepped over — and if one turns up there the line is left alone entirely.
    """
    depth = round_ = 0
    nested = closed = False
    for ch in masked:
        if ch in "([":
            round_ += 1
        elif ch in ")]":
            round_ = max(round_ - 1, 0)
        elif round_:
            if ch in "{}":
                return False, False
        elif ch == "{":
            if depth:
                nested = True
            depth += 1
        elif ch == "}":
            if depth:
                closed = True
            depth = max(depth - 1, 0)
    return nested, closed


def _explode_one_line_blocks(code: str) -> str:
    """Give every block written on one line its own lines again.

    ``class C { public function h($a) { return $a; } }`` is ordinary PHP for a
    small holder, but read as a single line there is nowhere to put the steps
    it contains, so the whole class used to be quoted verbatim and nothing
    about it was explained. Writing it out as

    .. code-block:: text

        class C {
        public function h($a) {
        return $a;
        }
        }

    hands it to exactly the same reading as the spelled-out form. Only two
    shapes are pulled apart: a block holding another block, and a blueprint
    whose whole body shares its line. A lone one-line body such as
    ``while ($i < 3) { echo $i; }`` is already folded into its heading as one
    flowing sentence, which reads better, so it is left alone.
    """
    out: list[str] = []
    for raw in code.splitlines():
        out.extend(_split_one_line_block(raw))
    return "\n".join(out)


def _split_one_line_block(raw: str) -> list[str]:
    stripped = raw.strip()
    if "{" not in stripped or not _BLOCK_HEAD_RE.match(stripped):
        return [raw]
    masked = _mask(stripped)
    if masked.count("{") > _MAX_INLINE_BLOCKS:
        return [raw]
    note = ""
    at = _comment_start(masked)
    if at != -1:
        note = stripped[at:]
        stripped = stripped[:at].rstrip()
        masked = masked[:at].rstrip()
    nested, closed = _block_shape(masked)
    class_body = bool(_CLASS_HEAD_RE.match(stripped)) and closed
    if not (nested or class_body):
        return [raw]
    indent = raw[: len(raw) - len(raw.lstrip())]
    parts: list[str] = []
    buf = ""
    round_ = 0
    i, n = 0, len(stripped)
    while i < n:
        ch = masked[i]
        if ch in "([":
            round_ += 1
        elif ch in ")]":
            round_ = max(round_ - 1, 0)
        if round_ or ch not in "{}":
            buf += stripped[i]
            i += 1
            continue
        if ch == "{":
            parts.append((buf + stripped[i]).strip())
            buf = ""
            i += 1
            continue
        # a closing brace: what came before it is a step of its own
        if buf.strip():
            parts.append(buf.strip())
        buf = ""
        j = i + 1
        while j < n and masked[j] in " \t":
            j += 1
        rest = masked[j:]
        if _STICKS_TO_CLOSE_RE.match(rest) or _DO_WHILE_TAIL_RE.match(rest):
            buf = "} "        # `} else {`, `} catch (...) {`, `} while (...);`
            i = j
            continue
        close = "}"
        if j < n and masked[j] in ";,":
            close = "}" + stripped[j]
            j += 1
        parts.append(close)
        i = j
    if buf.strip():
        parts.append(buf.strip())
    if not parts:  # pragma: no cover - defensive
        return [raw]
    # A note written at the end of the line was about the whole block, so it
    # goes above it: left on the opening line it would be read as the first
    # thing inside, ahead of the steps that really are.
    if note:
        parts.insert(0, note)
    return [indent + p for p in parts]


# ---------------------------------------------------------------------------
# which blueprints list values of their own
# ---------------------------------------------------------------------------

_CLASS_OPEN_RE = re.compile(r"^(?:final\s+|abstract\s+|readonly\s+)*class\s+(\w+)\b")
_FIELD_LINE_RE = re.compile(
    r"^(?:(?:public|private|protected)\s+)?const\s+\w+\s*="
    # a `static` value belongs to the blueprint, not to each one made from it
    r"|^(?:public|private|protected|var)\s+(?!static\b)(?:\??[\w\\|]+\s+)?\$\w+"
)


def _classes_with_fields(text: str) -> set[str]:
    """Names of the classes whose body declares values of its own.

    The heading of a blueprint is written before its body is read, and it
    should only promise "Each one keeps track of:" when something to keep
    track of really does follow, so the bodies are looked over once up front.
    """
    found: set[str] = set()
    stack: list[tuple[int, str]] = []
    for depth, line in iter_code_lines(text):
        code = line.strip()
        while stack and stack[-1][0] >= depth:
            stack.pop()
        m = _CLASS_OPEN_RE.match(code)
        if m:
            stack.append((depth, m.group(1)))
            continue
        if stack and _FIELD_LINE_RE.match(code):
            found.add(stack[-1][1])
    return found


# ---------------------------------------------------------------------------
# the translator
# ---------------------------------------------------------------------------

class _State:
    """Per-translation bookkeeping (block kinds, extra indent, known names)."""

    def __init__(self) -> None:
        self.kinds: dict[int, str] = {}   # depth of a block's body -> its kind
        self.bonus: dict[int, int] = {}   # extra display indent (switch bodies)
        self.known: set[str] = set()      # variable names already introduced
        self.shapes: dict[str, str] = {}  # name -> "list" / "lookup table"
        self.last_params: list[str] = []  # inputs of the header just read
        # names in force outside each open function body, so a value created
        # inside one is not mistaken for a change to a same-named value
        # elsewhere: (body depth, outer known names, outer shapes)
        self.saved: list[tuple[int, set[str], dict[str, str]]] = []
        # names of blueprints whose body really does list values to keep track
        # of, so the heading only promises a list when one follows
        self.with_fields: set[str] = set()

    def class_noun(self, depth: int) -> str | None:
        for d in range(depth, -1, -1):
            kind = self.kinds.get(d, "")
            if kind.startswith("class:"):
                return _humanize_class(kind.split(":", 1)[1])
        return None

    def nearest(self, depth: int, wanted: tuple[str, ...]) -> str:
        for d in range(depth, 0, -1):
            kind = self.kinds.get(d, "")
            if kind in wanted:
                return kind
        return ""


@register
class PhpTranslator(Translator):
    name = "php"
    display_name = "PHP"
    aliases = ()
    extensions = (".php",)
    signature_patterns = (
        r"<\?php",
        r"^\s*\$\w+\s*=[^=>]",           # $total = ... at the start of a line
        r"foreach\s*\(\s*\$",             # foreach ($items ...
        r"\becho\s+[^;\n]*;",             # echo ...;  (bash echo has no ';')
        r"\bfunction\s+\w+\s*\(\s*[$)]",  # function f($x) / function f()
        r"\$this->\w+",
        r"->\w+\s*\(",
        r"=>",
        r"\$\w+\[",                        # $arr[...]
    )

    # ------------------------------------------------------------------
    # entry point
    # ------------------------------------------------------------------

    def translate(self, code: str):
        exp = self.new_explanation()
        try:
            text = code if isinstance(code, str) else str(code)
        except Exception:  # pragma: no cover - defensive
            return exp
        # join_wrapped_lines folds an Allman-style lone `{` back onto its
        # header line — PSR-12, the standard PHP style, puts every class and
        # function brace there, and left alone it reads as a step of its own.
        for clean in (_flatten_block_comments, _collapse_heredocs, _strip_tags,
                      join_wrapped_lines, _join_continuations,
                      _explode_one_line_blocks):
            try:
                text = clean(text)
            except Exception:  # pragma: no cover - defensive
                pass
        state = _State()
        try:
            state.with_fields = _classes_with_fields(text)
        except Exception:  # pragma: no cover - defensive
            pass
        for depth, line in iter_code_lines(text):
            try:
                self._handle_line(exp, depth, line, state)
            except Exception:
                exp.add(depth, f"Run this instruction: `{line.strip()}`")
        return exp

    # ------------------------------------------------------------------
    # one line at a time
    # ------------------------------------------------------------------

    def _handle_line(self, exp, depth: int, line: str, state: _State) -> None:
        # back out to the enclosing set of names once a function body ends
        while state.saved and state.saved[-1][0] > depth:
            _, known, shapes = state.saved.pop()
            state.known, state.shapes = known, shapes
        outer_known, outer_shapes = set(state.known), dict(state.shapes)
        masked = _mask(line)
        comment = None
        ci = masked.find("//")
        hm = re.search(r"#(?!\[)", masked)
        hi = hm.start() if hm else -1
        if ci != -1 and (hi == -1 or ci < hi):
            comment = line[ci + 2 :].strip()
            line = line[:ci].rstrip()
            masked = masked[:ci].rstrip()
        elif hi != -1:
            comment = line[hi + 1 :].strip()
            line = line[:hi].rstrip()
            masked = masked[:hi].rstrip()
        code = line.strip()

        # extra indent for lines living inside a switch's case bodies
        bonus = state.bonus.get(depth, 0)
        is_case = bool(re.match(r"^(case\b|default\s*:)", code))
        in_switch = state.kinds.get(depth, "") == "switch"
        if in_switch and not is_case and not code.startswith("}"):
            bonus += 1
        disp = depth + bonus

        if not code:
            if comment:
                exp.add(disp, f'Note from the programmer: "{comment}"')
            return

        # lines that begin by closing a block
        if code.startswith("}"):
            # a whole branch written on one line: `} else { echo "no"; }`.
            # Describe the header, then the steps, so nothing disappears.
            oneline = re.match(
                r"^(\}\s*(?:else\s*if|elseif)\s*\(.*\)\s*\{"
                r"|\}\s*else\s*\{"
                r"|\}\s*catch\s*\(.*\)\s*\{"
                r"|\}\s*finally\s*\{)(.*)\}\s*;?$",
                code,
            )
            if oneline:
                self._handle_line(exp, depth, oneline.group(1), state)
                steps = [s for s in _split_top(oneline.group(2), ";") if s]
                for step in steps:
                    self._handle_line(exp, depth + 1, step, state)
                if not steps:
                    exp.add(disp + 1, "There is nothing to do here.")
                if comment:
                    exp.add(disp, f'Note from the programmer: "{comment}"')
                return

            m = re.match(r"^\}\s*else\s*if\s*\((.*)\)\s*\{$", code) or re.match(
                r"^\}\s*elseif\s*\((.*)\)\s*\{$", code
            )
            if m:
                exp.add(disp, f"Otherwise, if {_cond(m.group(1))}, then do the following:")
            elif re.match(r"^\}\s*else\s*\{?:?$", code):
                exp.add(disp, "Otherwise, do the following instead:")
            elif re.match(r"^\}\s*while\s*\((.*)\)\s*;?$", code):
                m2 = re.match(r"^\}\s*while\s*\((.*)\)\s*;?$", code)
                exp.add(
                    disp,
                    f"Keep repeating those steps as long as {_cond(m2.group(1))} "
                    "(the check happens after each round).",
                )
            elif re.match(r"^\}\s*catch\s*\(", code):
                m2 = re.match(r"^\}\s*catch\s*\(\s*[\w\\|]*\s*\$(\w+)\s*\)\s*\{$", code)
                saved = (
                    f" (calling the problem {quote(m2.group(1))})" if m2 else ""
                )
                exp.add(
                    disp,
                    f"If anything went wrong in the part above{saved}, "
                    "do this instead:",
                )
            elif re.match(r"^\}\s*finally\s*\{$", code):
                exp.add(disp, "Finally, no matter what happened above:")
            else:
                # never let a line vanish: anything left over beyond the
                # closing brace itself is quoted rather than dropped
                if not re.fullmatch(r"[}\s;,)\]]*", code):
                    exp.add(disp, f"Run this instruction: `{code}`")
                if comment:
                    exp.add(disp, f'Note from the programmer: "{comment}"')
            return

        # split multiple statements sharing one line, e.g. `echo "hi"; $x = 1;`
        pieces = [p for p in _split_top(code, ";") if p]
        if not pieces:
            if comment:
                exp.add(disp, f'Note from the programmer: "{comment}"')
            return
        kind = "block"
        for piece in pieces:
            sentence, kind = self._statement(piece, state, depth)
            exp.add(disp, sentence)
        if comment:
            exp.add(disp, f'Note from the programmer: "{comment}"')

        if masked.count("{") - masked.count("}") > 0:
            state.kinds[depth + 1] = kind or "block"
            state.bonus[depth + 1] = bonus
            if kind == "function":
                # a fresh set of names: only this header's own inputs exist
                state.saved.append((depth + 1, outer_known, outer_shapes))
                state.known = set(state.last_params)
                state.shapes = {}
        elif kind == "function":
            # a set of instructions that opened and closed on this one line:
            # its inputs belong to it alone, not to the code that follows
            state.known, state.shapes = outer_known, outer_shapes

    # ------------------------------------------------------------------
    # statement dispatch
    # ------------------------------------------------------------------

    def _statement(self, code: str, state: _State, depth: int) -> tuple[str, str]:
        """Return (plain-English sentence, kind of block this line opens)."""
        code = code.strip()
        enclosing = state.kinds.get(depth, "")
        noun = state.class_noun(depth)

        # ---- classes, interfaces and traits ---------------------------
        m = re.match(
            r"^(?:final\s+|abstract\s+)*class\s+(\w+)"
            r"(?:\s+extends\s+([\w\\]+))?(?:\s+implements\s+[\w\\,\s]+)?\s*\{?\s*\}?$",
            code,
        )
        if m:
            name, parent = m.group(1), m.group(2)
            cnoun = _humanize_class(name)
            text = (
                f"Define a blueprint called {quote(name)} for making "
                f"{_pluralize(cnoun)}"
            )
            if parent:
                text += (
                    f" (each one is a special kind of {quote(parent)} and can do "
                    f"everything {_a(_humanize_class(parent))} can)"
                )
            if name in state.with_fields:
                return text + ". Each one keeps track of:", f"class:{name}"
            return text + ". It works like this:", f"class:{name}"

        m = re.match(r"^interface\s+(\w+)[\w\\,\s]*\{?$", code)
        if m:
            name = m.group(1)
            return (
                f"Define a role called {quote(name)}: anything counting as "
                f"{_a(_humanize_class(name))} must be able to do the following:",
                f"interface:{name}",
            )

        m = re.match(r"^trait\s+(\w+)\s*\{?$", code)
        if m:
            name = m.group(1)
            return (
                f"Define a reusable bundle of abilities called {quote(name)} "
                "that blueprints can borrow:",
                f"class:{name}",
            )

        # ---- things that only appear inside a class body --------------
        if enclosing.startswith("class:") or enclosing.startswith("interface:"):
            got = self._class_member(code, state, depth, noun, enclosing)
            if got:
                return got

        # ---- functions and methods -------------------------------------
        got = self._func_header(code, state, noun)
        if got:
            # a whole one-line body: `function f($x) { return $x; }`. It
            # opens and closes here, so no indented steps ever follow — left
            # alone, "Here is what it does:" is followed by nothing at all.
            masked = _mask(code)
            if masked.count("{") == 1 and masked.rstrip(" ;").endswith("}"):
                inside = code[masked.find("{") + 1 : code.rstrip(" ;").rfind("}")]
                steps = self._inline_steps(inside, state, depth)
                head = got[0].rstrip()
                if steps:
                    return f"{head} {steps[0].upper()}{steps[1:]}.", got[1]
                return f"{head} nothing — there are no steps inside.", got[1]
            return got

        # ---- control flow ----------------------------------------------
        m = re.match(r"^if\s*\(", code)
        if m:
            inner, j = _extract_paren(code, m.end() - 1)
            tail = code[j + 1 :].strip().rstrip(":").strip()
            if not tail or tail == "{":
                return f"If {_cond(inner)}, then do the following:", "block"
            # a whole one-line body: if (...) { do this; }
            if tail.startswith("{") and tail.endswith("}"):
                # ... with a one-line else branch hanging off it
                mt = re.match(r"^\{(.*)\}\s*else\s*\{(.*)\}$", _mask(tail), re.S)
                if mt:
                    yes = self._inline_steps(tail[mt.start(1) : mt.end(1)], state, depth)
                    no = self._inline_steps(tail[mt.start(2) : mt.end(2)], state, depth)
                    if yes and no:
                        return (
                            f"If {_cond(inner)}, then: {yes}. Otherwise: {no}.",
                            "block",
                        )
                    return f"Run this instruction: `{code}`", "block"
                if _closes_early(tail[1:-1]):
                    # more than one block shares the line (an `elseif` chain,
                    # say): quote it rather than describe it wrongly
                    return f"Run this instruction: `{code}`", "block"
                stmts = [s for s in _split_top(tail[1:-1], ";") if s]
                if len(stmts) == 1:
                    body, _ = self._statement(stmts[0], state, depth)
                    return f"{body.rstrip('.')}, but only if {_cond(inner)}.", "block"
                steps = self._inline_steps(tail[1:-1], state, depth)
                if steps:
                    return f"If {_cond(inner)}, then: {steps}.", "block"
                return f"If {_cond(inner)}, then do the following:", "block"
            body, _ = self._statement(tail.rstrip(";"), state, depth)
            return f"{body.rstrip('.')}, but only if {_cond(inner)}.", "block"

        m = re.match(r"^foreach\s*\(", code)
        if m:
            inner, j = _extract_paren(code, m.end() - 1)
            header = self._foreach_header(inner, state)
            return self._with_inline_body(header, code[j + 1 :], state, depth)

        m = re.match(r"^for\s*\(", code)
        if m:
            inner, j = _extract_paren(code, m.end() - 1)
            header = self._for_header(inner, state)
            return self._with_inline_body(header, code[j + 1 :], state, depth)

        m = re.match(r"^while\s*\(", code)
        if m:
            inner, j = _extract_paren(code, m.end() - 1)
            if inner.strip() == "true":
                header = (
                    "Keep repeating the following forever (a step inside "
                    "must stop it):",
                    "loop",
                )
            else:
                header = (
                    f"Keep repeating the following as long as {_cond(inner)}:",
                    "loop",
                )
            return self._with_inline_body(header, code[j + 1 :], state, depth)

        if re.match(r"^do\s*\{?$", code):
            return (
                "Do the following steps — they always run at least once:",
                "loop",
            )

        m = re.match(r"^switch\s*\(", code)
        if m:
            inner, _ = _extract_paren(code, m.end() - 1)
            return (
                f"Look at {_value_phrase(inner)} and pick whichever of the "
                "following cases matches:",
                "switch",
            )

        m = re.match(r"^case\s+(.+?)\s*:$", code)
        if m:
            vals = _join_or([_value(v) for v in _split_top(m.group(1), ",")])
            return f"If it is {vals}, then:", "block"
        if re.match(r"^default\s*:$", code):
            return "If none of the cases above matched, then:", "block"

        if code == "break" or re.match(r"^break\s+\d+$", code):
            near = state.nearest(depth, ("switch", "loop"))
            if near == "switch":
                return ("Stop here and leave this set of cases.", "block")
            return (
                "Stop repeating right here and move on to whatever comes "
                "after this repeating block.",
                "block",
            )
        if code == "continue" or re.match(r"^continue\s+\d+$", code):
            return (
                "Skip the rest of this round and start the next round.",
                "block",
            )

        if re.match(r"^try\s*\{?$", code):
            return "Try the following steps, ready to catch any problem:", "block"

        m = re.match(r"^throw\s+new\s+([\w\\]+)\s*\((.*)\)$", code)
        if m:
            args = _args_of(m.group(2))
            saying = f", complaining: {_value(args[0])}" if args else ""
            return f"Stop everything with an error{saying}.", "block"
        m = re.match(r"^throw\s+(.+)$", code)
        if m:
            return f"Stop everything with an error: {_value_phrase(m.group(1))}.", "block"

        # end-markers of the alternative `if (...):` style — nothing to say
        if re.match(r"^end(if|foreach|for|while|switch)$", code):
            return "", "block"

        m = re.match(r"^return$", code)
        if m:
            return (
                "Finish this set of instructions here and hand back nothing.",
                "block",
            )
        m = re.match(r"^return\s+(.+)$", code)
        if m:
            desc = _value_phrase(m.group(1))
            if ", with the blank" in desc or ", and otherwise" in desc:
                return f"Hand back {desc}.", "block"
            return f"Hand back {desc} as the answer.", "block"

        # ---- output ----------------------------------------------------
        m = re.match(r"^echo\b\s*(.*)$", code)
        if m:
            return self._echo_sentence(m.group(1)), "block"
        m = re.match(r"^print\b\s*(.*)$", code)
        if m and m.group(1).strip():
            return self._echo_sentence(m.group(1)), "block"
        m = re.match(r"^printf\s*\((.*)\)$", code)
        if m and _mask(code).endswith(")"):
            args = _args_of(m.group(1))
            if args:
                filled = _fill_format(args[0], args[1:])
                if filled is not None and len(args) > 1:
                    return (
                        f'Display the message "{filled}" on the screen — each part '
                        "in [square brackets] is filled in with that value.",
                        "block",
                    )
                if filled is not None:
                    return f'Display the message "{filled}" on the screen.', "block"
                return (
                    f"Display a message built from the pattern "
                    f"{_value(args[0])} on the screen.",
                    "block",
                )
        m = re.match(r"^(print_r|var_dump)\s*\((.*)\)$", code)
        if m and _mask(code).endswith(")"):
            what = _join([_value_phrase(a) for a in _args_of(m.group(2))])
            return (
                f"Display {what or 'a value'} on the screen, shown exactly the "
                "way the computer stores it.",
                "block",
            )

        # ---- bringing in other files -----------------------------------
        m = re.match(
            r"^(require_once|include_once|require|include)\s*\(?\s*(.+?)\s*\)?$", code
        )
        if m:
            kw, what = m.group(1), m.group(2)
            target = (
                f"the file {what}" if _STRING_LIT_RE.match(_mask(what))
                else f"the file named by {_value_phrase(what)}"
            )
            text = f"Bring in {target} and run what is inside it, so this program can use its code"
            if kw.endswith("_once"):
                text += " (but only if it has not been brought in already)"
            if kw.startswith("include"):
                text += " — if the file is missing, carry on anyway"
            return text + ".", "block"

        m = re.match(r"^global\s+(.+)$", code)
        if m:
            names = _join(
                [quote(n.lstrip("$")) for n in _split_top(m.group(1), ",")]
            )
            return (
                f"Use the value called {names} that belongs to the whole "
                "program, not just this set of instructions.",
                "block",
            )

        m = re.match(r"^unset\s*\((.*)\)$", code)
        if m:
            what = _join([_value(a) for a in _args_of(m.group(1))])
            return f"Throw away {what or 'that value'} — it no longer exists.", "block"

        m = re.match(r"^define\s*\((.*)\)$", code)
        if m and _mask(code).endswith(")"):
            args = _args_of(m.group(1))
            if len(args) == 2 and _STRING_LIT_RE.match(_mask(args[0])):
                return (
                    f"Create a fixed value called {quote(args[0][1:-1])} set to "
                    f"{_value_phrase(args[1])} — it never changes.",
                    "block",
                )
        m = re.match(r"^const\s+(\w+)\s*=\s*(.+)$", code)
        if m:
            return (
                f"Create a fixed value called {quote(m.group(1))} set to "
                f"{_value_phrase(m.group(2))} — it never changes.",
                "block",
            )

        m = re.match(r"^(exit|die)\s*(?:\(\s*(.*?)\s*\))?$", code)
        if m:
            if m.group(2):
                return (
                    f"Stop the program right here, showing {_value(m.group(2))}.",
                    "block",
                )
            return "Stop the program right here.", "block"

        # ---- counting up and down --------------------------------------
        m = re.match(r"^(?:\+\+)(.+)$", code) or re.match(r"^(.+?)\+\+$", code)
        if m:
            return f"Increase {self._target(m.group(1), state)} by 1.", "block"
        m = re.match(r"^(?:--)(.+)$", code) or re.match(r"^(.+?)--$", code)
        if m:
            return f"Decrease {self._target(m.group(1), state)} by 1.", "block"

        # ---- compound assignment ---------------------------------------
        got = self._compound_assign(code, state)
        if got:
            return got, "block"

        # ---- plain assignment ------------------------------------------
        i = _find_assign(code)
        if i != -1:
            return self._plain_assign(code[:i].strip(), code[i + 1 :].strip(), state)

        # ---- calls used as their own statement -------------------------
        call = self._call_stmt(code, state)
        if call:
            return call, "block"

        return f"Run this instruction: `{code}`", "block"

    # ------------------------------------------------------------------
    # class members: properties, constants, methods
    # ------------------------------------------------------------------

    def _class_member(
        self, code: str, state: _State, depth: int, noun: str | None, enclosing: str
    ) -> tuple[str, str] | None:
        noun = noun or "one of these"
        m = re.match(r"^(?:public\s+|private\s+|protected\s+)?const\s+(\w+)\s*=\s*(.+)$", code)
        if m:
            return (
                f"Every {noun} knows the fixed value {quote(m.group(1))} — "
                f"{_value_phrase(m.group(2))} (it never changes).",
                "block",
            )
        m = re.match(
            r"^(public|private|protected|var)\s+(static\s+)?"
            r"(?:\??[\w\\|]+\s+)?\$(\w+)(?:\s*=\s*(.+))?$",
            code,
        )
        if m:
            vis, static, pname, default = m.group(1), m.group(2), m.group(3), m.group(4)
            start = f", starting as {_value_phrase(default)}" if default else ""
            if static:
                return (
                    f"All {_pluralize(noun)} together share one value called "
                    f"{quote(pname)}{start}.",
                    "block",
                )
            text = f"Every {noun} keeps track of its own {quote(pname)}{start}"
            if vis == "private":
                text += " — only the {0}'s own instructions can touch it".format(noun)
            return text + ".", "block"
        m = re.match(r"^use\s+([\w\\]+(?:\s*,\s*[\w\\]+)*)$", code)
        if m:
            names = _join([quote(n.strip()) for n in m.group(1).split(",")])
            return (
                f"Borrow all the abilities from the bundle called {names}.",
                "block",
            )
        # ability listed inside an interface: public function area(): float;
        if enclosing.startswith("interface:"):
            fm = re.match(r"^(?:public\s+)?function\s+(\w+)\s*\(", code)
            if fm:
                params_str, j = _extract_paren(code, fm.end() - 1)
                gives = self._returns_prose(code[j + 1 :])
                needs = self._params_prose(params_str, state)
                return f"Be asked to {quote(fm.group(1))}{needs}{gives}.", "block"
        return None

    # ------------------------------------------------------------------
    # functions and methods
    # ------------------------------------------------------------------

    def _func_header(
        self, code: str, state: _State, noun: str | None
    ) -> tuple[str, str] | None:
        m = re.match(
            r"^((?:(?:public|private|protected|final|abstract|static)\s+)*)"
            r"function\s+&?(\w+)\s*\(",
            code,
        )
        if not m:
            return None
        mods = m.group(1)
        name = m.group(2)
        params_str, j = _extract_paren(code, m.end() - 1)
        needs = self._params_prose(params_str, state)
        gives = self._returns_prose(code[j + 1 :])
        private = "private" in mods or "protected" in mods
        static = "static" in mods
        if noun and name == "__construct":
            text = f"Explain how each new {noun} is set up the moment it is created"
            if needs:
                text += needs.replace(
                    ". To use it, you give it", ". To make one, you give it", 1
                )
            return text + ". The setup steps are:", "function"
        if noun and name == "__toString":
            return (
                f"Explain how {_a(noun)} describes itself whenever it is "
                "shown as text:",
                "function",
            )
        if noun:
            text = f"Give every {noun} an ability called {quote(name)}"
            if private:
                text += f" (only the {noun}'s own code may use it)"
            if static:
                text += f" (the blueprint itself carries these out, not any single {noun})"
            return text + f"{needs}{gives}. Here is what it does:", "function"
        return (
            f"Define a set of instructions called {quote(name)}{needs}{gives}. "
            "Here is what it does:",
            "function",
        )

    def _params_prose(self, params_str: str, state: _State) -> str:
        params = _args_of(params_str)
        state.last_params = []
        if not params:
            return ". It needs nothing to start"
        descs = []
        for p in params:
            pm = re.match(
                r"^(\??[\w\\|]+\s+)?(&)?(\.\.\.)?\$(\w+)(?:\s*=\s*(.+))?$",
                p.strip(),
            )
            if not pm:
                descs.append(f"`{p}`")
                continue
            kind, byref, spread, pname, default = pm.groups()
            state.known.add(pname)
            state.last_params.append(pname)
            # the declared kind of value, when the programmer wrote one down.
            # A spread input collects many values, so its declared kind
            # describes each one, not the collection — saying it here would
            # name the wrong thing, so it is left out.
            named_kind = bool(kind) and kind.strip().lower() not in _NOT_A_KIND
            words = _type_words(kind) if named_kind and not spread else ""
            extra = ""
            if default:
                extra = f"if no value is given, it starts as {_value(default)}"
            elif spread:
                extra = "which collects any number of extra inputs"
            elif byref:
                extra = "handed over directly, so changes to it stick"
            inside = ", and ".join(bit for bit in (words, extra) if bit)
            desc = quote(pname) + (f" ({inside})" if inside else "")
            descs.append(desc)
        if len(descs) == 1:
            return f". To use it, you give it {descs[0]}"
        return f". To use it, you give it {_join(descs)}"

    @staticmethod
    def _returns_prose(rest: str) -> str:
        m = re.match(r"^\s*:\s*(\??[\w\\|]+)", rest)
        if not m:
            return ""
        t = m.group(1)
        if t.lstrip("?").lower() == "void":
            return ". It hands nothing back"
        return f". When it finishes, it hands back {_type_words(t)}"

    # ------------------------------------------------------------------
    # loop headers
    # ------------------------------------------------------------------

    def _with_inline_body(
        self,
        header: tuple[str, str],
        tail: str,
        state: _State,
        depth: int,
    ) -> tuple[str, str]:
        """Fold a whole one-line loop body into its header sentence.

        ``while ($i < 3) { echo $i; }`` opens and closes on one line, so no
        indented steps ever follow — the body has to be spelled out here or
        the reader is promised steps that never appear.
        """
        tail = tail.strip()
        if tail.startswith("{") and tail.endswith("}"):
            inside = tail[1:-1]
        elif tail and not tail.startswith("{") and tail not in (":", ";"):
            inside = tail  # a body written without braces: while (...) echo $i;
        else:
            return header
        sentence = header[0].strip()
        head = re.sub(r"\bthe following\b", "this", sentence).rstrip(":").rstrip()
        cut = re.search(r",?\s*(?:and\s+|then\s+)?do this$", head)
        if cut:
            head, joiner = head[: cut.start()], ": "
        else:
            joiner = ", each time: "
        steps = self._inline_steps(inside, state, depth)
        if not steps:
            return f"{head} — but there are no steps inside.", "block"
        return f"{head}{joiner}{steps}.", "block"

    def _inline_steps(self, src: str, state: _State, depth: int) -> str:
        """Describe the steps of a one-line body as a single run-on clause."""
        parts = []
        for piece in _split_top(src, ";"):
            if not piece:
                continue
            body, _ = self._statement(piece, state, depth)
            parts.append(_lower_first(body.strip().rstrip(".")))
        return "; then ".join(parts)

    def _foreach_header(self, inner: str, state: _State) -> tuple[str, str]:
        m = re.match(
            r"^(?P<subj>.+?)\s+as\s+(?:\$(?P<k>\w+)\s*=>\s*)?&?\s*\$(?P<v>\w+)$",
            inner.strip(),
        )
        if not m:
            return (
                f"Go through {_value_phrase(inner)} one item at a time and do "
                "the following:",
                "loop",
            )
        subj_src = m.group("subj").strip()
        if _VAR_RE.match(subj_src) and subj_src[1:] in state.shapes:
            subj = f"the {state.shapes[subj_src[1:]]} {quote(subj_src[1:])}"
        else:
            subj = _value_phrase(subj_src)
        key, val = m.group("k"), m.group("v")
        state.known.add(val)
        if key:
            state.known.add(key)
            return (
                f"Go through {subj} one entry at a time; call each label "
                f"{quote(key)} and its paired value {quote(val)}, "
                "and do the following:",
                "loop",
            )
        return (
            f"Go through {subj} one item at a time; call each one "
            f"{quote(val)} and do the following:",
            "loop",
        )

    def _for_header(self, inner: str, state: _State) -> tuple[str, str]:
        parts = _split_top(inner, ";")
        if len(parts) == 3:
            init, cond, post = parts
            m1 = re.match(r"^\$(\w+)\s*=\s*(-?\d+)$", init)
            m2 = re.match(r"^\$(\w+)\s*(<|<=)\s*(-?\d+)$", cond)
            plain_post = post.replace(" ", "")
            simple_post = m1 is not None and plain_post in (
                f"${m1.group(1)}++",
                f"++${m1.group(1)}",
                f"${m1.group(1)}+=1",
            )
            if m1 and m2 and m1.group(1) == m2.group(1) and simple_post:
                start, op, end = int(m1.group(2)), m2.group(2), int(m2.group(3))
                count = end - start + (1 if op == "<=" else 0)
                v = quote(m1.group(1))
                state.known.add(m1.group(1))
                if count > 0:
                    if start == 0 and op == "<":
                        return (
                            f"Repeat the following {count} times, counting {v} "
                            "up from 0:",
                            "loop",
                        )
                    last = end if op == "<=" else end - 1
                    return (
                        f"Repeat the following {count} times, counting {v} "
                        f"from {start} up to {last}:",
                        "loop",
                    )
            bits = []
            if init.strip():
                s, _ = self._statement(init, _State(), 0)
                bits.append("to start, " + s[0].lower() + s[1:].rstrip("."))
            if cond.strip():
                bits.append(f"keep going as long as {_cond(cond)}")
            if post.strip():
                s, _ = self._statement(post, _State(), 0)
                bits.append("after each round, " + s[0].lower() + s[1:].rstrip("."))
            return "Repeat the following (" + "; ".join(bits) + "):", "loop"
        return f"Keep repeating the following as long as {_cond(inner)}:", "loop"

    # ------------------------------------------------------------------
    # output
    # ------------------------------------------------------------------

    def _echo_sentence(self, argstr: str) -> str:
        argstr = _strip_parens(argstr.strip())
        if not argstr:
            return "Display a blank line on the screen."
        parts = [p for p in _split_top(argstr, ",") if p and not _is_blank_text(p)]
        if not parts:
            return "Display a blank line on the screen."
        if len(parts) > 1:
            return (
                f"Display {_join([_value_phrase(p) for p in parts])} on the screen."
            )
        expr = parts[0]
        pieces = _split_concat(expr) or [expr]
        pieces = [p for p in pieces if not _is_blank_text(p)]
        if not pieces:
            return "Display a blank line on the screen."
        merged = _template_of(pieces)
        if merged:
            template, fills = merged
            template = template.strip()
            if not fills:
                return f'Display the message "{template}" on the screen.'
            if template.replace("_", "").strip() == "" and len(fills) == 1:
                return f"Display {fills[0]} on the screen."
            if len(fills) == 1:
                return (
                    f'Display the message "{template}" on the screen, '
                    f"filling the blank in with {fills[0]}."
                )
            return (
                f'Display the message "{template}" on the screen, '
                f"filling the blanks in with {_join(fills)} (in that order)."
            )
        if len(pieces) == 1:
            single = pieces[0]
            call = _split_call(single)
            if call:
                head, inner = call
                args = _args_of(inner)
                giving = (
                    f", giving it {_join([_value_phrase(a) for a in args])},"
                    if args
                    else ""
                )
                if _IDENT_RE.match(head):
                    desc = _call_value(head, inner, 0)
                    if not desc.startswith("the answer from running"):
                        return f"Display {desc} on the screen."
                    return (
                        f"Run the set of instructions called {quote(head)}"
                        f"{giving} and display whatever it hands back on the screen."
                    )
                m = re.fullmatch(r"\$(\w+)->(\w+)", head)
                if m:
                    return (
                        f"Ask {quote(m.group(1))} to carry out its "
                        f"{quote(m.group(2))} instructions{giving} and display "
                        "whatever it hands back on the screen."
                    )
            return f"Display {_value_phrase(single)} on the screen."
        return (
            f"Display {_join([_value_phrase(p) for p in pieces])}, all joined "
            "together, on the screen."
        )

    # ------------------------------------------------------------------
    # assignments
    # ------------------------------------------------------------------

    def _target(self, target: str, state: _State) -> str:
        target = target.strip()
        m = re.fullmatch(r"\$this->(\w+)", target)
        if m:
            return f"this object's own {quote(m.group(1))}"
        if _VAR_RE.match(target):
            return quote(target[1:])
        chain = _split_subscripts(target)
        if chain and all(chain[1]):
            return _subscript_desc(chain[0], chain[1], 0)
        m = re.fullmatch(r"\$(\w+)->(\w+)", target)
        if m:
            return f"the {quote(m.group(2))} of {quote(m.group(1))}"
        m = re.fullmatch(r"(?:self|static)::\$(\w+)", target)
        if m:
            return f"the blueprint's shared value {quote(m.group(1))}"
        return f"`{target}`"

    def _compound_assign(self, code: str, state: _State) -> str | None:
        for op in ("**=", "??=", ".=", "+=", "-=", "*=", "/=", "%="):
            i = _find_top(code, op)
            if i <= 0:
                continue
            target = code[:i].strip()
            value = code[i + len(op) :].strip()
            if not target or not value:
                return None
            t = self._target(target, state)
            v = _value_phrase(value)
            if op == ".=":
                return f"Add {v} onto the end of the text in {t}."
            if op == "??=":
                return f"If {t} has no value yet, set it to {v}."
            if op == "+=":
                return f"Increase {t} by {v}."
            if op == "-=":
                return f"Decrease {t} by {v}."
            if op == "*=":
                return f"Multiply {t} by {v}."
            if op == "/=":
                return f"Divide {t} by {v}."
            if op == "**=":
                return f"Raise {t} to the power of {v}."
            return f"Replace {t} with the remainder of dividing it by {v}."
        return None

    def _plain_assign(
        self, left: str, right: str, state: _State
    ) -> tuple[str, str]:
        # [$a, $b] = ...  /  list($a, $b) = ...
        m = re.match(r"^(?:list\s*\((.*)\)|\[(.*)\])$", left)
        if m:
            names = _args_of(m.group(1) or m.group(2) or "")
            if names and all(_VAR_RE.match(n) for n in names):
                for n in names:
                    state.known.add(n[1:])
                return (
                    f"Split {_value_phrase(right)} into pieces called "
                    + _join([quote(n[1:]) for n in names])
                    + ".",
                    "block",
                )

        # $arr[] = value  — append to a list
        m = re.fullmatch(r"\$(\w+)(?:->(\w+))?\[\]", left)
        if m:
            base = (
                f"this object's own {quote(m.group(2))}"
                if m.group(1) == "this" and m.group(2)
                else quote(m.group(1))
            )
            return (
                f"Add {_value_phrase(right)} to the end of the list {base}.",
                "block",
            )

        # $arr[key] = value — store under a label
        chain = _split_subscripts(left)
        if chain and all(chain[1]):
            base, keys = chain
            key = keys[0]
            if len(keys) == 1 and _VAR_RE.match(base) and (
                _STRING_LIT_RE.match(_mask(key)) or _VAR_RE.match(key)
            ):
                keyd = (
                    f"the label held in {quote(key[1:])}" if _VAR_RE.match(key)
                    else "the label " + _value(key)
                )
                return (
                    f"In {quote(base[1:])}, store {_value_phrase(right)} "
                    f"under {keyd}.",
                    "block",
                )
            # a table of tables: every layer gets named, so no reader is told
            # about an entry whose label is really two labels glued together
            return (
                f"Change {_subscript_desc(base, keys, 0)} to "
                f"{_value_phrase(right)}.",
                "block",
            )

        # $this->prop = ...
        m = re.fullmatch(r"\$this->(\w+)", left)
        if m:
            prop = m.group(1)
            if right.strip() == "$" + prop:
                return (
                    f"Store the input {quote(prop)} as this object's own "
                    f"{quote(prop)}.",
                    "block",
                )
            grow = _accumulate_sentence(
                f"this object's own {quote(prop)}", left, right
            )
            if grow:
                return grow, "block"
            return (
                f"Set this object's own {quote(prop)} to {_value_phrase(right)}.",
                "block",
            )

        if not _VAR_RE.match(left):
            t = self._target(left, state)
            if t.startswith("`"):
                return f"Run this instruction: `{left} = {right}`", "block"
            return f"Change {t} to {_value_phrase(right)}.", "block"

        name = left[1:]
        is_new = name not in state.known
        state.known.add(name)

        # $x = $x + n  and friends read better as grow/shrink sentences. The
        # value is plainly already there — it is being added to — so this wins
        # even when the walker has not seen the name before.
        grow = _accumulate_sentence(quote(name), left, right)
        if grow:
            return grow, "block"

        # friendlier creation sentences for common shapes
        if right.startswith("[") and _mask(right).endswith("]"):
            desc = _array_value(right[1:-1], 0)
            state.shapes[name] = (
                "lookup table" if desc.startswith("a lookup table") else "list"
            )
            return self._array_create(name, desc, is_new), "block"
        m = re.match(r"^array\s*\((.*)\)$", right, re.S)
        if m and _mask(right).endswith(")"):
            desc = _array_value(m.group(1), 0)
            state.shapes[name] = (
                "lookup table" if desc.startswith("a lookup table") else "list"
            )
            return self._array_create(name, desc, is_new), "block"
        m = re.match(r"^new\s+([\w\\]+)\s*(?:\((.*)\))?$", right)
        if m:
            cnoun = _humanize_class(m.group(1))
            args = _args_of(m.group(2)) if m.group(2) else []
            using = (
                f", using {_join([_value_phrase(a) for a in args])}," if args else ""
            )
            return (
                f"Create a brand-new {cnoun}{using} and call it {quote(name)}.",
                "block",
            )
        m = re.match(r"^(?:function|fn)\s*\(", right)
        if m:
            return (
                f"Create a value called {quote(name)} that holds its own small "
                "set of instructions, to run later.",
                "block",
            )
        if is_new:
            return (
                f"Create a value called {quote(name)} and set it to "
                f"{_value_phrase(right)}.",
                "block",
            )
        return f"Change {quote(name)} to {_value_phrase(right)}.", "block"

    @staticmethod
    def _array_create(name: str, desc: str, is_new: bool) -> str:
        verb = "Create" if is_new else "Now make"
        if desc == "an empty list":
            return (
                f"{verb} an empty list called {quote(name)} "
                "(items can be added to it later)."
            )
        if desc.startswith("a list containing "):
            return f"{verb} a list called {quote(name)} containing {desc[18:]}."
        if desc.startswith("a lookup table where "):
            return f"{verb} a lookup table called {quote(name)}, where {desc[21:]}."
        return f"{verb} a value called {quote(name)}: {desc}."

    # ------------------------------------------------------------------
    # calls used as statements
    # ------------------------------------------------------------------

    def _call_stmt(self, code: str, state: _State) -> str | None:
        # A chained call (`$a->one()->two()`) gives no head here, so it never
        # gets described with an input it was never handed.
        call = _split_call(code)
        if not call:
            return None
        head, inner = call
        args = _args_of(inner)
        giving = (
            f", giving it {_join([_value_phrase(a) for a in args])}" if args else ""
        )
        # $obj->method(args) and $this->method(args)
        m = re.fullmatch(r"\$this->(\w+)", head)
        if m:
            return (
                f"Have this object carry out its own {quote(m.group(1))} "
                f"instructions{giving}."
            )
        m = re.fullmatch(r"\$(\w+)->(\w+)", head)
        if m:
            return (
                f"Tell {quote(m.group(1))} to carry out its {quote(m.group(2))} "
                f"instructions{giving}."
            )
        # parent:: / Class:: calls
        if head == "parent::__construct":
            return (
                "First do the setup steps from the blueprint this one builds "
                f"on{giving}."
            )
        m = re.fullmatch(r"parent::(\w+)", head)
        if m:
            return (
                f"Do what the original {quote(m.group(1))} instructions (from "
                f"the blueprint this one builds on) would do{giving}."
            )
        m = re.fullmatch(r"([\w\\]+)::(\w+)", head)
        if m:
            owner = (
                "this blueprint" if m.group(1) in ("self", "static")
                else quote(m.group(1))
            )
            return (
                f"Run the {quote(m.group(2))} instructions kept by "
                f"{owner}{giving}."
            )
        # plain function calls, with friendlier wording for common ones
        if not _IDENT_RE.match(head):
            return None
        target = head
        n = len(args)
        if target == "array_push" and n >= 2:
            vals = _join([_value_phrase(a) for a in args[1:]])
            return f"Add {vals} to the end of the list {_value(args[0])}."
        if target == "array_pop" and n == 1:
            return f"Remove the last item from {_value(args[0])}."
        if target == "array_shift" and n == 1:
            return f"Remove the first item from {_value(args[0])}."
        if target == "array_unshift" and n >= 2:
            vals = _join([_value_phrase(a) for a in args[1:]])
            return f"Add {vals} to the front of the list {_value(args[0])}."
        if target == "sort" and n == 1:
            return (
                f"Rearrange the items of {_value(args[0])} into order "
                "(smallest or A-to-Z first)."
            )
        if target == "rsort" and n == 1:
            return (
                f"Rearrange the items of {_value(args[0])} into reverse order "
                "(largest or Z-to-A first)."
            )
        if target == "sleep" and n == 1:
            a = args[0].strip()
            unit = "second" if a == "1" else "seconds"
            return f"Pause the program for {_value(args[0])} {unit}."
        if target == "error_log" and n >= 1:
            return f"Write {_value_phrase(args[0])} into the error notebook."
        if target == "session_start":
            return (
                "Start remembering notes about this visitor from one page "
                "to the next."
            )
        if target == "header" and n >= 1:
            return (
                f"Send the note {_value(args[0])} to the visitor's browser "
                "before the page itself."
            )
        return f"Run the set of instructions called {quote(target)}{giving}."
