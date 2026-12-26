"""Form I-130A (edition 04/01/24): supplemental information for the spouse beneficiary.

Most of it is what only the client knows (addresses, jobs, parents), so most answers come from the
client's follow-up answers (see followup/questions.py). Some box names on this form do not match their
item (e.g. "Pt1Line14_CountryofBirth" is item 15, city of residence); the map follows each box's own
description, and a test checks every box against the item number given here.
"""
from verdikt.forms.blocks import address, dates, job, name, parent
from verdikt.forms.spec import Form, History, Q

P1 = "Part 1. Spouse beneficiary"
P2 = "Part 2. Spouse beneficiary's work"
P4 = "Part 4. Spouse beneficiary's contact information"
FB = "followup.beneficiary"


def _addr(line: str, letters: str = "abcdefgh", us: bool = True) -> dict:
    """Box names of an address on line `line`: "Pt1Line4" + a street, b unit, c city, d state, e ZIP,
    f province, g postal code, h country. `letters=""` when the boxes carry no letter (Employer 2)."""
    keys = ("street", "unit", "city", "state", "zip", "province", "postal", "country") if us else \
        ("street", "unit", "city", "province", "postal", "country")
    names = {"street": "StreetNumberName", "unit": "Unit", "city": "CityOrTown", "state": "State", "zip": "ZipCode",
             "province": "Province", "postal": "PostalCode", "country": "Country"}
    out = {}
    for i, k in enumerate(keys):
        stem = f"{line}{letters[i] if letters else ''}_"
        if k == "unit":
            out["unit"] = tuple(f"{stem}Unit[{n}]" for n in range(3))
            out["unit_no"] = f"{stem}AptSteFlrNumber[0]"
        else:
            out[k] = f"{stem}{names[k]}[0]"
    return out


QUESTIONS = (
    Q("a_number", P1, "1", "A-Number (if any)", kind="a_number", pdf=("Pt1Line1_AlienNumber[0]", "Pt1Line1_AlienNumber[1]"),
      optional=True),
    Q("family_name", P1, "3.a", "Family name (last name)", pdf=("Pt1Line3a_FamilyName[0]", "Pt1Line3a_FamilyName[1]"),
      sources=("beneficiary.passport.surname",)),
    Q("given_name", P1, "3.b", "Given name (first name)", pdf=("Pt1Line3b_GivenName[0]", "Pt1Line3b_GivenName[1]"),
      sources=("beneficiary.passport.given_names",),
      note="The passport may show a middle name with the given name. Split it if needed."),
    Q("middle_name", P1, "3.c", "Middle name", pdf=("Pt1Line3c_MiddleName[0]", "Pt1Line3c_MiddleName[1]"), optional=True),

    *address("home", P1, "4", "Physical address 1 (now)", f"{FB}.home", _addr("Pt1Line4"), "abbcdefgh"),
    *dates("home.dates", P1, "5", "Physical address 1", f"{FB}.home", "Pt1Line5a_DateFrom[0]"),
    *address("previous_home", P1, "6", "Physical address 2 (before)", f"{FB}.previous_home", _addr("Pt1Line6"),
             "abbcdefgh", note="Only needed if the client moved in the last 5 years.", all_optional=True),
    *dates("previous_home.dates", P1, "7", "Physical address 2", f"{FB}.previous_home", "Pt1Line7a_DateFrom[0]",
           "Pt1Line7b_DateTo[0]", optional=True),
    *address("last_abroad", P1, "8", "Last address outside the U.S. (lived there over a year)", f"{FB}.home",
             _addr("Pt1Line8", "abcdef", us=False), "abbcdef",
             note="Suggested from the client's home address abroad. Check they lived there more than one year."),
    *dates("last_abroad.dates", P1, "9", "Last address outside the U.S.", f"{FB}.home", "Pt1Line9a_DateFrom[0]"),

    *parent("parent1", P1, {"name": "10", "dob": "11", "sex": "12", "birth_city": "13", "birth_country": "14",
                            "city": "15", "country": "16"}, "Parent 1", f"{FB}.parent1",
            {"name": ("Pt1Line10_FamilyName[0]", "Pt1Line10_GivenName[0]", "Pt1Line10_MiddleName[0]"),
             "dob": "Pt1Line11_DateofBirth[0]", "sex": ("Pt1Line12_Male[0]", "Pt1Line12_Female[0]"),
             "birth_city": "Pt1Line12CityTownOfBirth[0]", "birth_country": "Pt1Line13_CountryofBirth[0]",
             "city": "Pt1Line14_CountryofBirth[0]", "country": "Pt1Line15_CountryofResidence[0]"}),
    *parent("parent2", P1, {"name": "17", "dob": "18", "sex": "19", "birth_city": "20", "birth_country": "21",
                            "city": "22", "country": "23"}, "Parent 2", f"{FB}.parent2",
            {"name": ("Pt1Line16_FamilyName[0]", "Pt1Line16_GivenName[0]", "Pt1Line16_MiddleName[0]"),
             "dob": "Pt1Line17_DateofBirth[0]", "sex": ("Pt1Line19_Male[0]", "Pt1Line19_Female[0]"),
             "birth_city": "Pt1Line18_CityTownOfBirth[0]", "birth_country": "Pt1Line19_CountryofBirth[0]",
             "city": "Pt1Line20_CityTownVillageofRes[0]", "country": "Pt1Line21_CountryofResidence[0]"}),

    *job("job1", P2, {"employer": "1", "address": "2", "occupation": "3", "dates": "4"}, "Employer 1 (now)",
         f"{FB}.job", {"employer": "Pt2Line1_EmployerOrCompName[0]", "address": _addr("Pt2Line2"),
                      "occupation": "Pt2Line3_Occupation[0]", "from": "Pt2Line4a_DateFrom[0]"},
         "abbcdefgh", current=True),
    *job("job2", P2, {"employer": "5", "address": "6", "occupation": "7", "dates": "8"}, "Employer 2 (before)",
         f"{FB}.previous_job", {"employer": "Pt2Line5_EmployerOrCompName[0]", "address": _addr("Pt2Line6", ""),
                               "occupation": "Pt2Line7_Occupation[0]", "from": "Pt2Line8a_DateFrom[0]",
                               "to": "Pt2Line8b_DateTo[0]"},
         "abbcdefgh", current=False),

    Q("phone", P4, "3", "Daytime telephone", kind="phone", pdf=("Pt4Line3_DaytimePhoneNumber1[0]",),
      sources=(f"{FB}.phone",)),
    Q("mobile", P4, "4", "Mobile telephone", kind="phone", pdf=("Pt4Line4_MobileNumber1[0]",),
      sources=(f"{FB}.mobile",), optional=True),
    Q("email", P4, "5", "Email address", kind="email", pdf=("Pt4Line5_Email[0]",), sources=(f"{FB}.email",),
      optional=True),
)

I130A = Form(id="i130a", name="Form I-130A", edition="04/01/24", blank="i-130a.pdf", questions=QUESTIONS,
             history=(
                 History("beneficiary's homes", "Part 1", "4 to 7", "home.dates.from", "previous_home.dates.from",
                         "previous_home.dates.to", "Ask the client and add it in Part 7."),
                 History("beneficiary's jobs", "Part 2", "1 to 8", "job1.dates.from", "job2.dates.from",
                         "job2.dates.to", "Ask the client what they did then.")))
