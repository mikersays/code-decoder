---
type: Architecture
title: GitHub Pages site
description: How the docs/ site runs the decoder in the browser with Pyodide, and which of its files are generated copies that tests/test_docs.py pins to the code.
resource: https://mikersays.github.io/code-decoder
tags: [site, pyodide, github-pages, vendoring]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: app-js
    resource: https://github.com/mikersays/code-decoder/blob/master/docs/assets/app.js
    title: docs/assets/app.js
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: build-site
    resource: https://github.com/mikersays/code-decoder/blob/master/tools/build_site.py
    title: tools/build_site.py
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: test-docs
    resource: https://github.com/mikersays/code-decoder/blob/master/tests/test_docs.py
    title: tests/test_docs.py
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: readme
    resource: https://github.com/mikersays/code-decoder/blob/master/README.md
    title: README.md
    last_modified: "2026-07-28T08:59:58-07:00"
---

# Overview

The site in `docs/` is served by GitHub Pages at <https://mikersays.github.io/code-decoder>.
A visitor pastes code and reads the plain-English version in the browser; nothing pasted leaves
the page.[^readme] The site embeds the decoder twice:[^claude-md]

- `docs/assets/py/` is a byte-for-byte vendored copy of `code_decoder/`. `manifest.txt` lists
  every vendored `.py` file.
- `docs/assets/demos.js` holds pre-rendered translations of every `examples/` file.

# Live decoder

The decoder starts only when the visitor clicks the start button. `docs/assets/app.js` then:[^app-js]

1. Loads Pyodide `v0.26.4` from `https://cdn.jsdelivr.net/pyodide/v0.26.4/full/`.
2. Fetches `assets/py/manifest.txt`, then each file it lists.
3. Writes the files under `/app` in the Pyodide file system and imports `code_decoder`.
4. Calls `code_decoder.translate(src, language=lang or None)`. It returns an `ERR:` string for
   `UnknownLanguageError` or any other exception, instead of throwing.

If the Pyodide download fails, the page re-enables the button and tells the visitor to check the
connection.[^app-js]

# Generated files and the drift tests

`tools/build_site.py` regenerates the copies. Run it from the repository root. It does the
following:[^build-site]

1. Deletes `docs/assets/py/code_decoder/` and copies `code_decoder/` into it again, skipping
   `__pycache__` and `*.pyc`.
2. Rewrites `manifest.txt` as the sorted list of vendored `.py` paths.
3. Keeps the keys, labels, and file names in `demos.js`, and refreshes each entry's `code` and
   `english` from `examples/` and the live translator.
4. Runs `diff -r` to confirm that the vendored copy is identical, and prints the result.

`tests/test_docs.py` fails until the copies match the code. It checks the following:[^test-docs][^claude-md]

- The vendored tree matches the package, and the manifest lists every vendored file.
- Every `demos.js` translation equals what the translator produces today, and the demos cover
  every registered language.
- The hardcoded hero translation in `docs/assets/app.js` matches what the decoder really says.
- The README's quoted source, quoted output, and language table match reality.

The reason for these tests is in
[Tests pin the docs to the code](../decisions/tests-pin-docs-to-code.md). The steps are in
[Update the site after a code change](../playbooks/update-the-site.md).

[^claude-md]: CLAUDE.md
[^app-js]: docs/assets/app.js
[^build-site]: tools/build_site.py
[^test-docs]: tests/test_docs.py
[^readme]: README.md
