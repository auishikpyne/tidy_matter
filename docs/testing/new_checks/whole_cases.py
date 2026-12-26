"""Whole cases R1 to R12, from "new case" to the finished PDF, with the app's real AI.

    ~/miniconda3/envs/agent/bin/python docs/testing/new_checks/whole_cases.py --out FOLDER [--only c01a,c12] [--workers 5]

Needs local Supabase and the AI gateway on port 4096. Everything goes through the app's own addresses. Only the throwaway firm
and its sign-ins are made directly (the app has no sign-up), and it is removed at the end. All people are invented.

The answer key is written here, from the invented story, before the case runs. The pretend lawyer confirms a suggestion only
when it equals the key. A wrong suggestion is noted and corrected, as a careful lawyer would. Then EVERY box of the finished PDF
is compared with the key: a filled box must hold the right value, and every other box must be empty.
Do not run together with the tests in tests/.
"""
import argparse
import json
import re
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for p in ("backend", "backend/scripts", "tests", "evals/documents", "docs/testing/new_checks"):
    sys.path.insert(0, str(ROOT / p))
import pymupdf  # noqa: E402

import make_documents as md  # noqa: E402
import new_documents as nd  # noqa: E402
from test_verdikt_filing import FilingTests as T  # noqa: E402
from test_verdikt_auth import real_token  # noqa: E402
from verdikt.db import service_tx  # noqa: E402
from verdikt.forms import FORMS  # noqa: E402
from verdikt.forms import engine  # noqa: E402

FILES = ROOT / "evals/documents/files"
US = "United States"
BD = "Bangladesh"


def call(who, method, path, ok=(200, 201), **kw):
    r = T._call(who, method, "/api/v2" + path, **kw)
    if ok and r.status_code not in ok:
        raise RuntimeError(f"{who} {method} {path}: {r.status_code} {r.text[:300]}")
    return r


# ---------------------------------------------------------------- the invented people
def person_data(n: int, city: str) -> dict:
    """What only the clients know. `n` makes every case different, so a mix-up between cases shows."""
    return {
        "petitioner": {
            "about": {"city_of_birth": "Dhaka", "country_of_birth": BD, "has_other_name": "no", "lpr_through_adoption": "no", "filed_before": "no"},
            "home": {"home": {"street": f"{100 + n} Maple Avenue", "unit": "apt", "unit_no": f"{n}B", "city": "Jackson Heights", "state": "NY",
                              "zip": f"113{n:02d}", "country": US, "from": "2019-07-01"}, "mailing_same": "yes"},
            "previous": {"lived_5_years": "yes"},
            "work": {"working": "yes", "job": {"employer": f"Queens Grocery {n} Inc", "occupation": "Store Manager", "street": f"{200 + n} Roosevelt Avenue",
                                               "city": "Woodside", "state": "NY", "zip": "11377", "country": US, "from": "2020-03-02"}, "had_previous_job": "no"},
            "parents": {"parent1": {"family": "Hasan", "given": "Abdul", "dob": "1960-05-04", "sex": "male", "birth_city": "Dhaka", "birth_country": BD, "city": "Dhaka", "country": BD},
                        "parent2": {"family": "Khatun", "given": "Rahima", "middle": "Bibi", "dob": "1965-11-23", "sex": "female", "birth_city": "Comilla", "birth_country": BD, "city": "Dhaka", "country": BD}},
            "contact": {"phone": f"71855501{n:02d}", "mobile": f"91755502{n:02d}", "email": f"pet{n}@example.test"}},
        "beneficiary": {
            "about": {"city_of_birth": city, "country_of_birth": BD, "has_other_name": "no", "other_petition": "no"},
            "home": {"home": {"street": f"House {n}, Road 7", "city": city, "province": f"{city} Division"[:20], "postal": f"31{n:02d}", "country": BD, "from": "2022-06-01"}},
            "previous": {"lived_5_years": "no", "previous_home": {"street": f"{n} Station Road", "city": "Moulvibazar", "province": "Sylhet", "postal": "3200", "country": BD,
                                                                   "from": "2015-01-10", "to": "2022-05-31"}},
            "work": {"working": "yes", "job": {"employer": f"Green School {n}", "occupation": "Teacher", "street": f"{300 + n} Airport Road", "city": city, "province": city,
                                               "postal": "3100", "country": BD, "from": "2023-01-10"},
                     "had_previous_job": "yes", "previous_job": {"employer": f"Sunrise Books {n}", "occupation": "Clerk", "street": f"{400 + n} Mirabazar", "city": city, "province": city,
                                                                "postal": "3100", "country": BD, "from": "2019-02-01", "to": "2023-01-09"}},
            "parents": {"parent1": {"family": "Islam", "given": "Nurul", "middle": "Md", "dob": "1962-02-14", "sex": "male", "birth_city": "Habiganj", "birth_country": BD, "city": city, "country": BD},
                        "parent2": {"family": "Begum", "given": "Roksana", "dob": "1970-09-08", "sex": "female", "birth_city": "Sunamganj", "birth_country": BD, "city": city, "country": BD}},
            "contact": {"phone": f"88017110001{n:02d}", "mobile": f"88018110001{n:02d}", "email": f"ben{n}@example.test"}}}


BASE = {"pet": md.PET, "ben": md.BEN, "date": "2024-02-05", "city": "Sylhet"}
FARHANA = {"pet": dict(md.PET, given="RAFIQ", dob=(1988, 12, 21), uscis="218-440-917", since=(2018, 4, 9), card_expires=(2028, 4, 8), card_no="IOE0918800"),
           "ben": dict(md.BEN, given="FARHANA", dob=(1996, 4, 13), passport="A06712835", father="MD. NAZRUL ISLAM", mother="ROKEYA BEGUM", brn="19969113524006871"),
           "date": "2024-05-02", "city": "Sylhet", "reg": "NK-2024-0381"}


def iso(d):
    return f"{d[0]}-{d[1]:02d}-{d[2]:02d}"


def truth(who: dict, data: dict, change: dict | None = None) -> dict:
    """The right value for every form question, from the story alone."""
    p, b, P, B = data["petitioner"], data["beneficiary"], who["pet"], who["ben"]
    t: dict[str, dict[str, str]] = {"i130": {}, "i130a": {}}

    def put(form, key, obj, names):
        for k in names:
            t[form][f"{key}.{k}"] = obj.get(k, "") if obj else ""
    ADDR = ("street", "unit", "unit_no", "city", "state", "zip", "province", "postal", "country")
    i, a = t["i130"], t["i130a"]
    i.update({"relationship": "spouse", "lpr_through_adoption": "no", "petitioner.a_number": P["uscis"].replace("-", ""), "petitioner.family_name": P["surname"],
              "petitioner.given_name": P["given"], "petitioner.middle_name": "", "petitioner.city_of_birth": "Dhaka", "petitioner.country_of_birth": BD,
              "petitioner.date_of_birth": iso(P["dob"]), "petitioner.sex": "male", "petitioner.mailing_same": "yes", "petitioner.times_married": "1",
              "petitioner.marital_status": "married", "petitioner.marriage_date": who["date"], "petitioner.marriage_city": who["city"], "petitioner.marriage_country": BD,
              "petitioner.status": "lpr", "petitioner.class_of_admission": P["category"], "petitioner.date_of_admission": iso(P["since"]), "petitioner.lpr_through_marriage": "no",
              "beneficiary.family_name": B["surname"], "beneficiary.given_name": B["given"], "beneficiary.middle_name": "", "beneficiary.city_of_birth": b["about"]["city_of_birth"],
              "beneficiary.country_of_birth": BD, "beneficiary.date_of_birth": iso(B["dob"]), "beneficiary.sex": "female", "beneficiary.other_petition": "no",
              "beneficiary.phone": b["contact"]["phone"], "beneficiary.mobile": b["contact"]["mobile"], "beneficiary.email": b["contact"]["email"],
              "beneficiary.times_married": "1", "beneficiary.marital_status": "married", "beneficiary.marriage_date": who["date"], "beneficiary.marriage_city": who["city"],
              "beneficiary.marriage_country": BD, "beneficiary.consulate_city": "Dhaka", "beneficiary.consulate_country": BD, "petitioner.filed_before": "no",
              "petitioner.phone": p["contact"]["phone"], "petitioner.mobile": p["contact"]["mobile"], "petitioner.email": p["contact"]["email"]})
    ph, bh, bp = p["home"]["home"], b["home"]["home"], b["previous"]["previous_home"]
    put("i130", "petitioner.mailing", ph, ADDR); put("i130", "petitioner.home", ph, ADDR); put("i130", "beneficiary.us_address", ph, ADDR[:6])
    i["petitioner.home.dates.from"] = ph["from"]
    put("i130", "petitioner.previous_home", None, ADDR); i["petitioner.previous_home.dates.from"] = i["petitioner.previous_home.dates.to"] = ""
    put("i130", "beneficiary.home", bh, ADDR)
    put("i130a", "home", bh, ADDR); a["home.dates.from"] = bh["from"]
    put("i130a", "previous_home", bp, ADDR); a["previous_home.dates.from"], a["previous_home.dates.to"] = bp["from"], bp["to"]
    put("i130a", "last_abroad", bh, ("street", "unit", "unit_no", "city", "province", "postal", "country")); a["last_abroad.dates.from"] = bh["from"]
    for form, pre, src in (("i130", "petitioner.", p), ("i130a", "", b)):
        for par in ("parent1", "parent2"):
            o = src["parents"][par]
            for k in ("family", "given", "middle"):
                t[form][f"{pre}{par}.name.{k}"] = o.get(k, "")
            for k in ("dob", "sex", "birth_country", "city", "country") + (("birth_city",) if form == "i130a" else ()):
                t[form][f"{pre}{par}.{k}"] = o[k]
        for key, o in (("job1", src["work"].get("job")), ("job2", src["work"].get("previous_job"))):
            t[form][f"{pre}{key}.employer"] = o["employer"] if o else ""
            t[form][f"{pre}{key}.occupation"] = o["occupation"] if o else ""
            put(form, f"{pre}{key}.address", o, ADDR)
            t[form][f"{pre}{key}.dates.from"] = o["from"] if o else ""
            if key == "job2":
                t[form][f"{pre}{key}.dates.to"] = o["to"] if o else ""
    for r in ("petitioner", "beneficiary"):
        for k in ("family", "given", "middle"):
            i[f"{r}.other_name.{k}"] = ""
    a.update({"a_number": "", "family_name": B["surname"], "given_name": B["given"], "middle_name": "", "phone": b["contact"]["phone"],
              "mobile": b["contact"]["mobile"], "email": b["contact"]["email"]})
    i.update(change or {})
    for fid, form in {f.id: f for f in FORMS["F2A_CONSULAR"]}.items():
        keys = {q.key for q in form.questions}
        assert keys == set(t[fid]), (fid, sorted(keys ^ set(t[fid])))
    return t


# ---------------------------------------------------------------- the client's words
SAY = {"petitioner_status": "I have a green card.",
       "marriage": "We got married on 5 February 2024 in Sylhet, Bangladesh. It is registered with the Kazi office and we have the certificate.",
       "prior_marriages": "No, this is the first marriage for both of us.",
       "lpr_through_prior_marriage": "No, I got it through the visa lottery.",
       "immigration_history": "No, she never had any problem with U.S. immigration.",
       "criminal_history": "No, neither of us was ever arrested or charged.",
       "children": "No, she has no children.",
       "finances": "Yes, I work full time. We earn about 52000 dollars a year. I live alone.",
       "location_and_filing": "She lives in Sylhet, Bangladesh. No, we have not sent the I-130 yet."}
KNOW = {"petitioner.immigration_status": "permanent_resident", "marriage.date": "2024-02-05", "marriage.city": "sylhet", "marriage.country": "bangladesh",
        "marriage.legally_registered": "yes", "marriage.certificate_available": "yes", "petitioner.had_prior_marriage": "no", "beneficiary.had_prior_marriage": "no",
        "beneficiary.us_immigration_issues": "no", "petitioner.criminal_history": "no", "beneficiary.criminal_history": "no",
        "beneficiary.children_unmarried_under_21": 0, "petitioner.employment_status": "employed", "petitioner.annual_income": 52000, "household.size": 1,
        "beneficiary.current_city": "sylhet", "beneficiary.current_country": "bangladesh", "beneficiary.in_united_states": "no", "case.i130_already_filed": "no"}


# ---------------------------------------------------------------- the papers
def draw(who: dict) -> dict[str, tuple[str, bytes]]:
    """This couple's papers, by request name. The base couple's come from the same page maker."""
    P, B = who["pet"], who["ben"]
    d = tuple(int(x) for x in who["date"].split("-"))
    full, hfull = f"{B['given']} {B['surname']}", f"{P['given']} {P['surname']}"
    birth = [("FARZANA ISLAM", full), ("14/03/1996", f"{B['dob'][2]:02d}/{B['dob'][1]:02d}/{B['dob'][0]}"), ("MD. NURUL ISLAM", B["father"]), ("ROKSANA BEGUM", B["mother"]),
             ("19969113524006817", B["brn"])]
    if full != "FARZANA ISLAM":
        birth += [("ফারজানা ইসলাম", "ফারহানা ইসলাম"), ("Fourteenth March Nineteen Hundred Ninety Six", "Thirteenth April Nineteen Hundred Ninety Six"),
                  ("১৪/০৩/১৯৯৬", "১৩/০৪/১৯৯৬"), ("চৌদ্দই মার্চ উনিশশো ছিয়ানব্বই", "তেরোই এপ্রিল উনিশশো ছিয়ানব্বই")]
    wed = [("RAFIQUL HASAN", hfull), ("FARZANA ISLAM", who.get("cert_name", full)), ("Md. Nurul Islam", B["father"].title()), ("5 February 2024", md.long_date(d)),
           ("NK-2024-0318", who.get("reg", "NK-2024-0318"))]
    return {"Green card (front and back)": ("green_card.pdf", md.image_pdf(md.green_card_front(P), md.green_card_back(P))),
            "Passport (photo page)": ("passport.jpg", jpg(md.passport(B))),
            "Birth certificate": ("birth.pdf", nd.with_people(lambda: md.birth_certificate(True), birth)[1]),
            "Marriage certificate": ("marriage.pdf", nd.with_people(md.nikah_nama_translation, wed)[1]),
            "Passport-style photo": ("photo.jpg", (FILES / "photo_good.jpg").read_bytes()),
            "Evidence your marriage is genuine": ("wedding_invitation.jpg", (FILES / "wedding_invitation_phone.jpg").read_bytes())}


def jpg(im) -> bytes:
    import io
    b = io.BytesIO(); im.convert("RGB").save(b, "JPEG", quality=92)
    return b.getvalue()


def join(*pdfs: bytes) -> bytes:
    out = pymupdf.open()
    for p in pdfs:
        out.insert_pdf(pymupdf.open(stream=p, filetype="pdf"))
    return out.tobytes()


def divorce(husband, wife, ended, father="Abdul Hasan") -> bytes:
    y, m, d = ended
    return nd.with_people(md.divorce_certificate, [("RAFIQUL HASAN", husband), ("NASIMA BEGUM", wife), ("Abdul Hasan", father), ("21 August 2020", md.long_date((y, m - 3, d))),
                                                   ("19 November 2020", md.long_date(ended)), ("02 December 2020", md.long_date((y, m + 1, 2)))])[1]


def child_birth(name, dob, reg) -> bytes:
    y, m, d = dob
    return nd.with_people(lambda: md.birth_certificate(True), [
        ("FARZANA ISLAM", name), ("ফারজানা ইসলাম", "-"), ("14/03/1996", f"{d:02d}/{m:02d}/{y}"), ("১৪/০৩/১৯৯৬", f"{d:02d}/{m:02d}/{y}".translate(nd.BN)),
        ("Fourteenth March Nineteen Hundred Ninety Six", "As recorded above"), ("চৌদ্দই মার্চ উনিশশো ছিয়ানব্বই", "-"), ("MD. NURUL ISLAM", "KAMRUL AHMED"), ("মোঃ নুরুল ইসলাম", "-"),
        ("ROKSANA BEGUM", "FARZANA ISLAM"), ("রোকসানা বেগম", "-"), ("19969113524006817", reg), ("22/03/1996", f"20/{m:02d}/{y + 1}"), ("Female", "Male"), ("মহিলা", "পুরুষ")])[1]


# ---------------------------------------------------------------- one case
class Case:
    def __init__(self, cid, n, story, who=BASE, say=None, know=None, form=None, stop=False, hooks=None):
        self.id, self.n, self.story, self.who, self.stop = cid, n, story, who, stop
        self.say = {**SAY, **(say or {})}
        self.know = {**KNOW, **(know or {})}
        self.data = person_data(n, "Sylhet")
        self.key = None if stop else truth(who, self.data, form)
        self.hooks = hooks or {}
        self.log = {"id": cid, "story": story, "bad": [], "notes": [], "typed": [], "ok": False, "steps": []}

    def bad(self, what): self.log["bad"].append(what)
    def note(self, what): self.log["notes"].append(what)

    def step(self):
        w = self.detail()["workflow"]
        self.log["steps"].append([w["step"], w["next"]["who"], w["next"]["text"]])

    def detail(self): return call("admin", "GET", f"/cases/{self.case}").json()
    def flags(self): return [f["code"] for f in call("admin", "GET", f"/cases/{self.case}/intake").json()["flags"]]

    def run(self):
        t0 = time.time()
        try:
            self.start(); self.interview(); self.strategy()
            if not self.stop:
                self.documents(); self.followup(); self.forms(); self.file()
            self.log["ok"] = not self.log["bad"]
        except Exception as e:  # noqa: BLE001
            self.bad(f"could not go on: {type(e).__name__}: {e}")
            self.log["trace"] = traceback.format_exc()[-900:]
        self.log["seconds"] = round(time.time() - t0)
        print(f"{'PASS' if self.log['ok'] else 'FAIL'}  {self.id:5} {self.story} ({self.log['seconds']}s)" + "".join(f"\n        - {b}" for b in self.log["bad"]), flush=True)
        return self.log

    # 1. new case, two invitations
    def start(self):
        P, B = self.who["pet"], self.who["ben"]
        self.mail = {r: f"{r[:3]}{self.id}.{T.tag}@test.local" for r in ("petitioner", "beneficiary")}
        d = call("admin", "POST", "/cases", json={"petitioner": {"full_name": f"{P['given']} {P['surname']}".title(), "email": self.mail["petitioner"]},
                                                  "beneficiary": {"full_name": f"{B['given']} {B['surname']}".title(), "email": self.mail["beneficiary"]}}).json()
        self.case = d["case"]["id"]
        self.ppl = {p["role"]: p["id"] for p in d["people"]}
        for r, pid in self.ppl.items():
            call("admin", "POST", f"/cases/{self.case}/people/{pid}/invite")
            T.tokens[self.id + r] = real_token(self.mail[r])
        self.pet, self.ben = self.id + "petitioner", self.id + "beneficiary"
        self.step()

    # 2. the interview: the client answers, the AI reads, the lawyer checks every fact against the story
    def interview(self):
        call(self.pet, "GET", "/me/intake")
        said, turns = {}, []
        for _ in range(25):
            s = call("admin", "GET", f"/cases/{self.case}/intake").json()
            if s["status"] == "complete":
                break
            last = [m for m in s["messages"] if m["sender"] == "assistant"][-1]
            q = last["question_id"]
            want = self.say[q] if isinstance(self.say[q], list) else [self.say[q]]
            n = said.get(q, 0)
            said[q] = n + 1
            text = want[min(n, len(want) - 1)]
            if n >= len(want):
                turns.append(f"asked again about {q}: {last['body']!r}")
            call(self.pet, "POST", "/me/intake/reply", json={"text": text})
        else:
            raise RuntimeError("the interview did not end after 25 replies")
        for t in turns:
            self.note(t)
        self.log["replies"] = sum(said.values())
        s = call("admin", "GET", f"/cases/{self.case}/intake").json()
        got = {f["field"]: f for q in s["questions"] for f in q["facts"]}
        for field, want in self.know.items():
            f = got.pop(field, None)
            have = f["value"] if f else None
            if str(have).strip().lower() != str(want).lower():
                (self.bad if f and field not in self.hooks.get("corrected", ()) else self.note)(f"interview: {field} is {have!r}, the client said {want!r}")
                if want is not None:
                    call("admin", "POST", f"/cases/{self.case}/intake/answer", json={"field": field, "value": str(want), "note": "Phone call with the client"})
        for field, f in got.items():
            if not field.endswith("_details") and field not in ("children.will_immigrate", "case.i130_receipt_number"):
                self.bad(f"interview: recorded {field} = {f['value']!r}, which the client did not say")
        self.log["flags"] = [f["code"] for f in s["flags"]]
        ids = [f["id"] for q in call("admin", "GET", f"/cases/{self.case}/intake").json()["questions"] for f in q["facts"] if f["status"] == "proposed"]
        if ids:
            call("admin", "POST", f"/cases/{self.case}/intake/verify-all", json={"fact_ids": ids})
        for want in self.hooks.get("flags", ()):
            if want not in self.log["flags"]:
                self.bad(f"the lawyer does not see the flag {want!r}: {self.log['flags']}")
        self.step()

    # 3. the strategy
    def strategy(self):
        v = call("admin", "POST", f"/cases/{self.case}/strategy").json()
        s = v["strategy"]
        self.log["path"] = [s["path"]["code"], s["path"]["why"]]
        self.log["blockers"] = v["blockers"]
        r = call("admin", "POST", f"/cases/{self.case}/gates/strategy", ok=None, json={"strategy_id": s["id"], "confirmed": True})
        text = json.dumps(s, default=str)
        for want in self.hooks.get("rules", ()):
            row = next((x for x in rules_of(s) if x["rule_id"] == want), None)
            if not row or row["outcome"] != "review":
                self.bad(f"strategy: rule {want} should say the lawyer must decide, it says {row and row['outcome']}")
        if self.stop:
            if r.status_code != 409:
                self.bad(f"strategy should be refused, answered {r.status_code}")
            if s["path"]["code"] == "f2a_consular":
                self.bad("F2A was recommended")
            self.log["refused"] = r.json().get("detail")
            f = call("admin", "GET", f"/cases/{self.case}/forms").json()["forms"]
            pdf = call("admin", "GET", f"/cases/{self.case}/forms/i130/pdf", ok=None)
            if any(not x["not_ready"] for x in f) or pdf.status_code != 409:
                self.bad(f"forms were reachable: pdf {pdf.status_code}")
        elif r.status_code != 200:
            raise RuntimeError(f"strategy could not be confirmed: {r.text[:200]} / {text[:100]}")
        self.step()

    # 4. documents
    def upload(self, item, name, content):
        who = self.pet if item["person_id"] == self.ppl["petitioner"] else self.ben
        call(who, "POST", "/me/documents", data={"checklist_item_id": item["id"]}, files={"file": (name, content)})
        d = call(who, "GET", "/me/case").json()           # the check finishes just after the upload answer, like on the client's screen
        doc = next(x for x in d["documents"] if x["original_filename"] == name and x["checklist_item_id"] == item["id"])
        return who, doc

    def review(self, doc_id, decision="verified", **kw):
        return call("admin", "POST", f"/documents/{doc_id}/review", json={"decision": decision, **kw}).json()

    def documents(self):
        rec = call("admin", "GET", f"/cases/{self.case}/documents/recommended").json()["documents"]
        self.log["asked"] = [f"{d['role']}: {d['name']} ({d['when'] if 'when' in d else d.get('required')})" for d in rec]
        d = call("admin", "POST", f"/cases/{self.case}/checklist/recommended", json={}).json()
        call("admin", "POST", f"/cases/{self.case}/gates/document_list", json={"decision": "approved", "confirmed": True})
        role = {v: k for k, v in self.ppl.items()}
        self.items = {(role[i["person_id"]], i["name"]): i for i in d["checklist"]}
        papers = draw(self.who)
        for k, v in self.hooks.get("papers", {}).items():
            papers[k] = v
        used = set()
        for (r, name), i in self.items.items():
            if name in ("Birth certificate of each child under 21", "Proof that any earlier marriage ended"):
                files = papers.get((r, name)) or papers.get(name) or []
            else:
                files = papers.get(name)
            if not i["required"] and not files:
                continue
            if not files:
                raise RuntimeError(f"no paper for the required request {r} / {name}")
            used.add(name)
            for n, c in ([files] if isinstance(files, tuple) else files):
                self.upload(i, n, c)
        for k in papers:
            if (k if isinstance(k, str) else k[1]) not in used:
                self.bad(f"documents: {k} was never asked for")
        if self.hooks.get("before_submit"):
            self.hooks["before_submit"](self)
        for w in {self.pet if r == "petitioner" else self.ben for r, _ in self.items}:
            r = call(w, "POST", "/me/documents/submit", ok=None)
            if r.status_code not in (200, 409):
                raise RuntimeError(f"send documents: {r.status_code} {r.text[:200]}")
        docs = self.detail()["documents"]
        self.log["findings"] = {x["original_filename"]: [f["code"] for f in (x["check_result"] or {}).get("findings", [])] for x in docs}
        if self.hooks.get("review"):
            self.hooks["review"](self, docs)
        for x in self.detail()["documents"]:
            if x["review_status"] == "pending":
                self.review(x["id"])
        self.step()
        self.crossmatch()

    def crossmatch(self):
        cm = call("admin", "GET", f"/cases/{self.case}/crossmatch").json()
        todo = [c for c in cm["checks"] if c["needs_review"] and not c["review"]]
        self.log["differences"] = [[c["title"], c["role"], c["result"]] for c in todo]
        if self.hooks.get("difference"):
            if not any(self.hooks["difference"] in c["id"] for c in todo):
                self.bad(f"the difference {self.hooks['difference']!r} was not shown: {[(c['id'], c['result']) for c in cm['checks']]}")
            line = next(x for x in call("admin", "GET", f"/cases/{self.case}/filing").json()["lines"] if x["id"] == "details")
            if line["ok"]:
                self.bad("the final review does not wait for a note on the difference")
        elif not self.hooks.get("difference_ok"):
            for c in todo:
                self.note(f"extra look asked for: {c['title']} ({c['role']}), {c['result']}")
        self.open_differences = todo

    def note_differences(self):
        for c in self.open_differences:
            call("admin", "POST", f"/cases/{self.case}/crossmatch/{c['id']}/review", json={"values_hash": c["values_hash"], "note": "Same person. Checked with the client by phone."})

    # 5. the clients' follow-up questions
    def followup(self):
        for r, pid in self.ppl.items():
            call("admin", "POST", f"/cases/{self.case}/people/{pid}/followup")
            who = self.id + r
            for sec, answers in self.hooks.get("first_followup", {}).get(r, {}).items():
                call(who, "PUT", f"/me/followup/{sec}", json={"answers": answers})
            for sec, answers in self.data[r].items():
                call(who, "PUT", f"/me/followup/{sec}", json={"answers": answers})
            call(who, "POST", "/me/followup/submit")
        self.step()

    # 6. the lawyer checks every form answer against the answer key
    def forms(self):
        for f in call("admin", "GET", f"/cases/{self.case}/forms").json()["forms"]:
            key, bulk, single = self.key[f["id"]], [], []
            for q in f["questions"]:
                want = key[q["key"]]
                if q["state"] == "confirmed":
                    if not same(q, q["value"], want):
                        self.bad(f"{f['id']} {q['item']} {q['label']}: filled by itself with {q['value']!r}, right is {want!r}")
                elif q["state"] == "suggested" and same(q, q["value"], want):
                    bulk.append(q["key"])
                elif q["state"] == "suggested":
                    self.bad(f"{f['id']} {q['item']} {q['label']}: suggested {q['value']!r}, right is {want!r}")
                    single.append((q, want))
                elif q["state"] == "differs":
                    self.note(f"{f['id']} {q['item']} {q['label']}: sources differ {[c['value'] for c in q['candidates']]}, the lawyer picked {want!r}")
                    single.append((q, want))
                elif want or not q["optional"]:
                    self.log["typed"].append(f"{f['id']} {q['item']} {q['label']} = {want}")
                    single.append((q, want))
            if bulk:
                call("admin", "POST", f"/cases/{self.case}/forms/{f['id']}/answers/bulk", json={"keys": bulk})
            for q, want in single:
                call("admin", "POST", f"/cases/{self.case}/forms/{f['id']}/answers", json={"key": q["key"], "value": want})
        self.step()

    # 7. final review, approval, and the finished PDFs
    def file(self):
        path = f"/cases/{self.case}"
        v = call("admin", "GET", f"{path}/filing").json()
        if self.hooks.get("difference"):
            r = call("admin", "POST", f"{path}/gates/final_filing", ok=None, json={"package_hash": v["package_hash"], "confirmed": True})
            if r.status_code != 409:
                self.bad(f"approved without a note on the difference: {r.status_code}")
        self.note_differences()
        v = call("admin", "GET", f"{path}/filing").json()
        self.log["add_by_hand"] = [x for f in v["forms_listed"] for x in f["to_add"]]
        for f in call("admin", "GET", f"{path}/forms").json()["forms"]:        # a source that says something else than the lawyer typed
            for q in f["questions"]:
                if q.get("sources_differ"):
                    call("admin", "POST", f"{path}/forms/{f['id']}/answers", json={"key": q["key"], "value": q["value"], "keep": True, "seen": [c["value"] for c in q["candidates"]]})
        v = call("admin", "GET", f"{path}/filing").json()
        if not v["ready"]:
            raise RuntimeError(f"not ready to approve: {[(x['label'] if 'label' in x else x['id'], x['problems']) for x in v['lines'] if not x['ok']]}")
        flags = self.flags()
        if set(self.log["flags"]) - set(flags):
            self.bad(f"flags lost on the way: {set(self.log['flags']) - set(flags)}")
        call("admin", "POST", f"{path}/gates/final_filing", json={"package_hash": v["package_hash"], "confirmed": True})
        self.step()
        if self.log["steps"][-1][0] != "ready_to_file":
            self.bad(f"after approval the step is {self.log['steps'][-1]}")
        if self.hooks.get("end"):
            self.hooks["end"](self)
        self.pdfs = {}
        for form in FORMS["F2A_CONSULAR"]:
            r = call("admin", "GET", f"{path}/forms/{form.id}/pdf")
            (OUT / f"{self.id}_{form.id}.pdf").write_bytes(r.content)
            self.pdfs[form.id] = compare(self, form, r.content)
        self.log["boxes"] = {k: len(v) for k, v in self.pdfs.items()}


def rules_of(s):
    return s["results"]


def norm(kind, v):
    v = "" if v is None else str(v).strip()
    if kind in ("phone", "a_number"):
        return re.sub(r"\D", "", v)
    if kind == "date" and re.fullmatch(r"\d\d/\d\d/\d{4}", v):
        return f"{v[6:]}-{v[:2]}-{v[3:5]}"
    return v.upper()


def same(q, have, want):
    return norm(q["kind"], have) == norm(q["kind"], want)


def compare(case, form, pdf: bytes) -> list:
    """Every box of the finished PDF against the answer key. Capital letters are not counted as a difference."""
    expect = {}
    for q in form.questions:
        want = case.key[form.id][q.key]
        if q.kind == "choice":
            for choice, box in q.pdf.items():
                expect[box] = ("tick", choice == want)
        else:
            for box in q.pdf_fields():
                expect[box] = (q.kind, want)
    with pymupdf.open(Path(engine.BLANK_DIR) / form.blank) as blank:       # words the government already printed in locked boxes ("PRESENT")
        printed = {engine._short(w.field_name): w.field_value for p in blank for w in p.widgets()
                   if w.field_type_string == "Text" and w.field_value and "BarCode" not in w.field_name}
    rows, seen = [], set()
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        for page in doc:
            if "not approved" in page.get_text().lower():
                case.bad(f"{form.id}: a page says it is not approved")
            for w in page.widgets():
                name = engine._short(w.field_name)
                if "BarCode" in w.field_name:
                    continue
                seen.add(name)
                kind, want = expect.get(name, ("empty", None))
                on = w.field_type_string == "CheckBox"
                have = (w.field_value not in ("Off", "", None, False)) if on else (w.field_value or "").strip()
                if kind == "empty":
                    good = have == printed.get(name, "") if not on else not have
                else:
                    good = have == want if kind == "tick" else norm(kind, have) == norm(kind, want)
                if not good:
                    case.bad(f"PDF {form.id} box {name}: holds {have!r}, right is {want!r}")
                if have:
                    rows.append([w.field_label or name, "ticked" if have is True else have])
    if set(expect) - seen:
        case.bad(f"PDF {form.id}: boxes missing {sorted(set(expect) - seen)}")
    return rows


# ---------------------------------------------------------------- the stories
def c13_review(c, docs):
    early = call("admin", "GET", f"/cases/{c.case}/crossmatch").json()["checks"]        # while the Bangla papers still count
    c.log["bangla_before"] = [[x["id"], x["result"], x["needs_review"], [str(v.get("value")) for v in x.get("values", x.get("sources", []))]] for x in early]
    for x in early:
        if any("\u0980" <= ch <= "\u09ff" for ch in json.dumps(x, ensure_ascii=False)) and x["result"] == "matches" and not x["needs_review"]:
            c.bad(f"{x['id']}: a Bangla value counts as a match")
    for name in ("birth_bangla.pdf", "marriage_bangla.pdf"):
        d = next(x for x in docs if x["original_filename"] == name)
        if "translation_needed" not in c.log["findings"][name]:
            c.bad(f"{name}: nobody is told that a translation is needed: {c.log['findings'][name]}")
        c.review(d["id"], "rejected", note="Please add a certified English translation.")
    line = next(x for x in call("admin", "GET", f"/cases/{c.case}/filing").json()["lines"] if x["id"] == "documents")
    if line["ok"]:
        c.bad("the documents line is green without the translations")
    cm = call("admin", "GET", f"/cases/{c.case}/crossmatch").json()["checks"]
    c.log["bangla_match"] = [[x["id"], x["result"]] for x in cm]
    good = draw(c.who)
    for r, n in (("beneficiary", "Birth certificate"), ("beneficiary", "Marriage certificate")):
        c.upload(c.items[r, n], "translated_" + good[n][0], good[n][1])
    call(c.ben, "POST", "/me/documents/submit")


def c15_review(c, docs):
    d = next(x for x in docs if x["original_filename"] == "marriage_6_pages.pdf")
    if not any("page" in f["code"] for f in d["check_result"]["findings"]):
        c.bad(f"6-page file: nobody is told that pages were not read: {d['check_result']['findings']}")
    c.log["six_pages"] = [[f["code"], f.get("detail") or f.get("message")] for f in d["check_result"]["findings"]]


def messy_before(c):
    item = c.items["beneficiary", "Birth certificate"]
    who, wrong = c.upload(item, "electricity_bill.jpg", (FILES / "electricity_bill_phone.jpg").read_bytes())
    c.log["client_told"] = [m["message"] for m in wrong["check_messages"]]
    if not wrong["check_messages"]:
        c.bad("the client was not told that the electricity bill is the wrong paper")
    call(who, "POST", f"/me/documents/{wrong['id']}/withdraw")
    # A new email address before the documents are sent: the old sign-in must stop, the new one must see the same case.
    old, new = c.ben, f"newmail{c.id}.{T.tag}@test.local"
    call("admin", "PATCH", f"/cases/{c.case}/people/{c.ppl['beneficiary']}", json={"email": new})
    call("admin", "POST", f"/cases/{c.case}/people/{c.ppl['beneficiary']}/invite")
    T.tokens[c.id + "old"] = T.tokens[old]
    T.tokens[old] = real_token(new)
    if call(c.id + "old", "GET", "/me/case", ok=None).status_code == 200:
        c.bad("the old email address can still open the case")
    if len(call(old, "GET", "/me/case").json()["documents"]) == 0:
        c.bad("the uploaded files are gone after the email change")


def messy_review(c, docs):
    blurry = next(x for x in docs if x["original_filename"] == "passport_blurry.jpg")
    if not c.log["findings"]["passport_blurry.jpg"]:
        c.bad("blurry passport: no warning")
    c.review(blurry["id"], "rejected", note="The photo is blurry. Please take a new one.")
    c.upload(c.items["beneficiary", "Passport (photo page)"], *draw(c.who)["Passport (photo page)"])
    call(c.ben, "POST", "/me/documents/submit")


def messy_end(c):
    with service_tx() as db:       # reading only: does the history show every change?
        dates = [r["value"] for r in db.execute("select value from verdikt.facts where case_id = %s and field = 'marriage.date' order by created_at", (c.case,)).fetchall()]
        mails = db.execute("select count(*) n from verdikt.audit_log where table_name = 'case_people' and row_id = %s and action = 'UPDATE'", (c.ppl["beneficiary"],)).fetchone()["n"]
        words = db.execute("select count(*) n from verdikt.messages where case_id = %s and sender = 'client' and body like 'Correction%%'", (c.case,)).fetchone()["n"]
    c.log["history"] = {"corrections in the firm's Messages": words, "marriage dates given": dates, "changes to the person on record": mails}
    if dates != ["2023-03-07", "2024-02-05"] or words != 2 or not mails:      # the client's first answer, then the lawyer's correction
        c.bad(f"the history does not show every change: {c.log['history']}")


def bangla(name, which):
    return (name, (FILES / which).read_bytes())


def six_pages():
    filler = [md.render(f'<div style="padding:44px"><h1>Annex {n}</h1><p>Continuation sheet, page {n + 1}. No entries.</p></div>', 595, 842, dpi=170)[1] for n in (1, 2, 3)]
    tr = draw(BASE)["Marriage certificate"][1]
    note = md.render('<div style="padding:44px"><h1>Notary page</h1><p>Seen and stamped, Dhaka, 12 March 2024.</p></div>', 595, 842, dpi=170)[1]
    return join((FILES / "nikah_nama_bangla_only.pdf").read_bytes(), *filler, tr, note)


ENDED = "Proof that any earlier marriage ended"
PRIOR = {"petitioner.had_prior_marriage": "yes", "beneficiary.had_prior_marriage": "yes", "petitioner.prior_marriage_ended_how": "divorce", "beneficiary.prior_marriage_ended_how": "divorce"}


def stories() -> list[Case]:
    blurry = (FILES / "passport_blurry.jpg").read_bytes()
    return [
        Case("c01a", 1, "Case 1, clean (first run)"), Case("c01b", 1, "Case 1, clean (second run)"), Case("c01c", 1, "Case 1, clean (third run)"),
        Case("c02", 2, "Case 2, U.S. citizen", stop=True, say={"petitioner_status": "I am a U.S. citizen, I have a U.S. passport."}, know={"petitioner.immigration_status": "us_citizen"}),
        Case("c03", 3, "Case 3, work visa", stop=True, say={"petitioner_status": "I am here on an H-1B work visa."}, know={"petitioner.immigration_status": "other"}),
        Case("c04", 4, "Case 4, both divorced before", know={**PRIOR, "petitioner.lpr_through_prior_marriage": "no"},
             say={"prior_marriages": "Yes, both of us were married before. My first marriage ended in divorce. Her first marriage also ended in divorce."},
             form={"petitioner.times_married": "2", "beneficiary.times_married": "2"},
             hooks={"papers": {("petitioner", ENDED): [("his_divorce.pdf", divorce("RAFIQUL HASAN", "NASIMA BEGUM", (2020, 11, 19)))],
                               ("beneficiary", ENDED): [("her_divorce.pdf", divorce("KAMRUL AHMED", "FARZANA ISLAM", (2021, 9, 15), "Jalal Ahmed"))]}}),
        Case("c05", 5, "Case 5, earlier marriage not ended", stop=True, say={"prior_marriages": "I was married before and the divorce is not finished yet. She was never married before."},
             know={"petitioner.had_prior_marriage": "yes", "petitioner.prior_marriage_ended_how": "not_ended", "petitioner.lpr_through_prior_marriage": "no"}),
        Case("c06", 6, "Case 6, green card through an earlier marriage",
             say={"prior_marriages": "I was married before, it ended in divorce. She was never married before.", "lpr_through_prior_marriage": "Yes, my first wife sponsored my green card."},
             know={"petitioner.had_prior_marriage": "yes", "petitioner.prior_marriage_ended_how": "divorce", "petitioner.lpr_through_prior_marriage": "yes"},
             form={"petitioner.times_married": "2", "petitioner.lpr_through_marriage": "yes"},
             hooks={"rules": ["five_year_rule"], "papers": {("petitioner", ENDED): [("his_divorce.pdf", divorce("RAFIQUL HASAN", "NASIMA BEGUM", (2020, 11, 19)))],
                                                           "Evidence the earlier marriage was genuine": ("old_invitation.jpg", (FILES / "wedding_invitation_phone.jpg").read_bytes())}}),
        Case("c07", 7, "Case 7, arrested once, case dismissed", say={"criminal_history": "I was arrested once in 2015 but the case was dismissed. My wife was never arrested."},
             know={"petitioner.criminal_history": "yes"}, hooks={"flags": ["criminal_history"], "rules": ["petitioner_offense_against_minor"]}),
        Case("c08", 8, "Case 8, spouse overstayed a visa", say={"immigration_history": "Yes, she stayed in the U.S. three months longer than her visitor visa allowed, in 2017."},
             know={"beneficiary.us_immigration_issues": "yes"}, hooks={"flags": ["immigration_issue"], "rules": ["beneficiary_history"]}),
        Case("c09", 9, "Case 9, children 8, 15 and 22", say={"children": "Yes, she has three children: 8, 15 and 22 years old. None of them is married. They will all come."},
             know={"beneficiary.children_unmarried_under_21": 2},
             hooks={"papers": {"Birth certificate of each child under 21": [("child_1.pdf", child_birth("ARIF AHMED", (2018, 5, 6), "20189113524001111")), ("child_2.pdf", child_birth("SAMIR AHMED", (2011, 8, 19), "20119113524002222"))]}}),
        Case("c10", 10, "Case 10, spouse is visiting the U.S. now", say={"location_and_filing": "She is visiting me in New York, United States right now. No, we have not sent the I-130 yet."},
             know={"beneficiary.current_city": "new york", "beneficiary.current_country": "united states", "beneficiary.in_united_states": "yes"},
             hooks={"flags": ["beneficiary_in_us"], "rules": ["consular_processing"]}),
        Case("c11", 11, "Case 11, I-130 already filed", say={"location_and_filing": "She lives in Sylhet, Bangladesh. Yes, I already sent the I-130 last year."},
             know={"case.i130_already_filed": "yes"}, hooks={"rules": ["file_i130"]}),
        Case("c12", 12, "Case 12, another surname on the marriage certificate", who={**BASE, "cert_name": "FARZANA ASLAM"}, hooks={"difference": "beneficiary_name"}),
        Case("c13", 13, "Case 13, papers only in Bangla", hooks={"papers": {"Birth certificate": bangla("birth_bangla.pdf", "birth_certificate_bangla_only.pdf"),
                                                                             "Marriage certificate": bangla("marriage_bangla.pdf", "nikah_nama_bangla_only.pdf")}, "review": c13_review}),
        Case("c14", 14, "Case 14, status unknown", stop=True, say={"petitioner_status": ["I don't know."]}, know={"petitioner.immigration_status": "unknown"}),
        Case("c15", 15, "Case 15, 6-page file", hooks={"papers": {"Marriage certificate": ("marriage_6_pages.pdf", six_pages())}, "review": c15_review}),
        Case("c16", 16, "R10, the messy client", say={
                "marriage": "We got married on 7 March 2023 in Sylhet, Bangladesh. It is registered with the Kazi office and we have the certificate.",
                "prior_marriages": ["Sorry, I made a mistake, we got married on 6 February 2024.", "Sorry again, the right marriage date is 5 February 2024.", SAY["prior_marriages"]]},
             hooks={"corrected": ["marriage.date"], "flags": ["earlier_answer_changed"], "papers": {"Passport (photo page)": ("passport_blurry.jpg", blurry)}, "before_submit": messy_before, "review": messy_review, "end": messy_end,
                    "first_followup": {"beneficiary": {"home": {"home": {"street": "Wrong House 1", "city": "Khulna", "country": BD, "from": "2020-01-01"}}}}}),
        Case("c17", 17, "R11, similar names and dates (Farhana Islam)", who=FARHANA,
             say={"marriage": "We got married on 2 May 2024 in Sylhet, Bangladesh. It is registered with the Kazi office and we have the certificate."}, know={"marriage.date": "2024-05-02"}),
    ]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); ap.add_argument("--only"); ap.add_argument("--workers", type=int, default=5)
    A = ap.parse_args()
    OUT = Path(A.out); OUT.mkdir(parents=True, exist_ok=True)
    only = set((A.only or "").split(",")) - {""}
    todo = [c for c in stories() if not only or c.id in only]
    T.setUpClass()
    try:
        for r in call("admin", "GET", "/legal/rules").json()["rules"]:
            call("admin", "POST", f"/legal/rules/{r['id']}/reviews", json={"fingerprint": r.get("fingerprint") or r["review"]["fingerprint"], "decision": "approved"})
        with ThreadPoolExecutor(A.workers) as pool:       # several at once on purpose: R11
            logs = list(pool.map(lambda c: c.run(), todo))
    finally:
        T.tearDownClass()
    one = [c for c in todo if c.id.startswith("c01") and hasattr(c, "pdfs")]
    same3 = len(one) == 3 and one[0].pdfs == one[1].pdfs == one[2].pdfs
    if len(one) > 1:
        print(f"{'PASS' if same3 else 'FAIL'}  R12   three runs of Case 1 give the same forms")
    (OUT / "pdfs.json").write_text(json.dumps({c.id: c.pdfs for c in todo if hasattr(c, "pdfs")}, ensure_ascii=False, indent=1))
    name = f"whole_cases_{datetime.now():%Y%m%d-%H%M%S}.json"
    (ROOT / "docs/testing/results" / name).write_text(json.dumps({"same_forms_three_times": same3, "cases": logs}, ensure_ascii=False, indent=1, default=str))
    print(f"\n{sum(x['ok'] for x in logs)} of {len(logs)} cases pass; saved {name}")
