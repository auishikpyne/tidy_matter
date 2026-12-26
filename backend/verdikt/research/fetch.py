"""Copy the official texts for legal research into research_library.json. Official publishers only.

Run from backend/:
    ~/miniconda3/envs/agent/bin/python -m verdikt.research.fetch

Uses the same strict readers as the strategy library (verdikt/legal/fetch.py): the words are
kept exactly as published, every paragraph gets its exact citation, and anything unexpected
stops the run with an error (nothing is filled in).
"""
import io
import json
import re
import sys
import zipfile
from datetime import date
from pathlib import Path

from verdikt.legal import fetch as reader
from verdikt.legal import sources as pinned

from . import sources

LIBRARY = Path(__file__).with_name("research_library.json")


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _cfr_official(data: bytes, section: str) -> str:
    """The section's whole official text, paragraph after paragraph, for the word-for-word check."""
    import xml.etree.ElementTree as ET
    div = next(d for d in ET.fromstring(data).iter() if d.get("N") == section and d.get("TYPE") == "SECTION")
    return _flat(" ".join(reader._plain(ET.tostring(p, encoding="unicode")) for p in div.iter("P")))


class _Every:
    """'Keep every top-level paragraph' for the eCFR reader."""
    def __contains__(self, _):
        return True


def _usc_section(xml_root, sec_no: str):
    sec = next((el for el in xml_root.iter(f"{reader.USLM}section")
                if el.get("identifier") == f"/us/usc/t8/s{sec_no}"), None)
    if sec is None:
        raise RuntimeError(f"8 U.S.C. {sec_no} not found in the OLRC file")
    return sec


def _usc_roots(xml_root, sec_no: str) -> list[str]:
    """The top-level parts of a U.S. Code section, as reader.parse_usc wants them ('a', 'b', ...).
    Empty for a section that is one paragraph with no numbered parts."""
    return [c.get("identifier").split(f"/s{sec_no}/", 1)[1] for c in _usc_section(xml_root, sec_no)
            if reader._local(c) in reader.LEVELS and c.get("identifier")]


def _usc_whole(xml_root, sec_no: str) -> dict:
    """A section with no numbered parts: one passage, its whole text, cited as the section."""
    sec = _usc_section(xml_root, sec_no)
    credit = sec.find(f"{reader.USLM}sourceCredit")
    m = re.search(r"ch\. 477, title [IVX]+(?:, ch\. \d+)?, §\s*(\d+[A-Z]?)",
                  reader._inline(credit) if credit is not None else "")
    text = reader._render(sec, True)
    if not text:
        raise RuntimeError(f"8 U.S.C. {sec_no}: no text")
    return {"citation": f"8 U.S.C. {sec_no}", "ina": f"INA {m.group(1)}" if m else None, "source": "usc-title8",
            "section": f"8 U.S.C. {sec_no}", "section_heading": reader.tidy(reader._inline(sec.find(f"{reader.USLM}heading"))),
            "num": "", "heading": "", "text": text, "footnotes": [], "read_url": pinned.usc_read_url(sec_no)}


def _cfr_definitions(data: bytes, section: str, title: int) -> list[dict]:
    """A definitions section: a lead-in, then one paragraph per term, each starting with the term in
    italics and no paragraph letter. One passage per term, cited as the section with the term named."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(data)
    div = next((d for d in root.iter() if d.get("N") == section and d.get("TYPE") == "SECTION"), None)
    if div is None:
        raise RuntimeError(f"{title} CFR {section} not found in the eCFR file")
    heading = reader._plain(ET.tostring(div.find("HEAD"), encoding="unicode")).replace(f"§ {section}", "").strip()
    paras = [re.sub(r"^<P[^>]*>|</P>\s*$", "", ET.tostring(p, encoding="unicode").strip()) for p in div.iter("P")]
    lead, terms = paras[0], []
    for para in paras[1:]:
        if re.match(r"<I>[^<]+</I>", para):
            terms.append(para)
        elif re.match(r"\(\d+\) ", para) and terms:   # a numbered part of the definition above it
            terms[-1] += " " + para
        else:
            raise ValueError(f"{title} CFR {section}: not a simple list of definitions; add a reader for it")
    if not terms:
        raise ValueError(f"{title} CFR {section}: no definitions found")
    out = []
    for t in terms:
        term = reader._plain(re.match(r"<I>([^<]+)</I>", t).group(1)).rstrip(".")
        out.append({"citation": f"{title} CFR {section}", "ina": None, "source": f"ecfr-{title}-{section}",
                    "section": f"{title} CFR {section}", "section_heading": heading, "num": "",
                    "heading": f'Definition of "{term}"', "lead_in": reader._plain(lead),
                    "text": reader._plain(t), "footnotes": [], "read_url": pinned.ecfr_read_url(section, "", title)})
    return out


def build() -> dict:
    import xml.etree.ElementTree as ET
    today = date.today().isoformat()
    srcs, passages, official = [], [], {}

    zbytes = reader.download(pinned.USC_TITLE8_ZIP)
    with zipfile.ZipFile(io.BytesIO(zbytes)) as z:
        xml = z.read("usc08.xml")
    root = ET.fromstring(xml)
    srcs.append({"id": "usc-title8", "title": f"United States Code, Title 8 (release point {pinned.USC_RELEASE})",
                 "publisher": "Office of the Law Revision Counsel, U.S. House of Representatives",
                 "version": f"Current through Public Law {pinned.USC_RELEASE}",
                 "download_url": pinned.USC_TITLE8_ZIP, "download_sha256": reader.sha256(zbytes), "copied_on": today})
    for sec_no in sources.USC_SECTIONS:      # in the listed order, so reading order follows the Code
        roots = _usc_roots(root, sec_no)
        official[f"8 U.S.C. {sec_no}"] = _flat(reader._render(_usc_section(root, sec_no), True))
        passages += reader.parse_usc(xml, {sec_no: roots}) if roots else [_usc_whole(root, sec_no)]

    for title, section in sources.CFR_SECTIONS:
        url = pinned.ecfr_xml_url(section, title)
        data = reader.download(url)
        sid = f"ecfr-{title}-{section}"
        official[f"{title} CFR {section}"] = _cfr_official(data, section)
        try:
            found = reader.parse_cfr(data, section, _Every(), title)
        except ValueError as e:
            if "text before the first paragraph" not in str(e):
                raise
            found = _cfr_definitions(data, section, title)     # fails closed itself if it is not one
        if not found:
            raise RuntimeError(f"{title} CFR {section}: no paragraphs read")
        for p in found:
            p["source"] = sid
        srcs.append({"id": sid, "title": f"{title} CFR {section}",
                     "publisher": "eCFR, Office of the Federal Register and Government Publishing Office",
                     "version": f"eCFR as of {pinned.ECFR_DATE}", "download_url": url,
                     "download_sha256": reader.sha256(data), "copied_on": today})
        passages += found

    seen = set()
    for n, p in enumerate(passages):
        key = (p["citation"], p["heading"] if p["heading"].startswith("Definition of") else "")
        if key in seen:
            raise ValueError(f"duplicate citation {key}")
        seen.add(key)
        if not p["text"].strip():
            status = next((w for w in ("Repealed", "Omitted") if p["heading"].startswith(w)), None)
            if not status:
                raise ValueError(f"empty text for {p['citation']}")
            # A repealed or omitted part: the official words say so (and name the repealing law). Shown as they are.
            p["text"], p["heading"] = p["heading"], status
        elif _flat(p["text"]) not in official[p["section"]]:
            # Word for word: every passage must be one unbroken piece of the official text.
            raise ValueError(f"{p['citation']}: text is not word for word from the official file")
        p["position"] = n                          # reading order, for "the passages around it"
        p["sha256"] = reader.sha256(p["text"])
    return {"sources": srcs, "passages": passages}


def main() -> None:
    lib = build()
    LIBRARY.write_text(json.dumps(lib, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(lib['passages'])} passages from {len(lib['sources'])} sources -> {LIBRARY}")


if __name__ == "__main__":
    sys.exit(main())
