# Legal research (contract)

Status: draft, 2026-12-01. Code: `backend/verdikt/research/`. Page: Legal
research in the firm menu (`/firm/research`).

## Job

Lawyers find the law: the exact text, with its exact citation, from official
sources and from their firm's own documents. It is **its own section**, not
part of any case.

The standard: **nothing on the screen may be wrong.** Code checks every
quote and citation before it is shown; what cannot be checked is not shown.

## Version 1: search only (no AI writing)

The lawyer types words, a question, or a citation ("8 CFR 204.2(a)(2)",
"INA 204(c)", "evidence of a bona fide marriage"). Verdikt shows passages:

- the **exact text**, read from the stored official copy (never typed by AI);
- the **exact citation** (and the INA number for a U.S. Code section), the
  section's heading, the source, its version and the date it was copied;
- a link to the **official site** to read the whole section;
- the **parent provision** and the passages around it, to read in context.

No AI writes anything in version 1. The words on the screen are the source's
words. (A short AI answer, with every sentence checked against a cited passage,
comes later, only after the test questions below pass.)

## Sources

**Official law** (copied by `verdikt.research.fetch`, pinned versions, a
sha256 of every downloaded file and every passage):

- U.S. Code Title 8 (INA), from the Office of the Law Revision Counsel:
  family-based sections (see `research/sources.py`).
- 8 CFR and 22 CFR, from the eCFR (Office of the Federal Register / GPO):
  family petitions, evidence and translations, affidavit of support,
  conditional residence, immigrant visas at the consulate.

Not yet: the USCIS Policy Manual and the Foreign Affairs Manual (9 FAM). Until
they are added, a question about them gets "no source found", never an answer
from memory.

**Firm documents** (`research/firm_docs.py`, "Firm documents" on the page):
a firm adds its own documents (PDF, Word .docx or UTF-8 text: memos, guides,
practice notes).

- Admins and attorneys add and remove them; all of the firm's staff search
  and open them. Other firms never see them (database rule), not even that
  they exist. Saved as the signed-in user, so the audit log names who added
  or removed each one.
- Always labeled "Firm document", never mixed with official law in the labels.
- The text is shown exactly as read from the file. Cited by file name and page
  (PDF) or paragraph numbers (Word, text).
- PDF pages with no text layer (scans) are reported as not searchable. There
  is no OCR, because OCR can misread words. A file with no readable text, a
  damaged or password-protected file, or a file whose contents do not match
  its type is refused; nothing is added half-read.
- The original file is kept in its own private storage bucket
  (`research-documents`, apart from clients' case documents) and opened
  through a link that works for 2 minutes. The same file is added once.

## How it finds passages

1. **Citation:** a citation in the query ("204.2(a)(1)(i)", "INA 212(a)(9)(B)")
   is matched exactly first.
2. **Words:** full-text search over the passage text and headings.
3. **Meaning:** a local model (no text leaves the server) finds passages that
   say the same thing in other words ("proof the marriage is real" finds
   "bona fides of the marriage").
4. The three lists are merged and ranked. Results below a confidence bar are
   left out. If nothing clears it: **"No source found in the library."** with
   the sources the library holds, never a guess.

5. **Relevance check** (added 2026-12-23, `research/choose.py`): an AI suggests
   up to three search phrases and picks, by number, which stored passages are
   about the question. It never writes law or a citation, and firm documents are
   never sent to it. If it does not answer, the word search is shown with a
   warning.
6. **Second look** (added 2026-12-24): the AI reads each picked passage again,
   alone with the search, and must copy the words that state a rule about that
   exact thing. Code checks the words are really in the passage; if not, it is
   not shown. This stops law that only shares a word with the search.

   **Scores on 2026-12-24 with the app's own AI:** citations 10/10; known
   questions 44/45; unseen questions 18/20 (90%, target 95%); topics not in the
   library 39/39 show "No source found". The second look removed one unrelated
   passage and no correct one. A second set of
   unseen questions is kept private, to be scored once.

## Checks (fail closed)

- Every passage shown is read from the database by its id, and its text must
  match its stored sha256. A mismatch shows nothing for that passage.
- Every citation shown is the passage's own stored citation: none are built
  from the query or by AI.
- The fetch stops with an error when a section or paragraph number is not
  where expected; nothing is filled in.
- Firm documents: a file that cannot be read gives an error, not an empty
  document.

## What it cannot guarantee (measured instead)

- **Finding everything relevant.** Measured with test questions
  (`evals/cases/research.yaml`): for each, the passages a correct search must
  return. Targets before a firm relies on it: the right passage in the top 5
  for at least 95% of questions; "no source found" for questions the library
  cannot answer. An attorney reviews the test questions.
  Run: `~/miniconda3/envs/agent/bin/python evals/run_research_eval.py`.

  **Scores on 2026-12-01 (draft questions, not yet attorney-reviewed): below target.**
  Citations 10/10; questions 36/45 (80%); "no source found" 8/9. Combined 84%
  against the 95% target. Known gaps: lawyer shorthand not in the law's words
  ("F2A"); different word forms ("presence" vs "unlawfully present"); some
  right passages rank 6th to 18th. Settings chosen by measurement: meaning bar
  0.55 (0.45 let off-topic questions through); rare words weigh more in the
  words bar. Until the targets are met, firms should treat search as a way
  to find passages, not as proof that nothing else applies.
- **Legal judgment** (how a rule applies to a client) stays the lawyer's.
  The page says so.

## Who may use it

Firm staff (admin, attorney, paralegal). Clients never. Each firm sees only its
own uploaded documents; official law is shared.
