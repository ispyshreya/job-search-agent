"""No personal data from the system this project was generalized from may appear in the repository.

The forbidden terms are stored only as truncated SHA-256 fingerprints, so this
test doesn't itself leak them. Every text file is split into lowercase word
n-grams (1-5 words), and each n-gram is hashed and compared.
"""
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FINGERPRINTS = {
    "4ae6af4d07e4656f", "9063d4da67d4a930", "04c4866b2df0b867", "bd4a5d290eec4131", "71717cdb16be6b6b",
    "588689d0b0be56f9", "8c6bcd5f69a17744", "aed6be4b8fd0df11", "900fc3ec8970b44c", "827530c96eab4005",
    "bcb5bb964cf43146", "f15d2b1e1a487d65", "a8fe3f412d8f19be",
}
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "build", "dist", ".venv", "venv"}
TEXT_EXT = {".py", ".md", ".yaml", ".yml", ".json", ".toml", ".txt", ".tmpl", ".cfg", ".csv", ""}


def _files():
    for p in ROOT.rglob("*"):
        if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS) and p.suffix.lower() in TEXT_EXT:
            yield p


def _hits(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    found = set()
    for n in range(1, 6):
        for i in range(len(words) - n + 1):
            h = hashlib.sha256(" ".join(words[i:i + n]).encode()).hexdigest()[:16]
            if h in FINGERPRINTS:
                found.add(" ".join(words[i:i + n]))
    return found


def test_repository_contains_no_personal_data():
    leaks = {}
    for f in _files():
        hits = _hits(f.read_text(encoding="utf-8", errors="ignore"))
        if hits:
            leaks[str(f.relative_to(ROOT))] = len(hits)  # don't echo the terms themselves
    assert not leaks, f"personal data fingerprints found in: {leaks}"


def test_fingerprint_matcher_works():
    # sanity check with a known non-sensitive phrase
    probe = hashlib.sha256(b"hello world").hexdigest()[:16]
    FINGERPRINTS.add(probe)
    try:
        assert _hits("Hello, World!") == {"hello world"}
    finally:
        FINGERPRINTS.discard(probe)
