"""Plain-English translator for Python source code.

Parses the code with the stdlib :mod:`ast` module and walks the tree,
producing one friendly sentence per statement. If the code cannot be
parsed, a simple line-by-line fallback keeps :meth:`translate` from ever
raising.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize

from ..core import Explanation, Translator, quote, register


# ---------------------------------------------------------------------------
# Small wording helpers
# ---------------------------------------------------------------------------

def _join(items: list[str]) -> str:
    """Join phrases like a human: 'a', 'a and b', 'a, b and c'."""
    items = [i for i in items if i]
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]


def _plural(name: str) -> str:
    word = name.lower()
    if len(word) < 3 or not word.isalpha() or word.endswith("s"):
        return f"'{name}' objects"
    return word + "s"


def _class_noun(name: str) -> str:
    """The everyday word for one thing built from a blueprint: Dog -> dog."""
    if len(name) >= 3 and name.isalpha():
        return name.lower()
    return f"{quote(name)} object"


def _ordinal(n: int) -> str:
    """Say a small count as an English ordinal: 2 -> 'second', 7 -> '7th'."""
    words = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}
    if n in words:
        return words[n]
    if n % 100 in (11, 12, 13):
        return f"{n}th"
    suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


_COMPARE_WORDS = {
    ast.Eq: "is equal to",
    ast.NotEq: "is not",
    ast.Lt: "is less than",
    ast.LtE: "is at most",
    ast.Gt: "is greater than",
    ast.GtE: "is at least",
    ast.In: "is one of the items in",
    ast.NotIn: "is not one of the items in",
    ast.Is: "is exactly",
    ast.IsNot: "is not exactly",
}

# The plain-English opposite of each comparison above, so that "not (a == b)"
# can be read out as one smooth phrase instead of a negated one. Each entry is
# the literal English negation of its counterpart ("is at most" -> "is more
# than"), never a swap of the code operator, so it stays true even for values
# that compare in unusual ways.
_NEGATED_COMPARE_WORDS = {
    ast.Eq: "is not equal to",
    ast.NotEq: "is equal to",
    ast.Lt: "is not less than",
    ast.LtE: "is more than",
    ast.Gt: "is not greater than",
    ast.GtE: "is less than",
    ast.In: "is not one of the items in",
    ast.NotIn: "is one of the items in",
    ast.Is: "is not exactly",
    ast.IsNot: "is exactly",
}

_BINOP_WORDS = {
    ast.Add: "plus",
    ast.Sub: "minus",
    ast.Mult: "times",
    ast.Div: "divided by",
    ast.FloorDiv: "divided by, keeping only the whole-number part,",
    ast.Pow: "raised to the power of",
}

# How far to look inside a chain of "+" when deciding whether it builds text.
_MAX_TEXT_SCAN = 20


# Old-style fill-in markers such as %s, %d, %.2f, %(who)s or a literal %%.
_PERCENT_FIELD = re.compile(
    r"%(?:%|(?:\([^()]*\))?[-+ #0]*\d*(?:\.\d+)?[hlL]?[a-zA-Z])"
)


def _percent_template(text: str) -> tuple[str, int]:
    """Turn "Hi %s, you owe %.2f" into ("Hi ___, you owe ___", 2)."""
    blanks = 0

    def swap(match: re.Match) -> str:
        nonlocal blanks
        if match.group(0) == "%%":
            return "%"
        blanks += 1
        return "___"

    return _PERCENT_FIELD.sub(swap, text), blanks


def _extract_comments(code: str) -> list[tuple[int, str]]:
    """Return (line_number, comment_text) pairs, in order of appearance."""
    comments: list[tuple[int, str]] = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(code).readline):
            if tok.type == tokenize.COMMENT:
                comments.append((tok.start[0], tok.string.lstrip("#").strip()))
    except Exception:
        pass
    return comments


# ---------------------------------------------------------------------------
# The tree walker
# ---------------------------------------------------------------------------

class _Walker:
    """Walks a parsed Python tree and adds plain-English steps."""

    def __init__(
        self,
        exp: Explanation,
        comments: list[tuple[int, str]],
        classes: dict[str, str] | None = None,
    ):
        self.exp = exp
        self.known: set[str] = set()
        # Blueprint name -> the everyday word for one of them ("account").
        self.classes: dict[str, str] = dict(classes or {})
        # Stand-in wording for a name, e.g. a sort key's 't' -> "each one".
        self.aliases: dict[str, str] = {}
        self.comments = comments
        self._ci = 0  # position in the comments list

    # -- comments -----------------------------------------------------------

    def flush_comments(self, up_to_line: int, depth: int) -> None:
        while self._ci < len(self.comments) and self.comments[self._ci][0] <= up_to_line:
            text = self.comments[self._ci][1]
            self._ci += 1
            if text:
                self.exp.add(depth, f'Note from the programmer: "{text}"')

    # -- expression descriptions ---------------------------------------------

    def describe(self, node) -> str:
        """Describe an expression in words; fall back to verbatim code."""
        try:
            text = self._describe_inner(node)
            if text is not None:
                return text
        except Exception:
            pass
        return self.verbatim(node)

    # Calls that hand back a value (text, a list, a lookup) rather than a
    # yes/no answer. A test on one of these is really "is there anything
    # there?", so it deserves the same wording as a plain name.
    _VALUE_METHODS = frozenset(
        {
            "strip", "lstrip", "rstrip", "lower", "upper", "title",
            "split", "splitlines", "join", "replace", "format",
            "get", "keys", "values", "items", "copy", "read", "readlines",
        }
    )

    # Built-in helpers that hand back a plain count or amount.
    _NUMBER_CALLS = frozenset({"len", "sum", "abs", "round", "int", "float"})

    # Built-in helpers that hand back a container or some text.
    _VALUE_CALLS = frozenset({"str", "list", "dict", "set", "tuple", "sorted"})

    def _is_number_expr(self, node) -> bool:
        """True for expressions that work out to a plain number."""
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in self._NUMBER_CALLS
        )

    def _is_value_expr(self, node) -> bool:
        """True for expressions that hold a value rather than a yes/no answer."""
        if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)):
            return True
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Attribute):
                return node.func.attr in self._VALUE_METHODS
            if isinstance(node.func, ast.Name):
                return node.func.id in self._VALUE_CALLS
        return False

    def _needs_grouping(self, node) -> bool:
        """True for pieces of an "and"/"or" that would otherwise run together.

        Without the brackets a leading "not" swallows the rest of the test,
        so "not A or B" would read exactly like "not (A or B)".
        """
        if isinstance(node, ast.BoolOp):
            return True
        return isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not)

    def _grouped_condition(self, node) -> str:
        """One piece of an "and"/"or" test, kept visibly separate."""
        text = self._condition(node)
        return f"({text})" if self._needs_grouping(node) else text

    def _condition(self, node) -> str:
        """Describe an expression used as a yes/no test."""
        if self._is_number_expr(node):
            return f"{self.describe(node)} is not zero"
        if self._is_value_expr(node):
            return f"{self.describe(node)} is not empty or zero"
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return self._negated_condition(node.operand)
        if isinstance(node, ast.BoolOp):
            word = " and " if isinstance(node.op, ast.And) else " or "
            return word.join(self._grouped_condition(v) for v in node.values)
        return self.describe(node)

    def _negated_condition(self, operand) -> str:
        """Describe the yes/no test "this expression is false"."""
        if self._is_number_expr(operand):
            return f"{self.describe(operand)} is zero"
        if self._is_value_expr(operand):
            return f"{self.describe(operand)} is empty or zero"
        if isinstance(operand, ast.BoolOp):
            return f"it is not the case that ({self._condition(operand)})"
        if isinstance(operand, ast.UnaryOp) and isinstance(operand.op, ast.Not):
            # "not not x" only asks whether x has something in it; saying
            # "not the case that not the case that" would be unreadable.
            return self._condition(operand.operand)
        return f"it is not the case that {self._condition(operand)}"

    def _describe_not_value(self, operand) -> str:
        """Describe "not X" where the yes/no answer is itself the value used.

        A test can be introduced with "if it is not the case that ...", but
        stored or handed back it would stutter ("set it to it is not the case
        that ..."), so word it as the answer to a question instead.
        """
        if isinstance(operand, ast.Constant):
            # "not True" is simply false, and "not 0" is simply true.
            return "false" if operand.value else "true"
        if self._is_number_expr(operand):
            return f"whether {self.describe(operand)} is zero"
        if isinstance(operand, ast.UnaryOp) and isinstance(operand.op, ast.Not):
            # "not not x" only asks whether x has something in it.
            return f"whether {self._condition(operand.operand)}"
        if isinstance(operand, ast.Compare):
            flipped = self._describe_negated_compare(operand)
            if flipped is not None:
                return f"whether {flipped}"
            inner = self._condition(operand)
            if len(operand.ops) > 1:
                # A chain such as 0 < n < 9 reads as two joined tests, so keep
                # it visibly inside the "opposite of".
                inner = f"({inner})"
            return f"the opposite of whether {inner}"
        if isinstance(operand, ast.BoolOp):
            return f"the opposite of whether ({self._condition(operand)})"
        return f"whether {self.describe(operand)} is empty or zero"

    def _describe_negated_compare(self, node: ast.Compare) -> str | None:
        """Say the opposite of a single comparison, or None if we cannot."""
        if len(node.ops) != 1:
            return None
        word = _NEGATED_COMPARE_WORDS.get(type(node.ops[0]))
        if word is None:
            return None
        left = self.describe(node.left)
        right = self.describe(node.comparators[0])
        return f"{left} {word} {right}"

    def verbatim(self, node) -> str:
        try:
            return f"`{ast.unparse(node)}`"
        except Exception:
            return "`(something too complicated to spell out)`"

    def _describe_str(self, v: str) -> str:
        """Describe a string constant, making invisible characters visible."""
        special = {
            "": "an empty text",
            " ": "a single space",
            "\t": "a tab character",
            "\n": "a new-line character",
            "\r\n": "a new-line character",
        }
        if v in special:
            return special[v]
        if v.strip() == "":
            return f"a text made of {len(v)} blank spaces"
        if "\t" in v or "\n" in v:
            shown = v.replace("\t", "[tab]").replace("\n", "[new line]")
            return f'the text "{shown}"'
        return f'the text "{v}"'

    def _describe_inner(self, node):  # noqa: C901 - a big but flat dispatch
        if isinstance(node, ast.Constant):
            v = node.value
            if v is True:
                return "true"
            if v is False:
                return "false"
            if v is None:
                return "nothing"
            if isinstance(v, str):
                return self._describe_str(v)
            return str(v)

        if isinstance(node, ast.Name):
            if node.id in self.aliases:
                return self.aliases[node.id]
            if node.id == "self":
                return "this object"
            return quote(node.id)

        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id == "self":
                return f"its own {quote(node.attr)}"
            return f"the {quote(node.attr)} belonging to {self.describe(node.value)}"

        if isinstance(node, ast.JoinedStr):
            return self._describe_fstring(node)

        if isinstance(node, ast.Compare):
            return self._describe_compare(node)

        if isinstance(node, ast.BoolOp):
            word = " and " if isinstance(node.op, ast.And) else " or "
            return word.join(
                f"({self.describe(v)})" if self._needs_grouping(v)
                else self.describe(v)
                for v in node.values
            )

        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.Not):
                return self._describe_not_value(node.operand)
            if isinstance(node.op, ast.USub):
                if isinstance(node.operand, ast.Constant) and isinstance(
                    node.operand.value, (int, float)
                ):
                    return str(-node.operand.value)
                inner = self.describe(node.operand)
                if isinstance(node.operand, ast.BinOp):
                    inner = f"({inner})"
                return f"the negative of {inner}"
            return None

        if isinstance(node, ast.BinOp):
            left = self._grouped(node.left, node.op, on_the_right=False)
            right = self._grouped(node.right, node.op, on_the_right=True)
            if isinstance(node.op, ast.Mod):
                if self._looks_like_text(node.left):
                    return self._describe_percent_format(node.left, node.right)
                return f"the remainder of dividing {left} by {right}"
            if isinstance(node.op, ast.Add) and (
                self._looks_like_text(node.left) or self._looks_like_text(node.right)
            ):
                return f"{left} joined together with {right}"
            word = _BINOP_WORDS.get(type(node.op))
            if word:
                return f"{left} {word} {right}"
            return None

        if isinstance(node, ast.Call):
            return self._describe_call(node)

        if isinstance(node, ast.Await):
            return f"{self.describe(node.value)} (waiting for it to finish first)"

        if isinstance(node, ast.Starred):
            return f"all the items of {self.describe(node.value)}, one by one"

        if isinstance(node, ast.List):
            if not node.elts:
                return "an empty list (a container that can hold several values)"
            return "a list containing " + _join([self.describe(e) for e in node.elts])

        if isinstance(node, ast.Tuple):
            if not node.elts:
                return "an empty group of values"
            return "the group of values " + _join([self.describe(e) for e in node.elts])

        if isinstance(node, ast.Dict):
            if not node.keys:
                return "an empty lookup table (a container that stores values under labels)"
            pairs = []
            for k, v in zip(node.keys, node.values):
                key = self.describe(k) if k is not None else "everything"
                pairs.append(f"{key} paired with {self.describe(v)}")
            return "a lookup table with " + _join(pairs)

        if isinstance(node, ast.Set):
            return "a collection of unique values: " + _join(
                [self.describe(e) for e in node.elts]
            )

        if isinstance(node, ast.ListComp):
            return self._describe_listcomp(node)

        if isinstance(node, ast.GeneratorExp):
            return self._describe_listcomp(node, kind="generator")

        if isinstance(node, ast.SetComp):
            return self._describe_listcomp(node, kind="set")

        if isinstance(node, ast.DictComp):
            return self._describe_dictcomp(node)

        if isinstance(node, ast.NamedExpr):
            if isinstance(node.target, ast.Name):
                self.known.add(node.target.id)
                return (
                    f"{self.describe(node.value)} (storing it in "
                    f"{quote(node.target.id)} along the way)"
                )
            return self.describe(node.value)

        if isinstance(node, ast.Lambda):
            params = [a.arg for a in node.args.args]
            given = _join([quote(p) for p in params]) or "nothing"
            return (
                f"a small unnamed set of instructions that takes {given} "
                f"and gives back {self.describe(node.body)}"
            )

        if isinstance(node, ast.IfExp):
            return (
                f"{self.describe(node.body)} if {self._condition(node.test)}, "
                f"and otherwise {self.describe(node.orelse)}"
            )

        if isinstance(node, ast.Subscript):
            container = self.describe(node.value)
            idx = node.slice
            if isinstance(idx, ast.Constant) and isinstance(idx.value, int):
                return f"the item at position {idx.value} of {container}"
            if isinstance(idx, ast.Constant) and isinstance(idx.value, str):
                return f'the value stored under the label "{idx.value}" in {container}'
            if (
                isinstance(idx, ast.UnaryOp)
                and isinstance(idx.op, ast.USub)
                and isinstance(idx.operand, ast.Constant)
                and isinstance(idx.operand.value, int)
            ):
                n = idx.operand.value
                if n == 1:
                    return f"the last item in {container}"
                if n == 2:
                    return f"the next-to-last item in {container}"
                return f"the item {n} places from the end of {container}"
            if isinstance(idx, ast.Slice):
                return self._describe_slice(container, idx)
            return f"the item of {container} chosen by {self.describe(idx)}"

        return None

    def _describe_slice(self, container: str, s: ast.Slice):
        """Describe taking a stretch of a list or text, e.g. items[1:3]."""

        def const_int(n):
            if isinstance(n, ast.Constant) and isinstance(n.value, int):
                return n.value
            if (
                isinstance(n, ast.UnaryOp)
                and isinstance(n.op, ast.USub)
                and isinstance(n.operand, ast.Constant)
                and isinstance(n.operand.value, int)
            ):
                return -n.operand.value
            return None

        lo, hi, step = s.lower, s.upper, s.step
        if step is not None:
            step_n = const_int(step)
            if lo is None and hi is None:
                if step_n == -1:
                    return f"{container} in reverse order"
                if step_n is not None and step_n > 1:
                    return (
                        f"every {_ordinal(step_n)} item of {container}, "
                        "starting from the first"
                    )
            return None  # too gnarly — fall back to quoting the code
        lo_n = const_int(lo) if lo is not None else None
        hi_n = const_int(hi) if hi is not None else None
        if lo is None and hi is None:
            return f"a copy of {container}"
        if lo is None:
            if hi_n is not None and hi_n > 0:
                return f"the first {hi_n} item{'s' if hi_n != 1 else ''} of {container}"
            if hi_n is not None and hi_n < 0:
                n = -hi_n
                if n == 1:
                    return f"all of {container} except the last item"
                return f"all of {container} except the last {n} items"
            return (
                f"the part of {container} from the start up to (but not "
                f"including) position {self.describe(hi)}"
            )
        if hi is None:
            if lo_n is not None and lo_n < 0:
                n = -lo_n
                return f"the last {n} item{'s' if n != 1 else ''} of {container}"
            return f"the part of {container} from position {self.describe(lo)} to the end"
        return (
            f"the part of {container} from position {self.describe(lo)} "
            f"up to (but not including) position {self.describe(hi)}"
        )

    def _grouped(self, child, parent_op, on_the_right: bool) -> str:
        """Describe one side of a sum/product, keeping the grouping visible.

        Without this, `(2 + 3) * 4` and `2 + 3 * 4` would read the same even
        though they work out to different answers.
        """
        text = self.describe(child)
        if isinstance(child, (ast.BoolOp, ast.Compare)):
            return f"({text})"
        if isinstance(child, ast.BinOp) and (
            on_the_right or type(child.op) is not type(parent_op)
        ):
            return f"({text})"
        return text

    def _looks_like_text(self, node, _depth: int = 0) -> bool:
        if isinstance(node, ast.JoinedStr):
            return True
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return True
        # "a" + b + c is still text; stop after a sane depth so a huge
        # chain cannot make this scan expensive.
        if (
            _depth < _MAX_TEXT_SCAN
            and isinstance(node, ast.BinOp)
            and isinstance(node.op, ast.Add)
        ):
            return self._looks_like_text(
                node.left, _depth + 1
            ) or self._looks_like_text(node.right, _depth + 1)
        return False

    def _describe_compare(self, node: ast.Compare) -> str:
        parts = []
        left = node.left
        for op, right in zip(node.ops, node.comparators):
            word = _COMPARE_WORDS.get(type(op))
            if word is None:
                return self.verbatim(node)
            parts.append(f"{self.describe(left)} {word} {self.describe(right)}")
            left = right
        return _join(parts)

    def _describe_fstring(self, node: ast.JoinedStr) -> str:
        template_parts, fills = [], []
        for value in node.values:
            if isinstance(value, ast.Constant):
                template_parts.append(str(value.value))
            elif isinstance(value, ast.FormattedValue):
                template_parts.append("___")
                fills.append(self.describe(value.value))
            else:
                template_parts.append("___")
        template = "".join(template_parts)
        if not fills:
            return f'the text "{template}"'
        if len(fills) == 1:
            return f'the text "{template}", with the blank filled in by {fills[0]}'
        return (
            f'the text "{template}", with the blanks filled in by '
            + _join(fills)
            + " (in that order)"
        )

    def _describe_percent_format(self, left, right) -> str:
        """Describe old-style filling in of a text, e.g. "Hello %s" % name."""
        shown = self.describe(left)
        blanks = 0
        if isinstance(left, ast.Constant) and isinstance(left.value, str):
            template, blanks = _percent_template(left.value)
            shown = self._describe_str(template)
        if isinstance(right, ast.Tuple):
            fills = [self.describe(e) for e in right.elts]
        else:
            fills = [self.describe(right)]
        if not fills:
            return shown
        if len(fills) > 1:
            return (
                f"{shown}, with the blanks filled in by "
                + _join(fills)
                + " (in that order)"
            )
        word = "blanks" if blanks > 1 else "blank"
        return f"{shown}, with the {word} filled in by {fills[0]}"

    def _describe_listcomp(self, node, kind: str = "list") -> str:
        if len(node.generators) != 1:
            return self.verbatim(node)
        gen = node.generators[0]
        if isinstance(gen.target, (ast.Tuple, ast.List)):
            names = self._target_names(gen.target)
            self.known.update(names)
            target_desc = "pair of " + _join([quote(n) for n in names])
        else:
            self.known.update(self._target_names(gen.target))
            target_desc = self.describe(gen.target)
        openings = {
            "list": "a list built by taking",
            "set": "a collection of unique values built by taking",
            "generator": "the values produced by taking",
        }
        text = (
            f"{openings.get(kind, openings['list'])} {self.describe(node.elt)} "
            f"for each {target_desc} in {self.describe(gen.iter)}"
        )
        if gen.ifs:
            conds = _join([self._condition(c) for c in gen.ifs])
            text += f", but only when {conds}"
        return text

    def _describe_dictcomp(self, node: ast.DictComp) -> str:
        if len(node.generators) != 1:
            return self.verbatim(node)
        gen = node.generators[0]
        if isinstance(gen.target, (ast.Tuple, ast.List)):
            names = self._target_names(gen.target)
            self.known.update(names)
            target_desc = "pair of " + _join([quote(n) for n in names])
        else:
            self.known.update(self._target_names(gen.target))
            target_desc = self.describe(gen.target)
        text = (
            f"a lookup table built by going through each {target_desc} in "
            f"{self.describe(gen.iter)} and pairing {self.describe(node.key)} "
            f"with {self.describe(node.value)}"
        )
        if gen.ifs:
            conds = _join([self._condition(c) for c in gen.ifs])
            text += f", but only when {conds}"
        return text

    _TYPE_WORDS = {
        "int": "a whole number",
        "float": "a number with decimals",
        "str": "some text",
        "bool": "a true/false value",
        "list": "a list",
        "dict": "a lookup table",
        "set": "a collection of unique values",
        "tuple": "a group of values",
    }

    def _type_phrase(self, node) -> str:
        """Say what kind of thing a type check is looking for."""
        if isinstance(node, ast.Name):
            word = self._TYPE_WORDS.get(node.id)
            return word if word else f"a kind of {quote(node.id)}"
        if isinstance(node, ast.Tuple):
            return " or ".join(self._type_phrase(e) for e in node.elts)
        return f"a kind of {self.describe(node)}"

    def _keyword_map(self, node: ast.Call) -> dict:
        return {kw.arg: kw.value for kw in node.keywords if kw.arg is not None}

    def _keyword_tail(self, node: ast.Call, skip: set | None = None) -> str:
        """Describe any keyword arguments not already folded into the sentence."""
        skip = skip or set()
        bits = []
        for kw in node.keywords:
            if kw.arg is None or kw.arg in skip:
                continue
            bits.append(f"{quote(kw.arg)} set to {self.describe(kw.value)}")
        if not bits:
            return ""
        return " (with " + _join(bits) + ")"

    def _describe_call(self, node: ast.Call):
        args = [self.describe(a) for a in node.args]
        fn = node.func
        kwargs = self._keyword_map(node)

        if isinstance(fn, ast.Name):
            name = fn.id
            if name == "input":
                if node.args:
                    return (
                        f"whatever the person at the keyboard types in "
                        f"after being shown {args[0]}"
                    )
                return "whatever the person at the keyboard types in"
            if name == "len" and len(args) == 1:
                return f"how many items are in {args[0]}"
            if name == "str" and len(args) == 1:
                return f"{args[0]} written out as text"
            if name == "int" and len(args) == 1:
                return f"{args[0]} turned into a whole number"
            if name == "float" and len(args) == 1:
                return f"{args[0]} turned into a number"
            if name == "sum" and len(args) == 1:
                return f"the total of all the items in {args[0]}"
            if name == "sorted" and len(args) == 1:
                reverse = kwargs.get("reverse")
                key = kwargs.get("key")
                unclear_reverse = reverse is not None and not isinstance(
                    reverse, ast.Constant
                )
                if key is None and unclear_reverse:
                    return (
                        f"the items of {args[0]} arranged in order (backwards "
                        f"if {self.describe(reverse)} is true)"
                    ) + self._keyword_tail(node, {"reverse"})
                skip = {"key"} if unclear_reverse else {"key", "reverse"}
                return (
                    f"the items of {args[0]} arranged {self._sorted_order(node)}"
                ) + self._keyword_tail(node, skip)
            if name in ("max", "min") and args:
                word = "largest" if name == "max" else "smallest"
                key = kwargs.get("key")
                if key is not None and len(args) == 1:
                    return (
                        f"whichever item of {args[0]} gives the {word} result "
                        f"when handed to {self.describe(key)}"
                    ) + self._keyword_tail(node, {"key"})
                return (
                    f"the {word} of " + _join(args) + self._keyword_tail(node, {"key"})
                )
            if name == "abs" and len(args) == 1:
                return f"{args[0]} with any minus sign removed"
            if name == "round" and args:
                digits = None
                if len(node.args) >= 2:
                    digits = node.args[1]
                elif "ndigits" in kwargs:
                    digits = kwargs["ndigits"]
                if digits is not None:
                    if isinstance(digits, ast.Constant) and isinstance(
                        digits.value, int
                    ):
                        n = digits.value
                        return (
                            f"{args[0]} rounded to {n} decimal "
                            f"place{'s' if n != 1 else ''}"
                        )
                    return (
                        f"{args[0]} rounded to {self.describe(digits)} decimal "
                        "places"
                    )
                return f"{args[0]} rounded to the nearest whole number"
            if name == "set" and not node.args and not node.keywords:
                return (
                    "a new empty collection (it will hold items, keeping only "
                    "one copy of each)"
                )
            if name == "set" and len(args) == 1:
                return f"a collection of the unique items in {args[0]}"
            if name == "list" and not node.args and not node.keywords:
                return "a new empty list"
            if name == "dict" and not node.args and not node.keywords:
                return "a new empty lookup table"
            if name == "enumerate" and args:
                start = None
                if len(node.args) >= 2:
                    start = node.args[1]
                elif "start" in kwargs:
                    start = kwargs["start"]
                start_txt = "0" if start is None else self.describe(start)
                return (
                    f"the items of {args[0]}, each paired with a running count "
                    f"(starting at {start_txt})"
                )
            if name == "isinstance" and len(node.args) == 2 and len(args) == 2:
                return f"{args[0]} is {self._type_phrase(node.args[1])}"
            if name == "any" and len(args) == 1:
                return f"true if at least one of {args[0]} is true"
            if name == "all" and len(args) == 1:
                return f"true if every one of {args[0]} is true"
            if name == "zip" and len(args) >= 2:
                return (
                    "the items of " + _join(args) + ", matched up position by position"
                )
            if name == "bool" and len(args) == 1:
                return (
                    f"{args[0]} turned into a true/false value "
                    "(true unless it is empty or zero)"
                )
            if name == "range":
                return self._describe_range_values(node)
            if name in self.classes:
                made = f"a new {self.classes[name]}"
                if args:
                    made += ", giving it " + _join(args)
                return made + self._keyword_tail(node)
            base = f"the result of running the instructions called {quote(name)}"
            if args:
                base += ", giving them " + _join(args)
            return base + self._keyword_tail(node)

        if isinstance(fn, ast.Attribute):
            owner = self.describe(fn.value)
            method = fn.attr
            if isinstance(fn.value, ast.Name) and fn.value.id == "self":
                # Stay with the "its own ..." wording used for attributes.
                base = f"the result of using its own {quote(method)} ability"
                if args:
                    base += ", giving it " + _join(args)
                return base + self._keyword_tail(node)
            if method == "items" and not node.args:
                return f"every label-and-value pair stored in {owner}"
            if method == "keys" and not node.args:
                return f"every label used in {owner}"
            if method == "values" and not node.args:
                return f"every value stored in {owner}"
            if method == "upper" and not node.args:
                return f"{owner} changed to ALL CAPITAL LETTERS"
            if method == "lower" and not node.args:
                return f"{owner} changed to all small letters"
            if method == "strip" and not node.args:
                return f"{owner} with any extra spaces trimmed off the ends"
            if method == "split" and not node.args:
                return f"{owner} broken up into a list of separate words"
            if method == "get" and args:
                text = f"the value stored under {args[0]} in {owner}"
                if len(args) > 1:
                    text += f" (or {args[1]} if that label is missing)"
                return text
            if method == "startswith" and len(args) == 1:
                return f"{owner} starts with {args[0]}"
            if method == "endswith" and len(args) == 1:
                return f"{owner} ends with {args[0]}"
            if method == "join" and len(args) == 1:
                return f"all the pieces of {args[0]} glued together using {owner}"
            if method == "replace" and len(args) == 2:
                return (
                    f"{owner} with every occurrence of {args[0]} replaced by "
                    f"{args[1]}"
                )
            base = f"the result of asking {owner} to {quote(method)}"
            if args:
                base += ", giving it " + _join(args)
            return base + self._keyword_tail(node)

        return None

    # -- statement emission ---------------------------------------------------

    def emit_body(self, body, depth: int) -> None:
        for stmt in body:
            self.emit(stmt, depth)

    def emit(self, stmt, depth: int) -> None:
        try:
            self.flush_comments(getattr(stmt, "lineno", 0), depth)
        except Exception:
            pass
        try:
            self._emit_inner(stmt, depth)
        except Exception:
            self.exp.add(depth, f"Run this instruction: {self.verbatim(stmt)}.")

    def _emit_inner(self, stmt, depth: int) -> None:  # noqa: C901
        handler = getattr(self, "_stmt_" + type(stmt).__name__.lower(), None)
        if handler is not None:
            handler(stmt, depth)
        else:
            self.exp.add(depth, f"Run this instruction: {self.verbatim(stmt)}.")

    # imports ----------------------------------------------------------------

    def _stmt_import(self, stmt: ast.Import, depth: int) -> None:
        for alias in stmt.names:
            text = (
                f"Bring in the extra toolbox called {quote(alias.name)} "
                f"so its tools can be used here"
            )
            if alias.asname:
                text += f", and call it {quote(alias.asname)} for short"
            self.exp.add(depth, text + ".")

    def _stmt_importfrom(self, stmt: ast.ImportFrom, depth: int) -> None:
        module = quote(stmt.module) if stmt.module else "the current folder"
        if any(a.name == "*" for a in stmt.names):
            self.exp.add(
                depth,
                f"From the toolbox called {module}, bring in every tool it has.",
            )
            return
        tools = _join(
            [
                quote(a.name) + (f" (calling it {quote(a.asname)})" if a.asname else "")
                for a in stmt.names
            ]
        )
        self.exp.add(
            depth,
            f"From the toolbox called {module}, bring in the tool"
            f"{'s' if len(stmt.names) > 1 else ''} named {tools}.",
        )

    # assignments --------------------------------------------------------------

    def _target_names(self, target) -> list[str]:
        if isinstance(target, ast.Name):
            return [target.id]
        if isinstance(target, ast.Starred):
            return self._target_names(target.value)
        if isinstance(target, (ast.Tuple, ast.List)):
            names = []
            for e in target.elts:
                names.extend(self._target_names(e))
            return names
        return []

    _SELF_ADD_OPS = (ast.Add, ast.Sub, ast.Mult, ast.Div)

    def _same_place(self, a, b) -> bool:
        """True when two expressions point at the very same stored value."""
        if isinstance(a, ast.Name) and isinstance(b, ast.Name):
            return a.id == b.id
        if isinstance(a, ast.Attribute) and isinstance(b, ast.Attribute):
            return a.attr == b.attr and self._same_place(a.value, b.value)
        if isinstance(a, ast.Subscript) and isinstance(b, ast.Subscript):
            return self._same_place(a.value, b.value) and ast.dump(
                a.slice
            ) == ast.dump(b.slice)
        return False

    def _stmt_assign(self, stmt: ast.Assign, depth: int) -> None:
        # `total = total + price` is a running total, not a circular
        # restatement — say it the same way as `total += price`.
        if (
            len(stmt.targets) == 1
            and isinstance(stmt.targets[0], (ast.Name, ast.Attribute, ast.Subscript))
            and isinstance(stmt.value, ast.BinOp)
            and isinstance(stmt.value.op, self._SELF_ADD_OPS)
            and self._same_place(stmt.targets[0], stmt.value.left)
        ):
            if isinstance(stmt.targets[0], ast.Name):
                self.known.add(stmt.targets[0].id)
            self._stmt_augassign(
                ast.AugAssign(
                    target=stmt.targets[0],
                    op=stmt.value.op,
                    value=stmt.value.right,
                ),
                depth,
            )
            return
        value_desc = self.describe(stmt.value)
        is_input = isinstance(stmt.value, ast.Call) and (
            isinstance(stmt.value.func, ast.Name) and stmt.value.func.id == "input"
        )
        for target in stmt.targets:
            if isinstance(target, ast.Name):
                name = target.id
                if is_input:
                    prompt = ""
                    if stmt.value.args:
                        prompt = f" after showing them {self.describe(stmt.value.args[0])}"
                    self.exp.add(
                        depth,
                        f"Ask the person at the keyboard to type something in{prompt}, "
                        f"and store their answer in a value called {quote(name)}.",
                    )
                elif name in self.known:
                    self.exp.add(depth, f"Change {quote(name)} so it is now {value_desc}.")
                else:
                    self.exp.add(
                        depth,
                        f"Create a value called {quote(name)} and set it to {value_desc}.",
                    )
                self.known.add(name)
            elif isinstance(target, ast.Attribute) and isinstance(
                target.value, ast.Name
            ) and target.value.id == "self":
                self.exp.add(
                    depth,
                    f"Store {value_desc} inside this object, "
                    f"labeled as its {quote(target.attr)}.",
                )
            elif isinstance(target, (ast.Tuple, ast.List)) and self._target_names(target):
                names = self._target_names(target)
                self.known.update(names)
                joined = _join([quote(n) for n in names])
                starred = [
                    e.value.id
                    for e in target.elts
                    if isinstance(e, ast.Starred) and isinstance(e.value, ast.Name)
                ]
                tail = ""
                if starred:
                    tail = (
                        f" ({_join([quote(s) for s in starred])} gathers up "
                        "everything left over)"
                    )
                if len(names) == 1:
                    self.exp.add(depth, f"Set {joined} by taking it from {value_desc}.")
                else:
                    self.exp.add(
                        depth,
                        f"Set {joined} at the same time, matching them up with "
                        f"{value_desc}{tail}.",
                    )
            elif isinstance(target, ast.Subscript):
                self.exp.add(depth, f"Store {value_desc} as {self.describe(target)}.")
            else:
                self.exp.add(
                    depth,
                    f"Set {self.verbatim(target)} to {value_desc}.",
                )

    def _stmt_annassign(self, stmt: ast.AnnAssign, depth: int) -> None:
        if stmt.value is None:
            self.exp.add(
                depth,
                f"Announce that a value called {self.describe(stmt.target)} will exist.",
            )
            return
        fake = ast.Assign(targets=[stmt.target], value=stmt.value)
        self._stmt_assign(fake, depth)

    def _stmt_augassign(self, stmt: ast.AugAssign, depth: int) -> None:
        target = self.describe(stmt.target)
        value = self.describe(stmt.value)
        op = stmt.op
        if isinstance(op, ast.Add):
            if self._looks_like_text(stmt.value):
                self.exp.add(depth, f"Add {value} onto the end of {target}.")
            elif isinstance(stmt.value, (ast.List, ast.Tuple)):
                self.exp.add(depth, f"Add the items of {value} onto the end of {target}.")
            else:
                self.exp.add(depth, f"Increase {target} by {value}.")
        elif isinstance(op, ast.Sub):
            self.exp.add(depth, f"Decrease {target} by {value}.")
        elif isinstance(op, ast.Mult):
            self.exp.add(depth, f"Multiply {target} by {value}.")
        elif isinstance(op, ast.Div):
            self.exp.add(depth, f"Divide {target} by {value}.")
        else:
            word = _BINOP_WORDS.get(type(op))
            if isinstance(op, ast.Mod):
                self.exp.add(
                    depth,
                    f"Change {target} to the remainder of dividing {target} by {value}.",
                )
            elif word:
                self.exp.add(depth, f"Change {target} to {target} {word} {value}.")
            else:
                self.exp.add(depth, f"Run this instruction: {self.verbatim(stmt)}.")

    # bare expressions (print, method calls, docstrings) -----------------------

    def _stmt_expr(self, stmt: ast.Expr, depth: int) -> None:
        value = stmt.value

        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            note = " ".join(value.value.split())
            self.exp.add(depth, f'Note from the programmer: "{note}"')
            return

        if isinstance(value, ast.Await):
            self.exp.add(
                depth,
                f"Wait here for {self.describe(value.value)} before moving on.",
            )
            return

        if isinstance(value, ast.Yield):
            if value.value is None:
                self.exp.add(
                    depth,
                    "Hand out nothing as the next result, and pause here until "
                    "the next one is asked for.",
                )
            else:
                self.exp.add(
                    depth,
                    f"Hand out {self.describe(value.value)} as the next result, "
                    "and pause here until the next one is asked for.",
                )
            return

        if isinstance(value, ast.YieldFrom):
            self.exp.add(
                depth,
                f"Hand out, one at a time, everything produced by "
                f"{self.describe(value.value)}.",
            )
            return

        if isinstance(value, ast.Call):
            fn = value.func
            if isinstance(fn, ast.Name) and fn.id == "print":
                self._emit_print(value, depth)
                return
            if isinstance(fn, ast.Name) and fn.id == "input":
                prompt = ""
                if value.args:
                    prompt = f" after showing them {self.describe(value.args[0])}"
                self.exp.add(
                    depth,
                    f"Ask the person at the keyboard to type something in{prompt} "
                    f"(and then simply move on).",
                )
                return
            if isinstance(fn, ast.Attribute):
                owner = self.describe(fn.value)
                args = [self.describe(a) for a in value.args]
                if isinstance(fn.value, ast.Name) and fn.value.id == "self":
                    text = f"Use its own {quote(fn.attr)} ability"
                    if args:
                        text += ", giving it " + _join(args)
                    text += self._keyword_tail(value)
                    self.exp.add(depth, text + ".")
                    return
                if fn.attr == "append" and len(args) == 1:
                    self.exp.add(depth, f"Add {args[0]} to the end of {owner}.")
                    return
                if fn.attr == "remove" and len(args) == 1:
                    self.exp.add(depth, f"Take {args[0]} out of {owner}.")
                    return
                if fn.attr == "insert" and len(args) == 2:
                    self.exp.add(
                        depth,
                        f"Put {args[1]} into {owner} at position {args[0]}.",
                    )
                    return
                if fn.attr == "sort" and not args:
                    self.exp.add(
                        depth,
                        f"Arrange the items of {owner} "
                        f"{self._sorted_order(value)}"
                        f"{self._keyword_tail(value, {'reverse', 'key'})}.",
                    )
                    return
                if fn.attr == "update" and len(args) == 1:
                    self.exp.add(depth, f"Update {owner} using {args[0]}.")
                    return
                text = f"Ask {owner} to {quote(fn.attr)}"
                if args:
                    text += ", giving it " + _join(args)
                text += self._keyword_tail(value)
                self.exp.add(depth, text + ".")
                return
            if isinstance(fn, ast.Name):
                args = [self.describe(a) for a in value.args]
                if fn.id in self.classes:
                    text = f"Make a new {self.classes[fn.id]}"
                    if args:
                        text += ", giving it " + _join(args)
                    self.exp.add(depth, text + self._keyword_tail(value) + ".")
                    return
                text = f"Run the set of instructions called {quote(fn.id)}"
                if args:
                    text += ", giving it " + _join(args)
                text += self._keyword_tail(value)
                self.exp.add(depth, text + ".")
                return

        self.exp.add(depth, f"Work out {self.describe(value)} (and ignore the answer).")

    def _print_tail(self, call: ast.Call) -> str:
        """Extra wording for print keywords like end=''."""
        kwargs = {kw.arg: kw.value for kw in call.keywords if kw.arg}
        end = kwargs.get("end")
        if isinstance(end, ast.Constant) and isinstance(end.value, str):
            if "\n" not in end.value:
                return " (without moving to a new line afterwards)"
        elif end is not None:
            return f" (ending it with {self.describe(end)})"
        return ""

    def _emit_print(self, call: ast.Call, depth: int) -> None:
        if not call.args:
            self.exp.add(depth, "Display a blank line on the screen.")
            return
        if len(call.args) == 1:
            arg = call.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                self.exp.add(
                    depth,
                    f'Display the message "{arg.value}" on the screen'
                    f"{self._print_tail(call)}.",
                )
                return
            if isinstance(arg, ast.JoinedStr):
                template_parts, fills = [], []
                for v in arg.values:
                    if isinstance(v, ast.Constant):
                        template_parts.append(str(v.value))
                    elif isinstance(v, ast.FormattedValue):
                        template_parts.append("___")
                        fills.append(self.describe(v.value))
                template = "".join(template_parts)
                if not fills:
                    self.exp.add(depth, f'Display the message "{template}" on the screen.')
                elif len(fills) == 1:
                    self.exp.add(
                        depth,
                        f'Display the message "{template}" on the screen, '
                        f"filling the blank in with {fills[0]}.",
                    )
                else:
                    self.exp.add(
                        depth,
                        f'Display the message "{template}" on the screen, '
                        f"filling the blanks in with " + _join(fills) + " (in that order).",
                    )
                return
            if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Name):
                inner_args = _join([self.describe(a) for a in arg.args])
                text = f"Run the set of instructions called {quote(arg.func.id)}"
                if inner_args:
                    text += f", giving it {inner_args},"
                self.exp.add(
                    depth, text + " and display whatever it hands back on the screen."
                )
                return
            described = self.describe(arg)
            tail = self._print_tail(call)
            # "Display the text "…", with the blank filled in by 'total' on the
            # screen" strands the destination behind the fill-in clause, so it
            # reads as though the blank were filled in by "'total' on the
            # screen". Long or comma-carrying descriptions go after the colon
            # instead, the same shape the JavaScript translator uses.
            if "," in described or len(described) > 60:
                self.exp.add(depth, f"Display this on the screen{tail}: {described}.")
            else:
                self.exp.add(depth, f"Display {described} on the screen{tail}.")
            return
        args = _join([self.describe(a) for a in call.args])
        kwargs = {kw.arg: kw.value for kw in call.keywords if kw.arg}
        sep = kwargs.get("sep")
        if isinstance(sep, ast.Constant) and isinstance(sep.value, str):
            if sep.value == "":
                sep_text = "run together with nothing between them"
            elif sep.value == " ":
                sep_text = "separated by spaces"
            else:
                sep_text = f'separated by "{sep.value}"'
        elif sep is not None:
            sep_text = f"separated by {self.describe(sep)}"
        else:
            sep_text = "separated by spaces"
        self.exp.add(
            depth,
            f"Display the following on the screen, {sep_text}: {args}"
            f"{self._print_tail(call)}.",
        )

    # control flow ---------------------------------------------------------------

    def _stmt_if(self, stmt: ast.If, depth: int, lead: str = "If") -> None:
        test = stmt.test
        # Special, very common pattern: if __name__ == "__main__":
        if (
            lead == "If"
            and isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == "__name__"
            and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq)
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__"
        ):
            self.exp.add(
                depth,
                "When this file is run directly (instead of being borrowed by "
                "another program), do the following:",
            )
        else:
            word = "Otherwise, if" if lead == "Otherwise, if" else "If"
            self.exp.add(depth, f"{word} {self._condition(test)}, then:")
        before = set(self.known)
        self.emit_body(stmt.body, depth + 1)
        if not stmt.orelse:
            return
        # Each branch starts from what was known before the choice, so the
        # same first assignment reads "Create" in every arm.
        from_body = self.known
        self.known = before
        if len(stmt.orelse) == 1 and isinstance(stmt.orelse[0], ast.If):
            elif_stmt = stmt.orelse[0]
            self.flush_comments(elif_stmt.lineno, depth)
            try:
                self._stmt_if(elif_stmt, depth, lead="Otherwise, if")
            except Exception:
                self.exp.add(depth, f"Run this instruction: {self.verbatim(elif_stmt)}.")
        else:
            self.exp.add(depth, "Otherwise:")
            self.emit_body(stmt.orelse, depth + 1)
        self.known |= from_body

    def _stmt_for(self, stmt: ast.For, depth: int) -> None:
        target_names = self._target_names(stmt.target)
        self.known.update(target_names)
        it = stmt.iter

        if (
            isinstance(it, ast.Call)
            and isinstance(it.func, ast.Name)
            and it.func.id == "range"
        ):
            self.exp.add(depth, self._range_loop_sentence(stmt.target, it))
        elif (
            isinstance(it, ast.Call)
            and isinstance(it.func, ast.Name)
            and it.func.id == "enumerate"
            and it.args
            and isinstance(stmt.target, ast.Tuple)
            and len(stmt.target.elts) == 2
        ):
            what = self.describe(it.args[0])
            count = self.describe(stmt.target.elts[0])
            item = self.describe(stmt.target.elts[1])
            start = "0"
            if len(it.args) >= 2:
                start = self.describe(it.args[1])
            else:
                for kw in it.keywords:
                    if kw.arg == "start":
                        start = self.describe(kw.value)
            self.exp.add(
                depth,
                f"Go through {what} one item at a time, keeping a "
                f"running count along the way; call the count {count} "
                f"(starting at {start}) and the current item {item}, and do the "
                "following:",
            )
        elif (
            isinstance(it, ast.Call)
            and isinstance(it.func, ast.Attribute)
            and it.func.attr == "items"
            and not it.args
            and isinstance(stmt.target, ast.Tuple)
            and len(stmt.target.elts) == 2
        ):
            owner = self.describe(it.func.value)
            label = self.describe(stmt.target.elts[0])
            val = self.describe(stmt.target.elts[1])
            self.exp.add(
                depth,
                f"Go through every label-and-value pair stored in {owner} one item "
                f"at a time; call the label {label} and the value {val}, "
                f"and do the following:",
            )
        elif (
            isinstance(it, ast.Call)
            and isinstance(it.func, ast.Name)
            and it.func.id == "sorted"
            and len(it.args) == 1
        ):
            target = _join([quote(n) for n in target_names]) or self.describe(stmt.target)
            self.exp.add(
                depth,
                f"Go through {self.describe(it.args[0])}, "
                f"arranged {self._sorted_order(it)}, one item at a time; "
                f"call each one {target} and do the following:",
            )
        else:
            target = _join([quote(n) for n in target_names]) or self.describe(stmt.target)
            source = self.describe(it)
            # A long source description needs a comma, or "one item at a time"
            # runs straight into it.
            pause = ", one item at a time" if "," in source else " one item at a time"
            self.exp.add(
                depth,
                f"Go through {source}{pause}; "
                f"call each one {target} and do the following:",
            )
        self.emit_body(stmt.body, depth + 1)
        if stmt.orelse:
            self.exp.add(depth, "Once the repetition finishes without being stopped early:")
            self.emit_body(stmt.orelse, depth + 1)

    _stmt_asyncfor = _stmt_for

    def _sorted_order(self, call: ast.Call) -> str:
        """Say how a sort orders things: "in order by the price of each one"."""
        kwargs = self._keyword_map(call)
        reverse = kwargs.get("reverse")
        backwards = isinstance(reverse, ast.Constant) and reverse.value is True
        order = "from largest to smallest" if backwards else "in order"
        key = kwargs.get("key")
        if key is None:
            return order
        return f"{order} by {self._key_phrase(key)}"

    def _key_phrase(self, key) -> str:
        """Describe what a sort key looks at, in terms of "each one"."""
        if (
            isinstance(key, ast.Lambda)
            and len(key.args.args) == 1
            and not key.args.posonlyargs
            and not key.args.kwonlyargs
            and key.args.vararg is None
            and key.args.kwarg is None
        ):
            name = key.args.args[0].arg
            saved = self.aliases.get(name)
            self.aliases[name] = "each one"
            try:
                return self.describe(key.body)
            finally:
                if saved is None:
                    self.aliases.pop(name, None)
                else:
                    self.aliases[name] = saved
        return f"what {self.describe(key)} gives back for each one"

    def _range_loop_sentence(self, target, call: ast.Call) -> str:
        t = self.describe(target)
        args = call.args
        if len(args) == 1:
            stop = args[0]
            if isinstance(stop, ast.Constant) and isinstance(stop.value, int):
                n = stop.value
                return (
                    f"Repeat the following {n} time{'s' if n != 1 else ''}, "
                    f"counting {t} up from 0 to {n - 1}:"
                )
            return (
                f"Repeat the following once for each number, counting {t} "
                f"up from 0 to one less than {self.describe(stop)}:"
            )
        if len(args) == 2:
            a, b = args
            if (
                isinstance(a, ast.Constant)
                and isinstance(a.value, int)
                and isinstance(b, ast.Constant)
                and isinstance(b.value, int)
            ):
                return (
                    f"Repeat the following with {t} counting up "
                    f"from {a.value} to {b.value - 1}:"
                )
            return (
                f"Repeat the following with {t} counting up from {self.describe(a)} "
                f"to one less than {self.describe(b)}:"
            )
        if len(args) == 3:
            return (
                f"Repeat the following with {t} starting at {self.describe(args[0])} "
                f"and moving {self.describe(args[2])} at a time, stopping before "
                f"it reaches {self.describe(args[1])}:"
            )
        return f"Repeat the following for each number {t} in {self.verbatim(call)}:"

    def _describe_range_values(self, call: ast.Call) -> str:
        args = call.args

        def const_int(n):
            if isinstance(n, ast.Constant) and isinstance(n.value, int):
                return n.value
            return None

        if len(args) == 1:
            n = const_int(args[0])
            if n is not None:
                return f"every whole number from 0 to {n - 1}"
            return f"every whole number from 0 up to one less than {self.describe(args[0])}"
        if len(args) == 2:
            a, b = const_int(args[0]), const_int(args[1])
            if a is not None and b is not None:
                return f"every whole number from {a} to {b - 1}"
            return (
                f"every whole number from {self.describe(args[0])} up to one "
                f"less than {self.describe(args[1])}"
            )
        return self.verbatim(call)

    def _stmt_while(self, stmt: ast.While, depth: int) -> None:
        if isinstance(stmt.test, ast.Constant) and stmt.test.value is True:
            self.exp.add(
                depth,
                "Repeat the following over and over, forever "
                "(until something inside says to stop):",
            )
        else:
            self.exp.add(
                depth,
                f"As long as {self._condition(stmt.test)}, keep repeating the following:",
            )
        self.emit_body(stmt.body, depth + 1)
        if stmt.orelse:
            self.exp.add(depth, "Once the repetition finishes without being stopped early:")
            self.emit_body(stmt.orelse, depth + 1)

    def _describe_match_pattern(self, pattern) -> str | None:
        """Describe one `case` pattern, or None for a catch-all pattern."""
        if isinstance(pattern, ast.MatchValue):
            return self.describe(pattern.value)
        if isinstance(pattern, ast.MatchSingleton):
            return self.describe(ast.Constant(value=pattern.value))
        if isinstance(pattern, ast.MatchOr):
            parts = [self._describe_match_pattern(p) for p in pattern.patterns]
            if all(p is not None for p in parts):
                return " or ".join(parts)
            return None
        if isinstance(pattern, ast.MatchAs):
            if pattern.pattern is None:
                return None  # `case _:` or `case name:` — matches anything
            return self._describe_match_pattern(pattern.pattern)
        return f"a value shaped like {self.verbatim(pattern)}"

    def _stmt_match(self, stmt, depth: int) -> None:
        self.exp.add(
            depth,
            f"Look at {self.describe(stmt.subject)} and pick the first of the "
            "following cases that matches:",
        )
        for case in stmt.cases:
            self.flush_comments(getattr(case, "lineno", 0), depth + 1)
            described = self._describe_match_pattern(case.pattern)
            if described is None:
                if (
                    isinstance(case.pattern, ast.MatchAs)
                    and case.pattern.name
                    and case.pattern.name != "_"
                ):
                    self.known.add(case.pattern.name)
                    text = (
                        "If none of the cases above matched (calling the value "
                        f"{quote(case.pattern.name)}):"
                    )
                else:
                    text = "If none of the cases above matched:"
            else:
                text = f"If it is {described}:"
            if case.guard is not None:
                text = text.rstrip(":") + f", and {self._condition(case.guard)}:"
            self.exp.add(depth + 1, text)
            self.emit_body(case.body, depth + 2)

    def _stmt_break(self, stmt, depth: int) -> None:
        self.exp.add(
            depth,
            "Stop repeating right here and move on to whatever comes after "
            "this repeating block.",
        )

    def _stmt_continue(self, stmt, depth: int) -> None:
        self.exp.add(depth, "Skip the rest of this round and start the next round.")

    def _stmt_pass(self, stmt, depth: int) -> None:
        self.exp.add(depth, "Do nothing here.")

    # functions and classes --------------------------------------------------------

    def _params(self, args_node: ast.arguments, skip_self: bool = False) -> list[str]:
        names = [a.arg for a in list(args_node.posonlyargs) + list(args_node.args)]
        if skip_self and names and names[0] in ("self", "cls"):
            names = names[1:]
        defaults = list(args_node.defaults)
        described = []
        without_default = len(names) - len(defaults)
        for i, name in enumerate(names):
            self.known.add(name)
            if i >= without_default:
                d = defaults[i - without_default]
                described.append(
                    f"{quote(name)} (normally {self.describe(d)} if none is given)"
                )
            else:
                described.append(quote(name))
        if args_node.vararg:
            described.append(
                f"any number of extra values (gathered up as {quote(args_node.vararg.arg)})"
            )
        for kwarg, d in zip(args_node.kwonlyargs, args_node.kw_defaults):
            if d is not None:
                described.append(
                    f"{quote(kwarg.arg)} (normally {self.describe(d)} if none is given)"
                )
            else:
                described.append(quote(kwarg.arg))
            self.known.add(kwarg.arg)
        if args_node.kwarg:
            described.append(
                f"any other labeled values (gathered up as {quote(args_node.kwarg.arg)})"
            )
        return described

    def _decorator_names(self, stmt) -> list[str]:
        """Quoted names of the helpers listed above a def/class with @."""
        names = []
        for d in getattr(stmt, "decorator_list", []):
            target = d.func if isinstance(d, ast.Call) else d
            try:
                names.append(quote(ast.unparse(target)))
            except Exception:
                pass
        return names

    def _new_scope(self) -> set:
        """Start a fresh set of known names for a function body.

        Values made inside one set of instructions are not the same values as
        those made inside another, so a first assignment there really is a
        "Create", not a "Change".
        """
        outer = self.known
        self.known = set()
        return outer

    def _stmt_functiondef(self, stmt: ast.FunctionDef, depth: int) -> None:
        self.known.add(stmt.name)
        outer = self._new_scope()
        params = self._params(stmt.args)
        text = f"Define a set of instructions called {quote(stmt.name)}"
        decs = self._decorator_names(stmt)
        if decs:
            text += (
                f" (wrapped by the helper{'s' if len(decs) > 1 else ''} called "
                f"{_join(decs)}, which can change how it behaves)"
            )
        if params:
            text += f". To use it, you give it {_join(params)}"
        else:
            text += ". It needs nothing to start"
        text += ". Here is what it does:"
        self.exp.add(depth, text)
        try:
            self.emit_body(stmt.body, depth + 1)
        finally:
            self.known = outer

    _stmt_asyncfunctiondef = _stmt_functiondef

    def _stmt_return(self, stmt: ast.Return, depth: int) -> None:
        if stmt.value is None:
            self.exp.add(depth, "Stop here and go back, handing back nothing.")
        elif isinstance(stmt.value, (ast.Name, ast.Constant, ast.Attribute)):
            self.exp.add(
                depth, f"Hand back {self.describe(stmt.value)} as the answer."
            )
        else:
            self.exp.add(
                depth, f"Hand back the answer: {self.describe(stmt.value)}."
            )

    @staticmethod
    def _has_fields(stmt: ast.ClassDef) -> bool:
        """True when the blueprint itself lists values, not only abilities."""
        for item in stmt.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                return True
            if isinstance(item, ast.Assign) and any(
                isinstance(t, ast.Name) for t in item.targets
            ):
                return True
        return False

    def _stmt_classdef(self, stmt: ast.ClassDef, depth: int) -> None:
        self.known.add(stmt.name)
        each = _class_noun(stmt.name)
        self.classes[stmt.name] = each
        text = (
            f"Define a blueprint called {quote(stmt.name)} "
            f"for making {_plural(stmt.name)}"
        )
        bases = [b.id for b in stmt.bases if isinstance(b, ast.Name)]
        if bases:
            text += f". It is a special kind of {_join([quote(b) for b in bases])}"
        decs = self._decorator_names(stmt)
        if decs:
            text += (
                f". It is prepared with help from {_join(decs)}"
            )
        if self._has_fields(stmt):
            text += ". Each one keeps track of:"
        else:
            text += ". It works like this:"
        self.exp.add(depth, text)

        for item in stmt.body:
            self.flush_comments(getattr(item, "lineno", 0), depth + 1)
            try:
                if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                    outer = self._new_scope()
                    try:
                        params = self._params(item.args, skip_self=True)
                        if params:
                            sentence = (
                                f"When a new {each} is created, it must be given "
                                f"{_join(params)}. Setting one up goes like this:"
                            )
                        else:
                            sentence = f"When a new {each} is created, this happens:"
                        self.exp.add(depth + 1, sentence)
                        self.emit_body(item.body, depth + 2)
                    finally:
                        self.known = outer
                elif isinstance(item, ast.FunctionDef):
                    dec_ids = {
                        d.id for d in item.decorator_list if isinstance(d, ast.Name)
                    }
                    outer = self._new_scope()
                    try:
                        if "property" in dec_ids:
                            self.exp.add(
                                depth + 1,
                                f"Every {each} has a value called {quote(item.name)}, "
                                "worked out on the spot like this:",
                            )
                            self.emit_body(item.body, depth + 2)
                            continue
                        params = self._params(item.args, skip_self=True)
                        sentence = (
                            f"Give every {each} an ability called {quote(item.name)}."
                        )
                        if params:
                            sentence += f" To use it, you give it {_join(params)}."
                        else:
                            sentence += " It needs nothing to start."
                        sentence += " Here is what it does:"
                        self.exp.add(depth + 1, sentence)
                        self.emit_body(item.body, depth + 2)
                    finally:
                        self.known = outer
                elif isinstance(item, ast.Assign):
                    named = False
                    for t in item.targets:
                        if isinstance(t, ast.Name):
                            self.exp.add(
                                depth + 1,
                                f"Give every {each} a shared value called {quote(t.id)}, "
                                f"set to {self.describe(item.value)}.",
                            )
                            self.known.add(t.id)
                            named = True
                    if not named:
                        # e.g. `WIDTH, HEIGHT = 8, 8` — let the general
                        # handler describe it rather than dropping it.
                        self.emit(item, depth + 1)
                else:
                    self.emit(item, depth + 1)
            except Exception:
                self.exp.add(depth + 1, f"Run this instruction: {self.verbatim(item)}.")

    # errors and resources -----------------------------------------------------------

    def _stmt_try(self, stmt, depth: int) -> None:
        self.exp.add(depth, "Attempt the following steps, watching out for problems:")
        self.emit_body(stmt.body, depth + 1)
        for handler in stmt.handlers:
            self.flush_comments(getattr(handler, "lineno", 0), depth)
            if handler.type is None:
                text = "If any problem comes up during those steps"
            elif isinstance(handler.type, ast.Tuple):
                kinds = " or ".join(self.describe(e) for e in handler.type.elts)
                text = f"If a problem of one of the kinds called {kinds} comes up"
            else:
                kind = self.describe(handler.type)
                text = f"If a problem of the kind called {kind} comes up"
            if handler.name:
                self.known.add(handler.name)
                text += f" (call the problem {quote(handler.name)})"
            self.exp.add(depth, text + ", then:")
            self.emit_body(handler.body, depth + 1)
        if stmt.orelse:
            self.exp.add(depth, "If no problem came up:")
            self.emit_body(stmt.orelse, depth + 1)
        if stmt.finalbody:
            self.exp.add(depth, "Finally, whether or not a problem happened:")
            self.emit_body(stmt.finalbody, depth + 1)

    _stmt_trystar = _stmt_try

    def _stmt_with(self, stmt, depth: int) -> None:
        phrases = []
        for item in stmt.items:
            ctx = item.context_expr
            phrase = None
            if (
                isinstance(ctx, ast.Call)
                and isinstance(ctx.func, ast.Name)
                and ctx.func.id == "open"
                and ctx.args
            ):
                fname = self.describe(ctx.args[0])
                mode = ""
                if len(ctx.args) > 1 and isinstance(ctx.args[1], ast.Constant):
                    m = str(ctx.args[1].value)
                    if "w" in m:
                        mode = " for writing"
                    elif "a" in m:
                        mode = " for adding to the end"
                    elif "r" in m:
                        mode = " for reading"
                phrase = f"Open the file named {fname}{mode}"
            else:
                phrase = f"Using {self.describe(ctx)}"
            if item.optional_vars is not None:
                var = self.describe(item.optional_vars)
                self.known.update(self._target_names(item.optional_vars))
                phrase += f" and call it {var} while it is in use"
            phrases.append(phrase)
        self.exp.add(
            depth,
            "; ".join(phrases)
            + ". Do the following, and tidy up automatically afterwards:",
        )
        self.emit_body(stmt.body, depth + 1)

    _stmt_asyncwith = _stmt_with

    # odds and ends --------------------------------------------------------------

    def _stmt_raise(self, stmt: ast.Raise, depth: int) -> None:
        if stmt.exc is None:
            self.exp.add(depth, "Stop and re-report the problem that was caught.")
            return
        tail = ""
        if stmt.cause is not None:
            if isinstance(stmt.cause, ast.Constant) and stmt.cause.value is None:
                tail = " (hiding the earlier problem that led here)"
            else:
                tail = (
                    f", noting that {self.describe(stmt.cause)} was the "
                    "underlying cause"
                )
        exc = stmt.exc
        if isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name):
            text = (
                f"Stop everything here and report a problem of the kind "
                f"called {quote(exc.func.id)}"
            )
            if exc.args:
                text += f", explained as {self.describe(exc.args[0])}"
            self.exp.add(depth, text + tail + ".")
        else:
            self.exp.add(
                depth,
                f"Stop everything here and report a problem: {self.describe(exc)}{tail}.",
            )

    def _stmt_assert(self, stmt: ast.Assert, depth: int) -> None:
        text = (
            f"Double-check that {self._condition(stmt.test)}; "
            "if that is not so, stop with an error"
        )
        if stmt.msg is not None:
            text += f" saying {self.describe(stmt.msg)}"
        self.exp.add(depth, text + ".")

    def _stmt_delete(self, stmt: ast.Delete, depth: int) -> None:
        targets = _join([self.describe(t) for t in stmt.targets])
        self.exp.add(depth, f"Forget about {targets} entirely.")

    def _stmt_global(self, stmt, depth: int) -> None:
        # These already exist outside, so assigning to them changes them.
        self.known.update(stmt.names)
        names = _join([quote(n) for n in stmt.names])
        self.exp.add(
            depth,
            f"Use the shared value{'s' if len(stmt.names) > 1 else ''} called {names} "
            f"from the main program, not a private copy.",
        )

    _stmt_nonlocal = _stmt_global


# ---------------------------------------------------------------------------
# The translator
# ---------------------------------------------------------------------------

@register
class PythonTranslator(Translator):
    name = "python"
    display_name = "Python"
    aliases = ("py", "python3")
    extensions = (".py",)
    signature_patterns = (
        r"^\s*def \w+\(.*\)\s*:",              # def with a trailing colon
        r"^\s*elif\b",                          # elif keyword
        r"^\s*from\s+[\w.]+\s+import\s",        # from x import y
        r"^\s*import\s+[\w.]+\s*$",             # import x (no semicolon)
        r"\bself\.\w+",                         # self.attribute
        r"^\s*(if|for|while|else|try|except|finally|with|class)\b[^{};]*:\s*$",
        r"\b(True|False|None)\b",               # capitalized keywords
        r"f\"[^\"\n]*\{",                       # f-strings
        r"f'[^'\n]*\{",
        r"(?<![\w.])print\(",                   # print( but not printf( or console.print
    )

    def translate(self, code: str) -> Explanation:
        exp = self.new_explanation()
        if not isinstance(code, str):
            try:
                code = str(code)
            except Exception:
                exp.add(0, "Run this instruction: `(unreadable input)`.")
                return exp
        try:
            tree = ast.parse(code)
        except Exception:
            self._line_fallback(code, exp)
            return exp
        try:
            classes = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    classes[node.name] = _class_noun(node.name)
            walker = _Walker(exp, _extract_comments(code), classes)
            walker.emit_body(tree.body, 0)
            walker.flush_comments(10 ** 9, 0)
        except Exception:
            exp = self.new_explanation()
            self._line_fallback(code, exp)
        return exp

    def _line_fallback(self, code: str, exp: Explanation) -> None:
        """Very rough line-by-line reading used when the code will not parse."""
        indents = [0]
        block = None  # the """ or ''' mark of a text block we are inside
        for raw in code.splitlines():
            stripped = raw.strip()
            if not stripped:
                continue
            if block is not None:
                # These lines are text the program holds, not instructions.
                if block in stripped:
                    block = None
                continue
            opens = None
            for mark in ('"""', "'''"):
                if stripped.count(mark) % 2 == 1:
                    opens = mark
                    break
            prefix = raw[: len(raw) - len(raw.lstrip())]
            width = len(prefix.expandtabs(4))
            while len(indents) > 1 and width < indents[-1]:
                indents.pop()
            if width > indents[-1]:
                indents.append(width)
            depth = len(indents) - 1
            if opens is not None:
                block = opens
                exp.add(
                    depth,
                    "Set up a block of text spanning several lines, "
                    f"starting: `{stripped}`.",
                )
            elif stripped.startswith("#"):
                exp.add(
                    depth,
                    f'Note from the programmer: "{stripped.lstrip("#").strip()}"',
                )
            else:
                exp.add(depth, f"Run this instruction: `{stripped}`.")
