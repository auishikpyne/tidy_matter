# Tidy Matter

**Case preparation software for small U.S. immigration law firms.** The client answers questions and uploads papers. Tidy Matter checks them and prepares the government forms. The lawyer approves every step.

[Watch the 4-minute demo](demo/verdikt_portfolio_final.mp4) · [How a case moves](#one-case-start-to-finish) · [How it's built](#how-its-built) · [Test results](#does-it-work) · [My portfolio](https://auishikpyne.github.io)

![The Tidy Matter home page](docs/images/home.png)

> The project was called Verdikt until December 2026. You'll still hear that name in the video and see it in some folder names.

## The problem

Say a green card holder in Texas wants to bring his wife over from Bangladesh. His lawyer has to collect his history, her history, a passport, a birth certificate, a marriage certificate and more. Then someone at the firm types all of it into long government forms by hand.

The typing is slow, but the small mistakes are worse. A name is spelled one way on the passport and another way on the marriage certificate. A scan has its bottom edge cut off. Nobody notices for weeks, and then the government writes back asking for more evidence.

I'm building Tidy Matter to catch those problems on the day they happen, and to take the retyping away.

## What changes for the firm

| Today | With Tidy Matter |
|---|---|
| Staff chase clients by phone and email for answers | The client answers a short interview online, in plain words |
| A bad scan is found weeks later | The client is told soon after uploading, and can replace it before sending |
| Someone compares names and dates across papers by eye | Every detail is compared side by side, and differences are flagged |
| The same facts are typed into form after form | Forms are filled from checked facts, and each answer shows where it came from |
| "Did we check everything?" | A final checklist blocks approval until everything is done |

## One case, start to finish

Meet Rafiqul, a green card holder, and his wife Farzana, who lives in Bangladesh. They're made up, and so are their papers.

```mermaid
flowchart LR
    A["1. Interview"] --> B["2. Strategy"]
    B --> C["3. Documents"]
    C --> D["4. Compare"]
    D --> E["5. Forms"]
    E --> F["6. Final review"]
    F --> G["Lawyer files<br/>with USCIS"]

    classDef client fill:#e0ecff,stroke:#2f5fa8,color:#10233f
    classDef lawyer fill:#e6f6ea,stroke:#2e7d46,color:#12351f
    classDef code fill:#f4f1ea,stroke:#8a8172,color:#2c2922
    class A,C client
    class B,F,G lawyer
    class D,E code
```

Blue steps start with the client. Beige steps are prepared by code. Green steps are the lawyer's decisions. **Open any step below to see it.**

<details open>
<summary><b>1. The client answers a short interview</b></summary>
<br>

The firm sends Rafiqul a sign-in link by email, so there's no password to remember. He answers one question at a time, the way he'd talk to a paralegal: *"We got married on 5 February 2024 in Sylhet."*

AI turns that sentence into a date and a place, and keeps his exact words next to it. If an answer isn't clear, it asks again. If he mentions an arrest or a visa refusal, the lawyer gets a warning.

**Who decides:** the firm marks each answer correct or wrong.

</details>

<details>
<summary><b>2. The lawyer gets a recommended path, with the law behind it</b></summary>
<br>

Nine rules, written in code, check whether the case qualifies. The same facts always give the same result. Each reason quotes the official law word for word and links to the source.

![A recommended strategy with exact legal quotes](docs/images/strategy.png)

**Who decides:** the lawyer accepts it, or rejects it and says why.

</details>

<details>
<summary><b>3. The client uploads documents, and bad ones are caught early</b></summary>
<br>

Rafiqul sees one simple list and can upload straight from his phone. Each file is checked when it arrives. Is it the right document? Can it be read? Is part of it cut off? Is a translation missing?

![The client's document page](docs/images/client-portal.png)

**Who decides:** the firm looks at every document and accepts it, or sends it back with a reason.

</details>

<details>
<summary><b>4. Every detail is compared across the papers</b></summary>
<br>

Names, birth dates and the marriage date are lined up from every place they appear. No AI is used here, just code comparing values.

![Names and dates compared across documents](docs/images/details-match.png)

**Who decides:** if something differs, a lawyer has to look at it and leave a note before the case can go on.

</details>

<details>
<summary><b>5. The forms fill themselves from checked facts</b></summary>
<br>

Tidy Matter prepares two forms: the I-130 (the petition for a relative) and the I-130A (information about the spouse). Every answer shows its source. If two sources disagree, the box stays empty until the lawyer chooses.

![Form answers, each with its source](docs/images/forms.png)

**Who decides:** the firm confirms the answers. Only confirmed ones go into the final PDF.

</details>

<details>
<summary><b>6. The lawyer does a final review</b></summary>
<br>

In this picture, one answer hasn't been confirmed yet, so the case can't be approved. The older approval no longer counts either, because something changed after it was given. That's on purpose.

![The final checklist, blocking approval because one answer is unconfirmed](docs/images/final-review.png)

The page also lists the boxes the app left blank, so nothing is skipped quietly.

**Who decides:** the lawyer. Tidy Matter never files anything with the government.

</details>

### Looking up the law

Lawyers can also search the law directly. They see the official text, its citation and a link to the source. If the library has no answer, it says so.

![Searching for a regulation by its citation](docs/images/legal-research.png)

## The idea behind it

In this work, a confident wrong answer is worse than no answer. That shaped most of my decisions:

1. **AI reads. Code decides. People approve.** AI is used where language and images are messy. Anything that must be exact, such as eligibility, comparing details and filling forms, is ordinary code.
2. **When unsure, ask.** An unclear reply gets a follow-up question. An unclear document goes to a person.
3. **Everything has a source.** You can trace a box on a form back to the document or the sentence it came from.
4. **The AI never writes the law.** Legal text comes from a stored copy of official sources.

## How it's built

```mermaid
flowchart TB
    U["Client portal and firm workspace<br/>Next.js, React, TypeScript"] --> API["Backend<br/>FastAPI, Python"]
    API --> AI["AI steps<br/>interview, document reading,<br/>search help"]
    API --> R["Plain code<br/>rules, comparison, forms,<br/>final checklist"]
    API --> DB[("Supabase<br/>Postgres, sign-in, files")]
```

| Part | What does the work | AI? |
|---|---|---|
| [Interview](docs/agents/01-intake.md) | Claude Haiku 5.5 reads each reply, then code checks the result | Yes |
| [Strategy](docs/agents/02-strategy.md) | Rules in code, with quotes from a stored law library | No |
| [Document check](docs/agents/03-document-check.md) | Qwen3.7 Plus reads the image, then code checks what it read | Yes |
| [Comparing details](docs/agents/04-cross-match.md) | Code | No |
| [Forms](docs/agents/05-forms.md) | Code fills the PDF, then reads each box back to confirm it | No |
| [Final review](docs/gate-3-final-filing.md) | Code runs the checklist and the lawyer approves | No |
| [Legal research](docs/legal-research.md) | Search over 2,350 stored passages. AI helps pick the relevant ones | Partly |

<details>
<summary><b>Engineering choices worth a look</b></summary>
<br>

- **Firms are separated inside the database.** Postgres row-level security decides who can see what, so it doesn't depend on the screens getting it right.
- **History can't be rewritten.** Approvals and the audit log are append-only.
- **An approval belongs to one exact package.** Change an answer afterwards and the lawyer has to approve again.
- **Each part has a written contract.** The pages linked in the table say what each part may do, and what it must never do.
- **AI output is treated as a claim to check.** Dates, choices and document details go through code before they're used.

</details>

## Does it work?

It's ready to be tried on invented cases. It isn't ready for real clients yet. These are the results from 24 and 25 December 2026, including the ones I'm not happy with.

| What I tested | Result |
|---|---|
| Whole cases, from first question to finished PDF | 19 of 19 runs passed. 15 produced forms with no wrong boxes, and 4 correctly stopped early |
| Interview, 227 replies it had never seen | No wrong answers saved on the first try. **93% fully understood, and my target is 95%** |
| Reading documents, 64 files | 350 of 360 details read correctly. The other 10 were held back for a person |
| Automated tests | 183 rule tests and 133 database tests pass |
| Full test plan, 254 checks | 162 pass, 37 partly pass, **14 fail, 41 not run yet** |

**What these numbers don't prove:** the clients and papers were invented, the whole-case runs didn't click through the screens, and no lawyer has checked the finished forms yet.

One bug from this testing stayed with me. If a client corrected an earlier answer while on a later question, the app ignored it and told nobody. Now the lawyer sees the client's exact words with a red warning.

[Read the full results](docs/testing/AI_AND_WHOLE_CASE_RESULTS_2026-12-24.md) · [See two finished sample forms](docs/testing/whole_case_pdfs/)

This is a public copy of the project. The full test plan and raw results are in my private working repository, and I'm happy to walk through them.

## What's next

- [ ] Get the interview past 95%, then finish the remaining tests
- [ ] Have immigration lawyers check finished sample cases by hand
- [ ] Independent security review, before any real client data
- [ ] More family case types. Today it handles one: a green card holder petitioning for a spouse abroad

## Run it yourself

<details>
<summary><b>Setup steps</b></summary>
<br>

You'll need Node.js 20 or newer, Python 3.11 or newer, Docker, and [OpenCode](https://opencode.ai) with access to the AI models.

```bash
# 1. Install
npm install
pip install -r backend/requirements.txt

# 2. Start the local database
npx supabase start

# 3. Add your settings, using the values from `npx supabase status`
cp backend/.env.example backend/.env
# Also create .env.local with NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY

# 4. Load the law library
(cd backend && python -m verdikt.research.load)
```

Then start each of these in its own terminal:

```bash
opencode serve --port 4096 --hostname 127.0.0.1
```

```bash
cd backend && python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

```bash
npm run dev
```

A new database has no law firm in it, so create one:

```bash
cd backend && python scripts/create_firm.py --firm "Example Immigration Law" --name "Jane Attorney" --email jane@example.com
```

Open [localhost:3000](http://localhost:3000) and sign in with that email. On your own computer, the sign-in message appears in the local test inbox at [localhost:54324](http://localhost:54324). To see a full case without any setup, watch the video.

To run one set of rule tests, which don't need AI:

```bash
PYTHONPATH=backend:tests python -m unittest -v tests/test_forms_rules.py
```

</details>

<details>
<summary><b>Where things are</b></summary>
<br>

| Folder | What's inside |
|---|---|
| `src/` | The website: client portal and firm workspace |
| `backend/verdikt/` | The backend, with one folder for each main part |
| `supabase/` | Database tables, access rules and their tests |
| `tests/` and `evals/` | Automated tests, and scoring for the AI |
| `docs/` | How each part works, and the test results |
| `demo/` | The video and its subtitles |

</details>

## About

Designed and built by **Auishik Pyne**. If you work in immigration law, or you're hiring people who build AI products, I'd be glad to talk. You can reach me through [my portfolio](https://auishikpyne.github.io).

*Tidy Matter is software for law firms. It isn't a law firm and doesn't give legal advice. Every person and document in this repository is fictional.*
