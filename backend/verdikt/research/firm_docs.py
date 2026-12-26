"""Read a firm's own document (PDF, Word or text) into research passages.

The words are kept exactly as the file gives them: nothing is corrected, summarized or guessed.
- PDF: the text layer, page by page. A page with no text layer (a scan) is reported as not
  searchable; there is no OCR, because OCR can misread words.
- Word (.docx): the paragraphs of the document body, in order.
- Text: UTF-8 only; paragraphs are separated by blank lines.
Each passage is cited by the file name and page (PDF) or paragraph numbers (Word, text).
A file that cannot be read gives an error, never an empty document.
"""
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field

CHUNK = 1200          # paragraphs are grouped into passages of about this many characters


class Unreadable(ValueError):
    """The file cannot be read as the type it claims to be. The message is for the lawyer."""


@dataclass
class Reading:
    passages: list[dict]
    pages_without_text: list[int] = field(default_factory=list)


def looks_like(ext: str, head: bytes) -> bool:
    """Does the file really start the way this type of file starts?"""
    if ext == ".pdf":
        return head.startswith(b"%PDF-")
    if ext == ".docx":
        return head.startswith(b"PK\x03\x04")
    if ext == ".txt":
        return b"\x00" not in head
    return False


def _group(paras: list[str]) -> list[tuple[int, int, str]]:
    """Consecutive paragraphs, about CHUNK characters together -> (first, last, text), numbered from 1."""
    out, start, buf = [], 0, []
    for i, p in enumerate(paras):
        if buf and len("\n\n".join(buf + [p])) > CHUNK:
            out.append((start + 1, i, "\n\n".join(buf)))
            start, buf = i, []
        buf.append(p)
    if buf:
        out.append((start + 1, len(paras), "\n\n".join(buf)))
    return out


def _pdf(content: bytes) -> tuple[list[tuple[int, list[str]]], list[int]]:
    import pymupdf
    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception:
        raise Unreadable("This PDF could not be opened. It may be damaged.")
    if doc.needs_pass:
        raise Unreadable("This PDF is password protected. Remove the password and add it again.")
    pages, blank = [], []
    for n, page in enumerate(doc, start=1):
        # Text blocks in reading order; the lines of one block are one paragraph.
        paras = [" ".join(b[4].split()) for b in page.get_text("blocks", sort=True) if b[6] == 0]
        paras = [p for p in paras if p]
        if paras:
            pages.append((n, paras))
        else:
            blank.append(n)
    return pages, blank


def _docx(content: bytes) -> list[str]:
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            body = ET.fromstring(z.read("word/document.xml")).find(f"{W}body")
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise Unreadable("This Word file could not be opened. Save it again as .docx and add it again.")
    paras = []
    for p in body.iter(f"{W}p"):
        text = []
        for el in p.iter():
            if el.tag == f"{W}t":
                text.append(el.text or "")
            elif el.tag == f"{W}tab":
                text.append("\t")
            elif el.tag in (f"{W}br", f"{W}cr"):
                text.append("\n")
        t = "".join(text).strip()
        if t:
            paras.append(t)
    return paras


def _txt(content: bytes) -> list[str]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Unreadable("This text file is not UTF-8. Save it as UTF-8 text and add it again.")
    return [p.strip() for p in re.split(r"\n\s*\n", text.replace("\r\n", "\n")) if p.strip()]


def read(ext: str, content: bytes, file_name: str, title: str) -> Reading:
    def passage(citation: str, text: str, page: int | None) -> dict:
        return {"citation": citation, "section": file_name, "section_heading": title, "heading": "",
                "text": text, "page": page}

    if ext == ".pdf":
        pages, blank = _pdf(content)
        out = [passage(f"{file_name}, page {n}", text, n) for n, paras in pages for _, _, text in _group(paras)]
    else:
        paras = _docx(content) if ext == ".docx" else _txt(content)
        blank = []
        out = [passage(f"{file_name}, paragraph{'s' if a != b else ''} {a}{f'–{b}' if a != b else ''}", text, None)
               for a, b, text in _group(paras)]
    if not out:
        raise Unreadable("No text could be read from this file. If it is a scan, add a version with real text.")
    return Reading(out, blank)
