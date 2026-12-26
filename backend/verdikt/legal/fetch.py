"""Copy official legal text into the source library (library.json).

Run from backend/:
    ~/miniconda3/envs/agent/bin/python -m verdikt.legal.fetch

What it does, for each section in sources.py:
  1. downloads the official file, and records its address and sha256;
  2. splits it into paragraphs, each with its exact citation, for example
     "8 CFR 204.2(a)(1)(i)(A)" or "8 U.S.C. 1154(a)(2)(A)" (= "INA 204(a)(2)(A)");
  3. keeps the words exactly as published (only spacing is tidied).

Nothing is written from memory: if the file cannot be read or a paragraph
number does not fit the expected pattern, it stops with an error (fail closed).
"""
import gzip
import hashlib
import html
import io
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from pathlib import Path

from . import sources

LIBRARY = Path(__file__).with_name("library.json")
USLM = "{http://xml.house.gov/schemas/uslm/1.0}"
LEVELS = {"subsection", "paragraph", "subparagraph", "clause", "subclause", "item", "subitem", "subsubitem"}
SKIP = {"note", "notes", "sourceCredit", "footnote", "toc"}


def sha256(data: bytes | str) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def tidy(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "legal-source-library/1.0", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=120) as r:
        if r.status != 200:
            raise RuntimeError(f"{url}: HTTP {r.status}")
        data = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            data = gzip.decompress(data)
    return data


# ---------- U.S. Code (USLM XML from the OLRC) ----------

def _local(el) -> str:
    return el.tag.replace(USLM, "")


def _inline(el) -> str:
    """Words inside an element, without footnote markers or editorial notes."""
    out = [el.text or ""]
    for c in el:
        tag = _local(c)
        if tag in SKIP or (tag == "ref" and c.get("class") == "footnoteRef"):
            out.append(c.tail or "")
            continue
        out.append(_inline(c))
        out.append(c.tail or "")
    if _local(el) == "p":
        out.append(" ")
    return "".join(out)


def _render(el, top: bool) -> str:
    """Full text of a provision and everything under it. top=True leaves out its own number and heading."""
    parts = []
    for c in el:
        tag = _local(c)
        if tag in SKIP:
            continue
        if tag in ("num", "heading"):
            if not top:
                parts += [_inline(c), " "]
        elif tag in LEVELS:
            parts += [" ", _render(c, False), " "]
        else:
            parts.append(_inline(c))
    return tidy("".join(parts))


def _usc_citation(identifier: str) -> tuple[str, str]:
    """'/us/usc/t8/s1153/a/2/A' -> ('1153', '(a)(2)(A)')."""
    m = re.fullmatch(r"/us/usc/t8/s(\d+[a-z]?)((?:/[A-Za-z0-9]+)*)", identifier)
    if not m:
        raise ValueError(f"unexpected identifier {identifier}")
    tail = "".join(f"({p})" for p in m.group(2).split("/") if p)
    return m.group(1), tail


def parse_usc(xml: bytes, wanted: dict) -> list[dict]:
    root = ET.fromstring(xml)
    footnotes = {el.get("id"): tidy(re.sub(r"^\s*\d+\s*", "", "".join(el.itertext())))
                 for el in root.iter() if _local(el) in ("footnote", "note") and el.get("type", "footnote") == "footnote"
                 and el.get("id")}
    passages, seen = [], set()
    for sec_no, roots in wanted.items():
        sec = next((el for el in root.iter(f"{USLM}section") if el.get("identifier") == f"/us/usc/t8/s{sec_no}"), None)
        if sec is None:
            raise RuntimeError(f"8 U.S.C. {sec_no} not found in the OLRC file")
        credit = sec.find(f"{USLM}sourceCredit")
        m = re.search(r"ch\. 477, title [IVX]+(?:, ch\. \d+)?, §\s*(\d+[A-Z]?)", _inline(credit) if credit is not None else "")
        ina = m.group(1) if m else None   # the INA section number, as the official source note states it
        sec_heading = tidy(_inline(sec.find(f"{USLM}heading")))
        for r in roots:
            ident = f"/us/usc/t8/s{sec_no}/{r}"
            top = next((el for el in sec.iter() if el.get("identifier") == ident), None)
            if top is None:
                raise RuntimeError(f"{ident} not found")
            for el in top.iter():
                if _local(el) not in LEVELS or not el.get("identifier"):
                    continue
                _, tail = _usc_citation(el.get("identifier"))
                cite = f"8 U.S.C. {sec_no}{tail}"
                if cite in seen:   # the official text numbers two subclauses the same; its footnote says so
                    cite, tail = cite + " (second)", tail + " (second)"
                seen.add(cite)
                num, head = el.find(f"{USLM}num"), el.find(f"{USLM}heading")
                text = _render(el, True)
                own = [el] + [c for c in el if _local(c) in ("num", "heading", "chapeau", "content", "continuation")]
                refs = [r.get("idref") for o in own for r in (o.iter(f"{USLM}ref") if o is not el else [])
                        if r.get("class") == "footnoteRef"]
                passages.append({
                    "citation": cite,
                    "ina": f"INA {ina}{tail}" if ina else None,
                    "source": "usc-title8",
                    "section": f"8 U.S.C. {sec_no}",
                    "section_heading": sec_heading,
                    "num": tidy(_inline(num)) if num is not None else "",
                    "heading": tidy(_inline(head)) if head is not None else "",
                    "text": text,
                    "footnotes": [footnotes[i] for i in refs if i in footnotes],
                    "read_url": sources.usc_read_url(sec_no),
                })
    return passages


# ---------- Code of Federal Regulations (eCFR XML) ----------

MARK = re.compile(r"\((<I>)?([a-z]{1,5}|\d{1,2}|[A-Z])(</I>)?\)")
HEAD = re.compile(r"\s*<I>(.*?)</I>", re.S)
ROMAN = re.compile(r"(?=[ivxl]+$)l?x{0,3}(ix|iv|v?i{0,3})$")


def _plain(markup: str) -> str:
    return tidy(html.unescape(re.sub(r"<[^>]+>", "", markup)))


def _roman(tok: str) -> int:
    vals = {"i": 1, "v": 5, "x": 10, "l": 50}
    n = 0
    for a, b in zip(tok, tok[1:] + " "):
        n += -vals[a] if vals.get(b, 0) > vals[a] else vals[a]
    return n


def _end(tok: str) -> str:
    """A reserved range "(c)-(e)" is kept as the token "c)-(e"; the list continues after its last number."""
    return tok.rsplit(")-(", 1)[-1]


def _level(kind: str, tok: str, path: list, next_tok: str | None = None) -> int:
    """1 (a)  2 (1)  3 (i)  4 (A)  5 (1 in italics).

    "(i)", "(v)", "(x)" can be a letter or a roman numeral. It is roman when it continues the roman
    list in progress ((iv) then (v)) or starts one under a (1)-level paragraph; it is a letter when it
    is the letter after the current one ((h) then (i)). When both fit, the next paragraph decides,
    as a reader would: (ii) or (A) next means roman, (1) next means letter. Otherwise: error."""
    if kind == "italic" and tok.isdigit():
        return 5
    if tok.isdigit():
        return 2
    if tok.isupper():
        return 4
    roman = False
    if ROMAN.match(tok) and len(path) >= 2:
        last3 = next((_end(t) for lv, t in reversed(path) if lv == 3), None)
        roman = (tok == "i" and path[-1][0] >= 2) or (last3 is not None and _roman(tok) == _roman(last3) + 1)
    letter = False
    if len(tok) == 1:
        last1 = next((_end(t) for lv, t in path if lv == 1), None)
        letter = last1 is None or ord(tok) == ord(last1) + 1
    if roman and letter:
        if next_tok is None:
            raise ValueError(f"cannot tell if ({tok}) is a letter or a roman numeral")
        if next_tok == "ii" or next_tok.isupper():
            return 3
        if next_tok.isdigit():
            return 1
        raise ValueError(f"cannot tell if ({tok}) is a letter or a roman numeral (next is ({next_tok}))")
    if roman:
        return 3
    if letter:
        return 1
    raise ValueError(f"cannot place paragraph ({tok})")


def _segments(p_markup: str):
    """Split one <P> into (kind, token, heading, markup) pieces: '(a) <I>X</I>—(1) <I>Y.</I> text' gives two."""
    pos, out = 0, []
    while True:
        m = MARK.match(p_markup, pos)
        if not m:
            if not out:
                return [(None, None, "", p_markup)]   # a paragraph without its own number
            break
        kind = "italic" if m.group(1) else "plain"
        h = HEAD.match(p_markup, m.end())
        nxt = None
        if h:
            after = re.match(r"[\s—.]*", p_markup[h.end():]).end() + h.end()
            nxt = MARK.match(p_markup, after)
        else:
            nxt = MARK.match(p_markup, m.end())    # stacked numbers with no words between: "(1)(i)(A) In any case"
        if nxt:
            out.append((kind, m.group(2), _plain(h.group(1)) if h else "", p_markup[m.start():nxt.start()]))
            pos = nxt.start()
            continue
        out.append((kind, m.group(2), _plain(h.group(1)) if h else "", p_markup[m.start():]))
        break
    return out


def parse_cfr(xml: bytes, section: str, roots, title: int = 8, on: str = sources.ECFR_DATE) -> list[dict]:
    """roots: the top-level paragraph letters to keep (anything with `in`)."""
    root = ET.fromstring(xml)
    div = next((d for d in root.iter() if d.get("N") == section and d.get("TYPE") == "SECTION"), None)
    if div is None:
        raise RuntimeError(f"{title} CFR {section} not found in the eCFR file")
    sec_heading = _plain(ET.tostring(div.find("HEAD"), encoding="unicode")).replace(f"§ {section}", "").strip()
    nodes, path = [], []          # path: [(level, token)]
    segs, glue = [], []           # glue: " " before a piece that starts a new <P>, "" inside one <P>
    for p in div.iter("P"):
        markup = ET.tostring(p, encoding="unicode")
        markup = re.sub(r"^<P[^>]*>|</P>\s*$", "", markup.strip())
        parts = _segments(markup)
        segs += parts
        glue += [" "] + [" " if prev[3] != prev[3].rstrip() else "" for prev in parts[:-1]]   # as published
    numbered = [i for i, sg in enumerate(segs) if sg[1] is not None]
    following = {a: segs[b][1] for a, b in zip(numbered, numbered[1:])}   # the next paragraph number
    for i, (kind, tok, heading, seg) in enumerate(segs):
        if tok is None:
            if not nodes:
                raise ValueError(f"{title} CFR {section}: text before the first paragraph")
            nodes[-1]["own"] += " " + _plain(seg)
            nodes[-1]["seg"] += " " + _plain(seg)     # parents include it too
            continue
        lv = _level(kind, tok, path, following.get(i))
        rng = re.match(r"\((\w+)\)-\((\w+)\)", _plain(seg))      # "(c)-(e) [Reserved]."
        if rng:
            if (lv, len(rng.group(2))) != (1, 1) or not rng.group(1) < rng.group(2):
                raise ValueError(f"{title} CFR {section}: unexpected range {rng.group(0)}")
            tok = f"{rng.group(1)})-({rng.group(2)}"
        while path and path[-1][0] >= lv:
            path.pop()
        if (path and lv > path[-1][0] + 1) or (not path and lv != 1):
            raise ValueError(f"{title} CFR {section}: paragraph ({tok}) skips a level after {path}")
        path.append((lv, tok))
        body = _plain(seg)
        num = f"({tok})"
        own = body[len(num):].strip() if body.startswith(num) else body
        if heading and own.startswith(heading):
            own = own[len(heading):]
        nodes.append({"path": [t for _, t in path], "num": num, "heading": heading.rstrip(".—"),
                      "own": own.lstrip("—. ").strip(), "seg": body, "glue": glue[i]})
    passages = []
    for j, n in enumerate(nodes):
        if n["path"][0] not in roots:
            continue
        below = [m["glue"] + m["seg"] for m in nodes[j + 1:] if m["path"][:len(n["path"])] == n["path"]]
        tail = "".join(f"({t})" for t in n["path"])
        passages.append({
            "citation": f"{title} CFR {section}{tail}",
            "ina": None,
            "source": f"ecfr-{section}",
            "section": f"{title} CFR {section}",
            "section_heading": sec_heading,
            "num": n["num"],
            "heading": n["heading"],
            "text": tidy(n["own"] + "".join(below)),
            "footnotes": [],
            "read_url": sources.ecfr_read_url(section, tail, title, on),
        })
    return passages


# ---------- build ----------

def build() -> dict:
    today = date.today().isoformat()
    srcs, passages = [], []

    zbytes = download(sources.USC_TITLE8_ZIP)
    with zipfile.ZipFile(io.BytesIO(zbytes)) as z:
        xml = z.read("usc08.xml")
    srcs.append({"id": "usc-title8", "title": f"United States Code, Title 8 (release point {sources.USC_RELEASE})",
                 "publisher": "Office of the Law Revision Counsel, U.S. House of Representatives",
                 "version": f"Current through Public Law {sources.USC_RELEASE}",
                 "download_url": sources.USC_TITLE8_ZIP, "download_sha256": sha256(zbytes), "copied_on": today,
                 "read_note": "The reading link opens GovInfo's latest annual edition, which can be older than this copy."})
    passages += parse_usc(xml, sources.USC_SECTIONS)

    for section, roots in sources.CFR_SECTIONS.items():
        url = sources.ecfr_xml_url(section)
        data = download(url)
        srcs.append({"id": f"ecfr-{section}", "title": f"8 CFR {section}",
                     "publisher": "eCFR, Office of the Federal Register and Government Publishing Office",
                     "version": f"eCFR as of {sources.ECFR_DATE}",
                     "download_url": url, "download_sha256": sha256(data), "copied_on": today, "read_note": ""})
        passages += parse_cfr(data, section, roots)

    seen = set()
    for p in passages:
        if p["citation"] in seen:
            raise ValueError(f"duplicate citation {p['citation']}")
        seen.add(p["citation"])
        if not p["text"]:
            raise ValueError(f"empty text for {p['citation']}")
        p["sha256"] = sha256(p["text"])
    return {"sources": srcs, "passages": passages}


def main() -> None:
    lib = build()
    LIBRARY.write_text(json.dumps(lib, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(lib['passages'])} passages from {len(lib['sources'])} sources -> {LIBRARY}")


if __name__ == "__main__":
    sys.exit(main())
