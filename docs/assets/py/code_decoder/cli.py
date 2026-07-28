"""Command-line interface: ``code-decoder [file] [--language NAME]``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import core
from . import languages  # noqa: F401  (importing registers all translators)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="code-decoder",
        description=(
            "Translate source code into plain English that anyone can read. "
            "Give it a file, or pipe code on standard input."
        ),
    )
    parser.add_argument("file", nargs="?", help="source file to explain")
    parser.add_argument(
        "-l",
        "--language",
        help="force the language (otherwise detected from the file name and code)",
    )
    parser.add_argument(
        "--list", action="store_true", help="list supported languages and exit"
    )
    args = parser.parse_args(argv)

    if args.list:
        for name in core.available_languages():
            print(name)
        return 0

    filename = None
    if args.file:
        path = Path(args.file)
        try:
            code = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(f"code-decoder: cannot read {args.file}: {exc}", file=sys.stderr)
            return 1
        filename = path.name
    else:
        if sys.stdin.isatty():
            parser.error("give me a source file, or pipe code on standard input")
        # Read bytes where we can: piped input is often not valid UTF-8, and a
        # decoding crash would be a worse answer than a few replacement marks.
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None:
            code = sys.stdin.read()
        else:
            code = stream.read().decode("utf-8", errors="replace")

    try:
        print(core.translate(code, language=args.language, filename=filename), end="")
    except core.UnknownLanguageError as exc:
        print(f"code-decoder: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
