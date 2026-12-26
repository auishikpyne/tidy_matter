"""Plain labels the firm sees for each intake fact, value and flag."""
import re
from datetime import date

FIELD_LABELS = {
    "petitioner.immigration_status": "Petitioner's status",
    "marriage.date": "Date of marriage",
    "marriage.city": "City of marriage",
    "marriage.country": "Country of marriage",
    "marriage.legally_registered": "Marriage registered",
    "marriage.certificate_available": "Has marriage certificate",
    "petitioner.had_prior_marriage": "Petitioner married before",
    "beneficiary.had_prior_marriage": "Beneficiary married before",
    "petitioner.prior_marriage_ended_how": "How petitioner's earlier marriage ended",
    "beneficiary.prior_marriage_ended_how": "How beneficiary's earlier marriage ended",
    "petitioner.lpr_through_prior_marriage": "Green card through earlier marriage",
    "beneficiary.us_immigration_issues": "Beneficiary U.S. immigration problems",
    "beneficiary.us_immigration_issues_details": "Immigration problem details",
    "petitioner.criminal_history": "Petitioner arrests or charges",
    "beneficiary.criminal_history": "Beneficiary arrests or charges",
    "petitioner.criminal_history_details": "Petitioner arrest details",
    "beneficiary.criminal_history_details": "Beneficiary arrest details",
    "beneficiary.children_unmarried_under_21": "Unmarried children under 21",
    "children.will_immigrate": "Children will immigrate",
    "petitioner.employment_status": "Petitioner's work",
    "petitioner.annual_income": "Household income per year (USD)",
    "household.size": "Household size",
    "beneficiary.current_city": "Beneficiary's current city",
    "beneficiary.current_country": "Beneficiary's current country",
    "beneficiary.in_united_states": "Beneficiary is in the U.S.",
    "case.i130_already_filed": "I-130 already filed",
    "case.i130_receipt_number": "I-130 receipt number",
}

QUESTION_LABELS = {
    "petitioner_status": "Petitioner's status",
    "marriage": "Marriage",
    "prior_marriages": "Earlier marriages",
    "lpr_through_prior_marriage": "Green card through earlier marriage",
    "immigration_history": "U.S. immigration history",
    "criminal_history": "Arrests and charges",
    "children": "Children",
    "finances": "Work and income",
    "location_and_filing": "Where the spouse lives, I-130",
}

VALUE_LABELS = {
    "permanent_resident": "Green card holder",
    "us_citizen": "U.S. citizen",
    "other": "Other",
    "unknown": "Doesn't know",
    "yes": "Yes",
    "no": "No",
    "divorce": "Divorce",
    "annulment": "Annulment",
    "death": "Spouse died",
    "not_ended": "Not ended",
    "employed": "Employed",
    "self_employed": "Self-employed",
    "unemployed": "Not working",
    "retired": "Retired",
}

# What each flag means, and how serious it is for the attorney.
FLAG_LABELS = {
    "petitioner_us_citizen": ("Petitioner says U.S. citizen: this is not an F2A case", "danger"),
    "petitioner_not_eligible_status": ("Petitioner has no green card: cannot file F2A", "danger"),
    "marriage_not_registered": ("Marriage not registered with the government", "danger"),
    "prior_marriage_not_ended": ("An earlier marriage has not legally ended", "danger"),
    "lpr_through_prior_marriage": ("Green card came through an earlier marriage (INA 204(a)(2))", "warning"),
    "immigration_issue": ("Beneficiary had a U.S. immigration problem", "warning"),
    "criminal_history": ("Arrest, charge or conviction reported", "warning"),
    "risk_not_recorded": ("The client wrote about an arrest, a case or a visa problem that was not recorded as an answer: "
                          "read the full conversation", "danger"),
    "history_unclear": ("The client's words about an arrest or a visa problem were not clear to the AI: "
                        "read the full conversation", "warning"),
    "earlier_answer_changed": ("The client corrected an earlier answer later in the interview. The answer below was not changed: "
                               "read the words and correct it", "danger"),
    "client_question": ("The client asked a question: reply in Messages", "warning"),
    "beneficiary_in_us": ("Beneficiary is in the U.S.: consular processing may not fit", "warning"),
    "i130_already_filed": ("I-130 already filed", "info"),
    "unknown_answer": ("Client answered \"I don't know\" to something", "warning"),
    "approximate_value": ("Income is an estimate: confirm with tax papers", "info"),
    "unclear_answer": ("A question was left unclear after two follow-ups", "warning"),
    "answers_rejected": ("Some answers were rejected: follow up with the client", "warning"),
}


def value_label(value) -> str:
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        d = date.fromisoformat(value)
        return f"{d.day} {d:%B %Y}"  # "3 May 2021": never ambiguous
    if isinstance(value, str):
        return VALUE_LABELS.get(value, value)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{value:,}"
    return str(value)
