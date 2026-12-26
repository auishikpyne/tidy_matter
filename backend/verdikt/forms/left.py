"""The boxes on the official form that the app does not fill, by part and item. Code only, no AI.

The words are the form's own: every box on the blank PDF carries a description ("Part 3. Biographic Information. 5. Eye Color
(Select only one box). Select Blue."). Nothing here is written by hand, so a new form needs nothing extra.
See docs/agents/05-forms.md.
"""
import re

from verdikt.forms import engine
from verdikt.forms.spec import Form

PART = re.compile(r"^(Part \d+)\.\s*")
# "13. B. Date To": the item number right before the box's own words. The last one counts: a description often names
# other items first ("If you answered Yes to Item Number 38., complete the following. 39. A. Enter ...").
ITEM = re.compile(r"(?<![\d.])(\d{1,2})\.\s+(?:([A-Z])\.\s+)?(?=[A-Z\"])(?![A-Z]\.,)")
FIRM = "For the attorney or accredited representative"


SPACED = (("U S C I S", "USCIS"), (" - ", "-"), (" / ", "/"), ("(A. Number)", "(A-Number)"))
HOW_TO = re.compile(r"\s*(Enter as 2.digit.*|This signature field.*|\(Select [^)]*\)|, if any|\(if any\))", re.IGNORECASE)
FIRM_NOTE = re.compile(r"^To be completed by an attorney or accredited representative,? \(?if any\)?\.\s*")
UNIT = {"Apartment", "Suite", "Floor"}
LONGEST = 110


def _describe(label: str) -> tuple[str, str, str, str, str]:
    """(part, part title, item, heading above the item, the box's own words)"""
    for a, b in SPACED:
        label = label.replace(a, b)
    part = PART.match(label)
    if not part:
        return "", FIRM, "", "", FIRM_NOTE.sub("", label)
    rest = label[part.end():]
    title = re.match(r"(?:[^.(]|\([^)]*\))*", rest)[0]        # a full stop inside brackets does not end it
    found = list(ITEM.finditer(rest))
    if not found:
        return part[1], title, "", "", rest[rest.rfind("Enter "):] if "Enter " in rest else rest[len(title) + 2:]
    above = [x.strip(" .") for x in re.split(r"\.\s", rest[len(title):found[-1].start()])]
    heading = ": ".join(x for x in above if 0 < len(x) < 60 and not re.search(r"\d\.?$|Item|^[A-Z]$|^If |^NOTE|\?|, |U\.S|in$|in:$|USCIS|^(Additional )?Information", x)
                        or re.fullmatch(r"(Person|Spouse|Relative|Employer|Physical Address) \d", x))
    return part[1], title, found[-1][1], heading, rest[found[-1].end():]


def _short(words: str) -> str:
    """"Enter Date of Birth. Enter as 2 digit month ..." -> "Date of Birth"; a choice -> its question."""
    if words.startswith("Date To. Present"):
        return "Date To (the form prints \u201cPresent\u201d)"
    w = HOW_TO.sub("", words).strip()
    first = re.split(r"(?<=[.?)a-zA-Z])\s+(?:Enter|Select)\s", w, maxsplit=1)[0]
    w = re.sub(r"^(Select this Box for|Enter|Select(?! this box if))\s+", "", first).strip(" .")
    w = "State" if w == "State from List of States" else w
    return w if len(w) <= LONGEST else w[:LONGEST].rsplit(" ", 1)[0] + " \u2026"


_done: dict[tuple[str, str], list[dict]] = {}      # the blank form never changes while the app runs


def _choices(form: Form, part: str, item: str, mapped: set, filled: bool = False) -> list[str]:
    """The tick boxes of one item that the app does not tick (or, with filled, the ones it does)."""
    return [n for n, b in engine.layout(form.blank).items()
            if (n in mapped) == filled and b["type"] == "CheckBox" and _describe(b["label"])[::2][:2] == (part, item)]


def left_to_fill(form: Form) -> list[dict]:
    if (form.id, form.edition) not in _done:
        _done[form.id, form.edition] = _list(form)
    return _done[form.id, form.edition]


def _list(form: Form) -> list[dict]:
    """[{part, title, boxes, items: [{item, text, boxes}]}] in the form's order. Every box the app does not fill is
    counted once: the counts add up to engine.unhandled_boxes(form)."""
    mapped = {f for q in form.questions for f in q.pdf_fields()}
    parts: dict[str, dict] = {}
    for name, box in engine.layout(form.blank).items():
        if name in mapped:
            continue
        part, title, item, heading, words = _describe(box["label"])
        p = parts.setdefault(part, {"title": title, "items": {}})
        i = p["items"].setdefault(item, {"heading": heading, "texts": [], "boxes": 0})
        i["boxes"] += 1
        t = _short(words)
        if box["type"] == "CheckBox" and len(_choices(form, part, item, mapped)) == 1:
            option = words.rsplit("Select ", 1)[-1].strip(" .")     # one choice of several is left: say which
            t = t if words.lstrip().startswith("Select") else f"{t}: {option}"
        elif box["type"] == "CheckBox" and _choices(form, part, item, mapped, filled=True):
            t += " (the other choices)"                             # the app ticks one of them itself
        if t and t not in i["texts"]:
            i["texts"].append(t)
    out = []
    for part, p in sorted(parts.items()):
        items = []
        for item, i in sorted(p["items"].items(), key=lambda x: int(x[0] or 0)):
            texts = [t for t in i["texts"] if t not in UNIT]
            text = "; ".join(texts or i["texts"])
            items.append({"item": item, "text": f"{i['heading']}: {text}" if i["heading"] else text, "boxes": i["boxes"]})
        out.append({"part": part, "title": p["title"], "boxes": sum(x["boxes"] for x in items), "items": items})
    return out
