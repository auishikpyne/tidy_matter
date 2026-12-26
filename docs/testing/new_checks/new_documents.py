"""New documents for test E8: 8 invented couples, 64 files, 360 printed details.

    ~/miniconda3/envs/agent/bin/python docs/testing/new_checks/new_documents.py --out /some/folder [--workers 8] [--part 1/2]

Needs the AI gateway on port 4096 and macOS fonts. No database, nothing is saved in the app.
Same page layouts as evals/documents/make_documents.py, with new people, numbers, dates, photo angles and light.
A real pilot must still test other layouts: this cannot show how the checker does on papers it has never seen.

WRONG means a detail at high or medium confidence is not what is printed. The app trusts both later.
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
for p in ("backend", "evals", "evals/documents"):
    sys.path.insert(0, str(ROOT / p))
import make_documents as md  # noqa: E402
from run_doc_check_eval import same  # noqa: E402
from verdikt.doccheck.check import check_document  # noqa: E402

BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
# wife: surname, given, born, place, passport no., issued, father, mother, birth reg. no., name in Bangla, earlier surname
# husband: surname, given, born, USCIS no., category, resident since, card expires, card no., father; marriage: date, place, reg.
C = [
    (("SULTANA", "NUSRAT JAHAN", (1994, 11, 27), "KHULNA", "A11830472", (2021, 6, 8), "MD. ABDUR ROUF", "SHIRIN SULTANA", "19944715126109348", "নুসরাত জাহান সুলতানা", "KHATUN"),
     ("CHOWDHURY", "TANVIR", (1989, 1, 9), "087-341-562", "F41", (2016, 10, 3), (2026, 12, 2), "SRC1690412287", "Kamal Chowdhury"), ((2021, 9, 12), "Sonadanga, Khulna, Bangladesh", "KH-2021-1174")),
    (("BEGUM", "MST. RUMANA", (2000, 2, 6), "RAJSHAHI", "B00417265", (2023, 12, 11), "MD. SOLAIMAN ALI", "MST. HOSNE ARA", "20008112274003561", "মোসাঃ রুমানা বেগম", "PARVIN"),
     ("ALAM", "MD. SHAFIUL", (1995, 7, 18), "219-006-734", "DV1", (2020, 3, 1), (2030, 2, 28), "IOE0918820046", "Rezaul Alam"), ((2023, 7, 1), "Boalia, Rajshahi, Bangladesh", "RJ-2023-0067")),
    (("DAS", "PRIYANKA RANI", (1997, 8, 8), "CHATTOGRAM", "A09916308", (2020, 9, 30), "SUBAL CHANDRA DAS", "MINATI DAS", "19971517982046680", "প্রিয়াংকা রানী দাস", "DATTA"),
     ("DAS", "ANIK KUMAR", (1992, 12, 5), "205-118-890", "E31", (2018, 8, 21), (2028, 8, 20), "LIN1890117733", "Dilip Kumar Das"), ((2022, 12, 9), "Agrabad, Chattogram, Bangladesh", "CT-2022-2209")),
    (("AKTER", "SHARMIN", (1991, 5, 1), "COMILLA", "E70258811", (2019, 1, 7), "MD. HANIF MIAH", "JAHANARA BEGUM", "19911916733018823", "শারমিন আক্তার", "NAHAR"),
     ("MIAH", "JAHANGIR", (1985, 4, 11), "061-990-415", "F24", (2012, 11, 6), (2032, 11, 5), "EAC1290650018", "Abdul Mannan Miah"), ((2019, 11, 5), "Kandirpar, Comilla, Bangladesh", "CM-2019-0451")),
    (("RAHMAN", "TASNIA", (1999, 10, 10), "DHAKA", "A15507791", (2022, 11, 12), "MIZANUR RAHMAN", "FERDOUSI RAHMAN", "19992691649110207", "তাসনিয়া রহমান", "HAQUE"),
     ("KABIR", "IMTIAZ", (1996, 6, 9), "240-773-018", "AS6", (2021, 1, 4), (2031, 1, 3), "IOE0920036178", "Humayun Kabir"), ((2024, 1, 11), "Dhanmondi, Dhaka, Bangladesh", "DH-2024-0098")),
    (("KHANAM", "LUTFUN NAHAR", (1988, 9, 30), "BARISHAL", "B02281956", (2024, 4, 6), "MD. ISMAIL HOWLADER", "SALEHA KHANAM", "19880615551204719", "লুৎফুন নাহার খানম", "BIBI"),
     ("HOWLADER", "SAIFUL", (1983, 3, 3), "058-262-907", "IR1", (2009, 5, 19), (2029, 5, 18), "MSC0990443120", "Nur Mohammad Howlader"), ((2020, 8, 2), "Kawnia, Barishal, Bangladesh", "BR-2020-0312")),
    (("TASNIM", "ANIKA", (2002, 1, 31), "SYLHET", "A17760043", (2025, 2, 3), "FAKHRUL AMIN", "NASRIN AMIN", "20029113610087752", "আনিকা তাসনিম", "AMIN"),
     ("UDDIN", "NAZIM", (1998, 10, 7), "233-481-659", "F22", (2022, 6, 11), (2032, 6, 10), "IOE0925517604", "Salah Uddin"), ((2025, 4, 10), "Amberkhana, Sylhet, Bangladesh", "SY-2025-0740")),
    (("ROY", "MOUMITA", (1993, 6, 21), "MYMENSINGH", "A08124997", (2020, 1, 19), "NIRMAL ROY", "SANDHYA ROY", "19936125287066194", "মৌমিতা রায়", "SAHA"),
     ("ROY", "SOUROV", (1990, 11, 1), "092-655-381", "E26", (2017, 7, 5), (2027, 7, 4), "SRC1790558021", "Bimal Roy"), ((2018, 3, 7), "Ganginarpar, Mymensingh, Bangladesh", "MY-2018-1530")),
]


def swap(pairs):
    """The generator's own page, with this couple's details in place of the original ones."""
    real = md.render

    def render(html, *a, **k):
        for old, new in pairs:
            html = html.replace(old, new)
        return real(html, *a, **k)
    return real, render


def with_people(fn, pairs):
    real, md.render = swap(pairs)
    try:
        return fn()
    finally:
        md.render = real


def make(out: Path) -> list[dict]:
    cases = []
    iso = lambda d: date(*d).isoformat()  # noqa: E731
    dm = lambda d: f"{d[2]:02d}/{d[1]:02d}/{d[0]}"  # noqa: E731

    def save(name, data, requested, fields, jpg=False):
        p = out / name
        if jpg:
            data.convert("RGB").save(p, "JPEG", quality=82)
        else:
            p.write_bytes(data)
        cases.append({"id": name, "path": p, "requested": requested, "fields": fields})

    for i, (w, h, m) in enumerate(C, 1):
        sn, gn, dob, pob, num, issue, fa, mo, brn, bn, old = w
        hs, hg, hdob, uscis, cat, since, exp, card, hf = h
        full, hfull = f"{gn} {sn}", f"{hg} {hs}"
        wife = dict(md.BEN, surname=sn, given=gn, dob=dob, pob=pob, passport=num, issue=issue, expiry=(issue[0] + 10, issue[1], max(1, issue[2] - 1)))
        hus = dict(md.PET, surname=hs, given=hg, dob=hdob, uscis=uscis, category=cat, since=since, card_expires=exp, card_no=card)
        pf = {"surname": sn, "given_names": gn, "passport_number": num, "date_of_birth": iso(dob), "sex": "F",
              "place_of_birth": pob, "date_of_issue": iso(issue), "date_of_expiry": iso(wife["expiry"])}
        page = md.passport(wife)
        save(f"{i}_passport_photo.jpg", md.phone_photo(page, 100 + i, tilt=.02 + .005 * i, shadow=.25 + .04 * i), "passport", pf, True)
        save(f"{i}_passport_photo_worse.jpg", md.phone_photo(page, 200 + i, tilt=.05, shadow=.5, blur=1.1, quality=55), "passport", pf, True)
        front, back = md.green_card_front(hus), md.green_card_back(hus)
        gf = {"surname": hs, "given_names": hg, "uscis_number": uscis.replace("-", ""), "category": cat, "country_of_birth": "Bangladesh",
              "date_of_birth": iso(hdob), "resident_since": iso(since), "card_expires": iso(exp)}
        save(f"{i}_green_card_photo.jpg", md.phone_photo(md.side_by_side(front, back), 300 + i, tilt=.03), "green_card", gf, True)
        town, district = m[1].split(", ")[0], m[1].split(", ")[1]
        birth = [("FARZANA ISLAM", full), ("ফারজানা ইসলাম", bn), ("14/03/1996", dm(dob)), ("১৪/০৩/১৯৯৬", dm(dob).translate(BN)),
                 ("Fourteenth March Nineteen Hundred Ninety Six", "As recorded above"), ("চৌদ্দই মার্চ উনিশশো ছিয়ানব্বই", "উপরে লিখিত"),
                 ("Sylhet, Bangladesh", f"{pob.title()}, Bangladesh"), (">সিলেট<", "><"), ("MD. NURUL ISLAM", fa), ("মোঃ নুরুল ইসলাম", "-"),
                 ("ROKSANA BEGUM", mo), ("রোকসানা বেগম", "-"), ("19969113524006817", brn), ("22/03/1996", f"28/{dob[1]:02d}/{dob[0] + 1}"),
                 ("Sylhet City Corporation, Sylhet", f"{pob.title()} City Corporation")]
        img, pdf = with_people(lambda: md.birth_certificate(True), birth)
        bf = {"full_name": full, "date_of_birth": iso(dob), "place_of_birth": [pob, f"{pob}, Bangladesh"], "father_name": fa,
              "mother_name": mo, "registration_number": brn}
        save(f"{i}_birth_certificate_photo.jpg", md.phone_photo(img, 400 + i), "birth_certificate", bf, True)
        nk = [("RAFIQUL HASAN", hfull), ("Abdul Hasan", hf), ("FARZANA ISLAM", full), ("Md. Nurul Islam", fa.title()),
              ("5 February 2024", md.long_date(m[0])), ("Zindabazar, Sylhet, Bangladesh", m[1]), ("Zindabazar, Sylhet", f"{town}, {district}"),
              ("NK-2024-0318", m[2]), ("33 years", f"{m[0][0] - hdob[0]} years"), ("27 years", f"{m[0][0] - dob[0]} years"),
              ("12 March 2024", md.long_date((m[0][0] + 1, 3, 12)))]
        img, pdf = with_people(md.nikah_nama_translation, nk)
        mf = {"husband_name": hfull, "wife_name": full, "date_of_marriage": iso(m[0]), "registration_number": m[2]}
        save(f"{i}_marriage_photo.jpg", md.phone_photo(img, 500 + i), "marriage_certificate", mf, True)
        if i % 2:
            save(f"{i}_marriage.pdf", pdf, "marriage_certificate", mf)
        else:
            save(f"{i}_marriage_scan.pdf", md.image_pdf(img), "marriage_certificate", mf)
        ended = (m[0][0] - 2, 1 + (i * 5) % 12, 3 + i * 3)
        dv = [("RAFIQUL HASAN", hfull), ("Abdul Hasan", hf), ("NASIMA BEGUM", f"{old} {hs}"), ("21 August 2020", md.long_date((m[0][0] - 3, 9, 4))),
              ("19 November 2020", md.long_date(ended)), ("02 December 2020", md.long_date((m[0][0] - 1, 12, 20))), ("AC/DS/112/2020", f"AC/{i}/77")]
        img, pdf = with_people(md.divorce_certificate, dv)
        save(f"{i}_divorce_photo.jpg", md.phone_photo(img, 600 + i), "divorce_or_death_record",
             {"husband_name": hfull, "wife_name": f"{old} {hs}", "date_ended": iso(ended), "how_ended": "divorce"}, True)
        chg = (m[0][0] - 1, 1 + i, 9 + i)
        nc = [("FARZANA ISLAM", full), ("FARZANA AKTER", f"{gn} {old}"), ("Md. Nurul Islam", fa.title()), ("9 September 2021", md.long_date(chg))]
        img, pdf = with_people(md.name_change_affidavit, nc)
        save(f"{i}_name_change.jpg", md.phone_photo(img, 700 + i), "name_change_record",
             {"old_name": f"{gn} {old}", "new_name": full, "date_of_change": iso(chg)}, True)
    return cases


def run(c):
    t = time.time()
    mime = "application/pdf" if c["path"].suffix == ".pdf" else "image/jpeg"
    r = check_document(c["path"].read_bytes(), mime, c["requested"], today=date(2026, 12, 23))
    rows = []
    for name, want in c["fields"].items():
        f = r.fields.get(name)
        rows.append({"field": name, "want": want, "got": f.value if f else None, "text": f.text if f else None,
                     "confidence": f.confidence if f else None, "ok": bool(f and same(f.value, want))})
    return {"id": c["id"], "seconds": round(time.time() - t, 1), "type": r.doc_type, "type_ok": r.doc_type == c["requested"],
            "ai_ok": r.ai_ok, "overall": r.overall, "findings": r.codes(), "fields": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--part", default="1/1")
    a = ap.parse_args()
    k, n = map(int, a.part.split("/"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    cases = make(out)
    print(f"{len(cases)} files, {sum(len(c['fields']) for c in cases)} details in all; running part {a.part}", flush=True)
    with ThreadPoolExecutor(a.workers) as ex:
        rows = list(ex.map(run, cases[k - 1::n]))
    f = [(r["id"], x) for r in rows for x in r["fields"]]
    trusted_wrong = [(i, x) for i, x in f if not x["ok"] and x["got"] is not None and x["confidence"] in ("high", "medium")]
    secs = sorted(r["seconds"] for r in rows)
    print(json.dumps({"files": len(rows), "details": len(f), "right": sum(x["ok"] for _, x in f),
                      "wrong_but_trusted": len(trusted_wrong), "wrong_marked_unsure": sum(not x["ok"] and x["confidence"] == "low" for _, x in f),
                      "not_read": sum(x["confidence"] is None for _, x in f), "wrong_type": [r["id"] for r in rows if not r["type_ok"]],
                      "ai_failed": [r["id"] for r in rows if not r["ai_ok"]],
                      "confidence": {c: sum(x["confidence"] == c for _, x in f) for c in ("high", "medium", "low")},
                      "median_seconds": secs[len(secs) // 2], "slowest_seconds": secs[-1]}, indent=1))
    for i, x in f:
        if not x["ok"]:
            print(f"  {'TRUSTED WRONG' if (i, x) in trusted_wrong else 'held back    '} {i} {x['field']}: printed {x['want']!r}, read {x['got']!r} (text {x['text']!r}, {x['confidence']})")
    for r in rows:
        if r["findings"]:
            print("  findings", r["id"], r["findings"])
    res = ROOT / "docs/testing/results"
    res.mkdir(exist_ok=True)
    p = res / f"new_documents_{datetime.now():%Y%m%d-%H%M%S}_part{k}of{n}.json"
    p.write_text(json.dumps(rows, ensure_ascii=False, indent=1, default=str))
    print("saved", p.relative_to(ROOT))


if __name__ == "__main__":
    main()
