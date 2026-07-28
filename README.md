# Code Decoder

Code Decoder reads a program's source code and retells it in plain English, one numbered step at a time — no jargon, no setup, no dependencies beyond Python itself. If you can read English, you can follow what a program does: what it keeps track of, what decisions it makes, and what it shows on the screen. It is built for curious non-programmers, teachers introducing computational thinking, students checking their understanding line by line, and anyone who has ever stared at a colleague's script and wished it came with subtitles.

**Try it without installing anything:** <https://mikersays.github.io/code-decoder> — paste
code in and read the plain-English version, all inside your browser. Nothing you paste
leaves the page.

## Quick start

You only need Python 3.10+. From the repository folder:

```sh
# Explain one of the bundled example programs
python3 -m code_decoder examples/inventory.py

# Pipe code in and name the language with -l / --language
cat examples/cart.js | python3 -m code_decoder -l javascript

# See every language it understands
python3 -m code_decoder --list
```

Optionally install it so the `code-decoder` command works from anywhere:

```sh
pip install -e .
code-decoder examples/weather.go
```

## What it looks like

Given this small JavaScript program (`examples/cart.js`):

```js
// A tiny shopping cart: add items up, apply a discount, and print a receipt.

const cart = [
  { name: "apples", price: 3.5 },
  { name: "bread", price: 2.25 },
  { name: "cheese", price: 6.0 },
];

// Work out the price of everything in the cart combined.
function calculateTotal(items) {
  let total = 0;
  for (const item of items) {
    total += item.price;
  }
  return total;
}

let total = calculateTotal(cart);

// Big orders get 10% off.
if (total > 10) {
  total = total * 0.9;
  console.log("Discount applied!");
}

// Print one line per item, then the final amount owed.
cart.forEach(item => console.log(`- ${item.name}`));
console.log(`You owe $${total.toFixed(2)}`);
```

`python3 -m code_decoder examples/cart.js` prints (trimmed):

```text
This is a JavaScript program. In plain English, here is what it does:

1. Note from the programmer: "A tiny shopping cart: add items up, apply a discount, and print a receipt."
2. Create a list called 'cart' containing the following items:
   a) One item: a group of named details ('name' is the text "apples" and 'price' is 3.5).
   b) One item: a group of named details ('name' is the text "bread" and 'price' is 2.25).
   c) One item: a group of named details ('name' is the text "cheese" and 'price' is 6.0).
3. Note from the programmer: "Work out the price of everything in the cart combined."
4. Define a set of instructions called 'calculateTotal'. To use it, you give it 'items'. Here is what it does:
   a) Create a value called 'total' and start it at 0.
   b) Go through 'items' one item at a time; call each one 'item' and do the following:
      - Increase 'total' by the 'price' of 'item'.
   c) Hand back the value of 'total' as the answer.
5. Create a value called 'total' and start it at the answer from running the instructions called 'calculateTotal', giving it the value of 'cart'.
6. Note from the programmer: "Big orders get 10% off."
7. If 'total' is more than 10, then:
   a) Change 'total' to 'total' times 0.9.
   b) Display the text "Discount applied!" on the screen.
...
10. Display this on the screen: the text "You owe $[1]", where [1] is filled in with the value of 'total', rounded to 2 decimal places.
```

## Supported languages

| Language   | `--language` name | File extensions      | Example file           |
| ---------- | ----------------- | -------------------- | ---------------------- |
| Bash       | `bash`            | `.sh`, `.bash`       | `examples/backup.sh`   |
| C          | `c`               | `.c`, `.h`           | `examples/bank.c`      |
| C++        | `cpp`             | `.cpp`, `.cc`, `.hpp`| `examples/shapes.cpp`  |
| Go         | `go`              | `.go`                | `examples/weather.go`  |
| Java       | `java`            | `.java`              | `examples/Library.java`|
| JavaScript | `javascript`      | `.js`, `.mjs`, `.jsx`| `examples/cart.js`     |
| PHP        | `php`             | `.php`               | `examples/recipes.php` |
| Python     | `python`          | `.py`                | `examples/inventory.py`|
| Ruby       | `ruby`            | `.rb`                | `examples/playlist.rb` |
| Rust       | `rust`            | `.rs`                | `examples/orders.rs`   |

## How it works

Each language has its own translator in `code_decoder/languages/`, a small rule-based parser that walks the code line by line and turns each construct into an everyday-English sentence. When you don't pass `--language`, the tool detects the language from the file extension, and when reading from a pipe it scores the code against each translator's `signature_patterns` and picks the best match. Every translator feeds its sentences into a shared `Explanation` object, which nests steps under the loops, conditions, and functions they belong to and renders the whole thing as a numbered outline. There is no AI and no network access — it is deterministic pattern matching, so the same code always produces the same explanation.

## Adding a language

1. Create a new module in `code_decoder/languages/` and subclass `Translator` from `code_decoder.core`.
2. Decorate the class with `@register`, then set its `name` (lowercase, used by `--language`), `display_name` (what readers see, e.g. `"Kotlin"`), optional `aliases`, `extensions` (for file-name detection), and `signature_patterns` (regexes used to recognize the language in piped code).
3. Implement `translate(self, code)` — the name matters, it is the abstract method `Translator` requires. Start from `self.new_explanation()` and append steps with `exp.add(depth, sentence)`.

```python
from ..core import Explanation, Translator, register


@register
class KotlinTranslator(Translator):
    name = "kotlin"
    display_name = "Kotlin"
    extensions = (".kt",)
    signature_patterns = (r"^\s*fun\s+\w+\s*\(", r"\bval\s+\w+\s*=")

    def translate(self, code: str) -> Explanation:
        exp = self.new_explanation()
        for line in code.splitlines():
            if line.strip():
                exp.add(0, f"Run this instruction: `{line.strip()}`.")
        return exp
```

That's it — every module in `code_decoder/languages/` is imported automatically on startup, so the new language registers itself. Two things to know before you start: every module is imported at startup, so a module that fails to import takes the whole tool down with it; and `signature_patterns` compete against all the other languages, so make them distinctive and re-check that every file in `examples/` still detects correctly.

## Running the tests

```sh
python3 -m unittest discover -q
```

863 tests should pass in a few seconds. Most of them check one language's
phrasing; `tests/test_invariants.py` additionally throws malformed, truncated
and outright hostile input at every language at once, to make sure the decoder
always answers with something readable and never stalls.
