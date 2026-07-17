"""Code Decoder — translate source code into plain English."""

from . import core as _core
from .core import (
    UnknownLanguageError,
    available_languages,
    detect_language,
    translate,
)
from . import languages as _languages  # noqa: F401  (registers all translators)

__version__ = "0.1.0"
__all__ = [
    "translate",
    "detect_language",
    "available_languages",
    "UnknownLanguageError",
]
