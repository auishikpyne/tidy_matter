"""The client's follow-up questions: what only the client knows (addresses, jobs, parents, contact details).

Asked once, after the strategy is confirmed. Each answer is saved as one fact "followup.<role>.<id>"
(source client_answer, status proposed) and the form maps read from it, so the client never answers
the same thing twice (e.g. the home address goes on both the I-130 and the I-130A).

Kinds:
  text, date, state, phone, email, choice        one value
  name, address, address_dated, address_past,    an object with the keys in GROUPS
  job, job_past, parent
A question with `show_if` is asked only when an earlier answer has that value; when it is not asked,
it is saved as {} (an object) so the forms show those boxes as "Left blank".
"""
import re
from dataclasses import dataclass

from verdikt.forms.spec import Q, clean

YES_NO = (("yes", "Yes"), ("no", "No"))
UNIT = (("apt", "Apartment"), ("ste", "Suite"), ("flr", "Floor"))
SEX = (("male", "Male"), ("female", "Female"))
US_NAMES = {"us", "usa", "u.s.", "u.s.a.", "united states", "united states of america", "america"}


@dataclass(frozen=True)
class Part:
    """One box inside an object answer, e.g. the city of an address."""
    id: str
    label: str
    kind: str = "text"
    required: bool = True
    maxlen: int | None = None
    choices: tuple[tuple[str, str], ...] = ()
    help: str | None = None


@dataclass(frozen=True)
class Field:
    id: str
    label: str
    kind: str = "text"
    required: bool = True
    choices: tuple[tuple[str, str], ...] = ()
    help: str | None = None
    show_if: tuple[str, str] | None = None      # (field id, value)
    roles: tuple[str, ...] = ("petitioner", "beneficiary")


@dataclass(frozen=True)
class Section:
    id: str
    title: str
    intro: str
    fields: tuple[Field, ...]


# Box sizes are the smallest on the I-130 and I-130A, so an answer always fits.
_ADDRESS = (
    Part("street", "Street number and name", maxlen=34),
    Part("unit", "Apartment, suite or floor", "choice", required=False, choices=UNIT),
    Part("unit_no", "Apartment, suite or floor number", required=False, maxlen=6),
    Part("city", "City or town", maxlen=20),
    Part("state", "State (U.S. only)", "state", required=False, help="2 letters, e.g. NY"),
    Part("zip", "ZIP code (U.S. only)", required=False, maxlen=5),
    Part("province", "Province or district (outside the U.S.)", required=False, maxlen=20),
    Part("postal", "Postal code (outside the U.S.)", required=False, maxlen=9),
    Part("country", "Country"),
)
_FROM = Part("from", "Lived here since", "date")
_TO = Part("to", "Lived here until", "date")
_JOB = (Part("employer", "Employer or company name", maxlen=34), Part("occupation", "Your job title"),
        *_ADDRESS, Part("from", "Started on", "date"))
_NAME = (Part("family", "Family name (last name)"), Part("given", "Given name (first name)"),
         Part("middle", "Middle name", required=False))

GROUPS: dict[str, tuple[Part, ...]] = {
    "name": _NAME,
    "address": _ADDRESS,
    "address_dated": (*_ADDRESS, _FROM),
    "address_past": (*_ADDRESS, _FROM, _TO),
    "job": _JOB,
    "job_past": (*_JOB, Part("to", "Ended on", "date")),
    "parent": (*_NAME, Part("dob", "Date of birth", "date"), Part("sex", "Sex", "choice", choices=SEX),
               Part("birth_city", "City or town of birth", maxlen=20), Part("birth_country", "Country of birth"),
               Part("city", "City or town where they live now", maxlen=20),
               Part("country", "Country where they live now")),
}

PETITIONER = ("petitioner",)
BENEFICIARY = ("beneficiary",)

SECTIONS: tuple[Section, ...] = (
    Section("about", "About you", "A few details about you.", (
        Field("city_of_birth", "City or town where you were born"),
        Field("country_of_birth", "Country where you were born"),
        Field("has_other_name", "Have you ever used another name?", "choice", choices=YES_NO,
              help="For example a name before marriage, or a different spelling."),
        Field("other_name", "The other name you used", "name", show_if=("has_other_name", "yes")),
        Field("lpr_through_adoption", "Did you get your green card through adoption?", "choice", choices=YES_NO,
              roles=PETITIONER),
        Field("filed_before", "Before this case, have you ever filed a petition for your spouse or anyone else?",
              "choice", choices=YES_NO, roles=PETITIONER),
        Field("other_petition", "Has anyone else ever filed a petition for you?", "choice",
              choices=(("yes", "Yes"), ("no", "No"), ("unknown", "I don't know")), roles=BENEFICIARY),
    )),
    Section("home", "Your home", "Where you live now.", (
        Field("home", "Your home address", "address_dated"),
        Field("mailing_same", "Do you get your mail at this address?", "choice", choices=YES_NO, roles=PETITIONER),
        Field("mailing", "Your mailing address", "address", show_if=("mailing_same", "no"), roles=PETITIONER),
    )),
    Section("previous", "Earlier homes", "Where you lived in the last 5 years.", (
        Field("lived_5_years", "Have you lived at your current home for 5 years or more?", "choice", choices=YES_NO),
        Field("previous_home", "Your home before this one", "address_past", show_if=("lived_5_years", "no"),
              help="If you lived in more than two places in the last 5 years, tell your law firm in Messages."),
    )),
    Section("work", "Your work", "Your jobs in the last 5 years.", (
        Field("working", "Do you have a job now?", "choice", choices=YES_NO),
        Field("job", "Your job now", "job", show_if=("working", "yes")),
        Field("had_previous_job", "Did you have another job in the last 5 years?", "choice", choices=YES_NO),
        Field("previous_job", "Your job before", "job_past", show_if=("had_previous_job", "yes")),
    )),
    Section("parents", "Your parents", "Your parents' details, as far as you know them.", (
        Field("parent1", "Parent 1", "parent"),
        Field("parent2", "Parent 2", "parent"),
    )),
    Section("contact", "How to reach you", "So the government can reach you if needed.", (
        Field("phone", "Daytime phone number", "phone", help="Digits only, with the country code if outside the U.S."),
        Field("mobile", "Mobile phone number", "phone", required=False),
        Field("email", "Email address", "email", required=False),
    )),
)


def sections_for(role: str) -> list[Section]:
    return [Section(s.id, s.title, s.intro, tuple(f for f in s.fields if role in f.roles)) for s in SECTIONS]


def section(role: str, section_id: str) -> Section | None:
    return next((s for s in sections_for(role) if s.id == section_id), None)


def as_json(role: str) -> list[dict]:
    """The questions for the client screens."""
    def part(p: Part) -> dict:
        return {"id": p.id, "label": p.label, "kind": p.kind, "required": p.required, "maxlen": p.maxlen,
                "choices": [{"value": v, "label": l} for v, l in p.choices], "help": p.help}
    return [{"id": s.id, "title": s.title, "intro": s.intro, "fields": [
        {"id": f.id, "label": f.label, "kind": f.kind, "required": f.required, "help": f.help,
         "choices": [{"value": v, "label": l} for v, l in f.choices],
         "show_if": {"field": f.show_if[0], "value": f.show_if[1]} if f.show_if else None,
         "parts": [part(p) for p in GROUPS.get(f.kind, ())]} for f in s.fields]} for s in sections_for(role)]


# ---------------------------------------------------------------------------
# Checking answers (code only)
# ---------------------------------------------------------------------------

def _one(kind: str, raw, choices=()) -> str | None:
    """A single value in its standard form, or None if it does not fit."""
    return clean(Q("x", "", "", "", kind=kind, choices=choices), raw)


MESSAGES = {"date": "Enter a real date.", "choice": "Pick one.", "state": "Enter the 2-letter state, e.g. NY.",
            "phone": "Enter a phone number (7 to 15 digits).", "email": "Enter a real email address."}


def _value(kind: str, raw, required: bool, choices, maxlen) -> tuple[str, str | None]:
    if raw is None or str(raw).strip() == "":
        return "", ("Please answer this." if required else None)
    v = _one(kind, raw, choices)
    if v is None:
        return "", MESSAGES.get(kind, "Please check this answer.")
    if maxlen and len(v) > maxlen:
        return "", f"The form's box fits at most {maxlen} characters. Please shorten it."
    return v, None


def is_us(country: str) -> bool:
    return re.sub(r"\s+", " ", country or "").strip().lower() in US_NAMES


def check_section(role: str, section_id: str, raw: dict) -> tuple[dict, dict]:
    """(answers in standard form, {field or field.part: problem}). Questions not asked are saved as {} or ""."""
    sec = section(role, section_id)
    if sec is None:
        raise KeyError(section_id)
    out: dict = {}
    errors: dict[str, str] = {}
    for f in sec.fields:
        asked = f.show_if is None or out.get(f.show_if[0]) == f.show_if[1]
        if f.kind in GROUPS:
            if not asked:
                out[f.id] = {}
                continue
            given = raw.get(f.id) if isinstance(raw.get(f.id), dict) else {}
            obj = {}
            for p in GROUPS[f.kind]:
                v, err = _value(p.kind, given.get(p.id), p.required and f.required, p.choices, p.maxlen)
                obj[p.id] = v
                if err:
                    errors[f"{f.id}.{p.id}"] = err
            if "country" in obj:
                if is_us(obj["country"]):
                    obj["country"] = "United States"
                    for k, label in (("state", "the state"), ("zip", "the ZIP code")):
                        if k in obj and not obj[k] and f"{f.id}.{k}" not in errors:
                            errors[f"{f.id}.{k}"] = f"Please enter {label} for a U.S. address."
                    if obj.get("zip") and not re.fullmatch(r"\d{5}", obj["zip"]):
                        errors[f"{f.id}.zip"] = "A ZIP code has 5 digits."
                if obj.get("unit_no") and not obj.get("unit"):
                    errors[f"{f.id}.unit"] = "Pick apartment, suite or floor."
            if obj.get("from") and obj.get("to") and obj["to"] < obj["from"]:
                errors[f"{f.id}.to"] = "This date is before the start date."
            out[f.id] = obj
        else:
            if not asked:
                out[f.id] = ""
                continue
            v, err = _value(f.kind, raw.get(f.id), f.required, f.choices, None)
            out[f.id] = v
            if err:
                errors[f.id] = err
    # The mailing address is the home address when the client gets mail there.
    if section_id == "home" and out.get("mailing_same") == "yes":
        out["mailing"] = {k: v for k, v in out["home"].items() if k != "from"}
    return out, errors


def missing_sections(role: str, saved: dict[str, dict]) -> list[str]:
    """Titles of the sections not yet answered fully. `saved`: {section id: raw answers}."""
    return [s.title for s in sections_for(role) if s.id not in saved or check_section(role, s.id, saved[s.id])[1]]
