"""Core of Code Decoder: translator registry, language detection, output building.

Language modules live in ``code_decoder.languages``. Each defines a subclass of
:class:`Translator` decorated with :func:`register`. The public entry point is
:func:`translate`, which picks (or detects) a language and returns plain English.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod

__all__ = [
    "Explanation",
    "Translator",
    "register",
    "get_translator",
    "available_languages",
    "detect_language",
    "translate",
    "UnknownLanguageError",
    "mask_strings",
    "iter_code_lines",
    "join_wrapped_lines",
    "join_multiline_strings",
    "quote",
]


class UnknownLanguageError(ValueError):
    """Raised when no translator matches the requested or detected language."""


class Explanation:
    """Accumulates plain-English steps and renders them as a numbered outline.

    Depth 0 steps are numbered ``1.``, depth 1 steps are lettered ``a)``, and
    anything deeper gets a dash, indented three spaces per level.
    """

    def __init__(self, intro: str = ""):
        self.intro = intro
        self._steps: list[tuple[int, str]] = []

    def add(self, depth: int, text: str) -> None:
        """Add one step at the given nesting depth (0 = top level)."""
        text = _tidy_spacing(str(text))
        if text:
            self._steps.append((max(int(depth), 0), text))

    def render(self) -> str:
        lines: list[str] = []
        if self.intro:
            lines.append(self.intro)
            lines.append("")
        counters: dict[int, int] = {}
        for depth, text in self._steps:
            for d in [d for d in counters if d > depth]:
                del counters[d]
            counters[depth] = counters.get(depth, 0) + 1
            n = counters[depth]
            if depth == 0:
                marker = f"{n}."
            elif depth == 1:
                marker = f"{_letter_label(n)})"
            else:
                marker = "-"
            lines.append(f"{'   ' * depth}{marker} {text}")
        if not self._steps:
            lines.append("The program is empty — it does nothing.")
        return "\n".join(lines).rstrip() + "\n"

    def __str__(self) -> str:
        return self.render()


#: Spans whose spacing is the program's, not ours: quoted text the program
#: prints, and code quoted verbatim in backticks.
_VERBATIM_SPAN = re.compile(r'"[^"\n]*"|`[^`\n]*`')


def _tidy_spacing(text: str) -> str:
    """Tidy the spacing of a sentence without touching what it quotes.

    Sentences are normalised to single spaces, but a run of spaces inside
    quoted text belongs to the program being explained — collapsing it would
    misreport what the program prints.
    """

    def squeeze(part: str) -> str:
        if not part:
            return ""
        middle = " ".join(part.split())
        if not middle:
            return " "
        lead = " " if part[:1].isspace() else ""
        trail = " " if part[-1:].isspace() else ""
        return lead + middle + trail

    pieces: list[str] = []
    at = 0
    for match in _VERBATIM_SPAN.finditer(text):
        pieces.append(squeeze(text[at : match.start()]))
        pieces.append(re.sub(r"[\t\r\n]+", " ", match.group(0)))
        at = match.end()
    pieces.append(squeeze(text[at:]))
    return "".join(pieces).strip()


def _letter_label(n: int) -> str:
    """1 -> 'a', 26 -> 'z', 27 -> 'aa' … so long blocks never reuse a marker."""
    label = ""
    while n > 0:
        n, remainder = divmod(n - 1, 26)
        label = chr(ord("a") + remainder) + label
    return label


class Translator(ABC):
    """Base class for one programming language's plain-English translator."""

    #: Canonical lowercase language name, e.g. ``"python"``.
    name: str = ""
    #: Human-facing name, e.g. ``"Python"``.
    display_name: str = ""
    #: Extra names accepted by ``--language``, e.g. ``("js", "node")``.
    aliases: tuple[str, ...] = ()
    #: File extensions (with dot) that identify this language, e.g. ``(".py",)``.
    extensions: tuple[str, ...] = ()
    #: Regexes whose match counts vote for this language during auto-detection.
    #: Make them distinctive — they compete against every other language.
    signature_patterns: tuple[str, ...] = ()

    @abstractmethod
    def translate(self, code: str) -> "Explanation | str":
        """Turn source code into plain English. Must never raise on odd input."""

    def new_explanation(self) -> Explanation:
        label = self.display_name or self.name
        return Explanation(
            f"This is a {label} program. In plain English, here is what it does:"
        )

    def score(self, code: str) -> int:
        """How strongly this code looks like this language (higher wins)."""
        return sum(
            len(re.findall(p, code, re.MULTILINE)) for p in self.signature_patterns
        )


_REGISTRY: dict[str, Translator] = {}
_BY_ALIAS: dict[str, Translator] = {}


def register(cls: type[Translator]) -> type[Translator]:
    """Class decorator: instantiate a Translator and add it to the registry."""
    instance = cls()
    if not instance.name:
        raise ValueError(f"{cls.__name__} must set a non-empty 'name'")
    _REGISTRY[instance.name] = instance
    for key in (instance.name, *instance.aliases):
        _BY_ALIAS[key.lower()] = instance
    return cls


def get_translator(language: str) -> Translator:
    translator = _BY_ALIAS.get(language.lower().strip())
    if translator is None:
        raise UnknownLanguageError(
            f"No translator for {language!r}. "
            f"Known languages: {', '.join(available_languages())}"
        )
    return translator


def available_languages() -> list[str]:
    return sorted(_REGISTRY)


def detect_language(code: str, filename: str | None = None) -> str | None:
    """Guess the language from a filename extension, else from the code itself."""
    if filename and "." in filename:
        suffix = "." + filename.rsplit(".", 1)[-1].lower()
        for translator in _REGISTRY.values():
            if suffix in tuple(e.lower() for e in translator.extensions):
                return translator.name
    best_name, best_score = None, 0
    for name in available_languages():
        s = _REGISTRY[name].score(code)
        if s > best_score:
            best_name, best_score = name, s
    return best_name


def translate(code: str, language: str | None = None, filename: str | None = None) -> str:
    """Translate source code into plain English text.

    ``language`` may be any registered name or alias; if omitted, the language
    is auto-detected from ``filename`` and the code's contents.
    """
    lang = language or detect_language(code, filename)
    if lang is None:
        raise UnknownLanguageError(
            "Could not tell which programming language this is. "
            "Specify one of: " + ", ".join(available_languages())
        )
    result = get_translator(lang).translate(code)
    return result.render() if isinstance(result, Explanation) else str(result)


# ---------------------------------------------------------------------------
# Shared parsing helpers for line-based translators
# ---------------------------------------------------------------------------

_STRING_RE = re.compile(
    r'"(?:\\.|[^"\\])*"'
    r"|'(?:\\.|[^'\\])*'"
    r"|`(?:\\.|[^`\\])*`"
)


def mask_strings(line: str) -> str:
    """Replace quoted contents with '…' so braces/comment marks inside string
    literals don't confuse structural parsing. Quotes themselves are kept."""
    return _STRING_RE.sub(lambda m: m.group(0)[0] + "…" + m.group(0)[-1], line)


def quote(name: object) -> str:
    """Wrap an identifier or value in single quotes for prose."""
    return f"'{str(name).strip()}'"


_COMMENT_RE = re.compile(r"/\*.*?\*/|//.*$|/\*.*$")


def _open_brackets(line: str) -> int:
    """How many ``(`` / ``[`` on this line are still waiting to be closed."""
    text = _COMMENT_RE.sub("", mask_strings(line))
    return sum(text.count(c) for c in "([") - sum(text.count(c) for c in ")]")


#: A line that carries on the previous one's method chain.
_CONTINUES_A_CHAIN = re.compile(r"(\?\.|->|::|\.)(?![.\d])")


def _holds_a_block(line: str) -> bool:
    """True if ``{`` appears anywhere but the very end — i.e. this text wraps a
    body of its own rather than just a wrapped signature or call."""
    text = _COMMENT_RE.sub("", mask_strings(line)).rstrip()
    return "{" in text[:-1]


def join_wrapped_lines(code: str, max_join: int = 24) -> str:
    """Reassemble one logical statement that was split across physical lines.

    Two formatting styles otherwise read as separate instructions: a signature
    or call whose bracket list wraps, and a brace parked on its own line
    (Allman style). Both are joined back onto the line they belong to. Lines
    that never balance out are left exactly as they were, so odd input degrades
    instead of swallowing the rest of the file.
    """
    lines = code.splitlines()
    out: list[str] = []
    i, total = 0, len(lines)
    while i < total:
        line = lines[i]
        if not line.strip():
            out.append(line)
            i += 1
            continue
        pending = _open_brackets(line)
        joined, cursor, used = line, i, 0
        while used < max_join:
            if pending > 0:
                if cursor + 1 >= total:
                    break
                cursor += 1
                used += 1
                nxt = lines[cursor].strip()
                if nxt:
                    joined = joined.rstrip() + " " + nxt
                    pending += _open_brackets(nxt)
                continue
            # A chain continued on the next line (`.map(…)`, `->where(…)`) is
            # one statement; left split, its head reads as the whole value.
            look = cursor + 1
            while look < total and not lines[look].strip():
                look += 1
            if look >= total or joined.rstrip()[-1:] in ";{}":
                break
            follow = lines[look].strip()
            if not _CONTINUES_A_CHAIN.match(follow):
                break
            joined = joined.rstrip() + follow
            pending += _open_brackets(follow)
            cursor, used = look, used + 1
        if used and (pending > 0 or _holds_a_block(joined)):
            # Never balanced, or the brackets wrap a block of their own (a
            # callback body, an object literal): joining would bury real steps
            # inside one sentence, so leave the lines exactly as they were.
            out.append(line)
            i += 1
            continue
        i = cursor
        tail = joined.rstrip()
        if tail and tail[-1] not in ";{},\\:" and not tail.lstrip().startswith("#"):
            look = i + 1
            while look < total and not lines[look].strip():
                look += 1
            if look < total and lines[look].strip() == "{":
                joined, i = tail + " {", look
        out.append(joined)
        i += 1
    return "\n".join(out)


def join_multiline_strings(code: str, marker: str = "[new line]", limit: int = 400) -> str:
    """Fold a backtick text block that spans several lines into one line.

    Each physical break becomes ``marker`` so the text can still be quoted
    faithfully. A block that is never closed is left alone.
    """
    if "`" not in code:
        return code
    lines = code.splitlines()
    out: list[str] = []
    i, total = 0, len(lines)
    while i < total:
        line = lines[i]
        if mask_strings(line).count("`") % 2 == 0:
            out.append(line)
            i += 1
            continue
        parts, cursor, closed = [line.rstrip()], i, False
        while cursor + 1 < total and cursor - i < limit:
            cursor += 1
            piece = lines[cursor].strip()
            parts.append(piece)
            if re.search(r"(?<!\\)`", piece):
                closed = True
                break
        if not closed:
            out.append(line)
            i += 1
            continue
        out.append(f" {marker} ".join(p for p in parts if p))
        i = cursor + 1
    return "\n".join(out)


def iter_code_lines(code: str):
    """For brace-structured languages, yield ``(depth, stripped_line)`` pairs.

    ``depth`` is the nesting level the line belongs to: a line that starts by
    closing a brace (``}``, ``} else {`` …) is reported at the outer level.
    Blank lines are skipped. Braces inside string literals are ignored.
    """
    depth = 0
    for raw in code.splitlines():
        line = raw.strip()
        if not line:
            continue
        masked = mask_strings(line)
        line_depth = depth - 1 if masked.startswith("}") else depth
        yield max(line_depth, 0), line
        depth = max(depth + masked.count("{") - masked.count("}"), 0)
