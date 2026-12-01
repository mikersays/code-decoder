---
type: Playbook
title: Update the site after a code change
description: Re-vendor the package into docs/ and regenerate demos.js with tools/build_site.py after any translator or examples/ change, so tests/test_docs.py passes.
tags: [playbook, site, vendoring]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: build-site
    resource: https://github.com/mikersays/code-decoder/blob/master/tools/build_site.py
    title: tools/build_site.py
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: test-docs
    resource: https://github.com/mikersays/code-decoder/blob/master/tests/test_docs.py
    title: tests/test_docs.py
    last_modified: "2026-07-28T08:59:58-07:00"
---

# When to run it

Run this playbook after any change to a file in `code_decoder/` or `examples/`.
`tests/test_docs.py` fails until you do.[^claude-md][^build-site]

# Steps

1. From the repository root, run the build script:[^build-site]

   ```sh
   python3 tools/build_site.py
   ```

2. Check the script's three output lines. The first must end in `(identical)`; `DIFFERS` means
   the vendored copy does not match `code_decoder/`. The other lines say whether `manifest.txt`
   changed and how many languages `demos.js` was regenerated for.[^build-site]
3. Update the hand-written quotes that the script does not touch, if your change altered
   them:[^test-docs][^claude-md]
   - The README's listing of `examples/cart.js` and its quoted output for that file.
   - The `HERO` array in `docs/assets/app.js`. The test translates the hero's code lines as
     Python and expects one step per code line.
4. Run `python3 -m unittest discover -q` and confirm that the suite passes.
5. Commit the regenerated files in `docs/assets/` with the code change.

The script keeps the existing keys, labels, and file names in `demos.js`. To add a demo for a new
language, add its entry to `demos.js` first; the test
`test_demos_cover_every_registered_language` fails until an entry exists.[^build-site][^test-docs]

See [GitHub Pages site](../architecture/github-pages-site.md) for what the script regenerates.

[^claude-md]: CLAUDE.md
[^build-site]: tools/build_site.py
[^test-docs]: tests/test_docs.py
