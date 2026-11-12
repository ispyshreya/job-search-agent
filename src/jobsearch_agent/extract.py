"""Extract plain text from resumes, LinkedIn exports and job descriptions.

.txt/.md/.html/.docx/.csv work with the standard library. PDFs need the optional
`pypdf` package; without it, Claude should read the PDF directly with its Read tool.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

from .jobs import strip_html


def _docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml").decode("utf-8", errors="ignore")
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab/>", "\t", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    return "\n".join(ln.strip() for ln in text.splitlines() if ln.strip())


def _pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader  # optional dependency
    except ImportError as e:
        raise RuntimeError("PDF extraction needs `pip install pypdf`; or have Claude read the PDF directly.") from e
    return "\n".join((p.extract_text() or "") for p in PdfReader(str(path)).pages)


def extract_text(path: str | Path) -> str:
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix == ".docx":
        return _docx(p)
    if suffix == ".pdf":
        return _pdf(p)
    raw = p.read_text(encoding="utf-8", errors="ignore")
    if suffix in (".html", ".htm"):
        return strip_html(raw)
    return raw


SECTION_HINTS = {
    "experience": r"(work |professional )?experience|employment( history)?|career history",
    "education": r"education|academic",
    "skills": r"skills|technical skills|core competencies|competencies",
    "certifications": r"certifications?|licen[cs]es?|credentials",
    "summary": r"summary|profile|objective|about",
}


def sections(text: str) -> dict[str, str]:
    """Rough split of a resume into sections by common headings (helps the interview skip known items)."""
    found, current, buf = {}, "header", []
    for line in text.splitlines():
        stripped = line.strip().rstrip(":")
        hit = None
        if 0 < len(stripped) <= 40:
            for name, rx in SECTION_HINTS.items():
                if re.fullmatch(rx, stripped, re.I):
                    hit = name
                    break
        if hit:
            found[current] = "\n".join(buf).strip()
            current, buf = hit, []
        else:
            buf.append(line)
    found[current] = "\n".join(buf).strip()
    return {k: v for k, v in found.items() if v}


def contact_hints(text: str) -> dict:
    email = re.search(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)
    phone = re.search(r"(\+?\(?\d[\d\s().-]{8,}\d)", text)
    linkedin = re.search(r"(https?://)?(www\.)?linkedin\.com/in/[\w-]+/?", text, re.I)
    return {"email": email.group(0) if email else None, "phone": phone.group(0).strip() if phone else None,
            "linkedin": linkedin.group(0) if linkedin else None}
