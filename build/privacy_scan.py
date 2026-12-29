"""Check a folder or zip for personal or client data before it is shared.

    python build/privacy_scan.py PATH [PATH ...] [--words FILE]

Fails (exit 1) on:
- words from a private list (one per line, # for a note): --words FILE, or the PRIVACY_WORDS file
  path in the environment. Keep that list OUTSIDE the repo, e.g. in data\\. Words of up to 5
  letters only count as whole words, so a short name doesn't match inside other words.
- Windows user-folder paths, e-mail addresses not at example.*, phone
  numbers outside 555-01xx, dollar amounts in project or library files
- project data that shouldn't ship: project.yaml outside app/defaults, library.yaml,
  settings.json, PDFs, photos, Word files.
"""
import argparse
import os
import re
import sys
import zipfile
from pathlib import Path

TEXT_EXT = {".py", ".md", ".txt", ".yaml", ".yml", ".json", ".toml", ".bat", ".cfg", ".ini"}
DATA_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".heic", ".heif", ".docx", ".doc", ".xlsx"}
SKIP_DIRS = ("python/", ".git/", "__pycache__/", ".pytest_cache/")
RULES = [
    ("Windows user folder", re.compile(r"[A-Za-z]:\\+Users\\+(?!Public\b)[^\\\s\"']+", re.I)),
    ("e-mail address", re.compile(r"\b[\w.+-]+@(?!example\.)[\w-]+(\.[\w-]+)+\b")),
    ("phone number", re.compile(r"\(?\b\d{3}\)?[-. ]\d{3}[-.]\d{4}\b")),
]
PROJECT = "cdeboda/rfp-packet-builder"  # this project's address on GitHub, which updates.py needs
PRICE = re.compile(r"\$\s?\d[\d,]*(\.\d\d)?")


def entries(path: Path):
    """(name, bytes) for every file in a folder or zip."""
    if path.is_file() and path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                if not n.endswith("/"):
                    yield n, z.read(n)
    elif path.is_dir():
        for f in path.rglob("*"):
            if f.is_file():
                yield f.relative_to(path).as_posix(), f.read_bytes()


def word_pattern(word: str) -> re.Pattern:
    rx = re.escape(word)
    return re.compile(rf"(?<![a-z0-9]){rx}(?![a-z0-9])" if len(word) < 6 else rx, re.I)


def scan(path: Path, words: list[str]) -> list[str]:
    bad = []
    patterns = [(w, word_pattern(w)) for w in words]
    for name, data in entries(path):
        low = "/" + name.lower()
        if any("/" + d in low for d in SKIP_DIRS):
            continue
        ext = Path(name).suffix.lower()
        base = Path(name).name.lower()
        if ext in DATA_EXT and "/app/defaults/" not in low:
            bad.append(f"{name}: data file ({ext})")
            continue
        if base in ("library.yaml", "settings.json") or (
                base == "project.yaml" and "/app/defaults/" not in low):
            bad.append(f"{name}: personal project/settings file")
            continue
        if ext not in TEXT_EXT:
            continue
        text = data.decode("utf-8", "ignore").replace(PROJECT, "")
        for w, rx in patterns:
            if rx.search(text) or rx.search(name):
                bad.append(f"{name}: private word '{w}'")
        for label, rx in RULES:
            for m in rx.finditer(text):
                if label == "phone number" and re.search(r"555[-. ]01\d\d$", m.group()):
                    continue
                bad.append(f"{name}: {label} '{m.group()}'")
        if ext in (".yaml", ".yml") and PRICE.search(text):
            bad.append(f"{name}: dollar amount")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--words", default=os.environ.get("PRIVACY_WORDS"))
    args = ap.parse_args()
    words = []
    if args.words:
        if not Path(args.words).exists():  # never pass quietly without the list that was asked for
            print(f"Privacy scan: no private word list at {args.words}")
            return 1
        words = [w.strip() for w in Path(args.words).read_text("utf-8-sig").splitlines()
                 if w.strip() and not w.startswith("#")]
    problems = [f"{p}: {b}" for p in args.paths for b in scan(Path(p), words)]
    for line in problems:
        print("PRIVACY:", line)
    print(f"Privacy scan: {len(problems)} problem(s) in {len(args.paths)} item(s)"
          + ("" if words else " (no private word list given)"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
