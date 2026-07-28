/* Code Decoder site: hero line-linking, language gallery, in-browser playground. */
(function () {
  "use strict";

  /* ---------- hero: hover-linked code ⇄ English ----------
     Each code line maps 1:1 to one translated step (same index). */

  var HERO = [
    {
      code: '<span class="c-kw">def</span> apply_discount(cart, code):',
      depth: 0, marker: "1.",
      english: "Define a set of instructions called 'apply_discount'. To use it, you give it 'cart' and 'code'. Here is what it does:"
    },
    {
      code: '    <span class="c-comment"># Members get 10% off</span>',
      depth: 1, marker: "a)",
      english: 'Note from the programmer: "Members get 10% off"'
    },
    {
      code: "    total = 0",
      depth: 1, marker: "b)",
      english: "Create a value called 'total' and set it to 0."
    },
    {
      code: '    <span class="c-kw">for</span> item <span class="c-kw">in</span> cart:',
      depth: 1, marker: "c)",
      english: "Go through the items in 'cart' one at a time; call each one 'item' and do the following:"
    },
    {
      code: "        total += item.price",
      depth: 2, marker: "–",
      english: "Increase 'total' by the 'price' belonging to 'item'."
    },
    {
      code: '    <span class="c-kw">if</span> code == <span class="c-str">"MEMBER10"</span>:',
      depth: 1, marker: "d)",
      english: "If 'code' is equal to the text \"MEMBER10\", then:"
    },
    {
      code: "        total = total * 0.9",
      depth: 2, marker: "–",
      english: "Change 'total' so it is now 'total' times 0.9."
    },
    {
      code: '    <span class="c-kw">return</span> total',
      depth: 1, marker: "e)",
      english: "Hand back 'total' as the answer."
    }
  ];

  var codeList = document.getElementById("hero-code");
  var engList = document.getElementById("hero-english");

  HERO.forEach(function (pair, i) {
    var c = document.createElement("li");
    var codeSpan = document.createElement("span");
    codeSpan.className = "code-text";
    codeSpan.innerHTML = pair.code;
    c.appendChild(codeSpan);
    c.dataset.i = i;
    c.tabIndex = 0;
    codeList.appendChild(c);

    var e = document.createElement("li");
    e.dataset.i = i;
    e.dataset.depth = pair.depth;
    e.style.setProperty("--i", i);
    e.tabIndex = 0;
    var m = document.createElement("span");
    m.className = "marker";
    m.textContent = pair.marker;
    e.appendChild(m);
    e.appendChild(document.createTextNode(pair.english));
    engList.appendChild(e);
  });

  function setLinked(i, on) {
    document.querySelectorAll('#hero-decoder li[data-i="' + i + '"]').forEach(function (el) {
      el.classList.toggle("is-linked", on);
    });
  }

  ["mouseover", "focusin"].forEach(function (evt) {
    document.getElementById("hero-decoder").addEventListener(evt, function (ev) {
      var li = ev.target.closest("li[data-i]");
      if (li) setLinked(li.dataset.i, true);
    });
  });
  ["mouseout", "focusout"].forEach(function (evt) {
    document.getElementById("hero-decoder").addEventListener(evt, function (ev) {
      var li = ev.target.closest("li[data-i]");
      if (li) setLinked(li.dataset.i, false);
    });
  });

  /* ---------- gallery tabs ---------- */

  var ORDER = ["python", "javascript", "java", "c", "cpp", "go", "ruby", "bash", "rust", "php"];
  var tabs = document.getElementById("tabs");

  var panel = document.getElementById("gallery-panel");

  function showDemo(name, moveFocus) {
    var d = window.DEMOS.demos[name];
    document.getElementById("gallery-file").textContent = d.file;
    document.getElementById("gallery-code").textContent = d.code;
    document.getElementById("gallery-english").textContent = d.english;
    tabs.querySelectorAll(".tab").forEach(function (t) {
      var selected = t.dataset.name === name;
      t.setAttribute("aria-selected", selected ? "true" : "false");
      // Roving tabindex: only the selected tab is in the tab order, and the
      // arrow keys move between them — the pattern role="tab" promises.
      t.tabIndex = selected ? 0 : -1;
      if (selected) {
        panel.setAttribute("aria-labelledby", t.id);
        if (moveFocus) t.focus();
      }
    });
  }

  ORDER.forEach(function (name) {
    var b = document.createElement("button");
    b.className = "tab";
    b.id = "tab-" + name;
    b.dataset.name = name;
    b.type = "button";
    b.setAttribute("role", "tab");
    b.setAttribute("aria-controls", "gallery-panel");
    b.textContent = window.DEMOS.demos[name].label;
    b.addEventListener("click", function () { showDemo(name); });
    tabs.appendChild(b);
  });

  tabs.addEventListener("keydown", function (e) {
    var step = { ArrowRight: 1, ArrowLeft: -1, Home: "first", End: "last" }[e.key];
    if (!step) return;
    e.preventDefault();
    var at = ORDER.indexOf(document.activeElement.dataset.name);
    if (at === -1) at = 0;
    var next =
      step === "first" ? 0 :
      step === "last" ? ORDER.length - 1 :
      (at + step + ORDER.length) % ORDER.length;
    showDemo(ORDER[next], true);
  });

  showDemo("python");

  /* ---------- playground (Pyodide, loaded on demand) ---------- */

  var bootBtn = document.getElementById("boot-btn");
  var playUI = document.getElementById("play-ui");
  var playBoot = document.getElementById("play-boot");
  var statusEl = document.getElementById("play-status");
  var outputEl = document.getElementById("play-output");
  var decodeFn = null;

  var SAMPLE = [
    "package main",
    "",
    'import "fmt"',
    "",
    "func main() {",
    "    price := 40",
    "    if price > 25 {",
    '        fmt.Println("That is expensive!")',
    "    }",
    "}"
  ].join("\n");

  function setStatus(msg) { statusEl.textContent = msg; }

  bootBtn.addEventListener("click", function () {
    bootBtn.disabled = true;
    bootBtn.textContent = "Starting…";
    var s = document.createElement("script");
    s.src = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/pyodide.js";
    s.onload = boot;
    s.onerror = function () {
      bootBtn.disabled = false;
      bootBtn.textContent = "Start the decoder";
      alert("Couldn't download the Python runtime. Check your connection and try again.");
    };
    document.head.appendChild(s);
  });

  function boot() {
    loadPyodide({ indexURL: "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/" })
      .then(function (py) {
        return fetch("assets/py/manifest.txt")
          .then(function (r) { return r.text(); })
          .then(function (manifest) {
            var files = manifest.trim().split("\n");
            return Promise.all(
              files.map(function (f) {
                return fetch("assets/py/" + f).then(function (r) { return r.text(); })
                  .then(function (text) { return { path: f, text: text }; });
              })
            );
          })
          .then(function (files) {
            py.FS.mkdirTree("/app/code_decoder/languages");
            files.forEach(function (f) { py.FS.writeFile("/app/" + f.path, f.text); });
            py.runPython(
              "import sys\n" +
              "sys.path.insert(0, '/app')\n" +
              "import code_decoder\n" +
              "def _decode(src, lang):\n" +
              "    try:\n" +
              "        return code_decoder.translate(src, language=lang or None)\n" +
              "    except code_decoder.UnknownLanguageError as e:\n" +
              "        return 'ERR:' + str(e)\n" +
              "    except Exception as e:\n" +
              "        return 'ERR:' + type(e).__name__ + ': ' + str(e)\n"
            );
            decodeFn = py.globals.get("_decode");
            playBoot.hidden = true;
            playUI.hidden = false;
            document.getElementById("play-input").value = SAMPLE;
            setStatus("Ready — this Go sample is yours to edit.");
          });
      })
      .catch(function (err) {
        bootBtn.disabled = false;
        bootBtn.textContent = "Start the decoder";
        alert("The Python runtime failed to start: " + err);
      });
  }

  document.getElementById("play-btn").addEventListener("click", function () {
    if (!decodeFn) return;
    var src = document.getElementById("play-input").value;
    var lang = document.getElementById("play-lang").value;
    if (!src.trim()) {
      outputEl.textContent = "Paste some code on the left, then press Decode.";
      return;
    }
    var result;
    try {
      result = decodeFn(src, lang);
    } catch (err) {
      // The decoder is not supposed to fail, but a silent Decode button would
      // be the worst way to find out that it did.
      outputEl.textContent =
        "Something went wrong reading that code. Try a smaller piece of it.\n\n" + err;
      setStatus("");
      return;
    }
    if (result.indexOf("ERR:") === 0) {
      outputEl.textContent = result.slice(4) + "\n\nPick a language from the menu and try again.";
      setStatus("");
    } else {
      outputEl.textContent = result;
      setStatus(lang ? "" : "Language detected automatically.");
    }
  });
})();
