"""Which official legal texts the source library copies, and from where.

Only official publishers:
  - U.S. Code (the Immigration and Nationality Act as codified in Title 8):
    Office of the Law Revision Counsel (OLRC), U.S. House of Representatives,
    release point files (USLM XML).
  - Code of Federal Regulations, Title 8: eCFR, published by the Office of the
    Federal Register / Government Publishing Office.

Each entry names a section and the parts of it we keep ("roots"). Every
paragraph under a root becomes one passage with its exact citation.

To update the library: change the pinned version below, run
    ~/miniconda3/envs/agent/bin/python -m verdikt.legal.fetch   (from backend/)
and review the diff. A rule whose passages changed must be reviewed again.
"""

# OLRC release point: the Code as of Public Law 119-142.
USC_RELEASE = "119-142"
USC_TITLE8_ZIP = f"https://uscode.house.gov/download/releasepoints/us/pl/{USC_RELEASE.replace('-', '/')}/xml_usc08@{USC_RELEASE}.zip"

# eCFR point-in-time date (Title 8 was up to date as of this day when copied).
ECFR_DATE = "2026-11-19"

USC_SECTIONS = {
    # section number in Title 8 -> paragraph identifiers to keep (all paragraphs below each are kept too)
    "1101": ["b/1"],                 # definition of "child"
    "1153": ["a/2", "d", "h/1"],     # F2A category; children who come along; child age rule
    "1154": ["a/1/B/i", "a/2/A", "c", "g"],  # who may file; 5-year rule; marriage fraud bar; marriage during proceedings
    "1182": ["a/2/A", "a/6/C/i", "a/9/A", "a/9/B"],  # grounds that can stop a visa: crimes, misrepresentation, removal, unlawful presence
}

CFR_SECTIONS = {
    # "part.section" -> top-level paragraph letters to keep
    "204.1": ["a", "f", "g"],        # which form to file; supporting documents and translations; proof of status
    "204.2": ["a"],                  # petition for a spouse
}


def ecfr_xml_url(section: str, title: int = 8, on: str = ECFR_DATE) -> str:
    part = section.split(".")[0]
    return f"https://www.ecfr.gov/api/versioner/v1/full/{on}/title-{title}.xml?part={part}&section={section}"


def ecfr_read_url(section: str, citation_tail: str = "", title: int = 8, on: str = ECFR_DATE) -> str:
    anchor = f"#p-{section}{citation_tail}" if citation_tail else ""
    return f"https://www.ecfr.gov/on/{on}/title-{title}/section-{section}{anchor}"


def usc_read_url(section: str) -> str:
    return f"https://www.govinfo.gov/link/uscode/8/{section}?year=mostrecent&link-type=html"
