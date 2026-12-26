"""The same fact on two forms (or twice on one form) must read the same. Code only, no AI.

Each form is confirmed on its own, so the lawyer can split a name one way on the I-130 and another way on the I-130A.
USCIS then sees two names for one person. SAME lists, per case type, the answers that state one fact; a new category adds
its own list. See docs/agents/05-forms.md.
"""
from verdikt.forms.spec import Form

_I130A_HOME = ("street", "unit", "unit_no", "city", "state", "zip", "province", "postal", "country")
_I130A = ("a_number", "family_name", "given_name", "middle_name", "phone", "mobile", "email",
          *(f"home.{k}" for k in _I130A_HOME))
_MARRIAGE = ("marriage_date", "marriage_city", "marriage_country")

# case type -> groups of (form id, question key) that state the same fact
SAME: dict[str, tuple[tuple[tuple[str, str], ...], ...]] = {
    "F2A_CONSULAR": (
        *((("i130", f"beneficiary.{k}"), ("i130a", k)) for k in _I130A if k != "a_number"),   # the I-130 A-Number is by hand
        *((("i130", f"petitioner.{k}"), ("i130", f"beneficiary.{k}")) for k in _MARRIAGE),
    ),
}


def _on_the_form(row: dict) -> str | None:
    """What the form will say: the value, "" for a box that stays blank, None while nobody can know yet."""
    if row["state"] in ("confirmed", "suggested"):
        return row["value"] or ""
    return "" if row["state"] == "missing" and row["optional"] else None


def mark(case_type: str, forms: dict[str, Form], rows: dict[str, list[dict]]) -> list[str]:
    """Add `elsewhere` to every answer that reads differently in another place, and say it in one sentence each.
    `rows`: {form id: prepared answers}. Only pairs with at least one confirmed answer count: before that the lawyer has
    decided nothing. Upper and lower case count as the same, as everywhere in the app."""
    by_key = {(f, r["key"]): r for f, rs in rows.items() for r in rs}
    out = []
    for group in SAME.get(case_type, ()):
        a, b = (by_key.get(k) for k in group)
        if a is None or b is None or "confirmed" not in (a["state"], b["state"]):
            continue
        va, vb = _on_the_form(a), _on_the_form(b)
        if va is None or vb is None or va.casefold() == vb.casefold():
            continue
        places = [{"form": forms[f].name, "item": r["item"], "value": v, "shown": r["shown"] or "blank"}
                  for (f, _), r, v in zip(group, (a, b), (va, vb))]
        for p in places:
            p["shown"] = "blank" if p["value"] == "" else p["shown"]
        a["elsewhere"], b["elsewhere"] = places[1], places[0]
        out.append(f"{a['label']}: {places[0]['form']} item {places[0]['item']} says “{places[0]['shown']}”, "
                   f"{places[1]['form']} item {places[1]['item']} says “{places[1]['shown']}”.")
    return out
