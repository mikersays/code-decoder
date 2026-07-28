"""Plain-English translator for Rust.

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

# Rust string literals plus single-character literals ('a', '\n'). Lifetimes
# ('a without a closing quote) are deliberately left alone. Substituted with a
# length-preserving filler so character positions found in the masked line can
# be used to slice the original line.
_STRING_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])'"
)

_IDENT_RE = re.compile(r"^[A-Za-z_]\w*$")
_SELECTOR_RE = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+$")
_PATH_RE = re.compile(r"^[A-Za-z_]\w*(?:::[A-Za-z_]\w*)+$")
_NUMBER_RE = re.compile(r"^-?\d[\d_]*(?:\.\d[\d_]*)?(?:[iuf](?:8|16|32|64|128)|usize|isize)?$")
_STRING_LIT_RE = re.compile(r'^"(?:\\.|[^"\\])*"$')
_CHAR_LIT_RE = re.compile(r"^'(?:\\.|[^'\\])'$")
_PLACEHOLDER_RE = re.compile(r"\{\{|\}\}|\{([^{}]*)\}")


def _mask(line: str) -> str:
    """Blank out string contents but keep the line's length unchanged."""
    return _STRING_RE.sub(
        lambda m: m.group(0)[0] + "\x00" * (len(m.group(0)) - 2) + m.group(0)[-1],
        line,
    )


def _flatten_block_comments(code: str) -> str:
    """Turn /* ... */ comments into // lines so they become programmer notes."""

    if "/*" not in code:
        return code
    # A plain index scan, not a regex: `/\*+(.*?)\*+/` backtracks cubically on
    # a long run of stars that is never closed.
    out: list[str] = []
    pos = 0
    while True:
        start = code.find("/*", pos)
        if start == -1:
            break
        end = code.find("*/", start + 2)
        if end == -1:
            break  # never closed — leave the rest of the file untouched
        inner = code[start + 2 : end].strip("*")
        lines = [ln.strip().strip("*").strip() for ln in inner.splitlines()]
        out.append(code[pos:start])
        out.append("\n".join("// " + ln for ln in lines if ln))
        pos = end + 2
    out.append(code[pos:])
    return "".join(out)


def _open_parens(line: str) -> int:
    """How many '(' / '[' on this line are still waiting to be closed."""
    masked = _mask(line)
    return sum(masked.count(c) for c in "([") - sum(masked.count(c) for c in ")]")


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


def _split_generics(s: str) -> list[str]:
    """Split a generic argument list on commas, respecting (), [], {} and <>."""
    parts, depth, angle, start = [], 0, 0, 0
    for i, ch in enumerate(s):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "<":
            angle += 1
        elif ch == ">" and angle > 0:
            angle -= 1
        elif ch == "," and depth == 0 and angle == 0:
            parts.append(s[start:i])
            start = i + 1
    parts.append(s[start:])
    return [p.strip() for p in parts if p.strip()]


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


# ---------------------------------------------------------------------------
# pre-passes: put one logical construct back onto one line, and unpack a whole
# block that the programmer squeezed onto a single line
# ---------------------------------------------------------------------------

#: A line whose '{' opens a body of steps rather than a value.
_BLOCK_HEAD_RE = re.compile(
    r"^\}?\s*(?:pub(?:\s*\([^)]*\))?\s+)?"
    r"(?:(?:async|unsafe|const|default|extern)\s+)*"
    r"(fn|struct|enum|trait|impl|mod|if|else|for|while|loop|match)\b"
)

#: `let x = match … {`, `total = if … {`, `return match … {` — a '{' that opens a
#: body of steps whose job is to decide a *value*, not to run a block.
_VALUE_BLOCK_HEAD_RE = re.compile(
    r"^(?:return\s+|let\s+(?:mut\s+)?[^=;]*?=\s*|[\w.\[\]]+\s*=\s*)(match|if)\b"
)

#: `impl Foo {` on a line of its own (possibly Allman-joined already).
_IMPL_OPEN_RE = re.compile(r"^\s*(?:pub(?:\s*\([^)]*\))?\s+)?impl\b.*\{\s*$")

#: `... Foo {` / `... some::Path {` — a struct or enum-variant value opening.
_LITERAL_OPEN_RE = re.compile(r"(?:^|[^\w:])([A-Z]\w*(?:::\w+)*)\s*\{$")

#: A whole line that is nothing but a struct value opening: `Config {`.
_BARE_LITERAL_LINE_RE = re.compile(r"^(?:return\s+)?[A-Z]\w*(?:::\w+)*\s*\{$")


def _first_brace(line: str) -> int:
    """Index of the first '{' that is not inside () or [], or -1."""
    masked = _mask(line)
    depth = 0
    for i, ch in enumerate(masked):
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
        elif ch == "{" and depth <= 0:
            return i
    return -1


def _matching_brace(line: str, i: int) -> int:
    """Index of the '}' that closes the '{' at *i*, or -1."""
    masked = _mask(line)
    depth = 0
    for j in range(i, len(masked)):
        if masked[j] == "{":
            depth += 1
        elif masked[j] == "}":
            depth -= 1
            if depth == 0:
                return j
    return -1


#: How many branches an if/else chain may have and still fit in one sentence.
#: Longer than this and it is laid out as steps instead.
_MAX_INLINE_BRANCHES = 4


def _if_value_chain(expr: str, limit: int = 32) -> list[tuple[str | None, str]] | None:
    """Break a value-producing if/else chain into (condition, answer) pairs.

    ``if a { 1 } else if b { 2 } else { 3 }`` becomes
    ``[('a', '1'), ('b', '2'), (None, '3')]`` — the last pair is the ``else``,
    so its condition is None. Returns None unless the whole expression is one
    complete chain ending in a plain ``else``: without that there is no single
    value to talk about, so no honest sentence to write. ``if let`` chains are
    refused too — their wording belongs to :meth:`_if_let`.
    """
    rest = expr.strip().rstrip(";").strip()
    out: list[tuple[str | None, str]] = []
    for _ in range(limit):
        if rest.startswith("{"):  # the closing `else { … }`
            close = _matching_brace(rest, 0)
            if close == -1 or rest[close + 1 :].strip():
                return None
            body = rest[1:close].strip()
            if not body or not out:
                return None
            out.append((None, body))
            return out
        if not re.match(r"^if\s+(?!let\b)", rest):
            return None
        open_i = _first_brace(rest)
        if open_i == -1:
            return None
        close = _matching_brace(rest, open_i)
        cond = rest[2:open_i].strip()
        if close == -1 or not cond:
            return None
        body = rest[open_i + 1 : close].strip()
        if not body:
            return None
        out.append((cond, body))
        after = rest[close + 1 :].strip()
        if not re.match(r"^else\b", after):
            return None  # an `if` with no `else` cannot produce a value
        rest = after[4:].strip()
    return None


def _simple_value_body(body: str) -> bool:
    """Is this branch of a value-deciding if/else a single, sayable value?

    One value fits in one sentence; several steps, or another block, has to be
    laid out as steps instead.
    """
    body = body.strip()
    if not body:
        return False
    if _find_top(body, ";") != -1:
        return False
    masked = _mask(body)
    if "{" in masked or "}" in masked:
        # `Point { x: 1 }` still reads as one value; a block of steps does not
        return _struct_literal(_strip_parens(body), 0) is not None
    if re.match(r"^(if|match|loop|while|for|unsafe)\b", body):
        return False
    return True


def _one_line_match_arms_simple(inner: str) -> bool:
    """Does every arm of a match written on one line answer with one value?

    Arms that open a block of their own would need their steps split onto
    lines of their own, which this pre-pass does not attempt — such a match
    stays quoted verbatim rather than becoming a promise of steps that never
    arrive.
    """
    pieces = _split_keeping(inner, ",")
    if not pieces:
        return False
    for piece in pieces:
        ai = _find_top(piece, "=>")
        if ai == -1:
            return False
        body = piece[ai + 2 :].strip().rstrip(",").strip()
        if not body or "{" in _mask(body) or _find_top(body, ";") != -1:
            return False
    return True


def _unpack_value_block(rhs: str, keyword: str) -> bool:
    """Should a one-line value-deciding block be split into steps?

    A `match` reads best as one step per case. An `if` chain whose branches are
    each a single value reads best as one sentence, so leave that one alone and
    let :meth:`_let_stmt` say it; anything more tangled becomes steps.
    """
    if keyword == "match":
        open_i = _first_brace(rhs)
        if open_i == -1:
            return False
        close = _matching_brace(rhs, open_i)
        if close == -1:
            return False
        return _one_line_match_arms_simple(rhs[open_i + 1 : close].strip())
    chain = _if_value_chain(rhs)
    if chain is None:
        return False  # not a shape we can split reliably — keep it quoted whole
    if len(chain) > _MAX_INLINE_BRANCHES:
        return True  # too many branches to read in one breath
    return not all(_simple_value_body(body) for _, body in chain)


def _split_keeping(inner: str, sep: str) -> list[str]:
    """Split at top-level *sep*, putting the separator back on each piece."""
    parts = _split_top(inner, sep)
    if parts and not parts[-1].strip():
        parts = parts[:-1]
        return [p.strip() + sep for p in parts if p.strip()]
    out = [p.strip() + sep for p in parts[:-1] if p.strip()]
    if parts[-1].strip():
        out.append(parts[-1].strip())
    return out


def _unpack_one_line_block(line: str, depth: int = 0) -> list[str]:
    """`fn get(&self) -> u32 { self.hits }` -> header, body, closing brace.

    Only fires on lines whose '{' really opens a block of steps (a function,
    a struct, an `if`, …) — a struct *value* like `let p = Point { x: 1 };`
    is left exactly as it was.
    """
    if depth > 6 or "{" not in line:
        return [line]
    stripped = line.strip()
    # a leading '}' belongs to the block before this one
    check = stripped[1:] if stripped.startswith("}") else stripped
    masked = _mask(check)
    if masked.count("{") != masked.count("}"):
        return [line]
    head_match = _BLOCK_HEAD_RE.match(stripped)
    if head_match:
        keyword = head_match.group(1)
    else:
        # `let kind = match code { … };` — the braces open steps that decide a
        # value, so they deserve splitting too, but only when the result reads
        # better as steps than as one sentence.
        value_head = _VALUE_BLOCK_HEAD_RE.match(_mask(stripped))
        if not value_head:
            return [line]
        keyword = value_head.group(1)
        if not _unpack_value_block(stripped[value_head.start(1) :], keyword):
            return [line]
    open_i = _first_brace(stripped)
    if open_i == -1:
        return [line]
    close_i = _matching_brace(stripped, open_i)
    if close_i == -1:
        return [line]
    rest = stripped[close_i + 1 :].strip().strip(";,").strip()
    if rest and not re.match(r"^else\b", rest):
        return [line]
    inner = stripped[open_i + 1 : close_i].strip()
    if not inner:
        return [line]
    head = stripped[:open_i].rstrip() + " {"
    if keyword in ("struct", "enum", "match"):
        pieces = _split_keeping(inner, ",")
    else:
        pieces = _split_keeping(inner, ";")
    body: list[str] = []
    for piece in pieces:
        body.extend(_unpack_one_line_block(piece, depth + 1))
    if not body:
        return [line]
    if rest:  # ... } else { ... } — carry on with the rest of the chain
        return [head, *body, *_unpack_one_line_block("} " + rest, depth + 1)]
    return [head, *body, stripped[close_i:].strip()]


def _unpack_one_line_blocks(code: str) -> str:
    out: list[str] = []
    for raw in code.splitlines():
        if _mask(raw).find("//") != -1:
            out.append(raw)
            continue
        out.extend(_unpack_one_line_block(raw))
    return "\n".join(out)


def _close_empty_impls(code: str) -> str:
    """`impl Foo {` followed by nothing but `}` holds no abilities at all.

    Putting the pair back on one line lets it get its own plain sentence
    instead of promising a list of abilities that never arrives.
    """
    lines = code.splitlines()
    out: list[str] = []
    i, total = 0, len(lines)
    while i < total:
        line = lines[i]
        if (
            i + 1 < total
            and lines[i + 1].strip() == "}"
            and _IMPL_OPEN_RE.match(_mask(line))
        ):
            out.append(line.rstrip() + "}")
            i += 2
            continue
        out.append(line)
        i += 1
    return "\n".join(out)


def _fold_literals(code: str, max_join: int = 24) -> str:
    """Put a struct value that was written across several lines back on one.

    Left split, its first line reads as a whole instruction and its fields
    read as steps that somehow happen after a `return`. A `let` is left
    alone: it already has its own step-by-step "filled in like this" wording.
    """
    lines = code.splitlines()
    out: list[str] = []
    i, total = 0, len(lines)
    while i < total:
        line = lines[i]
        stripped = line.strip()
        masked = _mask(stripped)
        if (
            masked.endswith("{")
            and "//" not in masked
            and _LITERAL_OPEN_RE.search(masked)
            and (
                # inside a call, a whole line of its own, a match arm's answer
                # or the right-hand side of an assignment — but never a `let`,
                # which has its own step-by-step "filled in like this" wording
                _open_parens(stripped) > 0
                or _BARE_LITERAL_LINE_RE.match(masked)
                or (
                    not re.match(r"^let\b", stripped)
                    and (
                        _find_top(stripped, "=>") != -1
                        or _find_assign(stripped) != -1
                    )
                )
            )
        ):
            joined, cursor = stripped, i
            parens = _open_parens(stripped)
            braces = masked.count("{") - masked.count("}")
            ok = False
            while cursor + 1 < total and cursor - i < max_join:
                cursor += 1
                nxt = lines[cursor].strip()
                nxt_masked = _mask(nxt)
                if "//" in nxt_masked:
                    break
                if nxt:
                    joined = joined.rstrip() + " " + nxt
                    parens += _open_parens(nxt)
                    braces += nxt_masked.count("{") - nxt_masked.count("}")
                if parens <= 0 and braces <= 0:
                    ok = True
                    break
            if ok:
                out.append(joined)
                i = cursor + 1
                continue
        out.append(line)
        i += 1
    return "\n".join(out)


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
    """Index of a plain '=' (not ==, =>, <=, +=, ...), or -1."""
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
            if before not in "=!<>+-*/%&|^" and after not in "=>":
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
    """Remove redundant wrapping parentheses, if present.

    All layers are peeled in one scan (never one layer at a time), so even
    absurdly deep nesting like '((((…))))' costs a single pass. A layer is
    redundant when its ')' sits at the very end and the inside holds no
    top-level comma (which would make it a tuple, not a wrapper)."""
    expr = expr.strip()
    if not (expr.startswith("(") and expr.endswith(")")):
        return expr
    masked = _mask(expr)
    lead = len(masked) - len(masked.lstrip("("))
    trail = len(masked) - len(masked.rstrip(")"))
    layers = min(lead, trail)
    pdepth = bdepth = lead
    for ch in masked[lead : len(masked) - trail]:
        if ch == "(":
            pdepth += 1
        elif ch == ")":
            pdepth -= 1
            layers = min(layers, pdepth)
        if ch in "([{":
            bdepth += 1
        elif ch in ")]}":
            bdepth -= 1
        elif ch == ",":
            layers = min(layers, bdepth - 1)
    if pdepth != trail or layers <= 0:  # unbalanced, or nothing to peel
        return expr
    return expr[layers : len(expr) - layers].strip()


def _strip_refs(expr: str) -> str:
    """References are mostly invisible to the reader: drop leading & / &mut / *."""
    expr = expr.strip()
    while True:
        if expr.startswith("&mut "):
            expr = expr[5:].strip()
        elif expr.startswith("&"):
            expr = expr[1:].strip()
        elif expr.startswith("*") and not expr.startswith("**"):
            expr = expr[1:].strip()
        else:
            return expr


def _join(items: list[str]) -> str:
    """Join descriptions like prose: a, b and c."""
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _sentences(*parts: str) -> str:
    """Join finished sentences with one space, skipping the empty ones."""
    return " ".join(p for p in parts if p)


def _plural_noun(name: str) -> str:
    word = name.lower()
    if word.endswith(("s", "x", "ch", "sh")):
        return word + "es"
    if word.endswith("y") and len(word) > 1 and word[-2] not in "aeiou":
        return word[:-1] + "ies"
    return word + "s"


# ---------------------------------------------------------------------------
# vocabulary: toolboxes and types in plain words
# ---------------------------------------------------------------------------

_USE_PATHS = {
    "std::collections::HashMap": "a ready-made lookup table for matching labels to values",
    "std::collections::HashSet": "a ready-made collection that keeps each thing only once",
    "std::collections::VecDeque": "a ready-made list you can add to and take from at both ends",
    "std::io": "ready-made tools for reading input and writing output",
    "std::io::Read": "a ready-made ability for reading data",
    "std::io::Write": "a ready-made ability for writing data",
    "std::fs": "ready-made tools for working with files",
    "std::env": "ready-made tools for asking the computer about its settings",
    "std::fmt": "ready-made tools for shaping values into text",
    "std::time": "ready-made tools for working with clocks and delays",
    "std::thread": "ready-made tools for doing several things at once",
    "std::cmp": "ready-made tools for comparing values",
    "std::process": "ready-made tools for starting and stopping programs",
}

_INT_TYPES = {
    "i8", "i16", "i32", "i64", "i128", "isize",
    "u8", "u16", "u32", "u64", "u128", "usize",
}

_FLOAT_TYPES = {"f32", "f64"}


def _type_words(t: str | None, plural: bool = False) -> str:
    """Describe a Rust type in words a non-programmer understands."""
    t = (t or "").strip()
    # references and lifetimes are invisible to the reader
    t = re.sub(r"^&\s*(?:'\w+\s+)?(?:mut\s+)?", "", t)
    t = re.sub(r"^mut\s+", "", t)
    if not t:
        return "values" if plural else "a value"
    if t == "()":
        return "nothing"
    if t in _INT_TYPES:
        return "whole numbers" if plural else "a whole number"
    if t in _FLOAT_TYPES:
        return "decimal numbers" if plural else "a decimal number"
    if t == "bool":
        return "true/false values" if plural else "a true/false value"
    if t in ("String", "str", "&str"):
        return "pieces of text" if plural else "some text"
    if t == "char":
        return "single characters" if plural else "a single character"
    m = re.match(r"^Vec\s*<(.+)>$", t)
    if m:
        inner = _type_words(m.group(1), plural=True)
        return ("lists of " + inner) if plural else ("a list of " + inner)
    m = re.match(r"^\[\s*(.+?)\s*;\s*(\w+)\s*\]$", t)
    if m:
        inner = _type_words(m.group(1), plural=True)
        return f"a list of {m.group(2)} {inner}"
    m = re.match(r"^\[\s*(.+)\s*\]$", t)
    if m:
        inner = _type_words(m.group(1), plural=True)
        return ("lists of " + inner) if plural else ("a list of " + inner)
    m = re.match(r"^HashMap\s*<(.+)>$", t)
    if m:
        kv = _split_generics(m.group(1))
        if len(kv) == 2:
            k = _type_words(kv[0], plural=True)
            v = _type_words(kv[1], plural=True)
            return f"a lookup table matching {k} to {v}"
        return "a lookup table"
    m = re.match(r"^Option\s*<(.+)>$", t)
    if m:
        inner = _type_words(m.group(1))
        return f"{inner} that might be missing"
    m = re.match(r"^Result\s*<(.+)>$", t)
    if m:
        parts = _split_generics(m.group(1))
        ok = parts[0] if parts else ""
        if ok in ("()", ""):
            return "an answer that is either a success or an error"
        return (
            f"an answer that is either a success (holding {_type_words(ok)}) "
            "or an error"
        )
    m = re.match(r"^\((.+)\)$", t)
    if m:
        parts = _split_generics(m.group(1))
        if len(parts) == 2:
            return f"a pair holding {_type_words(parts[0])} and {_type_words(parts[1])}"
        if len(parts) > 2:
            return "a small group holding " + _join([_type_words(p) for p in parts])
    if _IDENT_RE.match(t) or _PATH_RE.match(t):
        return f"'{t}' values" if plural else f"a '{t}'"
    return f"`{t}` values" if plural else f"a `{t}`"


# ---------------------------------------------------------------------------
# format! / println! placeholders in plain words
# ---------------------------------------------------------------------------

def _fill_format(fmt_literal: str, args: list[str]) -> str | None:
    """Turn a println! pattern plus its values into "Day [i]: [temp]" text."""
    if not _STRING_LIT_RE.match(fmt_literal.strip()):
        return None
    body = fmt_literal.strip()[1:-1].replace("\\n", "\n").replace("\\t", " ")
    positional = iter(args)
    used_any_positional = False
    ran_out = False

    def repl(m: re.Match) -> str:
        nonlocal used_any_positional, ran_out
        if m.group(0) == "{{":
            return "{"
        if m.group(0) == "}}":
            return "}"
        inner = m.group(1) or ""
        name = inner.split(":", 1)[0].strip()
        if name == "":
            try:
                a = next(positional).strip()
            except StopIteration:
                ran_out = True
                return "[?]"
            used_any_positional = True
        elif name.isdigit():
            i = int(name)
            if i >= len(args):
                ran_out = True
                return "[?]"
            a = args[i].strip()
            used_any_positional = True
        else:
            return "[" + name + "]"
        a = _strip_refs(a)
        # Simple names and arithmetic read fine as-is; describe anything else.
        if re.match(r"^[\w.\s+\-*/]+$", a):
            return "[" + a + "]"
        return "[" + _value(a) + "]"

    filled = _PLACEHOLDER_RE.sub(repl, body)
    if ran_out:
        return None
    leftovers = list(positional)
    if leftovers and used_any_positional:
        return None
    if leftovers and any("=" not in _mask(a) for a in leftovers):
        return None
    return " ".join(filled.split())


# ---------------------------------------------------------------------------
# expressions in plain words
# ---------------------------------------------------------------------------

def _call_parts(expr: str) -> tuple[str, str] | None:
    """If expr is exactly one call like name(args) or A::b(args), split it
    into (target, argument text). Method calls (x.len()) go through
    :func:`_method_parts` instead."""
    m = re.match(r"^(\w+(?:::\w+)*)(?:::<[^>]*>)?\(", expr.strip())
    if not m:
        return None
    expr = expr.strip()
    inner, j = _extract_paren(expr, expr.index("(", len(m.group(1))))
    if j == len(expr) - 1:
        return m.group(1), inner
    return None


def _method_parts(expr: str) -> tuple[str, str, str] | None:
    """If expr ends in a single method call base.method(args), split it.

    The base may itself be any expression, e.g. (a + b).round().
    """
    expr = expr.strip()
    masked = _mask(expr)
    if not masked.endswith(")"):
        return None
    # find the matching '(' of the final ')'
    depth = 0
    for i in range(len(masked) - 1, -1, -1):
        if masked[i] == ")":
            depth += 1
        elif masked[i] == "(":
            depth -= 1
            if depth == 0:
                open_i = i
                break
    else:
        return None
    m = re.search(r"\.(\w+)(?:::<[^>]*>)?\($", masked[: open_i + 1])
    if not m:
        return None
    base = expr[: m.start()].strip()
    if not base:
        return None
    return base, m.group(1), expr[open_i + 1 : len(expr) - 1]


def _args_of(argstr: str) -> list[str]:
    return [a for a in _split_top(argstr, ",") if a]


def _closure_parts(expr: str) -> tuple[list[str], str] | None:
    """If expr is a closure like |n| n * 2, return (names, body text)."""
    m = re.match(r"^(?:move\s+)?\|([^|]*)\|\s*(.+)$", expr.strip(), re.S)
    if not m:
        return None
    names = [
        p.split(":")[0].strip("& ")
        for p in _split_top(m.group(1), ",")
        if p.strip()
    ]
    return names, m.group(2).strip()


_ARITH_WORDS = {
    "+": " plus ",
    "-": " minus ",
    "*": " times ",
    "/": " divided by ",
}


def _top_arith_ops(expr: str) -> list[tuple[int, str]]:
    """Positions of + - * / % that sit outside every bracket and string."""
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
                pass  # += etc., not arithmetic
            elif ch == "-" and nxt == ">":
                pass  # -> return arrow
            elif ch == "-" and (prev == "" or prev in "+-*/%(,[{<>=&|:"):
                pass  # unary minus
            else:
                ops.append((i, ch))
        if not ch.isspace():
            prev = ch
    return ops


def _arith(expr: str, d: int) -> str | None:
    """Describe an expression joined by + - * / % operators.

    Split at the weakest operators first (+ and -), so mixed sums like
    ``c * 9.0 / 5.0 + 32.0`` still read left to right the way the computer
    works them out.
    """
    ops = _top_arith_ops(expr)
    if not ops:
        return None
    weak = [o for o in ops if o[1] in "+-"]
    chosen = weak or ops
    if not weak and any(ch == "%" for _, ch in ops):
        # A remainder mixed in with other multiplying reads wrong in words.
        if len(ops) != 1:
            return None
        i = ops[0][0]
        return (
            f"the remainder of dividing {_value(expr[:i], d + 1)} by "
            f"{_value(expr[i + 1 :], d + 1)}"
        )
    pieces, start = [], 0
    for i, _ in chosen:
        pieces.append(expr[start:i])
        start = i + 1
    pieces.append(expr[start:])
    out = _arith_operand(pieces[0], d)
    for (_, op), piece in zip(chosen, pieces[1:]):
        out += _ARITH_WORDS[op] + _arith_operand(piece, d)
    return out


def _arith_operand(piece: str, d: int) -> str:
    """One side of a sum, with round brackets kept when the grouping matters."""
    desc = _value(piece, d + 1)
    inner = _strip_parens(_strip_refs(piece.strip()))
    if _top_arith_ops(inner) and not desc.startswith("`"):
        return f"({desc})"
    return desc


def _position_phrase(idx: str, base: str, d: int) -> str:
    idx = idx.strip()
    if _STRING_LIT_RE.match(idx) or _CHAR_LIT_RE.match(idx):
        return f"the entry stored under {idx} in {quote(base)}"
    ordinal = {"0": "first", "1": "second", "2": "third"}.get(idx)
    if ordinal:
        return f"the {ordinal} item in {quote(base)}"
    return f"the item at position {_value(idx, d + 1)} in {quote(base)}"


def _struct_literal(expr: str, d: int) -> str | None:
    """Describe  Name { field: value, ... }  used as a value."""
    m = re.match(r"^([A-Z]\w*(?:::\w+)*)\s*\{(.*)\}$", expr, re.S)
    if not m or not _mask(expr).endswith("}"):
        return None
    head, inner = m.group(1), m.group(2)
    items = _args_of(inner)
    if not items:
        return f"a new, blank '{head}'"
    fields = []
    for item in items:
        ci = _find_top(item, ":")
        if ci == -1:
            fields.append(f"{quote(item.strip())} filled in from the value of the same name")
        else:
            k, v = item[:ci].strip(), item[ci + 1 :].strip()
            fields.append(f"{quote(k)} set to {_value(v, d + 1)}")
    return f"a new '{head}' with {_join(fields)}"


def _method_value(base: str, method: str, argstr: str, d: int) -> str:
    """A method call used as a value."""
    args = _args_of(argstr)
    bd = _value(base, d + 1)
    if method == "len" and not args:
        return f"the length of {bd} (how many items or characters it holds)"
    if method == "unwrap" and not args:
        return (
            f"the value inside {bd} — and stop the program with an error "
            "message if it is missing or failed"
        )
    if method == "expect" and len(args) == 1:
        return (
            f"the value inside {bd} — and stop the program with the message "
            f"{args[0]} if it is missing or failed"
        )
    if method == "clone" and not args:
        return f"a copy of {bd}"
    if method == "to_string" and not args:
        if _STRING_LIT_RE.match(base.strip()):
            return f"the text {base.strip()}"
        return f"{bd} turned into text"
    if method == "to_owned" and not args and _STRING_LIT_RE.match(base.strip()):
        return f"the text {base.strip()}"
    if method == "parse" and not args:
        return f"the number read out of the text {bd}"
    if method == "trim" and not args:
        return f"{bd} with any blank space trimmed off the ends"
    if method == "to_uppercase" and not args:
        return f"{bd} written in capital letters"
    if method == "to_lowercase" and not args:
        return f"{bd} written in small letters"
    if method == "abs" and not args:
        return f"{bd} with any minus sign dropped"
    if method == "pop" and not args:
        return f"the last item taken off the end of the list {bd}"
    if method == "contains" and len(args) == 1:
        return f"whether {bd} contains {_value(args[0], d + 1)}"
    if method == "round" and not args:
        return f"{bd} rounded to the nearest whole number"
    # counts.entry(key).or_insert(0) — reach for one slot of a lookup table
    if method in ("or_insert", "or_default", "or_insert_with") and len(args) <= 1:
        em = _method_parts(base.strip())
        if em and em[1] == "entry" and em[2].strip():
            start = (
                f"starting it at {_value(args[0], d + 1)} if it is not there yet"
                if args and method == "or_insert"
                else "starting it from scratch if it is not there yet"
            )
            return (
                f"the entry for {_value(em[2], d + 1)} in "
                f"{_value(em[0], d + 1)} ({start})"
            )
    # counting only the items that pass a test
    if method == "count" and not args:
        fm = _method_parts(base.strip())
        if fm and fm[1] == "filter":
            cl = _closure_parts(fm[2])
            src = re.fullmatch(r"(.+?)\.(?:iter|into_iter)\(\)", fm[0].strip())
            if cl and len(cl[0]) == 1 and src:
                return (
                    f"the number of items in {_value(src.group(1), d + 1)} "
                    f"(each called {quote(cl[0][0])}) where "
                    f"{_cond(cl[1], d + 1)}"
                )
    # chains over .iter(): sum, count, max, min
    if method in ("sum", "count", "max", "min") and not args:
        # Only a bare `X.iter()` source; any extra steps in between (.map,
        # .filter, …) change the answer, so let those fall through to the
        # generic wording rather than quietly ignoring them.
        src = re.fullmatch(r"(.+?)\.(?:iter|into_iter)\(\)", base.strip())
        holder = re.fullmatch(
            r"(.+?)\.(?:into_)?(values|keys)\(\)", base.strip()
        )
        if holder:
            noun = "values" if holder.group(2) == "values" else "labels"
            what = f"the {noun} in {_value(holder.group(1), d + 1)}"
            if method == "sum":
                return f"the total you get by adding up {what}"
            if method == "count":
                return f"how many {noun} are in {_value(holder.group(1), d + 1)}"
            if method == "max":
                return f"the largest of {what}"
            return f"the smallest of {what}"
        if src:
            what = _value(src.group(1), d + 1)
            if method == "sum":
                return f"the total you get by adding up every item in {what}"
            if method == "count":
                return f"how many items are in {what}"
            if method == "max":
                return f"the largest item in {what}"
            return f"the smallest item in {what}"
        if bd.startswith("the items of "):
            # A longer chain (.map/.filter/…) already described in full by
            # `bd` — say what we do with whatever it leaves us.
            if method == "sum":
                return f"the total you get by adding up {bd}"
            if method == "count":
                return f"how many things you are left with after taking {bd}"
            if method == "max":
                return f"the largest of {bd}"
            return f"the smallest of {bd}"
    if method == "iter" and not args:
        return f"the items of {bd}, one at a time"
    # steps in an iterator chain: .map(|n| …), .filter(|n| …), .collect()
    if method in ("map", "filter") and len(args) == 1:
        cl = _closure_parts(args[0])
        if cl and len(cl[0]) == 1:
            name, body = cl[0][0], cl[1]
            if method == "map":
                return (
                    f"{bd}, with each one (called {quote(name)}) changed "
                    f"into {_value(body, d + 1)}"
                )
            return (
                f"{bd}, keeping only the ones (each called {quote(name)}) "
                f"where {_cond(body, d + 1)}"
            )
    if method == "collect" and not args:
        return f"a new list gathered up from {bd}"
    inputs = f", giving it {_join([_value(a, d + 1) for a in args])}" if args else ""
    return f"the answer from having {bd} use its {quote(method)} ability{inputs}"


def _call_value(target: str, argstr: str, d: int) -> str:
    """A call used as a value: 'the answer from running ...'."""
    args = _args_of(argstr)
    if target == "Some" and len(args) == 1:
        return f"{_value(args[0], d + 1)} (a value that is actually there)"
    if target == "Ok":
        if not args or args[0].strip() == "()":
            return "a success answer (with nothing extra to pass along)"
        return f"a success answer holding {_value(args[0], d + 1)}"
    if target == "Err" and len(args) == 1:
        return f"an error answer holding {_value(args[0], d + 1)}"
    if target in ("Vec::new", "VecDeque::new") and not args:
        return "a new, empty list"
    if target == "String::new" and not args:
        return "new, empty text"
    if target in ("HashMap::new", "BTreeMap::new") and not args:
        return "a new, empty lookup table"
    if target == "HashSet::new" and not args:
        return "a new, empty collection (it keeps each thing only once)"
    if target == "String::from" and len(args) == 1:
        if _STRING_LIT_RE.match(args[0].strip()):
            return f"the text {args[0].strip()}"
        return f"{_value(args[0], d + 1)} turned into text"
    m = re.match(r"^([A-Z]\w*)::new$", target)
    if m:
        if not args:
            return f"a brand-new '{m.group(1)}'"
        return (
            f"a brand-new '{m.group(1)}' built from "
            + _join([_value(a, d + 1) for a in args])
        )
    inputs = f" with {_join([_value(a, d + 1) for a in args])}" if args else ""
    return f"the answer from running {quote(target)}{inputs}"


def _vec_macro(expr: str, d: int) -> str | None:
    """Describe vec![...] used as a value."""
    m = re.match(r"^vec!\s*([\[(])", expr, re.S)
    if not m:
        return None
    closer = {"[": "]", "(": ")"}[m.group(1)]
    # Walk to the bracket that actually closes the macro; if anything trails
    # it (`vec![1, 2].len()`, `vec![1, 2][0]`) this is not a plain list value,
    # so let the method/position paths handle it instead.
    masked, depth, end = _mask(expr), 0, -1
    for i in range(m.end() - 1, len(masked)):
        if masked[i] in "([{":
            depth += 1
        elif masked[i] in ")]}":
            depth -= 1
            if depth == 0:
                end = i
                break
    if end != len(expr) - 1 or expr[end] != closer:
        return None
    inner = expr[m.end() : end].strip()
    if not inner:
        return "a new, empty list"
    sc = _split_top(inner, ";")
    if len(sc) == 2:
        return (
            f"a list holding {_value(sc[1], d + 1)} copies of "
            f"{_value(sc[0], d + 1)}"
        )
    items = _args_of(inner)
    return "a list containing " + _join([_value(i, d + 1) for i in items])


def _value(expr: str, d: int = 0) -> str:
    """Best-effort plain-English description of an expression (terse form)."""
    expr = (expr or "").strip()
    if not expr:
        return "nothing"
    if d > 6:
        return f"`{expr}`"
    expr = _strip_parens(_strip_refs(expr))
    if not expr:
        return "nothing"
    if expr == "()":
        return "nothing"
    if _NUMBER_RE.match(expr):
        return re.sub(r"(?:[iuf](?:8|16|32|64|128)|usize|isize)$", "", expr).replace("_", "")
    if _STRING_LIT_RE.match(expr) or _CHAR_LIT_RE.match(expr):
        return expr
    if expr in ("true", "false"):
        return expr
    if expr == "None":
        return "nothing (the value is missing)"
    if expr == "self":
        return "this one"
    if _IDENT_RE.match(expr) or _SELECTOR_RE.match(expr):
        return quote(expr)
    if _PATH_RE.match(expr):
        return quote(expr)
    # x as f64 — a conversion
    m = re.match(r"^(.+?)\s+as\s+([\w:<>\[\]&' ]+)$", expr)
    if m and _find_top(expr, " as ") != -1:
        return f"{_value(m.group(1), d + 1)} converted into {_type_words(m.group(2))}"
    # closures: |n| n * 2 — describe whole, never split at the body's operators
    cl = _closure_parts(expr)
    if cl:
        names, body = cl
        taking = f"takes {_join([quote(n) for n in names])} and " if names else ""
        return f"a little recipe that {taking}gives back {_value(body, d + 1)}"
    arith = _arith(expr, d)
    if arith:
        return arith
    vec = _vec_macro(expr, d)
    if vec:
        return vec
    m = re.match(r"^format!\s*\((.*)\)$", expr, re.S)
    if m and _mask(expr).endswith(")"):
        args = _args_of(m.group(1))
        if args:
            filled = _fill_format(args[0], args[1:])
            if filled is not None:
                return (
                    f'some text that reads "{filled}", where each part in '
                    "[square brackets] is filled in with that value"
                )
            return f"some text built from the pattern {args[0]}"
    lit = _struct_literal(expr, d)
    if lit:
        return lit
    # tuples: (a, b)
    m = re.match(r"^\((.*)\)$", expr, re.S)
    if m and _mask(expr).endswith(")"):
        items = _args_of(m.group(1))
        if len(items) == 2:
            return (
                f"a pair holding {_value(items[0], d + 1)} and "
                f"{_value(items[1], d + 1)}"
            )
        if len(items) > 2:
            return "a small group holding " + _join([_value(i, d + 1) for i in items])
    # indexing and slicing: xs[i], xs[a..b]
    m = re.match(r"^([\w.]+)\[(.+)\]$", expr, re.S)
    if m and _mask(expr).endswith("]"):
        base, idx = m.group(1), m.group(2)
        ri = _find_top(idx, "..")
        if ri != -1:
            a, b = idx[:ri].strip(), idx[ri + 2 :].lstrip("=").strip()
            frm = f"from position {_value(a, d + 1)} " if a else "from the start "
            to = f"up to position {_value(b, d + 1)}" if b else "through the end"
            return f"the part of {quote(base)} {frm}{to}"
        return _position_phrase(idx, base, d)
    # a trailing ? — pass errors back to the caller
    if expr.endswith("?"):
        return (
            f"{_value(expr[:-1], d + 1)} (if this step fails, stop here and "
            "pass the error back)"
        )
    call = _call_parts(expr)
    if call:
        return _call_value(call[0], call[1], d)
    meth = _method_parts(expr)
    if meth:
        return _method_value(meth[0], meth[1], meth[2], d)
    return f"`{expr}`"


def _value_phrase(expr: str) -> str:
    """Like _value, but reads well after 'set it to ...'."""
    expr = _strip_refs((expr or "").strip())
    if _IDENT_RE.match(expr) or _SELECTOR_RE.match(expr):
        if expr in ("true", "false", "None", "self"):
            return _value(expr)
        return f"the value of {quote(expr)}"
    v = _value(expr)
    if v.startswith("`"):
        return f"the result of {v}"
    return v


def _value_word(expr: str) -> str:
    """Like _value, but never leaves bare backticks sitting mid-sentence."""
    v = _value(expr)
    if v.startswith("`"):
        return f"whatever {v} works out to"
    return v


def _if_value_clauses(chain: list[tuple[str | None, str]]) -> str:
    """One sentence for a whole if/else chain that decides a value.

    'If 'total' is more than 3, it is "big"; otherwise it is "small".'
    """
    parts: list[str] = []
    for i, (cond, body) in enumerate(chain):
        answer = _value_word(body)
        if cond is None:
            parts.append(f"otherwise it is {answer}")
        elif i == 0:
            parts.append(f"If {_cond(cond)}, it is {answer}")
        else:
            parts.append(f"otherwise, if {_cond(cond)}, it is {answer}")
    return "; ".join(parts) + "."


def _sayable_if_value(expr: str) -> str | None:
    """The one-sentence wording for a value-deciding if/else, or None."""
    chain = _if_value_chain(expr)
    if not chain or len(chain) > _MAX_INLINE_BRANCHES:
        return None
    if not all(_simple_value_body(body) for _, body in chain):
        return None
    return _if_value_clauses(chain)


def _amount_phrase(expr: str) -> str:
    """Like _value_phrase, but reads well after 'Increase ... by ...'."""
    e = _strip_refs((expr or "").strip())
    if (_IDENT_RE.match(e) or _SELECTOR_RE.match(e)) and e not in (
        "true",
        "false",
        "None",
        "self",
    ):
        return quote(e)
    return _value_phrase(expr)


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
                if nxt not in "=-<>" and prv not in "<>-":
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
        inner = cond[1:].strip()
        if _IDENT_RE.match(inner) or _SELECTOR_RE.match(inner):
            return f"{quote(inner)} is not true"
        return f"it is NOT true that {_cond(inner, d + 1)}"
    meth = _method_parts(cond)
    if meth and not meth[2].strip():
        base, method = _value(meth[0], d + 1), meth[1]
        if method == "is_empty":
            return f"{base} is empty"
        if method == "is_some":
            return f"{base} actually has a value"
        if method == "is_none":
            return f"{base} is missing its value"
        if method == "is_ok":
            return f"{base} succeeded"
        if method == "is_err":
            return f"{base} failed"
    if meth and meth[1] == "contains" and meth[2].strip():
        return f"{_value(meth[0], d + 1)} contains {_value(meth[2], d + 1)}"
    found = _find_comparison(cond)
    if found:
        i, op = found
        left, right = cond[:i].strip(), cond[i + len(op) :].strip()
        lm = _method_parts(left)
        if lm and lm[1] == "len" and not lm[2].strip() and right in ("0", "1"):
            what = _value(lm[0], d + 1)
            if right == "0" and op == "==":
                return f"{what} is empty"
            if (right == "0" and op in (">", "!=")) or (right == "1" and op == ">="):
                return f"{what} has at least one item"
        return f"{_value(left, d + 1)} {_COMPARE_WORDS[op]} {_value(right, d + 1)}"
    if _IDENT_RE.match(cond) or _SELECTOR_RE.match(cond):
        return f"{quote(cond)} is true"
    call = _call_parts(cond)
    if call:
        return f"{_call_value(call[0], call[1], d)} is true"
    if meth:
        return f"{_method_value(meth[0], meth[1], meth[2], d)} is true"
    return f"the check `{cond}` passes"


# ---------------------------------------------------------------------------
# match arm patterns in plain words
# ---------------------------------------------------------------------------

def _pattern_words(pat: str) -> str:
    """Describe one match pattern: 'it is 3', 'the value is missing', ..."""
    pat = pat.strip()
    if pat == "_":
        return "it is anything else"
    alts = _split_top2(pat, "|")
    if len(alts) > 1:
        return "it is " + " or ".join(_pattern_alt(a) for a in alts)
    if pat == "None" or re.match(r"^(?:Some|Ok|Err)\s*\(", pat):
        return _pattern_special(pat)
    if _is_simple_pattern(pat):
        return "it is " + _pattern_alt(pat)
    return _pattern_special(pat)


def _is_simple_pattern(pat: str) -> bool:
    pat = pat.strip()
    return bool(
        _NUMBER_RE.match(pat)
        or _STRING_LIT_RE.match(pat)
        or _CHAR_LIT_RE.match(pat)
        or pat in ("true", "false")
        or re.match(r"^-?[\w:\.]+\s*\.\.=?\s*-?[\w:\.]*$", pat)
        or (_PATH_RE.match(pat) and "(" not in pat)
        or (_IDENT_RE.match(pat) and pat[0].isupper())
    )


def _pattern_alt(pat: str) -> str:
    """One alternative inside a simple pattern."""
    pat = pat.strip()
    m = re.match(r"^(-?[\w:'\.\"]+?)\s*\.\.=\s*(-?[\w:'\.\"]+)$", pat)
    if m:
        return (
            f"anywhere from {_value(m.group(1))} up to {_value(m.group(2))} "
            "(counting both ends)"
        )
    m = re.match(r"^(-?[\w:'\.\"]+?)\s*\.\.\s*(-?[\w:'\.\"]+)$", pat)
    if m:
        return (
            f"at least {_value(m.group(1))} but less than {_value(m.group(2))}"
        )
    if _PATH_RE.match(pat):
        return quote(pat.split("::")[-1])
    if _IDENT_RE.match(pat):
        return quote(pat)
    return _value(pat)


def _binds_a_name(tok: str) -> bool:
    """True when a pattern's payload names the value rather than testing it."""
    return bool(
        _IDENT_RE.match(tok)
        and not _NUMBER_RE.match(tok)
        and tok not in ("true", "false")
    )


def _pattern_special(pat: str) -> str:
    """Patterns that unpack something: Some(x), Ok(v), Err(e), ..."""
    m = re.match(r"^Some\s*\(\s*(\w+)\s*\)$", pat)
    if m:
        if not _binds_a_name(m.group(1)):
            return f"the value is actually there and it is {_value(m.group(1))}"
        return f"the value is actually there (calling it {quote(m.group(1))})"
    if pat == "Some(_)":
        return "the value is actually there"
    if pat == "None":
        return "the value is missing"
    m = re.match(r"^Ok\s*\(\s*(\w+)\s*\)$", pat)
    if m:
        if m.group(1) == "_":
            return "it succeeded"
        if not _binds_a_name(m.group(1)):
            return f"it succeeded and the answer is {_value(m.group(1))}"
        return f"it succeeded (calling the answer {quote(m.group(1))})"
    m = re.match(r"^Err\s*\(\s*(\w+)\s*\)$", pat)
    if m:
        if m.group(1) == "_":
            return "it failed"
        if not _binds_a_name(m.group(1)):
            return f"it failed with the error {_value(m.group(1))}"
        return f"it failed (calling the error {quote(m.group(1))})"
    m = re.match(r"^(\w+(?:::\w+)*)\s*\(\s*(\w+)\s*\)$", pat)
    if m:
        head = quote(m.group(1).split("::")[-1])
        if not _binds_a_name(m.group(2)):
            return f"it is {head} carrying {_value(m.group(2))}"
        return f"it is {head} (calling what it carries {quote(m.group(2))})"
    if _IDENT_RE.match(pat) and pat[0].islower():
        return f"it is anything else (calling it {quote(pat)})"
    return f"it matches the pattern `{pat}`"


# ---------------------------------------------------------------------------
# the translator
# ---------------------------------------------------------------------------

class _State:
    """Per-translation bookkeeping (block kinds, names seen so far)."""

    def __init__(self) -> None:
        self.kinds: dict[int, str] = {}   # depth of a block's body -> its kind
        self.known: set[str] = set()      # let-names seen (for shadowing)


@register
class RustTranslator(Translator):
    name = "rust"
    display_name = "Rust"
    aliases = ("rs",)
    extensions = (".rs",)
    # Kept deliberately Rust-specific: bare '::' or '->' would also fire on
    # C++/C code, so every pattern here is anchored to Rust-only syntax.
    signature_patterns = (
        r"\bfn\s+\w+\s*\(",
        r"\bfn\s+main\s*\(\s*\)",
        r"\blet\s+mut\s+\w+",
        r"\blet\s+\w+\s*:\s*[\w&<>\[\]]+\s*=",
        r"\b(?:e?println|print|format|panic|vec)!\s*[\[(]",
        r"\)\s*->\s*[\w&(\[]",
        r"#\[derive\(",
        r"\bmatch\s+[\w.]+\s*\{",
        r"&(?:mut\s+)?self\b",
        r"\bimpl\s+\w+",
        r"\buse\s+\w+(?:::\w+)+",
        r"\b(?:Some|Ok|Err)\s*\(",
        r"\bVec\s*<|\bVec::new\b|\bString::from\b",
        r"&str\b",
        r"\bpub\s+(?:fn|struct|enum)\b",
        r"\benum\s+\w+\s*\{",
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
        for prepass in (
            join_wrapped_lines,
            _close_empty_impls,
            _fold_literals,
            _unpack_one_line_blocks,
        ):
            try:
                text = prepass(text)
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
            comment = line[ci + 2 :].lstrip("/!").strip()
            line = line[:ci].rstrip()
            masked = masked[:ci].rstrip()
        code = line.strip()

        if not code:
            if comment:
                exp.add(depth, f'Note from the programmer: "{comment}"')
            return

        # attribute lines: #[derive(...)], #[test], ...
        m = re.match(r"^#!?\[(.+)\]$", code)
        if m:
            inner = m.group(1)
            dm = re.match(r"^derive\s*\((.+)\)$", inner)
            if dm:
                exp.add(
                    depth,
                    "Ask the computer to automatically give the next "
                    "definition some standard built-in abilities "
                    f"(`{dm.group(1).strip()}`).",
                )
            else:
                exp.add(depth, f"A special note for the computer: `{inner}`.")
            if comment:
                exp.add(depth, f'Note from the programmer: "{comment}"')
            return

        # lines that begin by closing a block
        if code.startswith("}"):
            # the block that just closed tells us whether this chain is deciding
            # a value or simply doing things
            deciding = state.kinds.get(depth + 1, "") == "if:value"
            m = re.match(r"^\}\s*else\s+if\s+(?:let\s+(.+?)\s*=\s*)?(.+?)\s*\{$", code)
            if m:
                if m.group(1):
                    sentence, _ = self._if_let(m.group(1), m.group(2), otherwise=True)
                else:
                    sentence, _ = self._if_header(
                        m.group(2), otherwise=True, value=deciding
                    )
                exp.add(depth, sentence)
            elif re.match(r"^\}\s*else\s*\{$", code):
                if deciding:
                    exp.add(depth, "Otherwise, work the value out like this instead:")
                else:
                    exp.add(depth, "Otherwise, do the following instead:")
            elif comment:
                exp.add(depth, f'Note from the programmer: "{comment}"')
            return

        # stray closers of multi-line brackets/parens: ]; ) );
        if re.fullmatch(r"[\])]+;?,?", code):
            return

        sentence, kind = self._statement(code, state, depth)
        if sentence:
            exp.add(depth, sentence)
        if comment:
            exp.add(depth, f'Note from the programmer: "{comment}"')

        if masked.count("{") - masked.count("}") > 0:
            state.kinds[depth + 1] = kind or "block"

    # ------------------------------------------------------------------
    # statement dispatch
    # ------------------------------------------------------------------

    def _statement(self, code: str, state: _State, depth: int) -> tuple[str, str]:
        """Return (plain-English sentence, kind of block this line opens)."""
        enclosing = state.kinds.get(depth, "")
        # a branch of an if/match whose job is to decide a value, so its final
        # expression reads as "The value is …" rather than as a handing back
        value_ctx = enclosing in ("valuearm", "if:value")
        code = code.strip()
        opens_block = _mask(code).count("{") > _mask(code).count("}")
        ends_statement = code.endswith(";")
        # A whole, self-contained expression: no semicolon, no braces of its
        # own, and every bracket closed. Only those really are the value the
        # surrounding block gives back.
        is_tail = (
            not ends_statement
            and not opens_block
            and "{" not in _mask(code)
            and not code.endswith(",")
            and _open_parens(code) == 0
        )
        if ends_statement and not opens_block:
            code = code[:-1].rstrip()
        # visibility markers are invisible to the reader
        code = re.sub(r"^pub(?:\s*\([^)]*\))?\s+", "", code)

        # entries inside struct / enum definitions and multi-line literals
        if enclosing == "struct":
            return self._struct_field(code), "block"
        if enclosing == "enum":
            return self._enum_variant(code), "block"
        if enclosing == "trait":
            return self._trait_member(code), "block"
        if enclosing == "structlit":
            return self._literal_entry(code), "block"
        if enclosing.startswith("match"):
            got = self._match_arm(code, state, depth)
            if got:
                return got

        m = re.match(r"^use\s+(.+)$", code)
        if m:
            return self._use_sentence(m.group(1)), "block"

        m = re.match(r"^mod\s+(\w+)\s*\{?$", code)
        if m:
            if code.endswith("{"):
                return (
                    f"Group the following under a section called "
                    f"{quote(m.group(1))}:",
                    "block",
                )
            return (
                f"This program also uses a section of code called "
                f"{quote(m.group(1))}, kept in its own file.",
                "block",
            )

        m = re.match(r"^struct\s+(\w+)(?:<[^>]*>)?\s*\{$", code)
        if m:
            name = m.group(1)
            return (
                f"Define a blueprint called {quote(name)} for making "
                f"{_plural_noun(name)}. Each one keeps track of:",
                "struct",
            )

        m = re.match(r"^struct\s+(\w+)(?:<[^>]*>)?\s*\((.*)\)$", code)
        if m:
            name = m.group(1)
            parts = _split_generics(m.group(2))
            holds = _join([_type_words(p) for p in parts]) or "some values"
            return (
                f"Define a blueprint called {quote(name)} for making "
                f"{_plural_noun(name)} — each one simply wraps {holds}.",
                "block",
            )

        m = re.match(r"^struct\s+(\w+)$", code)
        if m:
            return (
                f"Define a blueprint called {quote(m.group(1))} — it carries "
                "no information of its own; it exists just to have abilities.",
                "block",
            )

        m = re.match(r"^enum\s+(\w+)(?:<[^>]*>)?\s*\{$", code)
        if m:
            name = m.group(1)
            return (
                f"Define a kind of value called {quote(name)} — every "
                f"{quote(name)} is exactly one of the following choices:",
                "enum",
            )

        m = re.match(r"^trait\s+(\w+)(?:<[^>]*>)?\s*\{$", code)
        if m:
            name = m.group(1)
            return (
                f"Define a role called {quote(name)}: any kind of value counts "
                f"as a {quote(name)} as long as it can do all of the following:",
                "trait",
            )

        # an impl block with nothing in it: `impl Foo {}`
        m = re.match(
            r"^impl(?:<[^>]*>)?\s+((?:\w+::)*\w+)(?:<[^>]*>)?\s+for\s+"
            r"((?:\w+::)*\w+)(?:<[^>]*>)?\s*\{\s*\}$",
            code,
        )
        if m:
            role = m.group(1).split("::")[-1]
            owner = m.group(2).split("::")[-1]
            return (
                f"Every {quote(owner)} takes on the {quote(role)} role exactly "
                "as it comes, with nothing of its own to add.",
                "block",
            )

        m = re.match(r"^impl(?:<[^>]*>)?\s+((?:\w+::)*\w+)(?:<[^>]*>)?\s*\{\s*\}$", code)
        if m:
            owner = m.group(1).split("::")[-1]
            return (
                f"Set aside a place for the things every {quote(owner)} knows "
                "how to do — for now there is nothing in it.",
                "block",
            )

        m = re.match(
            r"^impl(?:<[^>]*>)?\s+((?:\w+::)*\w+)(?:<[^>]*>)?\s+for\s+"
            r"((?:\w+::)*\w+)(?:<[^>]*>)?\s*\{$",
            code,
        )
        if m:
            # `fmt::Display`, `std::fmt::Debug`, … read best by their last part
            role = m.group(1).split("::")[-1]
            owner = m.group(2).split("::")[-1]
            if role in ("Display", "Debug"):
                return (
                    f"Here is how a {quote(owner)} turns itself into text for "
                    "showing on screen:",
                    f"impl:{owner}",
                )
            return (
                f"Here is how every {quote(owner)} does the {quote(role)} role:",
                f"impl:{owner}",
            )

        m = re.match(r"^impl(?:<[^>]*>)?\s+(\w+)(?:<[^>]*>)?\s*\{$", code)
        if m:
            return (
                f"Here are the things every {quote(m.group(1))} knows how "
                "to do:",
                f"impl:{m.group(1)}",
            )

        if re.match(r"^(?:async\s+)?fn\b", code):
            got = self._func_header(code, enclosing, state)
            if got:
                return got

        m = re.match(r"^if\s+let\s+(.+?)\s*=\s*([^={]+?)\s*\{$", code)
        if m:
            return self._if_let(m.group(1), m.group(2))

        m = re.match(r"^if\s+(.+?)\s*\{$", code)
        if m:
            return self._if_header(m.group(1))

        m = re.match(r"^while\s+let\s+(.+?)\s*=\s*([^={]+?)\s*\{$", code)
        if m:
            pat, expr = m.group(1), m.group(2)
            pm = re.match(r"^Some\s*\(\s*(\w+)\s*\)$", pat.strip())
            if pm:
                return (
                    f"Keep repeating the following as long as "
                    f"{_value_phrase(expr)} keeps producing a value (each time, "
                    f"calling it {quote(pm.group(1))}):",
                    "block",
                )
            return (
                f"Keep repeating the following as long as {_value_phrase(expr)} "
                f"still matches the pattern `{pat}`:",
                "block",
            )

        m = re.match(r"^while\s+(.+?)\s*\{$", code)
        if m:
            return (
                f"Keep repeating the following as long as {_cond(m.group(1))}:",
                "block",
            )

        if re.match(r"^loop\s*\{$", code):
            return (
                "Repeat the following forever, until told to stop:",
                "block",
            )

        m = re.match(r"^for\s+(.+?)\s+in\s+(.+?)\s*\{$", code)
        if m:
            return self._for_header(m.group(1), m.group(2))

        m = re.match(r"^match\s+(.+?)\s*\{$", code)
        if m:
            return (
                f"Look at {_value_phrase(m.group(1))} and pick whichever of "
                "the following cases matches:",
                "match",
            )

        if code == "break":
            return (
                "Stop repeating right here and move on to whatever comes "
                "after this repeating block.",
                "block",
            )
        m = re.match(r"^break\s+(.+)$", code)
        if m:
            return (
                f"Stop repeating right here, handing back "
                f"{_value_phrase(m.group(1))} as the result of this repeating "
                "block.",
                "block",
            )
        if code == "continue":
            return (
                "Skip the rest of this round and start the next round.",
                "block",
            )

        m = re.match(r"^return\b\s*(.*)$", code)
        if m:
            return self._return_stmt(m.group(1)), "block"

        m = re.match(r"^(let\s+mut|let)\s+(.+)$", code)
        if m:
            return self._let_stmt(m.group(1) == "let mut", m.group(2), state)

        m = re.match(r"^(const|static)\s+(?:mut\s+)?(\w+)\s*:\s*([^=]+?)\s*=\s*(.+)$", code)
        if m:
            kw, name, typ, expr = m.groups()
            if kw == "const":
                return (
                    f"Create a fixed value called {quote(name)} "
                    f"({_type_words(typ)}) set to {_value_phrase(expr)} — it "
                    "never changes.",
                    "block",
                )
            return (
                f"Create a value called {quote(name)} ({_type_words(typ)}) set "
                f"to {_value_phrase(expr)}, shared by the whole program.",
                "block",
            )

        m = re.match(r"^(.+?)\s*(\+=|-=|\*=|/=|%=)\s*(.+)$", code)
        if m and _find_top(code, m.group(2)) != -1:
            return self._compound_assign(m.group(1), m.group(2), m.group(3)), "block"

        i = _find_assign(code)
        if i != -1:
            return self._plain_assign(code[:i].strip(), code[i + 1 :].strip())

        macro = self._macro_stmt(code)
        if macro:
            return macro, "block"

        # No semicolon: this expression is the value the block gives back, so
        # describe it as a value rather than as an action — but only when we
        # really have words for it, not the generic "answer from having …".
        if is_tail:
            tail = _value(code)
            if not tail.startswith("`"):
                # A branch of an if/match that is deciding a value always reads
                # as a value; elsewhere, leave a plain call to read as an action.
                if value_ctx:
                    return f"The value is {tail}.", "block"
                if not tail.startswith("the answer from "):
                    return (
                        f"Hand back {_value_phrase(code)} as the answer of "
                        "these steps.",
                        "block",
                    )

        call = self._call_stmt(code)
        if call:
            return call, "block"

        # a bare expression at the end of a block hands its value back
        tail = _value(code)
        if not tail.startswith("`"):
            if enclosing == "valuearm" or (value_ctx and is_tail):
                return f"The value is {tail}.", "block"
            return (
                f"Hand back {_value_phrase(code)} as the answer of these steps.",
                "block",
            )

        # No semicolon and no block of its own: in Rust that is the value the
        # surrounding steps give back. Say so even when the expression itself
        # is too gnarly to put into words.
        if is_tail:
            if value_ctx:
                return f"The value is whatever `{code}` works out to.", "block"
            return (
                f"Hand back whatever `{code}` works out to as the answer of "
                "these steps.",
                "block",
            )

        return f"Run this instruction: `{code}`", "block"

    # ------------------------------------------------------------------
    # use / struct fields / enum variants / trait members
    # ------------------------------------------------------------------

    @staticmethod
    def _use_sentence(path: str) -> str:
        path = path.strip().rstrip(";").strip()
        desc = _USE_PATHS.get(path)
        if desc:
            return f"Bring in the ready-made tool {quote(path.split('::')[-1])} — {desc}."
        m = re.match(r"^(.+)::\{(.+)\}$", path)
        if m:
            head, inner = m.group(1), m.group(2)
            names = _join([quote(n.strip()) for n in inner.split(",")])
            return (
                f"Bring in the ready-made tools called {names} from the "
                f"{quote(head)} toolbox."
            )
        if "::" in path:
            head, _, last = path.rpartition("::")
            if last == "*":
                return f"Bring in everything from the {quote(head)} toolbox."
            return (
                f"Bring in the ready-made tool called {quote(last)} from the "
                f"{quote(head)} toolbox."
            )
        return f"Bring in the toolbox called {quote(path)}."

    @staticmethod
    def _struct_field(code: str) -> str:
        code = code.strip().rstrip(",")
        code = re.sub(r"^pub(?:\s*\([^)]*\))?\s+", "", code)
        ci = _find_top(code, ":")
        if ci == -1:
            return f"`{code}`."
        name, typ = code[:ci].strip(), code[ci + 1 :].strip()
        return f"{quote(name)} — {_type_words(typ)}."

    @staticmethod
    def _enum_variant(code: str) -> str:
        code = code.strip().rstrip(",")
        m = re.match(r"^(\w+)$", code)
        if m:
            return f"{quote(m.group(1))}."
        m = re.match(r"^(\w+)\s*\((.*)\)$", code)
        if m:
            parts = _split_generics(m.group(2))
            holds = _join([_type_words(p) for p in parts]) or "a value"
            return f"{quote(m.group(1))} — this choice also carries {holds}."
        m = re.match(r"^(\w+)\s*\{", code)
        if m:
            return (
                f"{quote(m.group(1))} — this choice also carries some named "
                "details."
            )
        m = re.match(r"^(\w+)\s*=\s*(.+)$", code)
        if m:
            return f"{quote(m.group(1))} (stored as the number {m.group(2)})."
        return f"`{code}`."

    def _trait_member(self, code: str) -> str:
        code = code.strip().rstrip(";")
        code = re.sub(r"^pub\s+", "", code)
        m = re.match(r"^fn\s+(\w+)\s*\(", code)
        if m:
            name = m.group(1)
            params_str, j = _extract_paren(code, code.index("(", 3))
            ret = self._parse_return(code[j + 1 :])
            needs = self._params_prose(params_str)[0]
            gives = self._return_prose(ret)
            return _sentences(f"Be asked to {quote(name)}.", needs, gives)
        return f"`{code}`."

    @staticmethod
    def _literal_entry(code: str) -> str:
        code = code.rstrip(",").strip()
        if not code:
            return ""
        i = _find_top(code, ":")
        if i == -1:
            return f"Its {quote(code)} is filled in from the value of the same name."
        key, val = code[:i].strip(), code[i + 1 :].strip()
        return f"Its {quote(key)} is set to {_value(val)}."

    # ------------------------------------------------------------------
    # match arms
    # ------------------------------------------------------------------

    def _match_arm(self, code: str, state: _State, depth: int) -> tuple[str, str] | None:
        ai = _find_top(code, "=>")
        if ai == -1:
            return None
        pat, body = code[:ai].strip(), code[ai + 2 :].strip()
        # an extra 'if' guard on the arm: pattern if condition => ...
        guard = ""
        gi = _find_top(pat, " if ")
        if gi != -1:
            guard = f" and {_cond(pat[gi + 4 :])}"
            pat = pat[:gi].strip()
        # a match that is deciding a value keeps deciding it inside an arm that
        # opens a block of its own, so that arm's last expression is the value
        deciding = state.kinds.get(depth, "").startswith("match:value")
        block_kind = "valuearm" if deciding else "block"
        intro = f"If {_pattern_words(pat)}{guard}"
        if body in ("{", ""):
            return f"{intro}, then do the following:", block_kind
        body = body.rstrip(",").strip()
        if _mask(body).startswith("{") and _mask(body).endswith("}"):
            return f"{intro}, then do the following:", block_kind
        # an arm that answers with a small if/else of its own
        clauses = _sayable_if_value(body)
        if clauses:
            return f"{intro}: {clauses[0].lower()}{clauses[1:]}", "block"
        sub = _State()
        if state.kinds.get(depth, "").startswith("match:value"):
            # This match is deciding a value, not ending the function: a bare
            # arm like `Ok(v) => v` must not read as a return.
            sub.kinds[0] = "valuearm"
        inner, _ = self._statement(body, sub, 0)
        return f"{intro}: {inner[0].lower() + inner[1:]}", "block"

    # ------------------------------------------------------------------
    # functions and methods
    # ------------------------------------------------------------------

    def _func_header(self, code: str, enclosing: str, state: _State) -> tuple[str, str] | None:
        m = re.match(r"^(?:async\s+)?fn\s+(\w+)(?:<[^>]*>)?\s*\(", code)
        if not m:
            if re.match(r"^(?:async\s+)?fn\s*\(", code):
                return "Here is a small set of instructions, written in place:", "block"
            return None
        name = m.group(1)
        params_str, j = _extract_paren(code, m.end() - 1)
        ret = self._parse_return(code[j + 1 :])
        state.known = set()  # a new set of steps starts a fresh page of names
        needs, has_self = self._params_prose(params_str)
        gives = self._return_prose(ret)

        # `fn ping() {}` really has no steps: promising some would be a lie.
        empty = bool(re.search(r"\{\s*\}\s*$", _mask(code)))
        does = "It does nothing at all." if empty else "Here is what it does:"

        owner = enclosing.split(":", 1)[1] if enclosing.startswith("impl:") else None
        if owner and has_self:
            noun = owner.lower()
            return (
                _sentences(
                    f"Give every {noun} an ability called {quote(name)}.",
                    needs,
                    gives,
                    f"Inside these steps, 'self' means the particular {noun} "
                    "being used.",
                    does,
                ),
                "block",
            )
        if owner:
            # No `self`: this belongs to the type, not to any one of them, so
            # it is a plain set of instructions rather than an ability.
            return (
                _sentences(
                    f"Define a set of instructions called {quote(name)} that "
                    f"belongs to {quote(owner)}.",
                    needs,
                    gives,
                    does,
                ),
                "block",
            )
        if name == "main" and not params_str.strip():
            if empty:
                return (
                    "Here is the starting point of the program — it does "
                    "nothing at all.",
                    "block",
                )
            return (
                "Here is the starting point of the program — when it runs, "
                "it does the following:",
                "block",
            )
        return (
            _sentences(
                f"Define a set of instructions called {quote(name)}.",
                needs,
                gives,
                does,
            ),
            "block",
        )

    @staticmethod
    def _parse_params(s: str) -> tuple[list[tuple[str, str | None]], bool]:
        """Split 'a: i32, b: &str' into pairs; also report whether self appears."""
        has_self = False
        result: list[tuple[str, str | None]] = []
        for piece in _split_generics(s):
            piece = piece.strip()
            if not piece:
                continue
            if re.fullmatch(r"&?\s*(?:'\w+\s+)?(?:mut\s+)?self", piece):
                has_self = True
                continue
            ci = _find_top(piece, ":")
            if ci == -1:
                result.append((piece, None))
            else:
                name = piece[:ci].strip().removeprefix("mut ").strip()
                result.append((name, piece[ci + 1 :].strip()))
        return result, has_self

    @staticmethod
    def _parse_return(rest: str) -> str | None:
        rest = rest.strip().rstrip("{").strip()
        m = re.match(r"^->\s*(.+)$", rest)
        if m:
            return m.group(1).strip()
        return None

    def _params_prose(self, params_str: str) -> tuple[str, bool]:
        params, has_self = self._parse_params(params_str)
        if not params:
            return "It needs nothing to start.", has_self
        descs = [
            f"{quote(n)} ({_type_words(t)})" if t else quote(n)
            for n, t in params
        ]
        return f"To use it, you give it {_join(descs)}.", has_self

    @staticmethod
    def _return_prose(ret: str | None) -> str:
        if not ret or ret == "()":
            return ""
        return f"When it finishes, it hands back {_type_words(ret)}."

    # ------------------------------------------------------------------
    # if / if let / for headers
    # ------------------------------------------------------------------

    def _if_header(
        self, cond: str, otherwise: bool = False, value: bool = False
    ) -> tuple[str, str]:
        lead = "Otherwise, if" if otherwise else "If"
        if value:
            # part of an if/else chain that is deciding a value, not a block of
            # things to do
            return f"{lead} {_cond(cond)}, work the value out like this:", "if:value"
        return f"{lead} {_cond(cond)}, then do the following:", "block"

    def _if_let(self, pat: str, expr: str, otherwise: bool = False) -> tuple[str, str]:
        lead = "Otherwise, if" if otherwise else "If"
        pat = pat.strip()
        m = re.match(r"^Some\s*\(\s*(\w+)\s*\)$", pat)
        if m:
            return (
                f"{lead} {_value_phrase(expr)} actually has a value, call it "
                f"{quote(m.group(1))} and do the following:",
                "block",
            )
        m = re.match(r"^Ok\s*\(\s*(\w+)\s*\)$", pat)
        if m:
            return (
                f"{lead} {_value_phrase(expr)} succeeded, call its answer "
                f"{quote(m.group(1))} and do the following:",
                "block",
            )
        m = re.match(r"^Err\s*\(\s*(\w+)\s*\)$", pat)
        if m:
            return (
                f"{lead} {_value_phrase(expr)} failed, call the error "
                f"{quote(m.group(1))} and do the following:",
                "block",
            )
        return (
            f"{lead} {_value_phrase(expr)} matches the pattern `{pat}`, then "
            "do the following:",
            "block",
        )

    def _for_header(self, var: str, seq: str) -> tuple[str, str]:
        var, seq = var.strip(), seq.strip()
        # counting ranges: 0..n and 0..=n
        ri = _find_top(seq, "..")
        if ri != -1 and not seq.startswith("("):
            start = seq[:ri].strip()
            inclusive = seq[ri + 2 :].startswith("=")
            end = seq[ri + (3 if inclusive else 2) :].strip()
            if start and end:
                v = quote(var) if _IDENT_RE.match(var) else f"`{var}`"
                if inclusive:
                    return (
                        f"Repeat the following, counting {v} from "
                        f"{_value(start)} up to {_value(end)} (including "
                        f"{_value(end)} itself):",
                        "block",
                    )
                if _NUMBER_RE.match(start) and _NUMBER_RE.match(end):
                    count = int(end.replace("_", "")) - int(start.replace("_", ""))
                    if 0 < count:
                        return (
                            f"Repeat the following {count} times, counting {v} "
                            f"up from {_value(start)}:",
                            "block",
                        )
                return (
                    f"Repeat the following, counting {v} from {_value(start)} "
                    f"up to (but not including) {_value(end)}:",
                    "block",
                )
        seq = _strip_refs(seq)
        # peel .iter() / .iter().enumerate() / .chars() etc. off the sequence
        naming = f"; call each one {quote(var)}" if _IDENT_RE.match(var) else ""
        m = re.match(r"^\(\s*(\w+)\s*,\s*(\w+)\s*\)$", var)
        enumerated = False
        base = seq
        while True:
            meth = _method_parts(base)
            if meth and meth[1] in ("iter", "iter_mut", "into_iter") and not meth[2].strip():
                base = meth[0]
                continue
            if meth and meth[1] == "enumerate" and not meth[2].strip():
                base = meth[0]
                enumerated = True
                continue
            if meth and meth[1] == "lines" and not meth[2].strip():
                src = meth[0]
                lm = _method_parts(src)
                if lm and lm[1] == "lock" and not lm[2].strip():
                    src = lm[0]  # stdin.lock() is plumbing, not a step
                return (
                    f"Go through the lines of {_value(src)} one at a "
                    f"time{naming} and do the following:",
                    "block",
                )
            if meth and meth[1] == "chars" and not meth[2].strip():
                return (
                    f"Go through the text {_value(meth[0])} one character at a "
                    f"time{naming} and do the following:",
                    "block",
                )
            break
        if m and enumerated:
            # the trailing comma keeps the shared " and do the following:"
            # tail from reading as a third "and" in the same breath
            naming = (
                f"; count each item's position as {quote(m.group(1))} and "
                f"call the item itself {quote(m.group(2))},"
            )
        elif m:
            naming = (
                f"; call the two parts of each item {quote(m.group(1))} "
                f"and {quote(m.group(2))},"
            )
        return (
            f"Go through {_value(base)} one item at a time{naming} and do the "
            "following:",
            "block",
        )

    # ------------------------------------------------------------------
    # let / assignments
    # ------------------------------------------------------------------

    def _let_stmt(self, mutable: bool, rest: str, state: _State) -> tuple[str, str]:
        eq = _find_assign(rest)
        if eq == -1:
            left, expr = rest.strip(), None
        else:
            left, expr = rest[:eq].strip(), rest[eq + 1 :].strip()
        typ = None
        ci = _find_top(left, ":")
        if ci != -1:
            left, typ = left[:ci].strip(), left[ci + 1 :].strip()

        # let (a, b) = ... — unpacking a pair
        m = re.match(r"^\(\s*(\w+)\s*,\s*(\w+)\s*\)$", left)
        if m and expr is not None:
            return (
                f"Create two values, {quote(m.group(1))} and {quote(m.group(2))}, "
                f"by splitting {_value_phrase(expr)} into its two parts.",
                "block",
            )

        if not _IDENT_RE.match(left):
            return f"Run this instruction: `let {rest}`", "block"
        name = left
        fresh = name in state.known
        state.known.add(name)
        mut_note = " (it is allowed to change later)" if mutable else ""
        twords = f" ({_type_words(typ)})" if typ else ""

        if expr is None:
            return (
                f"Create a value called {quote(name)}{twords}{mut_note} — it "
                "will be filled in later.",
                "block",
            )

        # a multi-line struct literal:  let o = Order {
        if expr.endswith("{") and _mask(expr).count("{") > _mask(expr).count("}"):
            head = expr[:-1].strip()
            if _IDENT_RE.match(head) and head[0].isupper():
                return (
                    f"Create a new '{head}' called {quote(name)}{mut_note}, "
                    "filled in like this:",
                    "structlit",
                )
            m = re.match(r"^match\s+(.+)$", head)
            if m:
                return (
                    f"Create a value called {quote(name)}{mut_note}. To decide "
                    f"what it holds, look at {_value_phrase(m.group(1))} and "
                    "pick whichever of the following cases matches:",
                    "match:value",
                )
            m = re.match(r"^if\s+(.+)$", head)
            if m:
                return (
                    f"Create a value called {quote(name)}{mut_note}. To decide "
                    f"what it holds: if {_cond(m.group(1))}, work it out like "
                    "this:",
                    "if:value",
                )

        # let label = if total > 3 { "big" } else { "small" };
        clauses = _sayable_if_value(expr)
        if clauses:
            if fresh:
                lead = (
                    f"Create a fresh value called {quote(name)} — from here on, "
                    f"{quote(name)} means this new one."
                )
            else:
                lead = f"Create a value called {quote(name)}{twords}{mut_note}."
            return f"{lead} {clauses}", "block"

        verb = (
            f"Create a fresh value called {quote(name)} — from here on, "
            f"{quote(name)} means this new one — "
            if fresh
            else f"Create a value called {quote(name)}{twords}{mut_note} and "
        )
        # trailing ? — the step may fail
        qnote = ""
        if expr.endswith("?"):
            expr = expr[:-1].strip()
            qnote = (
                " If this step fails, stop here and pass the error back to "
                "whoever asked."
            )
        return f"{verb}set it to {_value_phrase(expr)}.{qnote}".replace(".. ", ". "), "block"

    def _compound_assign(self, target: str, op: str, val: str) -> str:
        t = _value(target)
        v = _value_phrase(val)
        if op == "+=":
            if val.strip().startswith('"'):
                return f"Add {_amount_phrase(val)} onto the end of {t}."
            return f"Increase {t} by {_amount_phrase(val)}."
        if op == "-=":
            return f"Decrease {t} by {_amount_phrase(val)}."
        # The same wording as `total = total * 3`, so both spellings read alike.
        if op == "*=":
            return f"Multiply {t} by {_amount_phrase(val)}."
        if op == "/=":
            return f"Divide {t} by {_amount_phrase(val)}."
        return f"Replace {t} with the remainder of dividing it by {v}."

    def _plain_assign(self, left: str, right: str) -> tuple[str, str]:
        left = _strip_refs(left)
        m = re.match(r"^([\w.]+)\[(.+)\]$", left)
        if m:
            base, idx = m.group(1), m.group(2)
            # Only a text key really reads as a lookup-table entry; a bare
            # name is a list position, same as when it is read back.
            if _STRING_LIT_RE.match(idx.strip()):
                return (
                    f"In {quote(base)}, store {_value_phrase(right)} under the "
                    f"entry {_value(idx)}.",
                    "block",
                )
            return (
                f"Change {_position_phrase(idx, base, 0)} to {_value_phrase(right)}.",
                "block",
            )
        if left == "_":
            return (
                f"Work out {_value_phrase(right)} but deliberately ignore it.",
                "block",
            )
        acc = self._accumulate(left, right)
        if acc:
            return acc, "block"
        clauses = _sayable_if_value(right)
        if clauses:
            return (
                f"Change {_value(left)} to a value worked out like this: "
                f"{clauses[0].lower()}{clauses[1:]}",
                "block",
            )
        return f"Change {_value(left)} to {_value_phrase(right)}.", "block"

    @staticmethod
    def _accumulate(left: str, right: str) -> str | None:
        """`total = total + price` really means "Increase 'total' by 'price'",
        and `total = total * 3` means "Multiply 'total' by 3."

        Only fires when the target is the first thing being worked on, and only
        for adding (any number of times) or a single subtraction, times or
        divided-by: `total = total - a - b` is *not* a decrease by "a minus b",
        and `total = total * 3 + 5` multiplies before it adds, so it is no
        multiply by "3 + 5" either.
        """
        ops = _top_arith_ops(right)
        if not ops:
            return None
        i, op = ops[0]
        if op == "+":
            if any(o != "+" for _, o in ops):
                return None
        elif op in "-*/":
            if len(ops) != 1:
                return None
        else:
            return None
        first = _strip_refs(_strip_parens(right[:i].strip()))
        rest = right[i + 1 :].strip()
        if not rest or first != left.strip():
            return None
        t = _value(left)
        if op == "-":
            return f"Decrease {t} by {_amount_phrase(rest)}."
        if op == "*":
            return f"Multiply {t} by {_amount_phrase(rest)}."
        if op == "/":
            return f"Divide {t} by {_amount_phrase(rest)}."
        if rest.startswith('"'):
            return f"Add {_amount_phrase(rest)} onto the end of {t}."
        return f"Increase {t} by {_amount_phrase(rest)}."

    # ------------------------------------------------------------------
    # returns, macros and calls
    # ------------------------------------------------------------------

    def _return_stmt(self, rest: str) -> str:
        rest = rest.strip()
        if not rest:
            return (
                "Finish this set of instructions here and go back to wherever "
                "it was used from."
            )
        if rest in ("Ok(())", "Ok ( () )"):
            return "Finish here, reporting that everything succeeded."
        m = re.match(r"^Err\s*\((.+)\)$", rest)
        if m and _mask(rest).endswith(")"):
            return (
                f"Give up here and hand back an error answer holding "
                f"{_value(m.group(1))}, so whoever asked knows it failed."
            )
        clauses = _sayable_if_value(rest)
        if clauses:
            return (
                "Hand back an answer worked out like this: "
                f"{clauses[0].lower()}{clauses[1:]}"
            )
        return f"Hand back {_value_phrase(rest)} as the answer."

    def _macro_stmt(self, code: str) -> str | None:
        """A macro used as its own statement: println!, panic!, ..."""
        qnote = ""
        if code.endswith("?"):
            code = code[:-1].rstrip()
            qnote = (
                " If this step fails, stop here and pass the error back to "
                "whoever asked."
            )
        m = re.match(r"^(\w+)!\s*\((.*)\)$", code, re.S)
        if not m or not _mask(code).endswith(")"):
            m2 = re.match(r"^(\w+)!\s*\[(.*)\]$", code, re.S)
            if not m2:
                return None
            m = m2
        name, argstr = m.group(1), m.group(2)
        args = _args_of(argstr)

        # write!(f, "...", …) — the text this value turns itself into
        if name in ("write", "writeln") and len(args) >= 2:
            filled = _fill_format(args[1], args[2:])
            if filled is not None and ("[" in filled or len(args) > 2):
                return (
                    f'Write out the text "{filled}" — each part in [square '
                    f"brackets] is filled in with that value.{qnote}"
                ).rstrip()
            if filled is not None:
                return f'Write out the text "{filled}".{qnote}'.rstrip()
            return (
                f"Write out some text built from the pattern "
                f"{args[1]}.{qnote}"
            ).rstrip()

        if name in ("println", "print", "eprintln", "eprint"):
            tail = ""
            if name in ("eprintln", "eprint"):
                tail = " as an error message"
            stay = "" if name in ("println", "eprintln") else (
                " (staying on the same line)"
            )
            if not args:
                return f"Display a blank line on the screen{tail}."
            filled = _fill_format(args[0], args[1:])
            if filled is not None and len(args) > 1:
                return (
                    f'Display the message "{filled}" on the screen{tail}{stay} — '
                    "each part in [square brackets] is filled in with that value."
                )
            if filled is not None and "[" in filled:
                return (
                    f'Display the message "{filled}" on the screen{tail}{stay} — '
                    "each part in [square brackets] is filled in with that value."
                )
            if filled is not None:
                return f'Display the message "{filled}" on the screen{tail}{stay}.'
            if len(args) == 1 and _STRING_LIT_RE.match(args[0].strip()):
                return f"Display the message {args[0].strip()} on the screen{tail}{stay}."
            return (
                f"Display a message built from the pattern {args[0]} on the "
                f"screen{tail}{stay}."
            )
        if name == "panic":
            if args:
                filled = _fill_format(args[0], args[1:])
                said = f'"{filled}"' if filled is not None else _value(args[0])
                return (
                    f"Stop the whole program immediately, complaining: {said}."
                )
            return "Stop the whole program immediately with an error."
        if name in ("assert", "debug_assert") and args:
            return (
                f"Double-check that {_cond(args[0])} — if not, stop the "
                "program with an error."
            )
        if name in ("assert_eq", "debug_assert_eq") and len(args) >= 2:
            return (
                f"Double-check that {_value(args[0])} is equal to "
                f"{_value(args[1])} — if not, stop the program with an error."
            )
        if name == "todo" or name == "unimplemented":
            return (
                "This part is not written yet — the program stops with an "
                "error if it ever gets here."
            )
        if name in ("vec", "format"):
            # These only build a value; on their own they do nothing. Leave
            # them for the value/tail-expression path to describe.
            return None
        return f"Use the ready-made shortcut called '{name}!'" + (
            f", giving it {_join([_value(a) for a in args])}." if args else "."
        )

    def _call_stmt(self, code: str) -> str | None:
        """A call used as its own statement, as a full sentence — or None."""
        qnote = ""
        if code.endswith("?"):
            code = code[:-1].strip()
            qnote = (
                " If this step fails, stop here and pass the error back to "
                "whoever asked."
            )

        meth = _method_parts(code)
        if meth:
            base, method, argstr = meth
            base = _strip_refs(base)
            args = _args_of(argstr)
            bd = _value(base)
            if method == "push" and len(args) == 1:
                return (
                    f"Add {_value_phrase(args[0])} to the end of the list "
                    f"{bd}.{qnote}"
                ).rstrip()
            if method == "push_str" and len(args) == 1:
                return f"Add {_value_phrase(args[0])} onto the end of the text {bd}."
            if method == "pop" and not args:
                return f"Remove the last item from the end of the list {bd}."
            if method == "insert" and len(args) == 2:
                return (
                    f"In {bd}, store {_value_phrase(args[1])} under the entry "
                    f"{_value(args[0])}."
                )
            if method == "remove" and len(args) == 1:
                return f"Remove the entry at {_value(args[0])} from {bd}."
            if method == "clear" and not args:
                return f"Empty out {bd} completely."
            if method == "sort" and not args:
                return f"Put the items of {bd} in order."
            if method in ("unwrap", "expect"):
                return (
                    f"Work out {_method_value(base, method, argstr, 0)}.{qnote}"
                ).rstrip()
            inputs = (
                f", giving it {_join([_value_phrase(a) for a in args])}" if args else ""
            )
            return (f"Have {bd} use its {quote(method)} ability{inputs}.{qnote}").rstrip()

        parts = _call_parts(code)
        if not parts:
            return None
        target, argstr = parts
        if target in ("Some", "Ok", "Err", "None"):
            return None  # a bare value, not an action — read as a tail expression
        args = _args_of(argstr)
        inputs = f", giving it {_join([_value_phrase(a) for a in args])}" if args else ""
        return (
            f"Run the set of instructions called {quote(target)}{inputs}.{qnote}"
        ).rstrip()
