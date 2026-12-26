"""Machine-readable zone (ICAO 9303) checks, in code.

The MRZ carries check digits, so a misread line almost always fails them.
When the lines pass and agree with the printed details, two independent
readings agree: that is what earns a field "high" confidence.
"""
import re
from datetime import date

_VALUES = {**{str(i): i for i in range(10)}, **{chr(65 + i): 10 + i for i in range(26)}, "<": 0}


def check_digit(s: str) -> str:
    return str(sum(_VALUES.get(c, 0) * w for c, w in zip(s, [7, 3, 1] * 30)) % 10)


def clean(line: str | None) -> str:
    """Uppercase, no spaces; common lookalikes of the filler '<' fixed."""
    if not line:
        return ""
    s = re.sub(r"\s+", "", line.upper()).replace("«", "<<").replace("‹", "<").replace("＜", "<")
    return s


def _mrz_date(yymmdd: str, future: bool) -> date | None:
    try:
        yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:6])
    except ValueError:
        return None
    # Expiry dates are in this century; birth dates are in the past.
    century = 2000 if future or yy <= date.today().year % 100 else 1900
    try:
        return date(century + yy, mm, dd)
    except ValueError:
        return None


def _names(field: str) -> tuple[str, str]:
    surname, _, rest = field.partition("<<")
    given = rest.split("<<")[0]  # the given names end at the filler
    return surname.replace("<", " ").strip(), given.replace("<", " ").strip()


def lines_from_text(text: str, length: int) -> list[str]:
    """Candidate MRZ lines of the given length in OCR text."""
    out = []
    for raw in text.splitlines():
        s = clean(raw)
        if s.count("<") >= 3 and abs(len(s) - length) <= 1:
            out.append(s[:length] if len(s) > length else s)
    return out


def parse_passport(line1: str | None, line2: str | None) -> dict | None:
    """Return the MRZ data with check results, or None if the lines are not a TD3 MRZ."""
    l1, l2 = clean(line1), clean(line2)
    if len(l1) != 44 or len(l2) != 44 or not l1.startswith("P"):
        return None
    number, dob, expiry = l2[0:9], l2[13:19], l2[21:27]
    checks_ok = (
        check_digit(number) == l2[9]
        and check_digit(dob) == l2[19]
        and check_digit(expiry) == l2[27]
        and check_digit(l2[0:10] + l2[13:20] + l2[21:43]) == l2[43]
    )
    surname, given = _names(l1[5:])
    return {
        "checks_ok": checks_ok,
        "passport_number": number.replace("<", ""),
        "nationality": l2[10:13],
        "date_of_birth": _mrz_date(dob, future=False),
        "sex": l2[20],
        "date_of_expiry": _mrz_date(expiry, future=True),
        "surname": surname,
        "given_names": given,
    }


def parse_green_card(line1: str | None, line2: str | None, line3: str | None) -> dict | None:
    """TD1 (3 lines of 30), on the back of the card."""
    l1, l2, l3 = clean(line1), clean(line2), clean(line3)
    if len(l1) != 30 or len(l2) != 30 or len(l3) != 30:
        return None
    dob, expiry = l2[0:6], l2[8:14]
    checks_ok = (
        check_digit(l1[5:14]) == l1[14]
        and check_digit(dob) == l2[6]
        and check_digit(expiry) == l2[14]
        and check_digit(l1[5:30] + l2[0:7] + l2[8:15] + l2[18:29]) == l2[29]
    )
    surname, given = _names(l3)
    return {
        "checks_ok": checks_ok,
        "date_of_birth": _mrz_date(dob, future=False),
        "sex": l2[7],
        "card_expires": _mrz_date(expiry, future=True),
        "surname": surname,
        "given_names": given,
    }
