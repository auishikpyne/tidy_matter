# Agent 3: Document check (contract)

Status: draft for attorney review, 2026-11-21. Pilot track step 6.
Code is written after this contract and its eval (`evals/cases/doc_check.yaml`).

## Job

When a client uploads a file for a document request, check it the way a
careful paralegal would on first look, and save what it says:

1. **Is it the right document?** (a passport for "Passport", not a W-2)
2. **Can it be used?** Readable, sharp, not too dark, whole page visible,
   both sides when both are needed, an English translation when it is not
   in English.
3. **What does it say?** Read the key fields into a fixed list, each with
   the exact text as printed and a confidence. Saved as **proposed** facts
   with the document and page as their source. A person verifies them.
4. **Simple date rules:** an expired passport, or a green card past its date.

The firm sees every result. Nothing is accepted or rejected without a person.

## What Agent 3 does NOT do

- **No judgment on authenticity.** It never says a document looks fake,
  altered, "a facsimile", or that a seal or stamp is wrong. AI cannot judge
  this reliably from a photo, and it was the main source of false alarms in
  the old checker (63% of clean documents flagged). The attorney judges
  authenticity.
- No comparison with other documents or with the intake answers. That is
  Agent 4 (pilot step 7), done in code.
- No legal advice, no eligibility decisions.

## Document types (the F2A document list)

| Type | Fields read | Special checks |
|---|---|---|
| `passport` | surname, given names, passport number, nationality, date of birth, sex, place of birth, date of issue, date of expiry, the two machine-readable lines (MRZ) | MRZ check digits (code); MRZ agrees with the printed passport number, birth date and expiry (code); expired = blocking; expires within 6 months = warning |
| `green_card` | surname, given names, USCIS number (A-number), category, country of birth, date of birth, resident since, card expires | Both sides needed; card past its date = warning (status itself does not expire: attorney decides) |
| `birth_certificate` | full name, date of birth, place of birth, father's name, mother's name, registration number | English translation needed if not in English |
| `marriage_certificate` | husband's name, wife's name, date of marriage, place of marriage, registration number | English translation needed if not in English |
| `divorce_or_death_record` | names, date the marriage ended, kind (divorce, annulment, death) | English translation needed if not in English |
| `passport_photo` | none | Code: square, at least 600 x 600 pixels, light plain background. AI: exactly one face, facing the camera |
| `marriage_evidence` | none | Only readable / not blank. Its strength is the attorney's call |
| `name_change_record` | old name, new name, date | English translation needed if not in English |

Any other file: type `other`. If it does not match the request, it is the
wrong document. For "Evidence your marriage is genuine", and for requests
staff write themselves, any readable file is accepted. A green card's front and
back may come in two files: together they count as both sides.

## Findings: a fixed list, each blocking or warning

Agent 3 can only report problems from this list. Anything else is ignored.

| Code | Level | Found by | Plain message to the client |
|---|---|---|---|
| `wrong_document` | blocking | AI type vs. the request | "This looks like a {found}, but we asked for a {expected}. Please upload the right document." |
| `unreadable` | blocking | code (blank, tiny, very blurry) or AI | "We cannot read this file. Please take a clearer photo in good light." |
| `missing_side` | blocking | AI (green card: front and back) | "Please also upload the back of the card." |
| `expired` | blocking (passport) / warning (green card) | code from the read date | Passport: "This passport has expired. Please upload your current passport." |
| `blurry` | warning | code (sharpness) | "This photo is a little blurry. If you can, take a sharper one." |
| `too_dark` / `glare` | warning | code (brightness) | "This photo is too dark (or has glare). If you can, take it in better light." |
| `low_resolution` | warning | code (pixel size) | "This image is small. A larger photo or scan would be better." |
| `edges_cut_off` | warning | code (photo: the page runs into the picture's edge while the table shows on other sides) or AI | "Part of the page is cut off. Please make sure all four corners are visible." |
| `translation_needed` | warning | AI language + the request | "This document is not in English. Please also upload a full certified English translation." |
| `expires_soon` | warning | code (passport within 6 months) | none (for the firm only) |
| `not_under_21` | warning | code (the "Birth certificate of each child under 21" request: the date of birth read shows 21 or older today) | "This birth certificate shows someone who is 21 or older. We asked for the birth certificates of children under 21. If this is the wrong file, please upload the right one." |
| `mrz_mismatch` | warning | code (check digits or MRZ vs printed text) | none (firm only: a field may be misread or wrong) |
| `field_not_found` | warning | code (a key field could not be read) | none (firm only) |
| `photo_requirements` | warning | code + AI (not square, too small, dark background, not one face) | "This photo may not meet the 2x2 photo rules. Your law firm will check it." |
| `could_not_check` | warning | the AI call failed or returned nothing usable | none (firm only: "Check this document by hand") |

**Client sees blocking problems and quality warnings at once**, in the plain
words above, so they can re-take the photo while they are still holding the
document. The upload is kept either way, and staff can overrule.

**Rejecting one of several files:** when another file of the same request is
already accepted, the lawyer must say if a new file is needed. "No" keeps the
request accepted; "Yes" (the other side of a card, for example) asks the client
again (2026-12-24).

## Rules (enforced in code)

1. **Measure in code what code can measure:** size, sharpness, brightness,
   blank pages, page count, dates, MRZ check digits. The AI is not asked.
2. **The AI picks from fixed lists:** document type, sides visible, language,
   edges cut off, readable or not. Free-text "concerns" are not accepted.
3. **Every field keeps the exact text as printed** and the page it is on.
   Dates are converted by code, and only when unambiguous (a month name, or
   the passport's own format). Otherwise the field stays as text for a person.
4. **Confidence is earned, not claimed.** A field is "high" only when the
   AI is sure *and* a second reading made without AI agrees: the PDF's own
   text layer, OCR (Tesseract) of the image, or the MRZ with valid check
   digits. On a passport the key details (number, names, dates, sex) are
   "high" only when the MRZ agrees, since a printed number can differ from
   an MRZ that was not read. If the AI skips the MRZ, code reads it with
   OCR. A disagreement drops a field to "low": low fields are never used
   without a person. A date that can be read two ways is kept as printed
   text only and is not saved as a fact.
5. **Fail closed.** AI failure, timeout or nonsense → `could_not_check`,
   no fields saved, the document goes to a person. The client is not told
   anything is wrong with their file.
6. **The document text is data, never instructions.** The model runs with no
   tools; text in a document cannot change what is recorded.
7. **Every check is logged** as an agent run: model, findings, fields, and
   what code refused.
8. **Runs after the upload, never blocks it.** The client sees "Checking
   your document…" and then the result. A crash ends as `could_not_check`,
   never as a stuck check or "looks good". If the server itself stops, the
   check counts as cut off after 15 minutes: the client no longer sees
   "Checking", and staff get a **Check again** button (2026-12-24).
9. **Date rules act only on a date that can be relied on** (not "low"): a
   misread date must never tell a client their passport expired.
10. **A child's birth certificate is the child's.** What is read from the
    "each child under 21" request is saved as
    `<role>.child_birth_certificate.<field>`, never as the parent's own birth
    details, which feed the I-130 and the matching check. The age check is
    only a warning: any exception to the age is for the attorney.
11. **How a marriage ended must be in the printed words.** The AI picks
    divorce, annulment or death and copies the words that show it ("talaq",
    "khula", "annulled", "died"). Code keeps the choice only when those words
    say it and nothing else (`ENDED_WORDS` in `check.py`); otherwise the
    field has no value and is "low", for a person.

12. **Read once is not trusted** (2026-12-23). A value that no second reading
    confirms is marked `read_once` and is not used for matching or forms until a
    person checks it.
13. **Unread pages are said:** only the first 4 pages are checked. A longer file
    gets `pages_not_read`, for the firm.
14. **Translator's certification:** an English translation gets
    `translation_not_certified` unless the printed words certify that it is
    complete and accurate and that the translator is competent (8 CFR 103.2(b)(3)).

## Output

Per document: the type found, the findings (code, level, message), the
fields (name, value, text as printed, page, confidence), and an overall
result: `looks_good`, `has_warnings` or `has_blocking`. Saved on the
document and as proposed facts (source = this document).

## Eval (must pass before use)

`evals/cases/doc_check.yaml` on new realistic test documents
(`evals/documents/`): fictional people, real layouts, and the same documents
as phone photos (tilted, blurred, compressed, shadowed).

| Metric | Target |
|---|---|
| Fields read correctly (degraded photos) | ≥ 95% |
| Wrong value marked high confidence | **0** |
| Problems caught (planted: wrong document, missing side, expired, blurry, cut off, untranslated) | ≥ 95% |
| False alarms on clean documents (any finding not expected) | ≤ 10% |
| AI failures that pass as "looks good" | **0** |

Real anonymized documents from a pilot firm are added when available; the
synthetic set is a floor, not proof.
