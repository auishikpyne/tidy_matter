"""The fixed lists Agent 3 works from: document types, their fields, findings.

See docs/agents/03-document-check.md. Nothing outside these lists is accepted.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DocType:
    label: str                         # plain name, used in client messages
    fields: tuple[str, ...] = ()       # fields the AI may read
    required: tuple[str, ...] = ()     # missing one of these -> field_not_found
    dates: tuple[str, ...] = ()        # fields that are dates
    enums: dict = field(default_factory=dict)  # field -> allowed values
    needs_translation: bool = False    # must have English (or a translation)
    us_dates: bool = False             # numeric dates are month/day/year on this document


MRZ_FIELDS = ("mrz_line1", "mrz_line2", "mrz_line3")

DOC_TYPES: dict[str, DocType] = {
    "passport": DocType(
        "passport photo page",
        fields=("surname", "given_names", "passport_number", "nationality", "date_of_birth", "sex",
                "place_of_birth", "date_of_issue", "date_of_expiry", "mrz_line1", "mrz_line2"),
        required=("surname", "given_names", "passport_number", "date_of_birth", "date_of_expiry"),
        dates=("date_of_birth", "date_of_issue", "date_of_expiry"),
    ),
    "green_card": DocType(
        "green card",
        fields=("surname", "given_names", "uscis_number", "category", "country_of_birth", "date_of_birth",
                "sex", "resident_since", "card_expires", "mrz_line1", "mrz_line2", "mrz_line3"),
        required=("surname", "given_names", "uscis_number", "date_of_birth", "resident_since"),
        dates=("date_of_birth", "resident_since", "card_expires"),
        us_dates=True,
    ),
    "birth_certificate": DocType(
        "birth certificate",
        fields=("full_name", "date_of_birth", "place_of_birth", "father_name", "mother_name", "registration_number"),
        required=("full_name", "date_of_birth"),
        dates=("date_of_birth",),
        needs_translation=True,
    ),
    "marriage_certificate": DocType(
        "marriage certificate",
        fields=("husband_name", "wife_name", "date_of_marriage", "place_of_marriage", "registration_number"),
        required=("husband_name", "wife_name", "date_of_marriage"),
        dates=("date_of_marriage",),
        needs_translation=True,
    ),
    "divorce_or_death_record": DocType(
        "divorce, annulment or death record",
        fields=("husband_name", "wife_name", "date_ended", "how_ended"),
        required=("date_ended", "how_ended"),
        dates=("date_ended",),
        enums={"how_ended": ("divorce", "annulment", "death")},
        needs_translation=True,
    ),
    "name_change_record": DocType(
        "name change record",
        fields=("old_name", "new_name", "date_of_change"),
        required=("old_name", "new_name"),
        dates=("date_of_change",),
        needs_translation=True,
    ),
    "passport_photo": DocType("passport-style photo"),
    "marriage_evidence": DocType("evidence of your marriage"),
    "other": DocType("different document"),
    "unspecified": DocType("document"),   # a request staff wrote themselves: any document is accepted
}

# Which type each document request expects (names from verdikt/legal/documents.py).
REQUEST_TYPES = {
    "Green card (front and back)": "green_card",
    "Passport-style photo": "passport_photo",
    "Proof that any earlier marriage ended": "divorce_or_death_record",
    "Legal name change document": "name_change_record",
    "Evidence your marriage is genuine": "marriage_evidence",
    "Passport (photo page)": "passport",
    "Birth certificate": "birth_certificate",
    "Marriage certificate": "marriage_certificate",
    "Birth certificate of each child under 21": "birth_certificate",
}

# Requests for a child's document: the age is checked, and what is read is saved as the child's
# ("<role>.child_birth_certificate.<field>"), never as the person's own birth details.
CHILD_REQUESTS = {"Birth certificate of each child under 21"}
CHILD_MAX_AGE = 21   # the request's own wording; any exception is for the attorney, not for code

BLOCKING, WARNING = "blocking", "warning"

# code -> (level, plain message for the client or None if only the firm sees it, note for the firm)
FINDINGS: dict[str, tuple[str, str | None, str]] = {
    "wrong_document": (BLOCKING, "This looks like a {found}, but we asked for a {expected}. Please upload the right document.",
                       "Looks like a different document than the one requested."),
    "unreadable": (BLOCKING, "We cannot read this file. Please take a clearer photo in good light.",
                   "The file could not be read."),
    "missing_side": (BLOCKING, "Please also upload the back of the card.", "Only one side of the card is visible."),
    "expired": (BLOCKING, "This passport has expired. Please upload your current passport.", "The document has expired."),
    "blurry": (WARNING, "This photo is a little blurry. If you can, take a sharper one.", "The image is blurry."),
    "too_dark": (WARNING, "This photo is too dark. If you can, take it in better light.", "The image is too dark."),
    "glare": (WARNING, "This photo has glare on it. If you can, take it again without the shine.", "Glare on part of the image."),
    "low_resolution": (WARNING, "This image is small. A larger photo or scan would be better.", "The image is small."),
    "edges_cut_off": (WARNING, "Part of the page is cut off. Please make sure all four corners are visible.",
                      "Part of the page is cut off."),
    "translation_needed": (WARNING, "This document is not in English. Please also upload a full certified English translation.",
                           "Not in English and no English translation found."),
    "expires_soon": (WARNING, None, "The passport expires within 6 months."),
    "mrz_mismatch": (WARNING, None, "The machine-readable lines do not match the printed details: a value may be misread or wrong."),
    "field_not_found": (WARNING, None, "Some key details could not be read."),
    "read_once": (WARNING, None, "Some key details were read only once and nothing else confirms them. They are not used "
                                 "until a person checks them: compare the values marked \"Read once\" or \"Check this\" with the document."),
    "pages_not_read": (WARNING, None, "Only the first {read} of {total} pages were checked automatically. Read the other pages by hand."),
    "translation_not_certified": (WARNING, None, "This file has an English translation, but no translator's certification was found "
                                                 "(that it is complete and accurate, and that the translator is competent to translate)."),
    "photo_requirements": (WARNING, "This photo may not meet the 2x2 photo rules. Your law firm will check it.",
                           "The photo may not meet the 2x2 photo rules."),
    "could_not_check": (WARNING, None, "The automatic check did not work. Check this document by hand."),
    "not_under_21": (WARNING, "This birth certificate shows someone who is 21 or older. We asked for the birth "
                              "certificates of children under 21. If this is the wrong file, please upload the right one.",
                     "The date of birth read shows someone 21 or older today: attorney to review."),
}
# A green card past its date is only a warning: permanent resident status does not expire with the card.
GREEN_CARD_EXPIRED = (WARNING, None, "The card is past its expiry date. Status does not expire with the card: attorney to review.")

# Quality limits. Set on the synthetic eval documents (evals/documents/), where
# good and bad files are far apart. To be re-checked on real pilot uploads.
MIN_SHARPNESS = 60.0        # below: blurry
UNREADABLE_SHARPNESS = 5.0  # below: cannot be read at all
MIN_BRIGHTNESS = 80.0       # below: too dark
MAX_GLARE = 45.0            # above: glare
MIN_PHOTO_SIDE = 800        # long side of a photo of a document, in pixels
PASSPORT_PHOTO_MIN = 600    # 2x2 photo: at least 600 x 600
EXPIRES_SOON_DAYS = 183     # passport: about 6 months
