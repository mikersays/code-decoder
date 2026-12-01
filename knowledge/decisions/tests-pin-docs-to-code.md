---
type: Decision
title: Tests pin the docs to the code
description: tests/test_docs.py fails whenever the site's vendored copy, demos.js, hero panel, or the README's examples drift from what the code produces, instead of relying on memory.
tags: [decision, testing, docs, site]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: test-docs
    resource: https://github.com/mikersays/code-decoder/blob/master/tests/test_docs.py
    title: tests/test_docs.py
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: git-d60b628
    resource: https://github.com/mikersays/code-decoder/commit/d60b628
    title: "Commit d60b628: Make the ten languages speak with one voice, and enforce the doc invariants"
  - id: git-2a3b8d3
    resource: https://github.com/mikersays/code-decoder/commit/2a3b8d3
    title: "Commit 2a3b8d3: Keep the site's hero panel honest too"
  - id: git-3cd12cd
    resource: https://github.com/mikersays/code-decoder/commit/3cd12cd
    title: "Commit 3cd12cd: Write down the glossary and the re-vendor step"
---

# Decision

The rules that keep the site and the README in step with the code are enforced by tests, not by
memory. Before commit `d60b628`, these rules were enforced by memory alone and had drifted twice
in one session.[^git-d60b628]

# What the tests check

`tests/test_docs.py` checks the following:[^test-docs]

- `docs/assets/py/` matches `code_decoder/` byte for byte.
- The Pyodide `manifest.txt` lists every vendored file.
- Every `demos.js` translation equals what the translator produces today, and the demos cover
  every registered language.
- The hero panel in `docs/assets/app.js` translates to what it shows. The test rebuilds the hero's
  source from its code lines, translates it, and compares the result step by
  step.[^git-2a3b8d3]
- The README's quoted source, quoted output, and language table match reality.

Commit `d60b628` confirmed that each check fails when its file is allowed to drift.[^git-d60b628]

# Consequence

Any change to a translator or an example breaks the suite until you run `tools/build_site.py`.
Commit `3cd12cd` added the script to the repository for this reason: without it, a contributor
would meet a red suite and have to rebuild the exact shape of `demos.js` by hand.[^git-3cd12cd]
See [Update the site after a code change](../playbooks/update-the-site.md).[^claude-md]

[^claude-md]: CLAUDE.md
[^test-docs]: tests/test_docs.py
[^git-d60b628]: Commit d60b628: Make the ten languages speak with one voice, and enforce the doc invariants
[^git-2a3b8d3]: Commit 2a3b8d3: Keep the site's hero panel honest too
[^git-3cd12cd]: Commit 3cd12cd: Write down the glossary and the re-vendor step
