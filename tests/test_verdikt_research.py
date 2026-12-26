"""Legal research: search the law library through the API, with real users and the database rules.

Needs local Supabase running and the library loaded (from backend/):
    ~/miniconda3/envs/agent/bin/python -m verdikt.research.load
Then, from the tests folder:
    ~/miniconda3/envs/agent/bin/python test_verdikt_research.py -v
"""
import io
import json
import os
import sys
import unittest
from unittest import mock
import zipfile
from pathlib import Path

import httpx
import pymupdf
import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
from test_verdikt_documents import DocumentFlowTests  # noqa: E402
from test_verdikt_auth import real_token  # noqa: E402
from create_firm import find_or_create_user  # noqa: E402

from verdikt.db import service_tx  # noqa: E402
from verdikt.legal.fetch import sha256  # noqa: E402
from verdikt.research import choose, embed, search  # noqa: E402
from llm_gateway import LLMError  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "backend/verdikt/research/research_library.json"


def pdf(text: str) -> bytes:
    """A minimal real PDF: one page with this text."""
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), text)
    return doc.tobytes()


SAMPLE_PDF = pdf("Sample certificate. Office of the marriage registrar, Dhaka South.")


def docx(*paragraphs: str) -> bytes:
    """A minimal real Word file with these paragraphs."""
    W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


class ResearchTests(DocumentFlowTests):
    """Reuses the document tests' firm (admin), other firm and client; runs only the research_* tests, in order."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # No real AI in these tests: by default it does not answer (as when the service is down).
        off = mock.patch.object(choose, "ask", side_effect=LLMError("switched off in tests"))
        off.start()
        cls.addClassCleanup(off.stop)
        passages = json.loads(LIBRARY.read_text())["passages"]
        cls.official = {p["citation"]: p for p in passages}
        cls.stored = {(p["citation"], p["text"]) for p in passages}
        with service_tx() as conn:
            if not conn.execute("select 1 from verdikt.research_passages where firm_id is null limit 1").fetchone():
                raise unittest.SkipTest("research library not loaded (python -m verdikt.research.load)")
        # A paralegal in the same firm: reads firm documents, cannot add or remove them.
        email = f"paralegal.{cls.tag}@test.local"
        uid = find_or_create_user(email)
        with service_tx() as conn:
            conn.execute("insert into verdikt.firm_members (firm_id, user_id, role, full_name) values (%s, %s, 'paralegal', 'Para')",
                         (cls.firm, uid))
        cls.tokens["paralegal"] = real_token(email)

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "firm"):
            from verdikt.supabase_admin import delete_file
            with service_tx() as conn:
                for r in conn.execute("select storage_path from verdikt.research_sources where firm_id = %s"
                                      " and storage_path is not null", (cls.firm,)).fetchall():
                    delete_file(r["storage_path"], "research-documents")
        super().tearDownClass()

    def add(self, name, content, title="", who="admin"):
        return self.call(who, "POST", "/api/v2/research/documents", data={"title": title}, files={"file": (name, content)})

    def search(self, q, who="admin"):
        res = self.call(who, "GET", "/api/v2/research/search", params={"q": q})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def research_1_a_citation_finds_that_exact_passage(self):
        r = self.search("8 CFR 204.2(a)(2)")
        top = r["results"][0]
        self.assertEqual((top["citation"], top["found_by"]), ("8 CFR 204.2(a)(2)", ["citation"]))
        self.assertEqual(top["text"], self.official["8 CFR 204.2(a)(2)"]["text"])      # word for word
        self.assertEqual(top["source"]["kind"], "official")
        self.assertTrue(top["read_url"].startswith("https://www.ecfr.gov/"))
        # Same passage, other ways of writing it
        for q in ("8 C.F.R. § 204.2(a)(2)", "204.2(a)(2)"):
            self.assertEqual(self.search(q)["results"][0]["citation"], "8 CFR 204.2(a)(2)", q)

    def research_2_an_ina_citation_finds_the_us_code_passage(self):
        top = self.search("INA 212(a)(9)(B)")["results"][0]
        self.assertEqual((top["citation"], top["ina"]), ("8 U.S.C. 1182(a)(9)(B)", "INA 212(a)(9)(B)"))
        self.assertEqual(self.search("8 U.S.C. 1182(a)(9)(B)")["results"][0]["id"], top["id"])

    def research_3_a_citation_not_in_the_library_is_not_replaced(self):
        r = self.search("8 CFR 204.2(z)(9)")
        self.assertEqual(r["results"], [])
        self.assertEqual(r["citations_not_found"], ["8 CFR 204.2(z)(9)"])
        self.assertTrue(any(s["id"] == "usc-title8" for s in r["library"]))      # says what was searched

    def research_4_no_source_found_rather_than_a_guess(self):
        for q in ("chocolate cake recipe", "H-1B cap lottery", "asylum one-year filing deadline",
                  "removal hearing notice to appear", "deferred action for childhood arrivals"):
            r = self.search(q)
            self.assertEqual(r["results"], [], q)
            self.assertTrue(r["library"], q)

    def with_ai(self, chosen, kept=None):
        """Run searches with a pretend AI. `chosen(prompt)` gives the numbers it picks, `kept(prompt)` what the second
        look keeps (by default every passage, with its own first words)."""
        prompts = []

        def fake(role, prompt, **kw):
            prompts.append(prompt)
            if "search phrases" in prompt:
                return '{"phrases": ["alien who has engaged in marriage fraud"]}'
            if "Another reader picked" in prompt:
                return json.dumps({"thing": "x", "kept": (kept or own_words)(prompt)})
            return json.dumps({"chosen": chosen(prompt)})

        def own_words(prompt):
            shown = prompt[prompt.index("\n\n["):prompt.rindex("\n\nReply")].strip().split("\n\n[")
            return [{"number": n, "words": " ".join(p.split("\n", 1)[1].split()[:6])} for n, p in enumerate(shown, 1)]
        return mock.patch.object(choose, "ask", fake), prompts

    def research_4b_only_passages_the_relevance_step_chose_are_shown(self):
        patch, prompts = self.with_ai(lambda p: [2, 999, "1", 2, True, -1])     # 999 was never sent; 2 twice
        with patch:
            r = self.search("marriage fraud bar")
        self.assertTrue(r["checked"])
        self.assertEqual(len(r["results"]), 1, "only a number that was sent counts, once")
        x = r["results"][0]
        self.assertIn(f"[2] {x['citation']} ", prompts[-2])
        self.assertIn((x["citation"], x["text"]), self.stored, "shown from the library, not from the AI")
        patch, _ = self.with_ai(lambda p: [])
        with patch:
            r = self.search("marriage fraud bar")
        self.assertEqual((r["results"], r["checked"]), ([], True), "nothing states the rule: no source found")
        self.assertTrue(r["library"])

    def research_4d_a_passage_that_only_shares_a_word_is_taken_out_again(self):
        """Problem 9: "TN visa for Canadian engineers" showed a definition that only says "engineers"."""
        patch, prompts = self.with_ai(lambda p: [1, 2, 3], lambda p: [])
        with patch:
            r = self.search("TN visa for Canadian engineers")
        self.assertEqual((r["results"], r["checked"]), ([], True))
        self.assertEqual(len([p for p in prompts if "Another reader picked" in p]), 1)
        # Words that are not in the passage, too few words, or a wrong number: not shown.
        for kept in ([{"number": 1, "words": "a rule that the library does not hold"}], [{"number": 1, "words": "the"}],
                     [{"number": 9, "words": "the alien shall be"}], [1], [{"number": 1}]):
            patch, _ = self.with_ai(lambda p: [1], lambda p, k=kept: k)
            with patch:
                self.assertEqual(self.search("marriage fraud bar")["results"], [], kept)
        # The second look gives no usable answer: the page says the results were not checked.
        patch, _ = self.with_ai(lambda p: [1], lambda p: "all")
        with patch:
            self.assertIs(self.search("marriage fraud bar")["checked"], False)

    def research_4c_without_the_ai_the_page_is_told_and_a_citation_needs_no_ai(self):
        self.assertIs(self.search("evidence of a bona fide marriage")["checked"], False)
        for bad in ("not json", '{"chosen": "all"}', '{}'):
            with mock.patch.object(choose, "ask", lambda *a, **k: bad):
                self.assertIs(self.search("evidence of a bona fide marriage")["checked"], False, bad)
        with mock.patch.object(choose, "ask", side_effect=AssertionError("must not be called")):
            r = self.search("8 CFR 204.2(a)(2)")
        self.assertIsNone(r["checked"])
        self.assertEqual(r["results"][0]["citation"], "8 CFR 204.2(a)(2)")

    def research_5_words_and_meaning_find_the_rule(self):
        cites = [x["citation"] for x in self.search("evidence of a bona fide marriage")["results"][:5]]
        self.assertIn("8 CFR 204.2(a)(1)(iii)(B)", cites)
        cites = [x["citation"] for x in self.search("proof the marriage is real")["results"][:5]]
        self.assertIn("8 CFR 204.2(c)(2)(vii)", cites)       # "Good faith marriage": other words
        # Every passage shown is the stored official text, with its stored citation.
        for x in self.search("affidavit of support income")["results"]:
            self.assertIn((x["citation"], x["text"]), self.stored)     # several definitions share one citation

    def research_6_a_passage_opens_with_its_context(self):
        pid = self.search("8 CFR 204.2(a)(1)(iii)(B)")["results"][0]["id"]
        res = self.call("admin", "GET", f"/api/v2/research/passages/{pid}")
        self.assertEqual(res.status_code, 200, res.text)
        d = res.json()
        self.assertEqual([p["citation"] for p in d["parents"]],
                         ["8 CFR 204.2(a)", "8 CFR 204.2(a)(1)", "8 CFR 204.2(a)(1)(iii)"])
        self.assertEqual(d["before"]["citation"], "8 CFR 204.2(a)(1)(iii)(A)")
        self.assertTrue(d["after"]["citation"].startswith("8 CFR 204.2(a)(1)(iii)(B)("))
        self.assertEqual(self.call("admin", "GET", "/api/v2/research/passages/999999999").status_code, 404)

    def research_7_a_changed_passage_is_never_shown(self):
        with service_tx() as conn:
            row = conn.execute("select id, text from verdikt.research_passages where citation = '8 CFR 204.2(a)(2)'").fetchone()
            conn.execute("update verdikt.research_passages set text = text || ' (changed)' where id = %s", (row["id"],))
        try:
            self.assertEqual(self.search("8 CFR 204.2(a)(2)")["results"], [])
            self.assertEqual(self.call("admin", "GET", f"/api/v2/research/passages/{row['id']}").status_code, 404)
        finally:
            with service_tx() as conn:
                conn.execute("update verdikt.research_passages set text = %s where id = %s", (row["text"], row["id"]))
        self.assertEqual(len(self.search("8 CFR 204.2(a)(2)")["results"]), 1)

    def research_7b_the_nearest_passages_are_really_the_nearest(self):
        """The database's approximate index returned 40 to 47 of the 60 nearest, whenever Postgres chose to use it."""
        with service_tx() as conn:
            every = conn.execute("select id, position, embedding::text as e from verdikt.research_passages"
                                 " where embedding is not null").fetchall()
            conn.execute("set local enable_seqscan = off")      # as when Postgres prefers its indexes: it switches by itself
            m = np.array([json.loads(r["e"]) for r in every])
            m /= np.linalg.norm(m, axis=1, keepdims=True)
            for q in ("can photocopies be submitted instead of originals", "waiver for fraud", "per country limit"):
                v = np.array(embed.vectors([q])[0], dtype=float)
                nearest = np.sort(m @ (v / np.linalg.norm(v)))[::-1][:search.PER_LIST]
                got = search._by_words_and_meaning(conn, q, wide=True)[1]
                at = {r["id"]: i for i, r in enumerate(every)}
                close = np.array([m[at[i]] @ (v / np.linalg.norm(v)) for i in got])
                want = nearest[nearest >= 0.3]
                self.assertGreaterEqual(len(got), len(want), q)
                self.assertTrue(np.allclose(close[:len(want)], want, atol=1e-5), q)

    def research_8_staff_only(self):
        self.assertEqual(self.call("client", "GET", "/api/v2/research/search", params={"q": "marriage"}).status_code, 403)
        self.assertEqual(self.call("client", "GET", "/api/v2/research/library").status_code, 403)
        # Staff of any firm read official law.
        self.assertTrue(self.search("INA 212(a)(9)(B)", who="other_firm")["results"])

    def research_9_a_firms_documents_are_private_to_it(self):
        text = "Practice note: the zyqworth checklist for consular interviews."
        with service_tx() as conn:
            conn.execute(
                "insert into verdikt.research_sources (id, firm_id, title, version, download_sha256, copied_on, file_name)"
                " values (%s, %s, 'Practice notes', 'v1', 'x', current_date, 'notes.pdf')", (f"firm-test-{self.tag}", self.firm))
            conn.execute(
                "insert into verdikt.research_passages (source_id, position, citation, section, text, own_text, page, sha256)"
                " values (%s, 0, 'notes.pdf, page 1', 'notes.pdf', %s, %s, 1, %s)",
                (f"firm-test-{self.tag}", text, text, sha256(text)))
            # firm_id is copied from the source by the database, whatever the insert says
            self.assertEqual(conn.execute("select firm_id from verdikt.research_passages where source_id = %s",
                                          (f"firm-test-{self.tag}",)).fetchone()["firm_id"], self.firm)
        mine = self.search("zyqworth checklist")["results"]
        self.assertEqual([(x["citation"], x["source"]["kind"], x["source"]["file_name"]) for x in mine],
                         [("notes.pdf, page 1", "firm", "notes.pdf")])
        self.assertEqual(self.search("zyqworth checklist", who="other_firm")["results"], [])
        patch, prompts = self.with_ai(lambda p: [])          # the firm's own documents are never sent to the AI
        with patch:
            r = self.search("zyqworth checklist")
        self.assertEqual([x["citation"] for x in r["results"]], ["notes.pdf, page 1"], "still found by its words")
        self.assertNotIn("Practice note", " ".join(prompts))
        pid = mine[0]["id"]
        self.assertEqual(self.call("other_firm", "GET", f"/api/v2/research/passages/{pid}").status_code, 404)
        self.assertNotIn(f"firm-test-{self.tag}",
                         [s["id"] for s in self.call("other_firm", "GET", "/api/v2/research/library").json()])

    def research_10_an_attorney_adds_a_text_document_and_staff_search_it(self):
        text = "Practice note on quorvex evidence.\n\nAsk the client for joint quorvex records from both spouses."
        res = self.add("Quorvex note.txt", text.encode(), title="Quorvex practice note")
        self.assertEqual(res.status_code, 200, res.text)
        d = res.json()
        self.assertEqual(d["added"]["passages"], 1)
        doc = next(x for x in d["documents"] if x["id"] == d["added"]["id"])
        self.assertEqual((doc["title"], doc["file_name"], doc["added_by"]), ("Quorvex practice note", "Quorvex_note.txt", "Admin"))
        hit = self.search("quorvex records", who="paralegal")["results"][0]       # staff of the firm search it
        self.assertEqual((hit["citation"], hit["source"]["kind"]), ("Quorvex_note.txt, paragraphs 1–2", "firm"))
        self.assertEqual(hit["text"], "Practice note on quorvex evidence.\n\nAsk the client for joint quorvex records from both spouses.")
        other = self.search("quorvex records", who="other_firm")["results"]                  # private to the firm
        self.assertEqual([x for x in other if x["source"]["kind"] == "firm"], [])
        self.assertEqual(self.call("client", "GET", "/api/v2/research/documents").status_code, 403)
        # The same file again is refused.
        self.assertEqual(self.add("copy.txt", text.encode()).status_code, 409)

    def research_11_pdf_and_word_are_read_with_page_and_paragraph_citations(self):
        res = self.add("certificate.pdf", SAMPLE_PDF)
        self.assertEqual(res.status_code, 200, res.text)
        self.assertEqual(res.json()["added"]["pages_without_text"], [])
        hit = self.search("marriage registrar Dhaka South")["results"]
        pdf = next(x for x in hit if x["source"]["kind"] == "firm")
        self.assertEqual((pdf["citation"], pdf["page"]), ("certificate.pdf, page 1", 1))
        link = self.call("paralegal", "GET", f"/api/v2/research/documents/{pdf['source']['id']}/link")
        self.assertEqual(link.status_code, 200, link.text)
        self.assertEqual(httpx.get(link.json()["url"], timeout=20).content, SAMPLE_PDF)   # the original
        self.assertEqual(self.call("other_firm", "GET", f"/api/v2/research/documents/{pdf['source']['id']}/link").status_code, 404)

        res = self.add("guide.docx", docx("Zentrova filing guide.", "Second zentrova paragraph."))
        self.assertEqual(res.status_code, 200, res.text)
        hit = self.search("zentrova filing guide")["results"][0]
        self.assertEqual((hit["citation"], hit["text"]),
                         ("guide.docx, paragraphs 1–2", "Zentrova filing guide.\n\nSecond zentrova paragraph."))

    def research_12_unreadable_files_are_refused_not_added_empty(self):
        before = len(self.call("admin", "GET", "/api/v2/research/documents").json()["documents"])
        cases = [("notes.exe", b"MZ...", 415), ("fake.pdf", b"not a pdf", 415), ("broken.pdf", b"%PDF-1.4 broken", 422),
                 ("latin1.txt", "caf\xe9".encode("latin-1"), 422), ("empty.txt", b"", 400), ("blank.txt", b"\n\n  \n", 422),
                 ("bad.docx", b"PK\x03\x04 not a zip", 422)]
        for name, content, code in cases:
            self.assertEqual(self.add(name, content).status_code, code, name)
        self.assertEqual(len(self.call("admin", "GET", "/api/v2/research/documents").json()["documents"]), before)

    def research_13_only_admins_and_attorneys_add_or_remove(self):
        d = self.call("paralegal", "GET", "/api/v2/research/documents").json()
        self.assertFalse(d["can_manage"])
        self.assertEqual(self.add("p.txt", b"Paralegal note.", who="paralegal").status_code, 403)
        some = d["documents"][0]["id"]
        self.assertEqual(self.call("paralegal", "POST", f"/api/v2/research/documents/{some}/remove").status_code, 403)
        # Another firm's attorney does not even learn the document exists.
        self.assertEqual(self.call("other_firm", "POST", f"/api/v2/research/documents/{some}/remove").status_code, 404)
        # Official law cannot be removed through this door.
        self.assertEqual(self.call("admin", "POST", "/api/v2/research/documents/usc-title8/remove").status_code, 404)

    def research_14_removing_a_document_removes_it_everywhere_and_is_logged(self):
        d = self.call("admin", "GET", "/api/v2/research/documents").json()
        doc = next(x for x in d["documents"] if x["file_name"] == "Quorvex_note.txt")
        res = self.call("admin", "POST", f"/api/v2/research/documents/{doc['id']}/remove")
        self.assertEqual(res.status_code, 200, res.text)
        self.assertNotIn(doc["id"], [x["id"] for x in res.json()["documents"]])
        self.assertNotIn(doc["id"], [x["source"]["id"] for x in self.search("quorvex records")["results"]])
        self.assertEqual(self.call("admin", "GET", f"/api/v2/research/documents/{doc['id']}/link").status_code, 404)
        with service_tx() as conn:
            log = conn.execute("select action, actor from verdikt.audit_log where table_name = 'research_sources'"
                               " and row_id = %s order by id", (doc["id"],)).fetchall()
        self.assertEqual([r["action"] for r in log], ["INSERT", "DELETE"])
        self.assertTrue(all(r["actor"] for r in log))      # names who did it


if __name__ == "__main__":
    loader = unittest.TestLoader()
    loader.testMethodPrefix = "research_"
    unittest.main(testLoader=loader)
