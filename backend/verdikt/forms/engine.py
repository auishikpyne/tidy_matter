"""Agent 5: prepare a form from the case's facts, then fill the official PDF. Code only, no AI.

`answers()` decides the state of each question (confirmed / suggested / differs / missing).
`fill()` writes only confirmed answers into the blank PDF, then reads every box back; any
difference and no PDF is given (fail closed). See docs/agents/05-forms.md.
"""
import os
import re
import unicodedata
from fnmatch import fnmatch
from functools import lru_cache

import pymupdf

from verdikt.forms.spec import Form, Q, clean, for_pdf, item_pattern, same, show

BLANK_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "data", "blank_forms")
SURE = 0.75    # a document reading below this is not offered as a suggestion (as in cross-match)

KEPT = "Kept by the lawyer"     # start of the source text when the lawyer keeps an answer the sources do not agree with
FONT_SIZES = (10, 9, 8)         # the form's own size first; smaller only when the text needs it, never below 8
PADDING = 4                     # points kept free inside a box

CLIENT = "Client's answers"     # the follow-up questionnaire (facts "followup.<role>.<answer>")
PREFILLED = re.compile(r"pre-?populat", re.IGNORECASE)   # repeated name boxes on the last page
BOX_TYPE = {"choice": "CheckBox", "state": "ComboBox"}

DOC_LABEL = {"passport": "Passport", "green_card": "Green card", "birth_certificate": "Birth certificate",
             "marriage_certificate": "Marriage certificate", "divorce_or_death_record": "Divorce or death record"}


class FormFillError(Exception):
    """The filled PDF does not hold exactly what was confirmed."""


# ---------------------------------------------------------------------------
# The blank PDF
# ---------------------------------------------------------------------------

def _short(name: str) -> str:
    return name.split(".")[-1]


@lru_cache(maxsize=8)
def layout(blank: str) -> dict[str, dict]:
    """Every fillable box on the blank form: {short field name: {type, maxlen, on, label, options}}.
    `label` is the box's own description (what a screen reader says), `options` a list box's choices."""
    out: dict[str, dict] = {}
    with pymupdf.open(os.path.join(BLANK_DIR, blank)) as doc:
        for page in doc:
            for w in page.widgets():
                if "BarCode" in w.field_name:
                    continue
                kind = w.field_type_string
                options = [o[0] if isinstance(o, (list, tuple)) else o for o in (w.choice_values or [])]
                out[_short(w.field_name)] = {"type": kind, "maxlen": w.text_maxlen or 0,
                                             "on": w.on_state() if kind == "CheckBox" else None,
                                             "width": w.rect.width, "comb": bool(w.field_flags & (1 << 24)),
                                             "label": " ".join((w.field_label or "").split()),
                                             "options": [o.strip() for o in options if o.strip()]}
    return out


def check_map(form: Form) -> list[str]:
    """Problems with the map itself: unknown boxes, wrong box types, a box used twice, and a box whose own
    description does not show the question's item number (box names on USCIS forms do not always match)."""
    boxes, seen, problems = layout(form.blank), set(), []
    for q in form.questions:
        want = BOX_TYPE.get(q.kind, "Text")
        item = item_pattern(q.item)
        for f in q.pdf_fields():
            if f not in boxes:
                problems.append(f"{q.key}: no box named {f}")
            elif boxes[f]["type"] != want:
                problems.append(f"{q.key}: {f} is a {boxes[f]['type']}, not a {want}")
            elif not PREFILLED.search(boxes[f]["label"]) and not item.search(boxes[f]["label"]):
                problems.append(f"{q.key}: {f} is not item {q.item} ({boxes[f]['label'][-80:]})")
            if f in seen:
                problems.append(f"{q.key}: {f} is used twice")
            seen.add(f)
        if q.kind == "choice" and set(q.pdf) != {c for c, _ in q.choices}:
            problems.append(f"{q.key}: every choice needs its own box")
        if q.fixed and clean(q, q.fixed[0]) is None:
            problems.append(f"{q.key}: fixed value does not fit")
    return problems


def unhandled_boxes(form: Form) -> int:
    """Boxes on the form this map does not fill: the lawyer completes them by hand for now."""
    mapped = {f for q in form.questions for f in q.pdf_fields()}
    return sum(1 for f in layout(form.blank) if f not in mapped)


def unprintable(text: str) -> str:
    """The letters the form's font cannot print (checked by picture: other letters come out cut off or missing)."""
    out = []
    for c in unicodedata.normalize("NFC", text):
        try:
            ok = c.isprintable() and c.encode("cp1252")
        except UnicodeEncodeError:
            ok = False
        if not ok and c not in out:
            out.append(c)
    return "".join(out)


def _width(text: str, size: float) -> float:
    """The widest the text can print: the form's own typewriter font (every letter 0.6 of the size) or the
    plain font some PDF readers use in its place."""
    return max(0.6 * size * len(text), pymupdf.get_text_length(text, fontname="helv", fontsize=size))


def font_size(text: str, box: dict) -> float | None:
    """The largest size at which the whole text shows in the box, or None if it does not fit."""
    if box["comb"]:
        return FONT_SIZES[0]             # one letter per cell: only the number of letters matters
    return next((s for s in FONT_SIZES if _width(text, s) <= box["width"] - PADDING), None)


def problem(form: Form, q: Q, value: str) -> str | None:
    """Why this value cannot go on the form, or None."""
    if value == "":
        return None if q.optional else "This question needs an answer."
    v = clean(q, value)
    if v is None:
        return {"date": "Enter a real date (mm/dd/yyyy).", "choice": "Pick one of the choices.",
                "number": "Enter a number.", "a_number": "An A-Number has 7 to 9 digits.",
                "state": "Enter the 2-letter state code, e.g. NY.", "phone": "Enter a phone number (digits only).",
                "email": "Enter an email address."}.get(q.kind, "Enter a value.")
    boxes = layout(form.blank)
    for f in q.pdf_fields():
        if q.kind == "state" and v not in boxes[f]["options"]:
            return "This is not a state on the form's list."
        limit = boxes[f]["maxlen"]
        if q.kind != "choice" and limit and len(for_pdf(q, v)) > limit:
            return f"Too long for the box on the form (at most {limit} characters)."
        if q.kind not in ("choice", "state"):
            text = for_pdf(q, v)
            if bad := unprintable(text):
                seen = " ".join(c if c.isprintable() else "(hidden character)" for c in bad)
                return f"The form cannot print: {seen}. Use English letters, as on the passport."
            if font_size(text, boxes[f]) is None:
                fits = next(n for n in range(len(text), -1, -1) if font_size(text[:n], boxes[f]) is not None)
                return (f"Too long to show in the box on the form: only the first {fits} characters fit. Shorten it here and "
                        "write it in full in the form's Additional Information part.")
    return None


# ---------------------------------------------------------------------------
# The answers
# ---------------------------------------------------------------------------

def _lookup(facts: dict, src: str):
    """(found, value) for a source. "followup.petitioner.home.city" reads key "city" of the fact
    "followup.petitioner.home" when there is no fact of that exact name."""
    if src in facts:
        return True, facts[src]
    head, _, tail = src.rpartition(".")
    while head:
        if head in facts:
            v = facts[head]
            for k in src[len(head) + 1:].split("."):
                if not isinstance(v, dict):
                    return False, None
                v = v.get(k)
            return True, v
        head, _, _ = head.rpartition(".")
    return False, None


def _label(src: str) -> str:
    return CLIENT if src.startswith("followup.") else "Interview answer"


def _lookup_at(times: dict, src: str):
    """When the fact behind a source was given or checked."""
    while src:
        if src in times:
            return times[src]
        src = src.rpartition(".")[0]
    return None


def _candidates(q: Q, interview: dict, readings: list[dict], interview_at: dict) -> list[dict]:
    out = []
    for src in q.sources:
        found, raw = _lookup(interview, src)
        at = _lookup_at(interview_at, src)
        if found and (v := clean(q, raw)) is not None:
            out.append({"value": v, "source": _label(src), "at": at})
        elif found and q.optional and src.startswith("followup."):
            out.append({"value": "", "source": _label(src), "at": at})     # the client left it out: "Left blank"
        for r in readings:
            if fnmatch(r["field"], src) and (r["confidence"] is None or r["confidence"] >= SURE):
                if (v := clean(q, r["value"])) is not None:
                    doc_type = r["field"].split(".")[1]
                    out.append({"value": v, "source": f"{DOC_LABEL.get(doc_type, doc_type)} ({r['filename']})", "at": r.get("at")})
    if q.derive and (a := interview.get(q.derive[0])) is not None:
        if (v := q.derive[1].get(str(a).lower())) is not None:
            out.append({"value": v, "source": "Interview answer", "at": interview_at.get(q.derive[0])})
    return out


def _comes_from(q: Q) -> list[str]:
    """Where a missing answer will come from, in plain words: "the green card", "the interview"."""
    out = []
    for src in q.sources + ((q.derive[0],) if q.derive else ()):
        parts = src.split(".")
        if parts[0] == "followup":
            label = "the client's answers"
        elif len(parts) == 3:
            label = f"the {DOC_LABEL.get(parts[1], parts[1]).lower()}"
        else:
            label = "the interview"
        if label not in out:
            out.append(label)
    return out


def _look_again(c: dict, cands: list[dict]) -> bool:
    """Must the lawyer look at a confirmed answer again?
    - a source that came after the confirmation says something else, even if an older source agrees; or
    - no source agrees (a typing mistake looks like this), until the lawyer presses "Keep my answer"."""
    other = [x for x in cands if not same(x["value"], c["value"])]
    if any(c["at"] is None or x["at"] is None or x["at"] > c["at"] for x in other):
        return True
    kept = (c["source"] or "").startswith(KEPT)
    return any(x["value"] for x in other) and len(other) == len(cands) and not kept


def answers(form: Form, confirmed: dict[str, dict], interview: dict, readings: list[dict],
            interview_at: dict | None = None) -> list[dict]:
    """Each question with its state and where its value comes from.

    confirmed: {key: {value, source, by, at}}  answers the lawyer confirmed
    interview: {field: value}                  interview answers the lawyer marked correct
    readings:  [{field, value, confidence, filename, at}]  readings from accepted documents
    interview_at: {field: when it was given or checked}
    """
    out = []
    for q in form.questions:
        cands = _candidates(q, interview, readings, interview_at or {})
        distinct: list[str] = []
        for c in cands:
            if not any(same(c["value"], d) for d in distinct):
                distinct.append(c["value"])
        row = {"key": q.key, "part": q.part, "item": q.item, "label": q.label, "kind": q.kind,
               "choices": [{"value": v, "label": l} for v, l in q.choices], "optional": q.optional,
               "ask": q.ask, "note": q.note, "fixed": bool(q.fixed), "comes_from": _comes_from(q),
               "candidates": [{**c, "shown": show(q, c["value"])} for c in cands]}
        if q.fixed:
            row.update(state="confirmed", value=q.fixed[0], source=q.fixed[1], by="Case type", at=None)
        elif q.key in confirmed:
            c = confirmed[q.key]
            row.update(state="confirmed", value=c["value"], source=c["source"], by=c["by"], at=c["at"],
                       sources_differ=_look_again(c, cands))
        elif len(distinct) == 1:
            row.update(state="suggested", value=distinct[0], source=" · ".join(c["source"] for c in cands))
        elif distinct:
            row.update(state="differs", value=None, source=None)
        else:
            row.update(state="missing", value=None, source=None)
        row["shown"] = show(q, row["value"])
        # Said before the lawyer presses Confirm, and for an answer confirmed before this rule existed.
        row["problem"] = problem(form, q, row["value"]) if row["value"] else None
        out.append(row)
    return out


# ---------------------------------------------------------------------------
# The PDF
# ---------------------------------------------------------------------------

def _plan(form: Form, rows: list[dict]) -> dict[str, str | bool]:
    """What each box must hold: text, or True/False for a checkbox. Only confirmed answers."""
    plan: dict[str, str | bool] = {}
    for q, row in zip(form.questions, rows):
        if row["state"] != "confirmed" or row["value"] in (None, ""):
            continue
        if q.kind == "choice":
            for choice, box in q.pdf.items():
                plan[box] = choice == row["value"]
        elif q.kind == "state":
            for box in q.pdf_fields():
                plan[box] = row["value"]
        else:
            for box in q.pdf_fields():
                plan[box] = for_pdf(q, row["value"])
    return plan


def fill(form: Form, rows: list[dict], stamp: str | None = None) -> bytes:
    """The official PDF with only confirmed answers, after reading every box back.
    `stamp`: words printed at the top of every page (a PDF that is not the approved package)."""
    plan = _plan(form, rows)
    boxes = layout(form.blank)
    with pymupdf.open(os.path.join(BLANK_DIR, form.blank)) as doc:
        for page in doc:
            for w in page.widgets():
                name = _short(w.field_name)
                if name not in plan:
                    continue
                want = plan[name]
                # A checkbox takes True, so the library writes its own "on" name ("APT " is stored as APT#20).
                w.field_value = (True if want else "Off") if isinstance(want, bool) else want
                if isinstance(want, str) and w.field_type_string == "Text":
                    size = font_size(want, boxes[name])
                    if size is None or unprintable(want):
                        raise FormFillError(f"{name}: the confirmed value cannot be printed in full")
                    if size != FONT_SIZES[0]:
                        w.text_fontsize = size
                w.update()
            if stamp:
                x = (page.rect.width - pymupdf.get_text_length(stamp, fontname="hebo", fontsize=12)) / 2
                page.insert_text((x, 20), stamp, fontname="hebo", fontsize=12, color=(0.75, 0, 0))
        data = doc.tobytes(garbage=1, deflate=True)

    # Read back: every planned box must hold exactly what was planned.
    found: dict[str, str | bool] = {}
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            for w in page.widgets():
                name = _short(w.field_name)
                if name in plan:
                    v = w.field_value
                    found[name] = v not in (False, "Off", "", None) if isinstance(plan[name], bool) else (v or "")
    wrong = [n for n, want in plan.items() if found.get(n) != want]
    if wrong:
        raise FormFillError(f"{len(wrong)} box(es) did not hold the confirmed value: {', '.join(sorted(wrong)[:5])}")
    return data
