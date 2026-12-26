"""What a form question is, and how its values are checked and compared. No database, no AI."""
import re
from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass(frozen=True)
class Q:
    key: str                         # saved as fact "form.<form id>.<key>"
    part: str
    item: str                        # item number on the form, e.g. "10.d"; checked against the box's own description
    label: str
    kind: str = "text"               # text | date | choice | number | a_number | state | phone | email
    pdf: tuple[str, ...] | dict[str, str] = ()   # text: box names; choice: {choice: checkbox name}
    choices: tuple[tuple[str, str], ...] = ()     # (value, label)
    sources: tuple[str, ...] = ()    # fact fields that may hold the answer; "a.b.c.city" reads key "city" of fact "a.b.c"
    derive: tuple[str, dict[str, str]] | None = None   # (answer, {answer: value})
    fixed: tuple[str, str] | None = None               # (value, reason): follows from the case type
    ask: str = "client"              # who supplies it when no source has it: client | firm
    optional: bool = False           # "if any": may be left blank
    note: str | None = None

    def pdf_fields(self) -> list[str]:
        return list(self.pdf.values()) if isinstance(self.pdf, dict) else list(self.pdf)


@dataclass(frozen=True)
class History:
    """A list of homes or jobs that must cover the last five years (see by_hand.py)."""
    title: str
    part: str
    items: str
    current: str                     # question key: when the current one started
    before_from: str
    before_to: str
    add: str                         # what to do about a gap


@dataclass(frozen=True)
class Family:
    """A part about family members that Tidy Matter does not fill."""
    part: str
    items: str
    ask: str
    count_field: str                 # the interview's count of children


@dataclass(frozen=True)
class Form:
    id: str
    name: str
    edition: str
    blank: str                       # file in backend/data/blank_forms
    questions: tuple[Q, ...] = field(default_factory=tuple)
    history: tuple[History, ...] = ()
    family: Family | None = None

    def question(self, key: str) -> Q | None:
        return next((q for q in self.questions if q.key == key), None)


ALIASES = {"m": "male", "f": "female", "true": "yes", "false": "no", "y": "yes", "n": "no"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def clean(q: Q, raw) -> str | None:
    """The value in its one standard form, or None if it does not fit this question."""
    if raw is None:
        return None
    if isinstance(raw, bool):
        raw = "yes" if raw else "no"
    v = re.sub(r"\s+", " ", str(raw)).strip()
    if not v:
        return None
    if q.kind == "date":
        for fmt in ("%Y-%m-%d", "%m/%d/%Y"):
            try:
                d = datetime.strptime(v, fmt).date()
            except ValueError:
                continue
            return d.isoformat() if date(1900, 1, 1) <= d <= date.today() else None
        return None
    if q.kind == "choice":
        v = ALIASES.get(v.lower(), v.lower())
        return v if v in {c for c, _ in q.choices} else None
    if q.kind == "number":
        return v if v.isdigit() and 0 < int(v) < 20 else None
    if q.kind == "a_number":
        digits = re.sub(r"\D", "", v)
        return digits if 7 <= len(digits) <= 9 else None
    if q.kind == "state":
        return v.upper() if re.fullmatch(r"[A-Za-z]{2}", v) else None    # the box's own list is checked when filling
    if q.kind == "phone":
        digits = re.sub(r"\D", "", v)
        return digits if 7 <= len(digits) <= 15 else None
    if q.kind == "email":
        return v if EMAIL.match(v) else None
    return v


def same(a: str, b: str) -> bool:
    return a.casefold() == b.casefold()


def for_pdf(q: Q, value: str) -> str:
    """How the value is written in a text box: dates as mm/dd/yyyy."""
    if q.kind == "date":
        y, m, d = value.split("-")
        return f"{m}/{d}/{y}"
    return value


def show(q: Q, value: str | None) -> str:
    """How the value reads for a person."""
    if value is None:
        return ""
    if value == "":
        return "Left blank"
    if q.kind == "choice":
        return dict(q.choices).get(value, value)
    if q.kind == "date":
        return datetime.strptime(value, "%Y-%m-%d").strftime("%b %-d, %Y")
    return value


def item_pattern(item: str) -> re.Pattern:
    """How an item number like "10.d" appears in a box's own description: "10. D."."""
    num, _, letter = item.partition(".")
    tail = rf"\.\s*{letter}\." if letter else r"\."
    return re.compile(rf"(?<![\d.]){num}{tail}", re.IGNORECASE)
