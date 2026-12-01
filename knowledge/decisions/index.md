# Decision

* [Deterministic, rule-based translation with no dependencies](deterministic-rule-based-translation.md) - Code Decoder uses hand-written rules on the Python standard library only, with no AI and no network, so the same code always gives the same explanation.
* [Never raise, never hang](never-raise-never-hang.md) - translate() must answer every input with readable text, never an exception and never a long stall, and tests/test_invariants.py enforces this for every registered language.
* [One voice: the shared glossary](one-voice-glossary.md) - All ten translators word the same idea with the same sentence, and diverge only when the shared wording would make the English wrong.
* [Plain English for readers with no programming knowledge](plain-english-output.md) - Output avoids programming jargon and quotes code verbatim when a translation would be wrong, because being vague is acceptable and being wrong is not.
* [Tests pin the docs to the code](tests-pin-docs-to-code.md) - tests/test_docs.py fails whenever the site's vendored copy, demos.js, hero panel, or the README's examples drift from what the code produces, instead of relying on memory.
