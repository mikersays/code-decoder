"""Re-vendor code_decoder/ into docs/assets/py/ and regenerate docs/assets/demos.js.

Required by the CLAUDE.md invariant: any translator or example change must be
mirrored into the Pyodide-loaded copy and the pre-rendered demo translations.
Keeps demos.js's existing shape (per-language label/file/code/english) and only
refreshes `code` and `english` from the live examples/ + translator.

Run it from the repo root after ANY translator or examples/ change:

    python3 tools/build_site.py

tests/test_docs.py fails until you do — that is the invariant, not a nuisance.
"""
import importlib
import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(".").resolve()
SRC = ROOT / "code_decoder"
PY_DIR = ROOT / "docs" / "assets" / "py"
VENDOR = PY_DIR / "code_decoder"
MANIFEST = PY_DIR / "manifest.txt"
DEMOS = ROOT / "docs" / "assets" / "demos.js"

sys.path.insert(0, str(ROOT))
translate = importlib.import_module("code_decoder").translate

# 1. Re-vendor: byte-for-byte copy, no stale files left behind.
if VENDOR.exists():
    shutil.rmtree(VENDOR)
shutil.copytree(SRC, VENDOR, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

# 2. Manifest: every vendored .py path, relative to docs/assets/py, sorted.
paths = sorted(str(p.relative_to(PY_DIR)) for p in VENDOR.rglob("*.py"))
before = MANIFEST.read_text() if MANIFEST.exists() else ""
MANIFEST.write_text("\n".join(paths) + "\n")

# 3. demos.js: same keys/labels/files as before, fresh code + english.
raw = DEMOS.read_text()
payload = raw[raw.index("{"): raw.rstrip().rstrip(";").rindex("}") + 1]
demos = json.loads(payload)["demos"]
for key, entry in demos.items():
    path = ROOT / "examples" / entry["file"]
    code = path.read_text()
    entry["code"] = code
    entry["english"] = translate(code, language=key, filename=str(path))
DEMOS.write_text("window.DEMOS = " + json.dumps({"demos": demos}) + ";\n")

# 4. Verify the vendored copy really is identical.
diff = subprocess.run(
    ["diff", "-r", str(SRC), str(VENDOR)], capture_output=True, text=True
)
status = "identical" if diff.returncode == 0 else "DIFFERS:\n" + diff.stdout

print(f"vendored {len(paths)} files -> {VENDOR} ({status})")
print("manifest.txt " + ("unchanged" if before == MANIFEST.read_text() else "CHANGED"))
print(f"demos.js regenerated for {len(demos)} languages")
