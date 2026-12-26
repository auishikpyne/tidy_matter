"""Form I-130 (edition 04/01/24) for an F2A spouse case: which question fills which PDF box, and from where.

Box names and item numbers are read from the official blank PDF; a test checks that each box's own
description shows the item number given here. Sources are fact fields:
  "<role>.<document type>.<reading>"  a reading from an accepted document (see doccheck/spec.py)
  "marriage.date"                      an interview answer the lawyer checked
  "followup.<role>.<answer>[.<key>]"   the client's follow-up answers (see followup/questions.py)
"*" matches either spouse.
"""
from verdikt.forms.blocks import address, dates, job, name, parent
from verdikt.forms.spec import Family, Form, History, Q

PET = "Part 2. Petitioner (green card holder)"
BEN = "Part 4. Beneficiary (spouse abroad)"
P6 = "Part 6. Petitioner's contact information"
YES_NO = (("yes", "Yes"), ("no", "No"))
SEX = (("male", "Male"), ("female", "Female"))
FP, FB = "followup.petitioner", "followup.beneficiary"

MARRIAGE_DATE = ("marriage.date", "*.marriage_certificate.date_of_marriage")


def _addr(line: str, unit_no: str | None = None, **names) -> dict:
    """Box names of a standard I-130 address on line `line`."""
    b = {"street": f"{line}_StreetNumberName[0]", "unit": tuple(f"{line}_Unit[{i}]" for i in range(3)),
         "unit_no": unit_no or f"{line}_AptSteFlrNumber[0]", "city": f"{line}_CityOrTown[0]", "state": f"{line}_State[0]",
         "zip": f"{line}_ZipCode[0]", "province": f"{line}_Province[0]", "postal": f"{line}_PostalCode[0]",
         "country": f"{line}_Country[0]"}
    b.update(names)
    return {k: v for k, v in b.items() if v}


QUESTIONS = (
    # ---------- Part 1. Relationship ----------
    Q("relationship", "Part 1. Relationship", "1", "I am filing this petition for my", kind="choice",
      choices=(("spouse", "Spouse"),), pdf={"spouse": "Pt1Line1_Spouse[0]"},
      fixed=("spouse", "F2A is a petition for a spouse.")),
    Q("lpr_through_adoption", "Part 1. Relationship", "4", "Did you gain permanent resident status through adoption?",
      kind="choice", choices=YES_NO, pdf={"yes": "Pt1Line4_Yes[0]", "no": "Pt1Line4_No[0]"},
      sources=(f"{FP}.lpr_through_adoption",)),

    # ---------- Part 2. Petitioner ----------
    Q("petitioner.a_number", PET, "1", "A-Number", kind="a_number",
      pdf=("Pt2Line1_AlienNumber[0]", "Pt2Line1_AlienNumber[1]"), sources=("petitioner.green_card.uscis_number",),
      optional=True),
    Q("petitioner.family_name", PET, "4.a", "Family name (last name)",
      pdf=("Pt2Line4a_FamilyName[0]", "Pt2Line4a_FamilyName[1]"), sources=("petitioner.green_card.surname",)),
    Q("petitioner.given_name", PET, "4.b", "Given name (first name)",
      pdf=("Pt2Line4b_GivenName[0]", "Pt2Line4b_GivenName[1]"), sources=("petitioner.green_card.given_names",),
      note="The card may show a middle name with the given name. Split it if needed."),
    Q("petitioner.middle_name", PET, "4.c", "Middle name",
      pdf=("Pt2Line4c_MiddleName[0]", "Pt2Line4c_MiddleName[1]"), optional=True),
    *name("petitioner.other_name", PET, "5", "Other name used", f"{FP}.other_name",
          ("Pt2Line5a_FamilyName[0]", "Pt2Line5b_GivenName[0]", "Pt2Line5c_MiddleName[0]"), optional=True),
    Q("petitioner.city_of_birth", PET, "6", "City or town of birth", pdf=("Pt2Line6_CityTownOfBirth[0]",),
      sources=(f"{FP}.city_of_birth",)),
    Q("petitioner.country_of_birth", PET, "7", "Country of birth", pdf=("Pt2Line7_CountryofBirth[0]",),
      sources=("petitioner.green_card.country_of_birth", f"{FP}.country_of_birth")),
    Q("petitioner.date_of_birth", PET, "8", "Date of birth", kind="date", pdf=("Pt2Line8_DateofBirth[0]",),
      sources=("petitioner.green_card.date_of_birth",)),
    Q("petitioner.sex", PET, "9", "Sex", kind="choice", choices=SEX,
      pdf={"male": "Pt2Line9_Male[0]", "female": "Pt2Line9_Female[0]"}, sources=("petitioner.green_card.sex",)),
    *address("petitioner.mailing", PET, "10", "Mailing address", f"{FP}.mailing",
             _addr("Pt2Line10"), "bccdefghi"),
    Q("petitioner.mailing_same", PET, "11", "Is your mailing address the same as your physical address?",
      kind="choice", choices=YES_NO, pdf={"yes": "Pt2Line11_Yes[0]", "no": "Pt2Line11_No[0]"},
      sources=(f"{FP}.mailing_same",)),
    *address("petitioner.home", PET, "12", "Physical address 1 (now)", f"{FP}.home", _addr("Pt2Line12"), "abbcdefgh"),
    *dates("petitioner.home.dates", PET, "13", "Physical address 1", f"{FP}.home", "Pt2Line13a_DateFrom[0]"),
    *address("petitioner.previous_home", PET, "14", "Physical address 2 (before)", f"{FP}.previous_home",
             _addr("Pt2Line14"), "abbcdefgh", note="Only needed if the client moved in the last 5 years.",
             all_optional=True),
    *dates("petitioner.previous_home.dates", PET, "15", "Physical address 2", f"{FP}.previous_home",
           "Pt2Line15a_DateFrom[0]", "Pt2Line15b_DateTo[0]", optional=True),
    Q("petitioner.times_married", PET, "16", "How many times have you been married?", kind="number",
      pdf=("Pt2Line16_NumberofMarriages[0]",), derive=("petitioner.had_prior_marriage", {"no": "1"})),
    Q("petitioner.marital_status", PET, "17", "Current marital status", kind="choice",
      choices=(("married", "Married"),), pdf={"married": "Pt2Line17_Married[0]"},
      fixed=("married", "This petition is for the petitioner's current spouse.")),
    Q("petitioner.marriage_date", PET, "18", "Date of current marriage", kind="date",
      pdf=("Pt2Line18_DateOfMarriage[0]",), sources=MARRIAGE_DATE),
    Q("petitioner.marriage_city", PET, "19.a", "Place of marriage: city or town", pdf=("Pt2Line19a_CityTown[0]",),
      sources=("marriage.city",)),
    Q("petitioner.marriage_country", PET, "19.d", "Place of marriage: country", pdf=("Pt2Line19d_Country[0]",),
      sources=("marriage.country",)),
    *parent("petitioner.parent1", PET, {"name": "24", "dob": "25", "sex": "26", "birth_country": "27", "city": "28",
                                         "country": "29"}, "Parent 1", f"{FP}.parent1",
            {"name": ("Pt2Line24_FamilyName[0]", "Pt2Line24_GivenName[0]", "Pt2Line24_MiddleName[0]"),
             "dob": "Pt2Line25_DateofBirth[0]", "sex": ("Pt2Line26_Male[0]", "Pt2Line26_Female[0]"),
             "birth_country": "Pt2Line27_CountryofBirth[0]", "city": "Pt2Line28_CityTownOrVillageOfResidence[0]",
             "country": "Pt2Line29_CountryOfResidence[0]"}),
    *parent("petitioner.parent2", PET, {"name": "30", "dob": "31", "sex": "32", "birth_country": "33", "city": "34",
                                         "country": "35"}, "Parent 2", f"{FP}.parent2",
            {"name": ("Pt2Line30a_FamilyName[0]", "Pt2Line30b_GivenName[0]", "Pt2Line30c_MiddleName[0]"),
             "dob": "Pt2Line31_DateofBirth[0]", "sex": ("Pt2Line32_Male[0]", "Pt2Line32_Female[0]"),
             "birth_country": "Pt2Line33_CountryofBirth[0]", "city": "Pt2Line34_CityTownOrVillageOfResidence[0]",
             "country": "Pt2Line35_CountryOfResidence[0]"}),
    Q("petitioner.status", PET, "36", "I am a", kind="choice",
      choices=(("lpr", "Lawful permanent resident"),), pdf={"lpr": "Pt2Line36_LPR[0]"},
      derive=("petitioner.immigration_status", {"permanent_resident": "lpr"})),
    Q("petitioner.class_of_admission", PET, "40.a", "Class of admission", pdf=("Pt2Line40a_ClassOfAdmission[0]",),
      sources=("petitioner.green_card.category",)),
    Q("petitioner.date_of_admission", PET, "40.b", "Date of admission", kind="date",
      pdf=("Pt2Line40b_DateOfAdmission[0]",), sources=("petitioner.green_card.resident_since",),
      note="Suggested from \"Resident since\" on the green card. Check it is the admission date."),
    Q("petitioner.lpr_through_marriage", PET, "41", "Did you gain permanent resident status through marriage?",
      kind="choice", choices=YES_NO, pdf={"yes": "Pt2Line41_Yes[0]", "no": "Pt2Line41_No[0]"},
      sources=("petitioner.lpr_through_prior_marriage",)),
    *job("petitioner.job1", PET, {"employer": "42", "address": "43", "occupation": "44", "dates": "45"},
         "Employer 1 (now)", f"{FP}.job",
         {"employer": "Pt2Line40_EmployerOrCompName[0]", "address": _addr("Pt2Line41"),
          "occupation": "Pt2Line42_Occupation[0]", "from": "Pt2Line43a_DateFrom[0]"}, "abbcdefgh", current=True),
    *job("petitioner.job2", PET, {"employer": "46", "address": "47", "occupation": "48", "dates": "49"},
         "Employer 2 (before)", f"{FP}.previous_job",
         {"employer": "Pt2Line44_EmployerOrOrgName[0]", "address": _addr("Pt2Line45"),
          "occupation": "Pt2Line46_Occupation[0]", "from": "Pt2Line47a_DateFrom[0]", "to": "Pt2Line47b_DateTo[0]"},
         "abbcdefgh", current=False),

    # ---------- Part 4. Beneficiary ----------
    Q("beneficiary.family_name", BEN, "4.a", "Family name (last name)", pdf=("Pt4Line4a_FamilyName[0]",),
      sources=("beneficiary.passport.surname",)),
    Q("beneficiary.given_name", BEN, "4.b", "Given name (first name)", pdf=("Pt4Line4b_GivenName[0]",),
      sources=("beneficiary.passport.given_names",),
      note="The passport may show a middle name with the given name. Split it if needed."),
    Q("beneficiary.middle_name", BEN, "4.c", "Middle name", pdf=("Pt4Line4c_MiddleName[0]",), optional=True),
    *name("beneficiary.other_name", BEN, "5", "Other name used", f"{FB}.other_name",
          ("P4Line5a_FamilyName[0]", "Pt4Line5b_GivenName[0]", "Pt4Line5c_MiddleName[0]"), optional=True),
    Q("beneficiary.city_of_birth", BEN, "6", "City or town of birth", pdf=("Pt4Line7_CityTownOfBirth[0]",),
      sources=(f"{FB}.city_of_birth",)),
    Q("beneficiary.country_of_birth", BEN, "7", "Country of birth", pdf=("Pt4Line8_CountryOfBirth[0]",),
      sources=(f"{FB}.country_of_birth",)),
    Q("beneficiary.date_of_birth", BEN, "8", "Date of birth", kind="date", pdf=("Pt4Line9_DateOfBirth[0]",),
      sources=("beneficiary.passport.date_of_birth", "beneficiary.birth_certificate.date_of_birth")),
    Q("beneficiary.sex", BEN, "9", "Sex", kind="choice", choices=SEX,
      pdf={"male": "Pt4Line9_Male[0]", "female": "Pt4Line9_Female[0]"}, sources=("beneficiary.passport.sex",)),
    Q("beneficiary.other_petition", BEN, "10", "Has anyone else ever filed a petition for the beneficiary?",
      kind="choice", choices=(("yes", "Yes"), ("no", "No"), ("unknown", "Unknown")),
      pdf={"yes": "Pt4Line10_Yes[0]", "no": "Pt4Line10_No[0]", "unknown": "Pt4Line10_Unknown[0]"},
      sources=(f"{FB}.other_petition",)),
    *address("beneficiary.home", BEN, "11", "Physical address", f"{FB}.home", _addr("Pt4Line11"), "abbcdefgh"),
    *address("beneficiary.us_address", BEN, "12", "Address in the U.S. where they will live", f"{FP}.home",
             _addr("Pt4Line12", street="Pt4Line12a_StreetNumberName[0]", unit=tuple(f"Pt4Line12b_Unit[{i}]" for i in range(3)),
                   unit_no="Pt4Line12b_AptSteFlrNumber[0]", city="Pt4Line12c_CityOrTown[0]", state="Pt4Line12d_State[0]",
                   zip="Pt4Line12e_ZipCode[0]", province=None, postal=None, country=None),
             "abbcde", note="Suggested from the petitioner's home address. Check that the spouse will live there."),
    Q("beneficiary.phone", BEN, "14", "Daytime telephone", kind="phone", pdf=("Pt4Line14_DaytimePhoneNumber[0]",),
      sources=(f"{FB}.phone",), optional=True),
    Q("beneficiary.mobile", BEN, "15", "Mobile telephone", kind="phone", pdf=("Pt4Line15_MobilePhoneNumber[0]",),
      sources=(f"{FB}.mobile",), optional=True),
    Q("beneficiary.email", BEN, "16", "Email address", kind="email", pdf=("Pt4Line16_EmailAddress[0]",),
      sources=(f"{FB}.email",), optional=True),
    Q("beneficiary.times_married", BEN, "17", "How many times has the beneficiary been married?", kind="number",
      pdf=("Pt4Line17_NumberofMarriages[0]",), derive=("beneficiary.had_prior_marriage", {"no": "1"})),
    Q("beneficiary.marital_status", BEN, "18", "Current marital status", kind="choice",
      choices=(("married", "Married"),), pdf={"married": "Pt4Line18_MaritalStatus[4]"},
      fixed=("married", "This petition is for the petitioner's current spouse.")),
    Q("beneficiary.marriage_date", BEN, "19", "Date of current marriage", kind="date",
      pdf=("Pt4Line19_DateOfMarriage[0]",), sources=MARRIAGE_DATE),
    Q("beneficiary.marriage_city", BEN, "20.a", "Place of marriage: city or town", pdf=("Pt4Line20a_CityTown[0]",),
      sources=("marriage.city",)),
    Q("beneficiary.marriage_country", BEN, "20.d", "Place of marriage: country", pdf=("Pt4Line20d_Country[0]",),
      sources=("marriage.country",)),
    Q("beneficiary.consulate_city", BEN, "62.a", "U.S. Embassy or consulate for the visa interview: city",
      pdf=("Pt4Line61a_CityOrTown[0]",), ask="firm"),
    Q("beneficiary.consulate_country", BEN, "62.c", "U.S. Embassy or consulate for the visa interview: country",
      pdf=("Pt4Line61c_Country[0]",), ask="firm"),

    # ---------- Part 5. Other information ----------
    Q("petitioner.filed_before", "Part 5. Other information", "1",
      "Have you ever filed a petition for this beneficiary or any other person?", kind="choice", choices=YES_NO,
      pdf={"yes": "Part4Line1_Yes[0]", "no": "Part4Line1_No[0]"}, sources=(f"{FP}.filed_before",)),

    # ---------- Part 6. Petitioner's contact information ----------
    Q("petitioner.phone", P6, "3", "Daytime telephone", kind="phone", pdf=("Pt6Line3_DaytimePhoneNumber[0]",),
      sources=(f"{FP}.phone",)),
    Q("petitioner.mobile", P6, "4", "Mobile telephone", kind="phone", pdf=("Pt6Line4_MobileNumber[0]",),
      sources=(f"{FP}.mobile",), optional=True),
    Q("petitioner.email", P6, "5", "Email address", kind="email", pdf=("Pt6Line5_Email[0]",),
      sources=(f"{FP}.email",), optional=True),
)

I130 = Form(id="i130", name="Form I-130", edition="04/01/24", blank="i-130.pdf", questions=QUESTIONS,
            family=Family("Part 4", "25 to 44", "add the beneficiary's spouse and every child.",
                          "beneficiary.children_unmarried_under_21"),
            history=(
                History("petitioner's homes", "Part 2", "12 to 15", "petitioner.home.dates.from",
                        "petitioner.previous_home.dates.from", "petitioner.previous_home.dates.to",
                        "Ask the client and add it in Part 9."),
                History("petitioner's jobs", "Part 2", "42 to 49", "petitioner.job1.dates.from",
                        "petitioner.job2.dates.from", "petitioner.job2.dates.to",
                        "Ask the client what they did then.")))
