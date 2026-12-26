"""Builders for the blocks that repeat on USCIS forms: an address, a job, a parent, a name.

Each builder turns one line in a form map into the form's separate questions. `src` is the fact
holding the client's answer as one object (see verdikt/followup/questions.py), e.g.
"followup.petitioner.home"; each question reads one key of it ("followup.petitioner.home.city").
"""
from verdikt.forms.spec import Q

UNIT = (("apt", "Apartment"), ("ste", "Suite"), ("flr", "Floor"))


def _src(src: str | tuple[str, ...], key: str) -> tuple[str, ...]:
    return tuple(f"{s}.{key}" for s in ((src,) if isinstance(src, str) else src))


def address(key: str, part: str, item: str, title: str, src, boxes: dict, letters: str,
            note: str | None = None, all_optional: bool = False) -> tuple[Q, ...]:
    """A street address. `boxes`: street, unit (3 checkboxes apt/ste/flr), unit_no, city, state, zip, province,
    postal, country (leave out what the form does not have). `letters`: the item letters in the same order."""
    order = [k for k in ("street", "unit", "unit_no", "city", "state", "zip", "province", "postal", "country") if k in boxes]
    if len(order) != len(letters):
        raise ValueError(f"{key}: {len(order)} boxes but {len(letters)} letters")
    # The unit type and number share one item letter on the form.
    lettered = dict(zip(order, letters))
    spec = {
        "street": ("Street number and name", "text", True),
        "unit": ("Apartment, suite or floor", "choice", True),
        "unit_no": ("Apartment, suite or floor number", "text", True),
        "city": ("City or town", "text", False),
        "state": ("State (U.S. only)", "state", True),
        "zip": ("ZIP code (U.S. only)", "text", True),
        "province": ("Province (outside the U.S.)", "text", True),
        "postal": ("Postal code (outside the U.S.)", "text", True),
        "country": ("Country", "text", False),
    }
    out = []
    for k in order:
        label, kind, optional = spec[k]
        pdf = dict(zip(("apt", "ste", "flr"), boxes[k])) if k == "unit" else (boxes[k],)
        out.append(Q(f"{key}.{k}", part, f"{item}.{lettered[k]}", f"{title}: {label.lower()}",
                     kind=kind, pdf=pdf, choices=UNIT if k == "unit" else (), sources=_src(src, k),
                     optional=optional or all_optional, note=note if not out else None))
    return tuple(out)


def name(key: str, part: str, item: str, title: str, src, boxes: tuple[str, str, str],
         optional: bool = False) -> tuple[Q, ...]:
    """Family, given and middle name in boxes a, b, c."""
    parts = (("family", "family name"), ("given", "given name"), ("middle", "middle name"))
    return tuple(Q(f"{key}.{k}", part, f"{item}.{l}", f"{title}: {label}", pdf=(box,), sources=_src(src, k),
                   optional=optional or k == "middle")
                 for (k, label), l, box in zip(parts, "abc", boxes))


def dates(key: str, part: str, item: str, title: str, src, date_from: str, date_to: str | None = None,
          optional: bool = False) -> tuple[Q, ...]:
    """From (and to) dates in boxes a and b. No "to" box when the form prints "Present"."""
    out = [Q(f"{key}.from", part, f"{item}.a", f"{title}: from", kind="date", pdf=(date_from,), sources=_src(src, "from"),
             optional=optional)]
    if date_to:
        out.append(Q(f"{key}.to", part, f"{item}.b", f"{title}: to", kind="date", pdf=(date_to,), sources=_src(src, "to"),
                     optional=optional))
    return tuple(out)


def parent(key: str, part: str, items: dict[str, str], title: str, src, boxes: dict) -> tuple[Q, ...]:
    """A parent: `items` and `boxes` keyed name (3 boxes), dob, sex (male, female), birth_city, birth_country,
    city, country (city and country of residence). Leave out what the form does not have."""
    out = list(name(f"{key}.name", part, items["name"], title, src, boxes["name"]))
    labels = {"dob": ("date of birth", "date"), "sex": ("sex", "choice"), "birth_city": ("city or town of birth", "text"),
              "birth_country": ("country of birth", "text"), "city": ("city or town where they live", "text"),
              "country": ("country where they live", "text")}
    for k, (label, kind) in labels.items():
        if k not in boxes:
            continue
        pdf = dict(zip(("male", "female"), boxes[k])) if k == "sex" else (boxes[k],)
        out.append(Q(f"{key}.{k}", part, items[k], f"{title}: {label}", kind=kind, pdf=pdf,
                     choices=(("male", "Male"), ("female", "Female")) if k == "sex" else (), sources=_src(src, k)))
    return tuple(out)


def job(key: str, part: str, items: dict[str, str], title: str, src, boxes: dict, letters: str,
        current: bool) -> tuple[Q, ...]:
    """A job: employer name, its address, occupation, and dates. Optional: the client may not work."""
    note = "Blank when the client says they do not work. Decide what the form needs."
    out = [Q(f"{key}.employer", part, items["employer"], f"{title}: employer or company", pdf=(boxes["employer"],),
             sources=_src(src, "employer"), optional=True, note=note)]
    out += address(f"{key}.address", part, items["address"], f"{title}: employer's address", src, boxes["address"], letters,
                   all_optional=True)
    out.append(Q(f"{key}.occupation", part, items["occupation"], f"{title}: occupation", pdf=(boxes["occupation"],),
                 sources=_src(src, "occupation"), optional=True))
    out += dates(f"{key}.dates", part, items["dates"], title, src, boxes["from"], None if current else boxes["to"],
                 optional=True)
    return tuple(out)
