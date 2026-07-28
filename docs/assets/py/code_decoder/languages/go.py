"""Plain-English translator for Go.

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

# ---------------------------------------------------------------------------
# low-level text helpers
# ---------------------------------------------------------------------------

# Same literal shapes core.mask_strings recognizes, but substituted with a
# length-preserving filler so character positions found in the masked line
# can be used to slice the original line.
_STRING_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
    r"|`[^`]*`"
)

_IDENT_RE = re.compile(r"^[A-Za-z_]\w*$")
_SELECTOR_RE = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+$")
_NUMBER_RE = re.compile(r"^-?\d+(?:\.\d+)?$")
_STRING_LIT_RE = re.compile(r'^"(?:\\.|[^"\\])*"$|^`[^`]*`$')
_FMT_VERB_RE = re.compile(r"%(?:[-+ #0]*\d*(?:\.\d+)?[a-zA-Z]|%)")

# How many layers of wrapping parentheses we bother to peel before giving up
# and quoting the expression verbatim (keeps pathological input fast).
_MAX_PAREN_LAYERS = 64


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


def _find_assign(code: str) -> int:
    """Index of a plain '=' (not ==, :=, <=, +=, ...), or -1."""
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
            if before not in "=!<>+-*/%:&|" and after != "=":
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


def _strip_parens(expr: str) -> str:
    """Remove one redundant layer of wrapping parentheses, if present."""
    expr = expr.strip()
    guard = 0
    while expr.startswith("(") and expr.endswith(")"):
        # Depth cap: pathologically nested input degrades to the verbatim
        # backtick fallback rather than costing quadratic time.
        guard += 1
        if guard > _MAX_PAREN_LAYERS:
            break
        inner, j = _extract_paren(expr, 0)
        if j == len(expr) - 1:
            expr = inner.strip()
        else:
            break
    return expr


_TYPE_BRACE_RE = re.compile(r"\b(?:struct|interface)\s*$")


def _body_brace(code: str) -> int:
    """Index of the first '{' that opens a body, or -1.

    Braces inside strings, inside `(`/`[`, and the ones belonging to a
    `struct{...}` / `interface{...}` type are all stepped over.
    """
    masked = _mask(code)
    depth, skip = 0, 0
    for i, ch in enumerate(masked):
        if skip:
            if ch == "{":
                skip += 1
            elif ch == "}":
                skip -= 1
        elif ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == "{":
            j = i - 1
            while j >= 0 and masked[j] in " \t":
                j -= 1
            before = masked[max(0, j - 9) : j + 1]
            if depth == 0 and not _TYPE_BRACE_RE.search(before):
                return i
            skip = 1
    return -1


def _expand_one_line_funcs(code: str) -> str:
    """Rewrite `func f() { a; b }` across lines so its steps get explained."""
    out: list[str] = []
    for line in code.split("\n"):
        stripped = line.strip()
        rewritten = None
        if re.match(r"^func\b", stripped) and stripped.endswith("}"):
            open_i = _body_brace(stripped)
            if open_i != -1:
                masked = _mask(stripped)
                depth = 0
                close_i = -1
                for k in range(open_i, len(masked)):
                    if masked[k] == "{":
                        depth += 1
                    elif masked[k] == "}":
                        depth -= 1
                        if depth == 0:
                            close_i = k
                            break
                if close_i == len(stripped) - 1:
                    indent = line[: len(line) - len(line.lstrip())]
                    header = stripped[:open_i].rstrip()
                    body = stripped[open_i + 1 : close_i].strip()
                    rewritten = [f"{indent}{header} {{"]
                    for part in _split_top(body, ";"):
                        if part.strip():
                            rewritten.append(f"{indent}\t{part.strip()}")
                    rewritten.append(indent + "}")
        if rewritten is None:
            out.append(line)
        else:
            out.extend(rewritten)
    return "\n".join(out)


_PAREN_DECL_OPEN = re.compile(r"^\s*(?:import|var|const|type)\s*\(\s*$")
_PAREN_DECL_CLOSE = re.compile(r"^\s*\)\s*$")


def _join_wrapped(code: str) -> str:
    """:func:`join_wrapped_lines`, but leaving ``import ( ... )`` blocks alone.

    gofmt splits a long call or signature across lines and each half then reads
    as its own instruction, so those want rejoining. An ``import``/``var``/
    ``const`` block spans lines on purpose — every entry is a step of its own —
    so those stretches are passed through untouched.
    """
    lines = code.splitlines()
    out: list[str] = []
    buf: list[str] = []
    i = 0
    while i < len(lines):
        if _PAREN_DECL_OPEN.match(lines[i]):
            if buf:
                out.append(join_wrapped_lines("\n".join(buf)))
                buf = []
            out.append(lines[i])
            i += 1
            while i < len(lines):
                out.append(lines[i])
                i += 1
                if _PAREN_DECL_CLOSE.match(out[-1]):
                    break
            continue
        buf.append(lines[i])
        i += 1
    if buf:
        out.append(join_wrapped_lines("\n".join(buf)))
    return "\n".join(out)


def _join(items: list[str]) -> str:
    """Join descriptions like prose: a, b and c."""
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


# ---------------------------------------------------------------------------
# vocabulary: packages and types in plain words
# ---------------------------------------------------------------------------

_PACKAGES = {
    "fmt": "ready-made tools for showing text on the screen and shaping messages",
    "time": "ready-made tools for working with clocks, dates and delays",
    "math": "ready-made tools for doing math calculations",
    "math/rand": "ready-made tools for picking random numbers",
    "strings": "ready-made tools for working with pieces of text",
    "strconv": "ready-made tools for turning text into numbers and back",
    "os": "ready-made tools for talking to the computer itself",
    "errors": "ready-made tools for creating error reports",
    "sort": "ready-made tools for putting things in order",
    "sync": "ready-made tools for coordinating background tasks",
    "net/http": "ready-made tools for talking to websites",
    "bufio": "ready-made tools for reading input a piece at a time",
    "io": "basic ready-made tools for reading and writing data",
    "log": "ready-made tools for writing progress and error messages",
}

_BASIC_TYPES = {
    "int": ("a whole number", "whole numbers"),
    "int8": ("a whole number", "whole numbers"),
    "int16": ("a whole number", "whole numbers"),
    "int32": ("a whole number", "whole numbers"),
    "int64": ("a whole number", "whole numbers"),
    "uint": ("a whole number (never negative)", "whole numbers"),
    "uint8": ("a whole number (never negative)", "whole numbers"),
    "uint16": ("a whole number (never negative)", "whole numbers"),
    "uint32": ("a whole number (never negative)", "whole numbers"),
    "uint64": ("a whole number (never negative)", "whole numbers"),
    "float32": ("a number with decimals", "numbers"),
    "float64": ("a number with decimals", "numbers"),
    "string": ("some text", "pieces of text"),
    "bool": ("a true/false value", "true/false values"),
    "error": ("an error report (empty if nothing went wrong)", "error reports"),
    "byte": ("a small whole number", "small whole numbers"),
    "rune": ("a single character", "single characters"),
}


def _type_words(t: str | None, plural: bool = False) -> str:
    t = (t or "").strip().lstrip("*").strip()
    if not t:
        return "values" if plural else "a value"
    if t.startswith("..."):
        return "any number of " + _type_words(t[3:], plural=True)
    if t.startswith("[]"):
        inner = _type_words(t[2:], plural=True)
        return ("lists of " + inner) if plural else ("a list of " + inner)
    m = re.match(r"^map\[([^\]]+)\](.+)$", t)
    if m:
        k = _type_words(m.group(1), plural=True)
        v = _type_words(m.group(2), plural=True)
        core = f"a lookup table matching {k} to {v}"
        return ("lookup tables (" + k + " to " + v + ")") if plural else core
    if t.startswith("<-chan"):
        inner = _type_words(t[6:], plural=True)
        return (
            f"a message channel carrying {inner}, which it can only "
            "receive from"
        )
    if t.startswith("chan<-"):
        inner = _type_words(t[6:], plural=True)
        return (
            f"a message channel carrying {inner}, which it can only "
            "send into"
        )
    if t.startswith("chan "):
        inner = _type_words(t[5:], plural=True)
        return f"a message channel for passing {inner} between parts of the program"
    if t in _BASIC_TYPES:
        return _BASIC_TYPES[t][1 if plural else 0]
    if _IDENT_RE.match(t) or _SELECTOR_RE.match(t):
        return f"'{t}' values" if plural else f"a '{t}'"
    return f"`{t}` values" if plural else f"a `{t}`"


def _plural_noun(name: str) -> str:
    word = name.lower()
    if word.endswith(("s", "x", "ch", "sh")):
        return word + "es"
    if word.endswith("y") and len(word) > 1 and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    return word + "s"


def _is_err_name(name: str) -> bool:
    return name == "err" or name.lower().endswith("err") or name.lower().endswith("error")


# ---------------------------------------------------------------------------
# expressions in plain words
# ---------------------------------------------------------------------------

def _fill_format(fmt_literal: str, args: list[str]) -> str | None:
    """Turn a Printf pattern plus its values into "Day [i]: [temp]" text."""
    if not _STRING_LIT_RE.match(fmt_literal):
        return None
    body = fmt_literal[1:-1].replace("\\n", "\n").replace("\\t", " ")
    real_verbs = [v for v in _FMT_VERB_RE.findall(body) if v != "%%"]
    if len(real_verbs) != len(args):
        return None
    it = iter(args)

    def repl(m: re.Match) -> str:
        if m.group(0) == "%%":
            return "%"
        a = next(it).strip()
        # Simple names and arithmetic read fine as-is; describe anything else.
        if re.match(r"^[\w.\s()+\-*/]+$", a) and "(" not in a:
            return "[" + a + "]"
        return "[" + _value(a) + "]"

    filled = _FMT_VERB_RE.sub(repl, body)
    return " ".join(filled.split())


def _call_parts(expr: str) -> tuple[str, str] | None:
    """If expr is exactly one call like name(args) or a.b(args), split it."""
    m = re.match(r"^(\w+(?:\.\w+)*)\(", expr.strip())
    if not m:
        return None
    expr = expr.strip()
    inner, j = _extract_paren(expr, len(m.group(1)))
    if j == len(expr) - 1:
        return m.group(1), inner
    return None


def _args_of(argstr: str) -> list[str]:
    return [a for a in _split_top(argstr, ",") if a]


def _arith(expr: str, d: int) -> str | None:
    """Describe an expression joined by one kind of + - * / % operator."""
    masked = _mask(expr)
    ops: list[tuple[int, str]] = []
    depth, prev = 0, ""
    for i, ch in enumerate(masked):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch in "+-*/%":
            nxt = masked[i + 1] if i + 1 < len(masked) else ""
            if nxt == "=" or nxt == ch:
                pass  # += or ++ etc., not arithmetic
            elif ch == "-" and (prev == "" or prev in "+-*/%(,[{<>=&|:"):
                pass  # unary minus
            elif ch == "*" and (prev == "" or prev in "+-*/%(,[{<>=&|:!"):
                pass  # `*p` reaches through a pointer; it is not multiplying
            else:
                ops.append((i, ch))
        if not ch.isspace():
            prev = ch
    if not ops:
        return None
    kinds = {c for _, c in ops}
    if len(kinds) != 1:
        return None
    op = kinds.pop()
    pieces, start = [], 0
    for i, _ in ops:
        pieces.append(expr[start:i])
        start = i + 1
    pieces.append(expr[start:])
    descs = [_value(p, d + 1) for p in pieces]
    if op == "%" and len(pieces) == 2:
        return f"the remainder of dividing {descs[0]} by {descs[1]}"
    if op == "%":
        return None
    if op == "+" and any(p.strip().startswith(('"', "`")) for p in pieces):
        return " joined together with ".join(descs)
    word = {"+": " plus ", "-": " minus ", "*": " times ", "/": " divided by "}[op]
    return word.join(descs)


_SELF_OP_VERBS = {
    "+": "Increase",
    "-": "Decrease",
    "*": "Multiply",
    "/": "Divide",
}


def _accum_parts(left: str, right: str) -> tuple[str, list[str]] | None:
    """For ``total = total + price``, return ``("+", ["price"])`` — or None.

    Spelling that out as "change 'total' to 'total' plus 'price'" restates the
    code instead of explaining it, so the caller says "Increase ... by ..."
    instead. ``total = total * 3`` reads as "Multiply ... by ..." the same way.
    Only ``+ - * /`` qualify, and only when the target really is the first of
    the values being worked on.
    """
    left = left.strip()
    if not left:
        return None
    masked = _mask(right)
    ops: list[int] = []
    kinds: set[str] = set()
    depth, prev = 0, ""
    for i, ch in enumerate(masked):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0 and ch in "+-*/%":
            nxt = masked[i + 1] if i + 1 < len(masked) else ""
            if nxt == "=" or nxt == ch:
                pass  # += or ++ etc., not arithmetic
            elif ch == "-" and (prev == "" or prev in "+-*/%(,[{<>=&|:"):
                pass  # unary minus
            elif ch == "*" and (prev == "" or prev in "+-*/%(,[{<>=&|:!"):
                pass  # `*p` reaches through a pointer; it is not multiplying
            else:
                ops.append(i)
                kinds.add(ch)
        if not ch.isspace():
            prev = ch
    if len(kinds) != 1:
        return None
    op = kinds.pop()
    if op not in "+-*/":
        return None
    pieces, start = [], 0
    for i in ops:
        pieces.append(right[start:i].strip())
        start = i + 1
    pieces.append(right[start:].strip())
    if op in "*/":
        # Only one extra piece is safe here: `total / a / b` divides by both,
        # which is not the same as dividing by `a / b`, and whole-number
        # division makes even `total * a / b` a different sum from `a / b`.
        if len(pieces) == 2 and pieces[0] == left:
            return op, pieces[1:]
        return None
    if pieces[0] == left:
        return op, pieces[1:]
    # `total = 1 + total` adds up to the same thing; subtracting does not.
    if op == "+" and len(pieces) == 2 and pieces[1] == left:
        return op, [pieces[0]]
    return None


def _position_phrase(idx: str, base: str, d: int) -> str:
    idx = idx.strip()
    if _STRING_LIT_RE.match(idx):
        return f"the entry stored under {idx} in {quote(base)}"
    ordinal = {"0": "first", "1": "second", "2": "third"}.get(idx)
    if ordinal:
        return f"the {ordinal} item in {quote(base)}"
    # `xs[len(xs)-1]` otherwise reads "at position the number of items in 'xs'
    # minus 1 in 'xs'", which nobody can follow.
    m = _LAST_ITEM_RE.fullmatch(idx)
    if m and m.group(1).strip() == base.strip():
        return f"the last item in {quote(base)}"
    return f"the item at position {_value(idx, d + 1)} in {quote(base)}"


_LAST_ITEM_RE = re.compile(r"len\(\s*([^()]*?)\s*\)\s*-\s*1")


_BASE_NAME_RE = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$")
_FIELD_TAIL_RE = re.compile(r"(?:\.[A-Za-z_]\w*)+$")


def _index_parts(expr: str) -> tuple[str, str, str] | None:
    """Split a lookup into (name, what is in the brackets, trailing fields).

    ``xs[i]`` gives ``("xs", "i", "")`` and ``l.tasks[i].Title`` gives
    ``("l.tasks", "i", ".Title")``. The opening ``[`` is found by counting
    brackets back from the closing one, so an expression that merely *ends*
    in ``]`` — ``names[i] < names[j]`` — is rejected here instead of being
    mis-read as one lookup with a nonsense position.
    """
    text = expr.strip()
    masked = _mask(text)  # same length as text, so positions line up
    tail = ""
    m = _FIELD_TAIL_RE.search(masked)
    if m:
        tail = text[m.start() : m.end()]
        if tail.count(".") > 4:
            # "the 'e' of the 'd' of the 'c' of ..." stops being English long
            # before this; let the caller fall back to quoting the code.
            return None
        masked = masked[: m.start()]
    if not masked.endswith("]"):
        return None
    depth = 0
    for i in range(len(masked) - 1, -1, -1):
        ch = masked[i]
        if ch == "]":
            depth += 1
        elif ch == "[":
            depth -= 1
            if depth == 0:
                base = masked[:i]
                if not base or not _BASE_NAME_RE.fullmatch(base):
                    return None
                return text[:i], text[i + 1 : len(masked) - 1], tail
    return None


def _fields_of(base_phrase: str, tail: str) -> str:
    """Wrap ``the 'Title' of ...`` around a described value, one field at a time."""
    phrase = base_phrase
    for field in [f for f in tail.split(".") if f]:
        phrase = f"the {quote(field)} of {phrase}"
    return phrase


def _call_value(target: str, argstr: str, d: int) -> str:
    """A call used as a value: 'the answer from running ...'."""
    args = _args_of(argstr)
    if target == "len" and len(args) == 1:
        return f"the number of items in {_value(args[0], d + 1)}"
    if target == "make" and args:
        t = args[0].strip()
        if t.startswith("chan"):
            inner = _type_words(t[4:].strip() or "int", plural=True)
            return f"a brand-new message channel for passing {inner} between background tasks"
        if t.startswith("[]"):
            return f"a new, empty list (it will hold {_type_words(t[2:], plural=True)})"
        if t.startswith("map["):
            return "a new, empty " + _type_words(t)[2:]
        return f"a new, empty {_type_words(t)}"
    if target == "append" and len(args) >= 2:
        vals = _join([_value(a, d + 1) for a in args[1:]])
        return f"the list {_value(args[0], d + 1)} with {vals} added to the end"
    if target == "fmt.Sprintf" and args:
        filled = _fill_format(args[0], args[1:])
        if filled is not None:
            return (
                f'some text that reads "{filled}", where each part in '
                f"[square brackets] is filled in with that value"
            )
        return f"some text built from the pattern {args[0]}"
    if target == "errors.New" and len(args) == 1:
        return f"an error report saying {args[0]}"
    if target == "fmt.Errorf" and args:
        filled = _fill_format(args[0], args[1:])
        if filled is not None:
            note = " ([bracketed] parts filled in)" if "[" in filled else ""
            return f'an error report saying "{filled}"{note}'
        return f"an error report built from the pattern {args[0]}"
    if target in _BASIC_TYPES and len(args) == 1:
        return f"{_value(args[0], d + 1)} converted into {_type_words(target)}"
    inputs = f" with {_join([_value(a, d + 1) for a in args])}" if args else ""
    return f"the answer from running {quote(target)}{inputs}"


def _func_literal(expr: str, d: int = 0) -> str | None:
    """Describe `func(x int) int { return x * 2 }` kept as a value."""
    m = re.match(r"^func\s*\(([^)]*)\)\s*([^{]*)\{(.*)\}$", expr.strip(), re.S)
    if not m or not _mask(expr.strip()).endswith("}"):
        return None
    params = GoTranslator._parse_params(m.group(1))
    body = m.group(3).strip()
    given = (
        "given " + _join([f"{quote(n)} ({_type_words(t)})" for n, t in params]) + ", "
        if params
        else "when run, "
    )
    mret = re.fullmatch(r"return\s+(.+)", body, re.S)
    if mret and _find_top(mret.group(1), ";") == -1:
        does = f"it hands back {_value(mret.group(1).strip(), d + 1)}"
    else:
        does = f"it runs the steps `{body}`"
    return (
        f"its own small set of instructions, kept to run later: {given}{does}"
    )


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
    if _NUMBER_RE.match(expr):
        return expr
    if _STRING_LIT_RE.match(expr):
        return expr
    if expr in ("true", "false"):
        return expr
    if expr == "nil":
        return "nothing"
    if expr.startswith("&"):
        return _value(expr[1:], d + 1)
    if expr.startswith("*") and not expr.startswith("**"):
        # `*p` is the thing 'p' points at — same value, said the short way, and
        # never "nothing times 'p'".
        inner = expr[1:].strip()
        if _IDENT_RE.match(inner) or _SELECTOR_RE.match(inner) or _index_parts(inner):
            return _value(inner, d + 1)
    if expr.startswith("<-"):
        return f"the next message received through the channel {_value(expr[2:], d + 1)}"
    if _IDENT_RE.match(expr) or _SELECTOR_RE.match(expr):
        return quote(expr)
    arith = _arith(expr, d)
    if arith:
        return arith
    # composite literals: []T{...}, map[K]V{...}, Type{...}
    m = re.match(r"^(\[\]\w+|map\[[^\]]+\]\S+?|[A-Z]\w*)\{(.*)\}$", expr, re.S)
    if m and _mask(expr).endswith("}"):
        head, inner = m.group(1), m.group(2)
        items = _args_of(inner)
        if head.startswith("[]"):
            if not items:
                return "an empty list"
            return f"a list containing {_join([_value(i, d + 1) for i in items])}"
        if head.startswith("map["):
            if not items:
                return "an empty " + _type_words(head)[2:]
            pairs = []
            for item in items:
                kv = _split_top(item, ":")
                if len(kv) == 2:
                    pairs.append(f"{_value(kv[0], d + 1)} points to {_value(kv[1], d + 1)}")
            if pairs:
                return "a lookup table where " + _join(pairs)
            return f"a lookup table (`{inner}`)"
        # struct literal
        if items and all(_find_top(i, ":") != -1 for i in items):
            fields = []
            for item in items:
                k, v = item.split(":", 1)
                fields.append(f"{quote(k.strip())} set to {_value(v, d + 1)}")
            return f"a new '{head}' with {_join(fields)}"
        if items:
            return f"a new '{head}' built from {_join([_value(i, d + 1) for i in items])}"
        return f"a new, blank '{head}'"
    # a bare braced group: {12, 40} or {Name: "Ada", Age: 36}
    m = re.match(r"^\{(.*)\}$", expr, re.S)
    if m and _mask(expr).endswith("}"):
        items = _args_of(m.group(1))
        if not items:
            return "an empty group"
        if all(_find_top(i, ":") != -1 for i in items):
            fields = []
            for item in items:
                ci = _find_top(item, ":")
                k, v = item[:ci].strip(), item[ci + 1 :].strip()
                fields.append(f"{quote(k)} set to {_value(v, d + 1)}")
            return "an item with " + _join(fields)
        return "a group holding " + _join([_value(i, d + 1) for i in items])
    # an anonymous function kept as a value
    fn = _func_literal(expr, d)
    if fn:
        return fn
    # indexing and slicing: xs[i], xs[a:b], l.tasks[i].Title
    parts = _index_parts(expr)
    if parts:
        base, idx, tail = parts
        if _find_top(idx, ":") != -1:
            if not tail:
                a, b = _split_top(idx, ":")[:2]
                frm = f"from position {_value(a, d + 1)} " if a else "from the start "
                to = f"up to position {_value(b, d + 1)}" if b else "through the end"
                return f"the part of {quote(base)} {frm}{to}"
        else:
            return _fields_of(_position_phrase(idx, base, d), tail)
    call = _call_parts(expr)
    if call:
        return _call_value(call[0], call[1], d)
    return f"`{expr}`"


def _value_phrase(expr: str) -> str:
    """Like _value, but reads well after 'set it to ...'."""
    expr = (expr or "").strip()
    if _IDENT_RE.match(expr) or _SELECTOR_RE.match(expr):
        if expr in ("true", "false", "nil"):
            return _value(expr)
        return f"the value of {quote(expr)}"
    v = _value(expr)
    if v.startswith("`"):
        return f"the result of {v}"
    return v


# ---------------------------------------------------------------------------
# conditions in plain words
# ---------------------------------------------------------------------------

_COMPARE_WORDS = {
    "==": "is equal to",
    "!=": "is not",
    ">=": "is at least",
    "<=": "is at most",
    ">": "is more than",
    "<": "is less than",
}


def _is_empty_text(expr: str) -> bool:
    """True for the empty text value, written `""` or an empty backtick block."""
    return expr.strip() in ('""', "``")


def _find_comparison(cond: str) -> tuple[int, str] | None:
    masked = _mask(cond)
    depth = 0
    for i, ch in enumerate(masked):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif depth == 0:
            two = masked[i : i + 2]
            if two in ("==", "!=", "<=", ">="):
                return i, two
            if ch in "<>":
                nxt = masked[i + 1] if i + 1 < len(masked) else ""
                prv = masked[i - 1] if i else ""
                if nxt not in "=-<>" and prv not in "<>":
                    return i, ch
    return None


def _cond(cond: str, d: int = 0) -> str:
    cond = _strip_parens(cond)
    if not cond:
        return "the check passes"
    if d > 6:
        return f"the check `{cond}` passes"
    ors = _split_top2(cond, "||")
    if len(ors) > 1:
        return " or ".join(_cond(p, d + 1) for p in ors)
    ands = _split_top2(cond, "&&")
    if len(ands) > 1:
        return " and ".join(_cond(p, d + 1) for p in ands)
    if cond.startswith("!") and not cond.startswith("!="):
        inner = _strip_parens(cond[1:].strip())
        # A plain thing being negated — a name, a field, a stored item, the
        # answer from one call — reads far better as "... is not true" than as
        # the double negative "it is NOT true that ... is true".
        if _IDENT_RE.match(inner) or _SELECTOR_RE.match(inner):
            return f"{quote(inner)} is not true"
        if _index_parts(inner) or _call_parts(inner):
            return f"{_value(inner, d + 1)} is not true"
        return f"it is NOT true that {_cond(inner, d + 1)}"
    m = re.match(r"^([\w.\[\]()]+)\s*(!=|==)\s*nil$", cond)
    if m:
        name, op = m.group(1), m.group(2)
        if _is_err_name(name):
            return "that step failed" if op == "!=" else "nothing went wrong"
        if op == "!=":
            return f"{quote(name)} actually exists"
        return f"there is nothing in {quote(name)}"
    found = _find_comparison(cond)
    if found:
        i, op = found
        left, right = cond[:i].strip(), cond[i + len(op) :].strip()
        lm = re.match(r"^len\((.+)\)$", left)
        if lm and right in ("0", "1"):
            what = _value(lm.group(1), d + 1)
            if right == "0" and op == "==":
                return f"{what} is empty"
            if (right == "0" and op in (">", "!=")) or (right == "1" and op == ">="):
                return f"{what} has at least one item"
        # `x == ""` renders as a bare pair of quote marks, which looks like a
        # missing word. Say it the way the len(x) == 0 case already does.
        if op in ("==", "!=") and (_is_empty_text(right) or _is_empty_text(left)):
            other = left if _is_empty_text(right) else right
            not_ = "" if op == "==" else "not "
            return f"{_value(other, d + 1)} is {not_}empty"
        return f"{_value(left, d + 1)} {_COMPARE_WORDS[op]} {_value(right, d + 1)}"
    if _IDENT_RE.match(cond) or _SELECTOR_RE.match(cond):
        return f"{quote(cond)} is true"
    call = _call_parts(cond)
    if call:
        return f"{_call_value(call[0], call[1], d)} is true"
    return f"the check `{cond}` passes"


#: `sort.Slice(xs, func(i, j int) bool {` and its stable twin.
_SORT_SLICE_RE = re.compile(
    r"^(sort\.Slice(?:Stable)?)\(\s*([^,]+?)\s*,\s*"
    r"func\s*\(\s*(\w+)\s*,\s*(\w+)\s+\w+\s*\)\s*bool\s*\{$"
)


def _order_rule_answer(rest: str, first: str) -> str:
    """A `return` inside a sort comparison rule, said as an ordering decision."""
    rest = (rest or "").strip()
    if rest == "true":
        return f"Then the one at position {quote(first)} comes first."
    if rest == "false":
        return f"Then the one at position {quote(first)} does not come first."
    if not rest:
        return "Stop comparing here."
    return f"The one at position {quote(first)} comes first if {_cond(rest)}."


def _bool_phrase(expr: str) -> str | None:
    """Describe a yes/no test used as a value: "true if ..., and false if not".

    Only fires when the expression really is a test — a comparison, an "and"/
    "or" of tests, or a negation — so ordinary values are left to _value.
    """
    e = _strip_parens((expr or "").strip())
    if not e:
        return None
    is_test = (
        len(_split_top2(e, "||")) > 1
        or len(_split_top2(e, "&&")) > 1
        or _find_comparison(e) is not None
        or (e.startswith("!") and not e.startswith("!="))
    )
    if not is_test:
        return None
    return f"true if {_cond(e)}, and false if not"


# ---------------------------------------------------------------------------
# the translator
# ---------------------------------------------------------------------------

class _State:
    """Per-translation bookkeeping (block kinds, extra indent, paren blocks)."""

    def __init__(self) -> None:
        self.kinds: dict[int, str] = {}   # depth of a block's body -> its kind
        self.bonus: dict[int, int] = {}   # extra display indent (switch bodies)
        # body depth and the two names of an open sort comparison rule, so the
        # answers it hands back aren't read as the enclosing function's answer
        self.order_rule: tuple[int, str, str] | None = None
        self.paren_block: tuple[str, int] | None = None  # ("import"/"var"/"const", depth)


@register
class GoTranslator(Translator):
    name = "go"
    display_name = "Go"
    aliases = ("golang",)
    extensions = (".go",)
    signature_patterns = (
        r"^\s*package\s+\w+\s*$",
        r"\bfunc\s+\w+\s*\(",
        r"\bfunc\s+main\s*\(\s*\)",
        r"\bfunc\s*\(\s*\w+\s+\*?\w+\s*\)\s*\w+\s*\(",
        r":=",
        r"\bfmt\.[A-Z]\w*\s*\(",
        r"^\s*import\s+\(",
        r'^\s*import\s+"[\w/.]+"',
        r"\bgo\s+\w+\s*\(",
        r"\bgo\s+func\b",
        r"<-\s*\w",
        r"\bnil\b",
        r"\berr\s*!=\s*nil\b",
        r"\brange\s+\w+",
        r"\bchan\s+\w+",
        r"\bdefer\s+\w",
        r"\btype\s+\w+\s+struct\b",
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
        try:
            text = _flatten_block_comments(text)
        except Exception:  # pragma: no cover - defensive
            pass
        try:
            # gofmt splits long call and signature bracket lists across lines;
            # put them back together so each statement gets one sentence.
            text = _join_wrapped(text)
        except Exception:  # pragma: no cover - defensive
            pass
        try:
            text = _expand_one_line_funcs(text)
        except Exception:  # pragma: no cover - defensive
            pass
        state = _State()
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
        masked = _mask(line)
        comment = None
        ci = masked.find("//")
        if ci != -1:
            comment = line[ci + 2 :].strip()
            line = line[:ci].rstrip()
            masked = masked[:ci].rstrip()
        code = line.strip()

        # left the body of a sort comparison rule
        if state.order_rule is not None and depth < state.order_rule[0]:
            state.order_rule = None

        # inside a multi-line import ( ... ) / var ( ... ) / const ( ... )
        if state.paren_block is not None:
            kw, bdepth = state.paren_block
            if code == ")":
                state.paren_block = None
                return
            if code:
                self._paren_entry(exp, bdepth + 1, kw, code)
            if comment:
                exp.add(bdepth + 1, f'Note from the programmer: "{comment}"')
            return

        # extra indent for lines living inside a switch's case bodies
        bonus = state.bonus.get(depth, 0)
        is_case = bool(re.match(r"^(case\b|default\s*:)", code))
        in_switch = state.kinds.get(depth, "").startswith("switch")
        if in_switch and not is_case and not code.startswith("}"):
            bonus += 1
        disp = depth + bonus

        if not code:
            if comment:
                exp.add(disp, f'Note from the programmer: "{comment}"')
            return

        # opening of a multi-line import/var/const block
        m = re.match(r"^(import|var|const)\s*\($", code)
        if m:
            kw = m.group(1)
            if kw == "import":
                exp.add(disp, "Bring in some toolboxes of ready-made code:")
            elif kw == "const":
                exp.add(disp, "Create some fixed values (they never change):")
            else:
                exp.add(disp, "Create some values the program will use:")
            state.paren_block = (kw, disp)
            if comment:
                exp.add(disp + 1, f'Note from the programmer: "{comment}"')
            return

        # lines that begin by closing a block
        if code.startswith("}"):
            m = re.match(r"^\}\s*else\s+if\s+(.+?)\s*\{$", code)
            if m:
                sentence, kind = self._if_header(m.group(1), otherwise=True)
                exp.add(disp, sentence)
            elif re.match(r"^\}\s*else\s*\{$", code):
                exp.add(disp, "Otherwise, do the following instead:")
            elif comment:
                exp.add(disp, f'Note from the programmer: "{comment}"')
            return

        sentence, kind = self._statement(code, state, depth)
        exp.add(disp, sentence)
        if comment:
            exp.add(disp, f'Note from the programmer: "{comment}"')

        if masked.count("{") - masked.count("}") > 0:
            state.kinds[depth + 1] = kind or "block"
            state.bonus[depth + 1] = bonus

    # ------------------------------------------------------------------
    # entries inside import ( ... ) / var ( ... ) / const ( ... )
    # ------------------------------------------------------------------

    def _paren_entry(self, exp, disp: int, kw: str, code: str) -> None:
        if kw == "import":
            m = re.match(r'^(?:(\w+|\.|_)\s+)?"([^"]+)"$', code)
            if m:
                exp.add(disp, self._import_sentence(m.group(2)))
            else:
                exp.add(disp, f"Bring in the toolbox `{code}`.")
            return
        sentence, _ = self._declaration(kw, code)
        exp.add(disp, sentence)

    @staticmethod
    def _import_sentence(path: str) -> str:
        desc = _PACKAGES.get(path) or _PACKAGES.get(path.rsplit("/", 1)[-1])
        if desc:
            return f"Bring in the toolbox called {quote(path)} — {desc}."
        return (
            f"Bring in the toolbox called {quote(path)} — a collection of "
            "ready-made code this program uses."
        )

    # ------------------------------------------------------------------
    # statement dispatch
    # ------------------------------------------------------------------

    def _statement(self, code: str, state: _State, depth: int) -> tuple[str, str]:
        """Return (plain-English sentence, kind of block this line opens)."""
        enclosing = state.kinds.get(depth, "")

        # entries inside struct definitions and multi-line literals
        if enclosing == "struct":
            return self._struct_field(code), "block"
        if enclosing == "interface":
            return self._interface_member(code), "block"
        if enclosing in ("listlit", "maplit", "structlit"):
            return self._literal_entry(enclosing, code), "block"

        m = re.match(r"^package\s+(\w+)$", code)
        if m:
            if m.group(1) == "main":
                return (
                    "This file is a program you can run directly (its code "
                    "belongs to the main package).",
                    "block",
                )
            return (
                f"Everything in this file belongs to a section of code called "
                f"{quote(m.group(1))}.",
                "block",
            )

        m = re.match(r'^import\s+(?:(\w+)\s+)?"([^"]+)"$', code)
        if m:
            return self._import_sentence(m.group(2)), "block"

        m = re.match(r"^type\s+(\w+)\s+struct\s*\{$", code)
        if m:
            name = m.group(1)
            return (
                f"Define a blueprint called {quote(name)} for making "
                f"{_plural_noun(name)}. Each one keeps track of:",
                "struct",
            )

        m = re.match(r"^type\s+(\w+)\s+interface\s*\{$", code)
        if m:
            name = m.group(1)
            return (
                f"Define a role called {quote(name)}: any kind of value counts "
                f"as a {quote(name)} as long as it can do all of the following:",
                "interface",
            )

        m = re.match(r"^type\s+(\w+)\s+(.+?)\s*\{?$", code)
        if m and not code.endswith("interface {"):
            return (
                f"Define a new kind of value called {quote(m.group(1))} — "
                f"under the hood it is {_type_words(m.group(2).rstrip('{').strip())}.",
                "block",
            )

        if code.startswith("func"):
            got = self._func_header(code)
            if got:
                return got

        # sort.Slice(xs, func(i, j int) bool {  — the sorting itself is the
        # point, so lead with it and mark the body as a comparison rule.
        m = _SORT_SLICE_RE.match(code)
        if m:
            what, first, second = m.group(2), m.group(3), m.group(4)
            steady = (
                " Items that tie keep the order they were already in."
                if m.group(1).endswith("Stable")
                else ""
            )
            state.order_rule = (depth + 1, first, second)
            return (
                f"Put the items in {_value(what)} into order.{steady} To compare "
                f"any two of them — the one at position {quote(first)} and the "
                f"one at position {quote(second)} — work through these steps:",
                "orderrule",
            )

        m = re.match(r"^if\s+(.+?)\s*\{$", code)
        if m:
            return self._if_header(m.group(1))

        m = re.match(r"^for\s*(.*?)\s*\{$", code)
        if m:
            return self._for_header(m.group(1))

        if re.match(r"^select\s*\{$", code):
            return (
                "Wait here until one of the following can happen, then do "
                "only that one:",
                "switchselect",
            )

        m = re.match(r"^switch\s*(.*?)\s*\{$", code)
        if m:
            subject = m.group(1).strip()
            # `switch init; subject {` — explain the setup step first
            lead_in = ""
            sparts = _split_top(subject, ";")
            if len(sparts) == 2:
                init_sentence, _ = self._statement(sparts[0], _State(), 0)
                inline = init_sentence[0].lower() + init_sentence[1:].rstrip(".")
                lead_in = f"First, {inline}; then "
                subject = sparts[1].strip()

            def led(sentence: str) -> str:
                if not lead_in:
                    return sentence
                return lead_in + sentence[0].lower() + sentence[1:]

            tm = re.match(r"^(?:(\w+)\s*:=\s*)?([\w.\[\]()]+)\.\(type\)$", subject)
            if tm:
                alias, subj = tm.group(1), tm.group(2)
                calling = (
                    f" (below, {quote(alias)} is a handy name for it)"
                    if alias and alias != "_"
                    else ""
                )
                return (
                    led(
                        f"Look at what kind of thing {quote(subj)} is{calling}, "
                        "and pick whichever of the following cases matches:"
                    ),
                    "switchtype",
                )
            if subject:
                return (
                    led(
                        f"Look at {_value_phrase(subject)} and pick whichever of "
                        "the following cases matches:"
                    ),
                    "switch",
                )
            return (
                led(
                    "Check the following possibilities in order and run the "
                    "first one that fits:"
                ),
                "switchcond",
            )

        m = re.match(r"^case\s+(.+?)\s*:$", _mask(code)) and re.match(
            r"^case\s+(.+?)\s*:$", code
        )
        if m:
            rest = m.group(1)
            if enclosing == "switchselect":
                return self._select_case(rest), "block"
            if enclosing == "switchtype":
                kinds = " or ".join(
                    "nothing at all" if k == "nil" else _type_words(k)
                    for k in _split_top(rest, ",")
                )
                return f"If it is {kinds}, then:", "block"
            if enclosing == "switchcond" or _find_comparison(rest):
                return f"If {_cond(rest)}, then:", "block"
            vals = " or ".join(_value(v) for v in _split_top(rest, ","))
            return f"If it is {vals}, then:", "block"

        if re.match(r"^default\s*:$", code):
            if enclosing == "switchselect":
                return (
                    "If none of those can happen right away, don't wait — "
                    "do this instead:",
                    "block",
                )
            return "If none of the cases above matched, then:", "block"

        if code == "break":
            # Case bodies share the switch's brace depth, so the enclosing kind
            # tells a `break` that leaves a set of cases from one that leaves a
            # loop. A loop *inside* a case body opens a block of its own, so its
            # `break` still reads as leaving the repeating.
            if enclosing.startswith("switch"):
                return "Stop here and leave this set of cases.", "block"
            return (
                "Stop repeating right here and move on to whatever comes "
                "after this repeating block.",
                "block",
            )
        if code == "continue":
            return "Skip the rest of this round and start the next round.", "block"
        if code == "fallthrough":
            return "Also run the next case below, no matter what.", "block"

        m = re.match(r"^return\b\s*(.*)$", code)
        if m:
            rule = state.order_rule
            if rule and depth >= rule[0]:
                return _order_rule_answer(m.group(1), rule[1]), "block"
            return self._return_stmt(m.group(1)), "block"

        m = re.match(r"^defer\s+(.+)$", code)
        if m:
            rest = m.group(1)
            if rest.startswith("func") and _mask(rest).count("{") > _mask(
                rest
            ).count("}"):
                return (
                    "Just before this set of instructions finishes (no matter "
                    "how it ends), do the following:",
                    "block",
                )
            inner = self._call_stmt(rest) or f"run `{rest}`"
            return (
                "Just before this set of instructions finishes (no matter how "
                f"it ends), {inner[0].lower() + inner[1:].rstrip('.')}.",
                "block",
            )

        m = re.match(r"^go\s+(.+)$", code)
        if m:
            rest = m.group(1)
            if rest.startswith("func"):
                return (
                    "Start doing the following in the background, while the "
                    "rest of the program carries on without waiting:",
                    "block",
                )
            inner = self._call_stmt(rest.rstrip("{").strip()) or f"run `{rest}`"
            return (
                f"In the background, {inner[0].lower() + inner[1:].rstrip('.')} — "
                "the rest of the program carries on without waiting for it.",
                "block",
            )

        # channel send / bare receive
        m = re.match(r"^([\w.\[\]]+)\s*<-\s*(.+)$", code)
        if m:
            return (
                f"Send {_value_phrase(m.group(2))} through the channel "
                f"{quote(m.group(1))} — passing a message to whichever part of "
                "the program is listening.",
                "block",
            )
        m = re.match(r"^<-\s*([\w.\[\]]+)$", code)
        if m:
            return (
                f"Wait here until a message arrives through the channel "
                f"{quote(m.group(1))}.",
                "block",
            )

        i = _find_top(code, ":=")
        if i != -1:
            return self._short_decl(code[:i].strip(), code[i + 2 :].strip())

        m = re.match(r"^(var|const)\s+(.+)$", code)
        if m:
            return self._declaration(m.group(1), m.group(2))

        m = re.match(r"^(.+?)\s*\+\+$", code)
        if m:
            return f"Increase {_value(m.group(1))} by 1.", "block"
        m = re.match(r"^(.+?)\s*--$", code)
        if m:
            return f"Decrease {_value(m.group(1))} by 1.", "block"

        m = re.match(r"^(.+?)\s*(\+=|-=|\*=|/=|%=)\s*(.+)$", code)
        if m:
            return self._compound_assign(m.group(1), m.group(2), m.group(3)), "block"

        i = _find_assign(code)
        if i != -1:
            return self._plain_assign(code[:i].strip(), code[i + 1 :].strip())

        call = self._call_stmt(code)
        if call:
            return call, "block"

        return f"Run this instruction: `{code}`", "block"

    # ------------------------------------------------------------------
    # struct fields and literal entries
    # ------------------------------------------------------------------

    @staticmethod
    def _struct_field(code: str) -> str:
        code = re.sub(r"`[^`]*`\s*$", "", code).strip().rstrip(",")
        # `name type` / `a, b type` — the type is everything after the names,
        # which may itself be several words (`chan int`, `func(int) error`).
        mnt = re.match(r"^([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s+(\S.*)$", code)
        if mnt:
            names, typ = mnt.group(1), mnt.group(2)
        else:
            pieces = code.split()
            names, typ = " ".join(pieces[:-1]) or code, pieces[-1] if pieces else ""
        names_list = [n.strip() for n in names.split(",") if n.strip()]
        if not names_list:
            return f"`{code}`"
        each = "each " if len(names_list) > 1 else ""
        return f"{_join([quote(n) for n in names_list])} — {each}{_type_words(typ)}."

    def _interface_member(self, code: str) -> str:
        code = code.strip().rstrip(",")
        m = re.match(r"^(\w+)\s*\(", code)
        if m:
            name = m.group(1)
            params_str, j = _extract_paren(code, m.end() - 1)
            rets = self._parse_returns(code[j + 1 :])
            needs = self._params_prose(params_str)
            gives = self._returns_prose(rets)
            return " ".join(
                s for s in (f"Be asked to {quote(name)}.", needs, gives) if s
            )
        if _IDENT_RE.match(code) or _SELECTOR_RE.match(code):
            return f"Everything a {quote(code)} can do."
        return f"`{code}`."

    @staticmethod
    def _select_case(rest: str) -> str:
        """One arm of a select block: waiting to receive or send a message."""
        m = re.match(r"^(?:(.+?)\s*:?=\s*)?<-\s*(.+)$", rest)
        if m:
            names = [n.strip() for n in (m.group(1) or "").split(",") if n.strip()]
            ch = m.group(2).strip()
            stored = ""
            if names and names[0] != "_":
                stored = f", store it in a new value called {quote(names[0])}"
            if len(names) == 2 and names[1] != "_":
                stored += (
                    f", store in {quote(names[1])} whether the channel is "
                    "still open"
                )
            return (
                f"When a message arrives through the channel {quote(ch)}"
                f"{stored}, then:"
            )
        m = re.match(r"^([\w.\[\]]+)\s*<-\s*(.+)$", rest)
        if m:
            return (
                f"When the channel {quote(m.group(1))} is ready to take a "
                f"message, send {_value_phrase(m.group(2))} through it, then:"
            )
        return f"If `{rest}` can happen, then:"

    @staticmethod
    def _literal_entry(kind: str, code: str) -> str:
        code = code.rstrip(",").strip()
        if not code:
            return ""
        if kind == "listlit":
            return f"One item: {_value(code)}."
        i = _find_top(code, ":")
        if i == -1:
            return f"One item: {_value(code)}."
        key, val = code[:i].strip(), code[i + 1 :].strip()
        if kind == "maplit":
            return f"Under {_value(key)}, store {_value(val)}."
        return f"Its {quote(key)} is set to {_value(val)}."

    # ------------------------------------------------------------------
    # functions and methods
    # ------------------------------------------------------------------

    def _func_header(self, code: str) -> tuple[str, str] | None:
        # method with a receiver: func (u User) Greet(...) ... {
        m = re.match(r"^func\s*\(\s*(\w+)\s+([*\w\[\]]+)\s*\)\s*(\w+)\s*\(", code)
        if m:
            recv, rtype, name = m.group(1), m.group(2).lstrip("*"), m.group(3)
            params_str, j = _extract_paren(code, m.end() - 1)
            rets = self._parse_returns(code[j + 1 :])
            needs = self._params_prose(params_str, say_none=True)
            gives = self._returns_prose(rets)
            noun = re.sub(r"\[.*\]", "", rtype).lower() or rtype.lower()
            return (
                " ".join(
                    s
                    for s in (
                        f"Give every {noun} an ability called {quote(name)}.",
                        needs,
                        f"Inside these steps, {quote(recv)} means the particular "
                        f"{noun} being used.",
                        gives,
                        "Here is what it does:",
                    )
                    if s
                ),
                "block",
            )
        # plain function: func name(...) ... {
        m = re.match(r"^func\s+(\w+)\s*\(", code)
        if m:
            name = m.group(1)
            params_str, j = _extract_paren(code, m.end() - 1)
            rets = self._parse_returns(code[j + 1 :])
            if name == "main" and not params_str.strip():
                return (
                    "Here is the starting point of the program — when it runs, "
                    "it does the following:",
                    "block",
                )
            needs = self._params_prose(params_str, say_none=True)
            gives = self._returns_prose(rets)
            return (
                " ".join(
                    s
                    for s in (
                        f"Define a set of instructions called {quote(name)}.",
                        needs,
                        gives,
                        "Here is what it does:",
                    )
                    if s
                ),
                "block",
            )
        if re.match(r"^func\s*\(", code):  # anonymous func header
            return "Here is a small set of instructions, written in place:", "block"
        return None

    @staticmethod
    def _parse_params(s: str) -> list[tuple[str, str | None]]:
        s = s.strip()
        if not s:
            return []
        pieces = _split_top(s, ",")
        result: list[tuple[str, str | None]] = []
        pending: str | None = None
        for piece in reversed(pieces):
            toks = piece.split(None, 1)
            if len(toks) == 2:
                name, typ = toks[0], toks[1]
                pending = typ
            else:
                name, typ = piece, pending
            result.append((name, typ))
        return list(reversed(result))

    @staticmethod
    def _parse_returns(rest: str) -> list[str]:
        # cut anything from the body-opening '{' onwards (one-line funcs keep
        # their whole body on the header line)
        brace = _body_brace(rest)
        if brace != -1:
            rest = rest[:brace]
        rest = rest.strip().rstrip("{").strip()
        if not rest:
            return []
        if rest.startswith("("):
            inner, _ = _extract_paren(rest, 0)
            out = []
            for piece in _split_top(inner, ","):
                toks = piece.split(None, 1)
                out.append(toks[1] if len(toks) == 2 else piece)
            return [t for t in out if t]
        return [rest]

    def _params_prose(self, params_str: str, say_none: bool = False) -> str:
        """The "To use it, you give it ..." sentence (empty when there is none)."""
        params = self._parse_params(params_str)
        if not params:
            return "It needs nothing to start." if say_none else ""
        descs = [f"{quote(n)} ({_type_words(t)})" for n, t in params]
        return f"To use it, you give it {_join(descs)}."

    @staticmethod
    def _returns_prose(rets: list[str]) -> str:
        """The "When it finishes, it hands back ..." sentence, or empty."""
        if not rets:
            return ""
        if len(rets) == 1:
            return f"When it finishes, it hands back {_type_words(rets[0])}."
        descs = _join([_type_words(t) for t in rets])
        return f"When it finishes, it hands back {len(rets)} things: {descs}."

    # ------------------------------------------------------------------
    # if / for headers
    # ------------------------------------------------------------------

    def _if_header(self, head: str, otherwise: bool = False) -> tuple[str, str]:
        lead = "Otherwise, if" if otherwise else "If"
        parts = _split_top(head, ";")
        if len(parts) == 2:
            init, cond = parts
            init_sentence, _ = self._statement(init, _State(), 0)
            inline = init_sentence[0].lower() + init_sentence[1:].rstrip(".")
            if re.match(r"^(\w+)\s*!=\s*nil$", cond) and _is_err_name(
                cond.split("!", 1)[0].strip()
            ):
                return (
                    f"{'Otherwise, try' if otherwise else 'Try'} this step: "
                    f"{inline}. If that step failed, do the following:",
                    "block",
                )
            return (
                f"{'Otherwise, first' if otherwise else 'First'}, {inline}; "
                f"then, if {_cond(cond)}, do the following:",
                "block",
            )
        cond = parts[0]
        if re.match(r"^(\w+)\s*!=\s*nil$", cond) and _is_err_name(
            cond.split("!", 1)[0].strip()
        ):
            failed = "if the step above failed, do the following:"
            return (("Otherwise, " + failed) if otherwise else failed.capitalize(), "block")
        return f"{lead} {_cond(cond)}, then do the following:", "block"

    def _for_header(self, inner: str) -> tuple[str, str]:
        inner = inner.strip()
        if not inner:
            return (
                "Repeat the following over and over, without end (until "
                "something inside stops it):",
                "block",
            )
        # for ... range ...
        m = re.match(r"^(?:(.+?)\s*:?=\s*)?range\s+(.+)$", inner)
        if m and _find_top(inner, ";") == -1:
            names = [n.strip() for n in (m.group(1) or "").split(",") if n.strip()]
            seq = m.group(2).strip()
            if _NUMBER_RE.match(seq):
                counting = (
                    f", counting {quote(names[0])} up from 0"
                    if names and names[0] != "_"
                    else ""
                )
                return f"Repeat the following {seq} times{counting}:", "block"
            seq_desc = _value(seq)
            if names and names[0].startswith("<-"):
                names = []
            if len(names) == 2 and names[0] == "_" and names[1] != "_":
                naming = f"call each one {quote(names[1])} and "
            elif len(names) == 2 and names[1] != "_":
                naming = (
                    f"call each one {quote(names[1])}, with its position or "
                    f"label called {quote(names[0])}, and "
                )
            elif len(names) >= 1 and names[0] != "_":
                naming = f"call each one {quote(names[0])} and "
            else:
                naming = ""
            return (
                f"Go through {seq_desc} one item at a time; {naming}do the "
                "following:",
                "block",
            )
        parts = _split_top(inner, ";")
        if len(parts) == 3:
            init, cond, post = parts
            m1 = re.match(r"^(\w+)\s*:=\s*(-?\d+)$", init)
            m2 = re.match(r"^(\w+)\s*(<|<=)\s*(-?\d+)$", cond)
            simple_post = post.replace(" ", "") in (
                (m1.group(1) + "++") if m1 else "",
                (m1.group(1) + "+=1") if m1 else "",
            )
            if m1 and m2 and m1.group(1) == m2.group(1) and simple_post:
                start, op, end = int(m1.group(2)), m2.group(2), int(m2.group(3))
                count = end - start + (1 if op == "<=" else 0)
                v = quote(m1.group(1))
                if count > 0:
                    if start == 0 and op == "<":
                        return (
                            f"Repeat the following {count} times, counting {v} "
                            f"up from 0:",
                            "block",
                        )
                    last = end if op == "<=" else end - 1
                    return (
                        f"Repeat the following {count} times, counting {v} "
                        f"from {start} up to {last}:",
                        "block",
                    )
            bits = []
            if init:
                s, _ = self._statement(init, _State(), 0)
                bits.append("to start, " + s[0].lower() + s[1:].rstrip("."))
            if cond:
                bits.append(f"keep going as long as {_cond(cond)}")
            if post:
                s, _ = self._statement(post, _State(), 0)
                bits.append("after each round, " + s[0].lower() + s[1:].rstrip("."))
            return "Repeat the following (" + "; ".join(bits) + "):", "block"
        # condition-only for — behaves like "while"
        return f"Keep repeating the following as long as {_cond(inner)}:", "block"

    # ------------------------------------------------------------------
    # declarations and assignments
    # ------------------------------------------------------------------

    def _short_decl(self, left: str, right: str) -> tuple[str, str]:
        names = [n.strip() for n in _split_top(left, ",")]
        if not all(_IDENT_RE.match(n) or n == "_" for n in names):
            return f"Run this instruction: `{left} := {right}`", "block"

        # opening of a multi-line composite literal:  xs := []string{
        if right.endswith("{") and _mask(right).count("{") > _mask(right).count("}"):
            head = right[:-1].lstrip("&").strip()
            got = self._literal_open(names[0], head)
            if got:
                return got
            if head.startswith("func"):
                return (
                    f"Create a value called {quote(names[0])} that holds its own "
                    "little set of instructions, described here:",
                    "block",
                )

        if right.startswith("<-"):
            ch = right[2:].strip()
            stored = quote(names[0])
            extra = ""
            if len(names) == 2:
                extra = (
                    f", and store in {quote(names[1])} whether the channel is "
                    "still open"
                )
            return (
                f"Wait for a message to arrive through the channel {quote(ch)} "
                f"and store it in a new value called {stored}{extra}.",
                "block",
            )

        # v, ok := data.(SomeType) — checking what kind of thing data is
        ta = re.match(r"^([\w.\[\]]+)\.\(([^)]+)\)$", right)
        if ta:
            base, typ = ta.group(1), ta.group(2)
            if len(names) == 2:
                return (
                    f"Check whether {quote(base)} is really {_type_words(typ)}: "
                    f"if so, store it in a new value called {quote(names[0])}, "
                    f"and store in {quote(names[1])} whether it really was.",
                    "block",
                )
            if len(names) == 1:
                return (
                    f"Create a value called {quote(names[0])} holding "
                    f"{quote(base)} treated as {_type_words(typ)} (the program "
                    "stops with an error if it is not).",
                    "block",
                )

        if len(names) > 1:
            # v, ok := m[key]
            m = _index_parts(right)
            if m and not m[2] and len(names) == 2 and names[1] in ("ok", "found", "exists"):
                return (
                    f"Look up {_value(m[1])} in {quote(m[0])}: store "
                    f"whatever is found in a new value called {quote(names[0])}, "
                    f"and store in {quote(names[1])} whether it was found at all.",
                    "block",
                )
            call = _call_parts(right)
            if call:
                target, argstr = call
                args = _args_of(argstr)
                inputs = (
                    f", giving it {_join([_value(a) for a in args])}" if args else ""
                )
                named = _join([quote(n) for n in names if n != "_"])
                n_words = {2: "two", 3: "three"}.get(len(names), str(len(names)))
                errnote = ""
                if _is_err_name(names[-1]):
                    errnote = (
                        f" ({quote(names[-1])} will hold an error report if "
                        "something goes wrong)"
                    )
                return (
                    f"Run {quote(target)}{inputs}, and store the {n_words} "
                    f"answers it hands back in new values called {named}{errnote}.",
                    "block",
                )
            values = _split_top(right, ",")
            if len(values) == len(names):
                pairs = _join(
                    [
                        f"{quote(n)} set to {_value_phrase(v)}"
                        for n, v in zip(names, values)
                    ]
                )
                return f"Create new values: {pairs}.", "block"
            return (
                f"Create new values called {_join([quote(n) for n in names])} "
                f"from `{right}`.",
                "block",
            )

        name = names[0]
        special = self._creation_phrase(name, right)
        if special:
            return special, "block"
        yesno = _bool_phrase(right)
        if yesno:
            return (
                f"Create a value called {quote(name)} and set it to {yesno}.",
                "block",
            )
        return (
            f"Create a value called {quote(name)} and set it to "
            f"{_value_phrase(right)}.",
            "block",
        )

    @staticmethod
    def _literal_open(name: str, head: str) -> tuple[str, str] | None:
        """Header sentence for a multi-line literal like  xs := []string{"""
        if head.startswith("[]"):
            return (
                f"Create a list called {quote(name)} (each item is "
                f"{_type_words(head[2:])}) holding the items listed below:",
                "listlit",
            )
        if head.startswith("map["):
            return (
                f"Create {_type_words(head)} called {quote(name)}, with these "
                "entries:",
                "maplit",
            )
        if _IDENT_RE.match(head) and head[0].isupper():
            return (
                f"Create a new '{head}' called {quote(name)}, filled in like this:",
                "structlit",
            )
        return None

    @staticmethod
    def _creation_phrase(name: str, right: str) -> str | None:
        """Friendlier sentences for x := make(...) and composite literals."""
        call = _call_parts(right)
        if call and call[0] == "make":
            args = _args_of(call[1])
            if args:
                t = args[0].strip()
                if t.startswith("chan"):
                    inner = _type_words(t[4:].strip() or "int", plural=True)
                    return (
                        f"Create a message channel called {quote(name)} — parts "
                        "of the program running side by side will use it to pass "
                        f"{inner} to each other."
                    )
                if t.startswith("[]"):
                    return (
                        f"Create a new empty list called {quote(name)} (it will "
                        f"hold {_type_words(t[2:], plural=True)})."
                    )
                if t.startswith("map["):
                    desc = _type_words(t)[2:]  # "lookup table matching X to Y"
                    head, _, rest = desc.partition(" matching ")
                    return (
                        f"Create a new empty {head} called {quote(name)}"
                        + (f" (matching {rest})." if rest else ".")
                    )
        m = re.match(r"^(\[\]\w+|map\[[^\]]+\]\S+?|[A-Z]\w*)\{(.*)\}$", right, re.S)
        if m and _mask(right).endswith("}"):
            return f"Create a value called {quote(name)}: {_value(right)}."
        return None

    def _declaration(self, kw: str, rest: str) -> tuple[str, str]:
        eq = _find_assign(rest)
        expr = None
        if eq != -1:
            left, expr = rest[:eq].strip(), rest[eq + 1 :].strip()
        else:
            left = rest.strip()
        pieces = _split_top(left, ",")
        typ = None
        last_toks = pieces[-1].split(None, 1) if pieces and pieces[-1] else []
        if len(last_toks) == 2:
            pieces[-1] = last_toks[0]
            typ = last_toks[1]
        names = [p for p in pieces if p]
        if not names or not all(_IDENT_RE.match(n) for n in names):
            return f"Run this instruction: `{kw} {rest}`", "block"
        named = _join([quote(n) for n in names])
        twords = f" ({_type_words(typ)})" if typ else ""

        if kw == "const":
            if expr is None:
                return f"Create a fixed value called {named}{twords}.", "block"
            return (
                f"Create a fixed value called {named}{twords} set to "
                f"{_value_phrase(expr)} — it never changes.",
                "block",
            )
        if expr is not None:
            if len(names) == 1:
                special = self._creation_phrase(names[0], expr)
                if special:
                    return special, "block"
            what = "a value" if len(names) == 1 else "values"
            return (
                f"Create {what} called {named}{twords} and set "
                f"{'it' if len(names) == 1 else 'them'} to {_value_phrase(expr)}.",
                "block",
            )
        tdesc = _type_words(typ)
        container = (typ or "").strip()
        if container.startswith(("[]", "map[", "chan")):
            start = "starting empty"
        elif "number" in tdesc:
            start = "starting at 0"
        elif "text" in tdesc:
            start = "starting as empty text"
        elif "true/false" in tdesc:
            start = "starting as false"
        elif "list" in tdesc or "lookup table" in tdesc:
            start = "starting empty"
        else:
            start = "starting out empty"
        what = "a value" if len(names) == 1 else "values"
        each = "each " if len(names) > 1 else ""
        return f"Create {what} called {named} — {each}{tdesc}, {start}.", "block"

    def _compound_assign(self, target: str, op: str, val: str) -> str:
        t = _value(target)
        v = _value_phrase(val)
        if op == "+=":
            if val.strip().startswith(('"', "`")):
                return f"Add {_value(val)} onto the end of {t}."
            return f"Increase {t} by {_value(val)}."
        if op == "-=":
            return f"Decrease {t} by {_value(val)}."
        # The same wording as `total = total * 3`, so both spellings read alike.
        if op == "*=":
            return f"Multiply {t} by {_value(val)}."
        if op == "/=":
            return f"Divide {t} by {_value(val)}."
        return f"Replace {t} with the remainder of dividing it by {v}."

    def _plain_assign(self, left: str, right: str) -> tuple[str, str]:
        lnames = _split_top(left, ",")
        rvals = _split_top(right, ",")
        # swap:  a, b = b, a
        if (
            len(lnames) == 2
            and len(rvals) == 2
            and lnames[0] == rvals[1]
            and lnames[1] == rvals[0]
        ):
            return (
                f"Swap the values of {quote(lnames[0])} and {quote(lnames[1])}.",
                "block",
            )
        if len(lnames) > 1 and len(lnames) == len(rvals):
            pairs = _join(
                [f"{_value(n)} to {_value_phrase(v)}" for n, v in zip(lnames, rvals)]
            )
            return f"Change {pairs}.", "block"
        # xs = append(xs, ...)
        call = _call_parts(right)
        if call and call[0] == "append":
            args = _args_of(call[1])
            if args and args[0].strip() == left:
                vals = _join([_value_phrase(a) for a in args[1:]])
                return f"Add {vals} to the end of the list {quote(left)}.", "block"
        # total = total + price — a value adding up into itself
        acc = _accum_parts(left, right)
        if acc:
            op, rest = acc
            t = _value(left)
            vals = _join([_value(r) for r in rest])
            if op == "+" and any(r.startswith(('"', "`")) for r in rest):
                return f"Add {vals} onto the end of {t}.", "block"
            return f"{_SELF_OP_VERBS[op]} {t} by {vals}.", "block"
        # m[key] = value, xs[i] = value, l.tasks[i].Done = value
        parts = _index_parts(left)
        if parts:
            base, idx, tail = parts
            if not tail and (
                _STRING_LIT_RE.match(idx.strip())
                or (_IDENT_RE.match(idx.strip()) and not _NUMBER_RE.match(idx.strip()))
            ):
                return (
                    f"In {quote(base)}, store {_value_phrase(right)} under the "
                    f"entry {_value(idx)}.",
                    "block",
                )
            spot = _fields_of(_position_phrase(idx, base, 0), tail)
            return (f"Change {spot} to {_value_phrase(right)}.", "block")
        if left == "_":
            return (
                f"Work out {_value_phrase(right)} but deliberately ignore it.",
                "block",
            )
        yesno = _bool_phrase(right)
        if yesno:
            return f"Change {_value(left)} to {yesno}.", "block"
        return f"Change {_value(left)} to {_value_phrase(right)}.", "block"

    # ------------------------------------------------------------------
    # returns and calls
    # ------------------------------------------------------------------

    def _return_stmt(self, rest: str) -> str:
        rest = rest.strip()
        if not rest:
            return (
                "Finish this set of instructions here and go back to wherever "
                "it was used from."
            )
        vals = _split_top(rest, ",")
        if len(vals) == 1:
            v = vals[0].strip()
            if _IDENT_RE.match(v) and _is_err_name(v):
                return (
                    "Hand the error report back to whoever asked, so they "
                    "know something went wrong."
                )
            # `return a < b` is a yes/no test, not a lookup: say so plainly
            # rather than letting the expression describer guess at it.
            yesno = _bool_phrase(v)
            if yesno:
                return f"Hand back {yesno}."
            return f"Hand back {_value_phrase(vals[0])} as the answer."
        if len(vals) == 2:
            first, second = vals
            if second == "nil":
                return (
                    f"Hand back {_value_phrase(first)} as the answer, and report "
                    "that nothing went wrong."
                )
            if _is_err_name(second):
                return (
                    f"Hand back {_value_phrase(first)} along with the error "
                    "report, so whoever asked knows something went wrong."
                )
            sc = _call_parts(second)
            if sc and sc[0] in ("errors.New", "fmt.Errorf"):
                return (
                    f"Give up here: hand back {_value_phrase(first)} together "
                    f"with {_call_value(sc[0], sc[1], 0)}."
                )
        descs = _join([_value_phrase(v) for v in vals])
        return f"Hand back {len(vals)} answers: {descs}."

    def _call_stmt(self, code: str) -> str | None:
        """A call used as its own statement, as a full sentence — or None."""
        parts = _call_parts(code)
        if not parts:
            return None
        target, argstr = parts
        args = _args_of(argstr)

        if target in ("fmt.Println", "fmt.Print", "log.Println", "log.Print"):
            return self._display_sentence(args)
        if target in ("fmt.Fprintln", "fmt.Fprint") and args:
            dest = args[0].strip()
            base = self._display_sentence(args[1:]).rstrip(".")
            if dest == "os.Stderr":
                return (
                    base.replace("on the screen", "", 1).rstrip()
                    + " on the screen as an error message."
                )
            if dest == "os.Stdout":
                return base + "."
            return base.replace(
                "on the screen", f"by writing it to {quote(dest)}", 1
            ) + "."
        if target == "fmt.Fprintf" and len(args) >= 2:
            dest = args[0].strip()
            filled = _fill_format(args[1], args[2:])
            if filled is not None:
                note = (
                    " ([bracketed] parts filled in with those values)"
                    if "[" in filled
                    else ""
                )
                body = f'the message "{filled}"{note}'
            else:
                body = f"a message built from the pattern {args[1]}"
            if dest == "os.Stderr":
                return f"Display {body} on the screen as an error message."
            return f"Write {body} to {quote(dest)}."
        if target == "os.Exit" and len(args) == 1:
            code_arg = args[0].strip()
            if code_arg == "0":
                return (
                    "Stop the whole program immediately, signalling that "
                    "everything went fine."
                )
            return (
                "Stop the whole program immediately, signalling that it "
                f"failed (error code {code_arg})."
            )
        if target in ("fmt.Printf", "log.Printf") and args:
            filled = _fill_format(args[0], args[1:])
            if filled is not None and len(args) > 1:
                return (
                    f'Display the message "{filled}" on the screen — each part '
                    "in [square brackets] is filled in with that value."
                )
            if filled is not None:
                return f'Display the message "{filled}" on the screen.'
            return f"Display a message built from the pattern {args[0]} on the screen."
        if target == "panic" and len(args) == 1:
            return (
                f"Stop the whole program immediately, complaining: "
                f"{_value(args[0])}."
            )
        if target in ("log.Fatal", "log.Fatalln") and args:
            return (
                f"Report {_join([_value(a) for a in args])} and stop the whole "
                "program immediately."
            )
        if target == "delete" and len(args) == 2:
            return (
                f"Remove the entry stored under {_value(args[1])} from "
                f"{quote(args[0])}."
            )
        if target == "close" and len(args) == 1:
            return (
                f"Close the channel {quote(args[0])} — no more messages will be "
                "sent through it."
            )
        if target == "time.Sleep" and len(args) == 1:
            return f"Pause the program for {self._duration(args[0])}."

        inputs = f", giving it {_join([_value_phrase(a) for a in args])}" if args else ""
        m = re.match(r"^(\w+(?:\.\w+)*)\.(\w+)$", target)
        if m:
            base, fn = m.group(1), m.group(2)
            if base in _PACKAGES or base.split(".")[0] in _PACKAGES:
                return (
                    f"Use the {quote(fn)} tool from the {quote(base)} toolbox"
                    f"{inputs}."
                )
            return f"Have {quote(base)} use its {quote(fn)} ability{inputs}."
        return f"Run the set of instructions called {quote(target)}{inputs}."

    @staticmethod
    def _duration(arg: str) -> str:
        m = re.match(
            r"^(\d+(?:\.\d+)?)\s*\*\s*time\.(Nanosecond|Microsecond|Millisecond|"
            r"Second|Minute|Hour)$",
            arg.strip(),
        )
        if m:
            n, unit = m.group(1), m.group(2).lower()
            return f"{n} {unit}{'s' if n != '1' else ''}"
        m = re.match(r"^time\.(Second|Minute|Hour|Millisecond)$", arg.strip())
        if m:
            return f"1 {m.group(1).lower()}"
        return f"`{arg.strip()}`"

    @staticmethod
    def _display_sentence(args: list[str]) -> str:
        if not args:
            return "Display a blank line on the screen."
        descs = []
        for a in args:
            if _STRING_LIT_RE.match(a):
                descs.append(f"the message {a}")
            else:
                descs.append(_value_phrase(a))
        return f"Display {_join(descs)} on the screen."
