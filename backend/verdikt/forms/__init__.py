"""Agent 5: forms. One list of forms per case type; a new category adds its own forms here."""
from verdikt.forms.i130 import I130
from verdikt.forms.i130a import I130A
from verdikt.forms.spec import Form

FORMS: dict[str, tuple[Form, ...]] = {
    "F2A_CONSULAR": (I130, I130A),
}


def form_for(case_type: str, form_id: str) -> Form | None:
    return next((f for f in FORMS.get(case_type, ()) if f.id == form_id), None)
