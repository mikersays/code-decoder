---
type: Reference
title: Code Decoder overview
description: What Code Decoder is, who it is for, the ten languages it reads, and where each part of the repository lives.
resource: https://github.com/mikersays/code-decoder
tags: [overview, languages, repository-layout]
generated: { by: claude-code/claude-opus-5-5, at: "2026-12-01T15:21:53Z" }
status: draft
sources:
  - id: readme
    resource: https://github.com/mikersays/code-decoder/blob/master/README.md
    title: README.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: claude-md
    resource: https://github.com/mikersays/code-decoder/blob/master/CLAUDE.md
    title: CLAUDE.md
    last_modified: "2026-07-28T08:59:58-07:00"
  - id: pyproject
    resource: https://github.com/mikersays/code-decoder/blob/master/pyproject.toml
    title: pyproject.toml
    last_modified: "2026-07-17T02:02:49-07:00"
  - id: git-log
    resource: https://github.com/mikersays/code-decoder/commits/master
    title: Commit history of the master branch
---

# What it is

Code Decoder reads a program's source code and retells it in plain English, one numbered step
at a time.[^readme] It is built for curious non-programmers, teachers, students, and anyone who
wants a colleague's script explained.[^readme] The translation is deterministic and rule-based.
It uses no AI and no network, and it depends only on the Python 3.10+ standard library.[^claude-md]

The package is `code-decoder` version `0.1.0`. It installs one console script, `code-decoder`,
which calls `code_decoder.cli:main`.[^pyproject] A live in-browser version runs at
<https://mikersays.github.io/code-decoder>; see [GitHub Pages site](architecture/github-pages-site.md).[^readme]

# Supported languages

The registry holds ten translators.[^readme] The following table lists each one:

| Language   | `--language` name | File extensions       | Example file            |
| ---------- | ----------------- | --------------------- | ----------------------- |
| Bash       | `bash`            | `.sh`, `.bash`        | `examples/backup.sh`    |
| C          | `c`               | `.c`, `.h`            | `examples/bank.c`       |
| C++        | `cpp`             | `.cpp`, `.cc`, `.hpp` | `examples/shapes.cpp`   |
| Go         | `go`              | `.go`                 | `examples/weather.go`   |
| Java       | `java`            | `.java`               | `examples/Library.java` |
| JavaScript | `javascript`      | `.js`, `.mjs`, `.jsx` | `examples/cart.js`      |
| PHP        | `php`             | `.php`                | `examples/recipes.php`  |
| Python     | `python`          | `.py`                 | `examples/inventory.py` |
| Ruby       | `ruby`            | `.rb`                 | `examples/playlist.rb`  |
| Rust       | `rust`            | `.rs`                 | `examples/orders.rs`    |

`tests/test_docs.py` checks that the README's copy of this table matches the live registry.[^claude-md]

# Repository layout

The repository has the following top-level parts:

- `code_decoder/`: the package. `core.py` holds the registry, detection, and output builder;
  `cli.py` holds the command-line interface; `languages/` holds one module per translator.
  See [Translation pipeline](architecture/translation-pipeline.md).
- `examples/`: one sample program per language. These files are also end-to-end and
  auto-detection fixtures.[^claude-md]
- `tests/`: stdlib `unittest` suites, one per language plus `test_core.py`, `test_cli.py`,
  `test_docs.py`, and `test_invariants.py`.
- `docs/`: the GitHub Pages site, including a vendored copy of the package.
- `tools/build_site.py`: re-vendors the package into the site and regenerates the demos.

# History

The first commit, `70619a6` ("Initial release: translate source code into plain English for 7
languages"), shipped seven languages. Commit `4e019aa` added the GitHub Pages site, and commit
`bd6c1c0` added Bash, Rust, and PHP for a total of ten.[^git-log]

[^readme]: README.md
[^claude-md]: CLAUDE.md
[^pyproject]: pyproject.toml
[^git-log]: Commit history of the master branch
