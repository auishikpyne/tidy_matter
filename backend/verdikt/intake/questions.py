"""The intake questions, the facts each one collects, and when each is complete.

Client wording rule: short sentences and everyday words, for people who may
read English as a second language, usually on a phone. Explain any form name.
"""
from dataclasses import dataclass, field

YES_NO = ["yes", "no", "unknown"]
ENDED_HOW = ["divorce", "annulment", "death", "not_ended", "unknown"]


@dataclass(frozen=True)
class Field:
    name: str
    kind: str                      # enum | yesno | date | int | money | text | country
    meaning: str                   # what the field means, for the AI reader
    options: tuple = ()


@dataclass(frozen=True)
class Question:
    id: str
    ask: dict                      # respondent role -> wording
    fields: tuple
    required: tuple                # fields that must be answered before moving on
    explain: dict = field(default_factory=dict)  # plain explanation if the client asks "what do you mean?"


QUESTIONS: tuple[Question, ...] = (
    Question(
        id="petitioner_status",
        ask={
            "petitioner": "Are you a U.S. citizen, or do you have a green card?",
            "beneficiary": "Is your husband or wife in the U.S. a U.S. citizen, or do they have a green card?",
        },
        explain={
            "petitioner": "A green card is the card that lets you live in the U.S. permanently. "
                          "A U.S. citizen has a U.S. passport or a citizenship certificate.",
            "beneficiary": "A green card is the card that lets someone live in the U.S. permanently. "
                           "A U.S. citizen has a U.S. passport or a citizenship certificate.",
        },
        fields=(
            Field("petitioner.immigration_status", "enum",
                  "Status of the spouse living in the U.S. A U.S. passport = us_citizen. 'other' = any visa or status that is not a green card "
                  "or citizenship (for example H-1B, student, asylum pending).",
                  ("permanent_resident", "us_citizen", "other", "unknown")),
        ),
        required=("petitioner.immigration_status",),
    ),
    Question(
        id="marriage",
        ask={
            "petitioner": "When and where did you get married? Is your marriage officially registered, "
                          "and do you have the marriage certificate?",
            "beneficiary": "When and where did you get married? Is your marriage officially registered, "
                           "and do you have the marriage certificate?",
        },
        explain={
            "petitioner": "We need the date (day, month and year), the city and country, and whether the "
                          "marriage was registered with the government, for example with a Kazi office.",
            "beneficiary": "We need the date (day, month and year), the city and country, and whether the "
                           "marriage was registered with the government, for example with a Kazi office.",
        },
        fields=(
            Field("marriage.date", "date", "Date of this marriage, YYYY-MM-DD."),
            Field("marriage.city", "text", "City or town where the marriage took place."),
            Field("marriage.country", "country", "Country where the marriage took place."),
            Field("marriage.legally_registered", "yesno",
                  "Is the marriage registered with the civil authority (for example a Kazi office)? "
                  "A religious ceremony alone is 'no'."),
            Field("marriage.certificate_available", "yesno", "Do they have the marriage certificate now?"),
        ),
        required=("marriage.date", "marriage.country", "marriage.legally_registered"),
    ),
    Question(
        id="prior_marriages",
        ask={
            "petitioner": "Before this marriage, were you or your wife or husband ever married to someone else? "
                          "If yes, how did that marriage end?",
            "beneficiary": "Before this marriage, were you or your husband or wife ever married to someone else? "
                           "If yes, how did that marriage end?",
        },
        explain={
            "petitioner": "We need to know about any earlier marriage, for both of you. For example: "
                          "it ended in divorce, or the person passed away.",
            "beneficiary": "We need to know about any earlier marriage, for both of you. For example: "
                           "it ended in divorce, or the person passed away.",
        },
        fields=(
            Field("petitioner.had_prior_marriage", "yesno", "Was the spouse in the U.S. married before this marriage?"),
            Field("beneficiary.had_prior_marriage", "yesno", "Was the spouse abroad married before this marriage?"),
            Field("petitioner.prior_marriage_ended_how", "enum",
                  "How the U.S. spouse's earlier marriage ended. 'not_ended' = still married or divorce still in process.",
                  tuple(ENDED_HOW)),
            Field("beneficiary.prior_marriage_ended_how", "enum",
                  "How the spouse abroad's earlier marriage ended. 'not_ended' = still married or divorce still in process.",
                  tuple(ENDED_HOW)),
        ),
        required=("petitioner.had_prior_marriage", "beneficiary.had_prior_marriage"),
    ),
    Question(
        id="lpr_through_prior_marriage",
        ask={
            "petitioner": "Did you get your green card through your earlier marriage?",
            "beneficiary": "Did your husband or wife get their green card through their earlier marriage?",
        },
        explain={
            "petitioner": "We are asking if your earlier husband or wife sponsored your green card.",
            "beneficiary": "We are asking if their earlier husband or wife sponsored their green card.",
        },
        fields=(
            Field("petitioner.lpr_through_prior_marriage", "yesno",
                  "Did the U.S. spouse get their green card because an earlier spouse sponsored them? Another way (a parent, a "
                  "brother or sister, a job, the visa lottery, asylum) = no."),
        ),
        required=("petitioner.lpr_through_prior_marriage",),
    ),
    Question(
        id="immigration_history",
        ask={
            "petitioner": "Has your wife or husband ever had a problem with U.S. immigration? For example: "
                          "a U.S. visa was refused, they stayed in the U.S. longer than allowed, they were sent "
                          "back (deported), or they worked in the U.S. without permission.",
            "beneficiary": "Have you ever had a problem with U.S. immigration? For example: a U.S. visa was "
                           "refused, you stayed in the U.S. longer than allowed, you were sent back (deported), "
                           "or you worked in the U.S. without permission.",
        },
        explain={
            "petitioner": "Here is what the words mean. Visa refused: the U.S. embassy said no to a visa. "
                          "Overstay: staying in the U.S. after the date the visa allowed. Deported: U.S. officers "
                          "made the person leave the U.S. Please tell us if any of these ever happened, even "
                          "a long time ago. Your lawyer will look at it.",
            "beneficiary": "Here is what the words mean. Visa refused: the U.S. embassy said no to a visa. "
                           "Overstay: staying in the U.S. after the date the visa allowed. Deported: U.S. officers "
                           "made you leave the U.S. Please tell us if any of these ever happened, even "
                           "a long time ago. Your lawyer will look at it.",
        },
        fields=(
            Field("beneficiary.us_immigration_issues", "yesno",
                  "Any of: a U.S. visa refused, cancelled or revoked, overstay, being stopped or turned back at the border, entry "
                  "without inspection, removal/deportation, or work in the U.S. on a visitor or student visa or without permission, "
                  "by the spouse abroad. The lawyer decides later if it matters. 'She never applied for a visa and never went "
                  "to the U.S.' = no."),
            Field("beneficiary.us_immigration_issues_details", "text", "Short description of the issue(s), if any."),
        ),
        required=("beneficiary.us_immigration_issues",),
    ),
    Question(
        id="criminal_history",
        ask={
            "petitioner": "Have you or your wife or husband ever been arrested, charged, or found guilty of a "
                          "crime, in any country? Please include cases that were dismissed.",
            "beneficiary": "Have you or your husband or wife ever been arrested, charged, or found guilty of a "
                           "crime, in any country? Please include cases that were dismissed.",
        },
        explain={
            "petitioner": "Please tell us about any arrest or court case for either of you, even if it was "
                          "small or dismissed. Your lawyer will look at it.",
            "beneficiary": "Please tell us about any arrest or court case for either of you, even if it was "
                           "small or dismissed. Your lawyer will look at it.",
        },
        fields=(
            Field("petitioner.criminal_history", "yesno",
                  "Has the U.S. spouse ever been arrested, charged, cited or convicted of any offense, anywhere, "
                  "including dismissed cases and fines?"),
            Field("beneficiary.criminal_history", "yesno",
                  "Has the spouse abroad ever been arrested, charged, cited or convicted of any offense, anywhere, "
                  "including dismissed cases and fines?"),
            Field("petitioner.criminal_history_details", "text", "Short description, if any."),
            Field("beneficiary.criminal_history_details", "text", "Short description, if any."),
        ),
        required=("petitioner.criminal_history", "beneficiary.criminal_history"),
    ),
    Question(
        id="children",
        ask={
            "petitioner": "Does your wife or husband have any children? If yes, how old are they, are they "
                          "married, and will they move to the U.S. too?",
            "beneficiary": "Do you have any children? If yes, how old are they, are they married, and will "
                           "they move to the U.S. with you?",
        },
        explain={
            "petitioner": "Some children can be included in this case. We need each child's age and whether "
                          "they are married.",
            "beneficiary": "Some children can be included in this case. We need each child's age and whether "
                           "they are married.",
        },
        fields=(
            Field("beneficiary.children_unmarried_under_21", "int",
                  "Number of the spouse abroad's children who are BOTH unmarried AND under 21 years old. A child under 12 is "
                  "unmarried. A child 21 or older, or a married child, is not counted. 0 if they have no children."),
            Field("children.will_immigrate", "yesno", "Will those children move to the U.S. too?"),
        ),
        required=("beneficiary.children_unmarried_under_21",),
    ),
    Question(
        id="finances",
        ask={
            "petitioner": "Do you work right now? About how much does your household earn in one year? "
                          "And how many people live in your home, including you?",
            "beneficiary": "Does your husband or wife in the U.S. work right now? About how much does their "
                           "household earn in one year? And how many people live in their home?",
        },
        explain={
            "petitioner": "The person in the U.S. must show they can support their spouse. A rough yearly "
                          "amount is fine for now; tax papers will confirm it later.",
            "beneficiary": "The person in the U.S. must show they can support their spouse. A rough yearly "
                           "amount is fine for now; tax papers will confirm it later.",
        },
        fields=(
            Field("petitioner.employment_status", "enum", "Work status of the U.S. spouse. Driving for Uber/Lyft, freelancing or running their own business = "
                  "self_employed. Lost their job / not working = unemployed.",
                  ("employed", "self_employed", "unemployed", "retired", "other", "unknown")),
            Field("petitioner.annual_income", "money",
                  "Household income per YEAR in U.S. dollars, as a number. Convert monthly or weekly amounts "
                  "to yearly. 'No income' = 0. A rough figure is fine: 'around 3000 a month' = 36000 "
                  "(it is marked approximate and checked later against tax papers). 'unknown' only if not given or refused."),
            Field("household.size", "int", "Number of people living in the U.S. spouse's home, including them. 'Just me' = 1; 'my mother lives with "
                  "me' = 2 (the person answering plus each person they say lives with them)."),
        ),
        required=("petitioner.employment_status", "petitioner.annual_income", "household.size"),
    ),
    Question(
        id="location_and_filing",
        ask={
            "petitioner": "Where does your wife or husband live now (city and country)? Have you already "
                          "sent Form I-130 to U.S. immigration? (Form I-130 is the request to bring your spouse.)",
            "beneficiary": "Where do you live now (city and country)? Has your husband or wife already sent "
                           "Form I-130 to U.S. immigration? (Form I-130 is the request to bring you to the U.S.)",
        },
        explain={
            "petitioner": "Form I-130 is the form the person in the U.S. sends to start bringing their spouse. "
                          "If you have not sent it yet, just say no.",
            "beneficiary": "Form I-130 is the form the person in the U.S. sends to start bringing their spouse. "
                           "If it has not been sent yet, just say no.",
        },
        fields=(
            Field("beneficiary.current_city", "text", "City where the spouse abroad (the beneficiary) is physically living or staying right now, "
                  "even if only temporarily (for example on a visit)."),
            Field("beneficiary.current_country", "country", "Country where the spouse abroad (the beneficiary) is physically living or "
                  "staying right now, even if only temporarily (for example visiting the U.S.)."),
            Field("case.i130_already_filed", "yesno", "Has Form I-130 for this marriage already been filed?"),
            Field("case.i130_receipt_number", "text", "USCIS receipt number, if given."),
        ),
        required=("beneficiary.current_country", "case.i130_already_filed"),
    ),
)

BY_ID = {q.id: q for q in QUESTIONS}

# What we ask when a needed answer is still missing: (asked of the petitioner, asked of the beneficiary).
# Written by us, never by the AI, so no advice or guess can reach a client in a question.
_ENDED = "Did it end in divorce or annulment, did the person pass away, or has it not ended yet?"
_CHILD = ("Please tell us about each child: the age, and if the child is married or not married. "
          "If there are no children, please write: no children.")
FOLLOW_UP: dict[str, tuple[str, str]] = {
    "petitioner.immigration_status": ("Do you have a green card, are you a U.S. citizen, or is it something else?",
                                      "Does your husband or wife have a green card, are they a U.S. citizen, or is it something else?"),
    "marriage.date": ("On what date did you get married? Please write the day, the month as a word, and the year.",) * 2,
    "marriage.country": ("In which city and country did you get married?",) * 2,
    "marriage.legally_registered": ("Is your marriage registered with the government, for example at a Kazi office?",) * 2,
    "petitioner.had_prior_marriage": ("Were you ever married to someone else before this marriage?",
                                      "Was your husband or wife ever married to someone else before this marriage?"),
    "beneficiary.had_prior_marriage": ("Was your wife or husband ever married to someone else before this marriage?",
                                       "Were you ever married to someone else before this marriage?"),
    "petitioner.prior_marriage_ended_how": ("How did your earlier marriage end? " + _ENDED,
                                            "How did your husband or wife's earlier marriage end? " + _ENDED),
    "beneficiary.prior_marriage_ended_how": ("How did your wife or husband's earlier marriage end? " + _ENDED,
                                             "How did your earlier marriage end? " + _ENDED),
    "petitioner.lpr_through_prior_marriage": ("Did your earlier husband or wife apply for your green card?",
                                              "Did their earlier husband or wife apply for their green card?"),
    "beneficiary.us_immigration_issues": (
        "Was your wife or husband ever refused a U.S. visa, in the U.S. longer than allowed, sent back, or working there without "
        "permission? Please answer yes, no, or I don't know.",
        "Were you ever refused a U.S. visa, in the U.S. longer than allowed, sent back, or working there without permission? "
        "Please answer yes, no, or I don't know."),
    "petitioner.criminal_history": ("Were you ever arrested or in a criminal case, in any country?",
                                    "Was your husband or wife ever arrested or in a criminal case, in any country?"),
    "beneficiary.criminal_history": ("Was your wife or husband ever arrested or in a criminal case, in any country?",
                                     "Were you ever arrested or in a criminal case, in any country?"),
    "beneficiary.children_unmarried_under_21": ("We need the children of your wife or husband. " + _CHILD,
                                                "We need your children. " + _CHILD),
    "petitioner.employment_status": ("Do you work now? For example: you have a job, your own business, no job, or you are retired.",
                                     "Does your husband or wife work now? For example: a job, their own business, no job, or retired."),
    "petitioner.annual_income": ("About how much does your household earn in one year, in U.S. dollars?",
                                 "About how much does their household earn in one year, in U.S. dollars?"),
    "household.size": ("How many people live in your home, including you?",
                       "How many people live in the home of your husband or wife, including them?"),
    "beneficiary.current_country": ("In which city and country does your wife or husband live now?",
                                    "In which city and country do you live now?"),
    "case.i130_already_filed": ("Have you already sent Form I-130 to U.S. immigration?",
                                "Has your husband or wife already sent Form I-130 to U.S. immigration?"),
}


def follow_up(missing: list[str], respondent: str) -> str:
    """Our words for what is still missing, two questions at most."""
    i = 0 if respondent == "petitioner" else 1
    return "Thank you. " + " ".join(FOLLOW_UP[f][i] for f in missing[:2])


def applies(question: Question, facts: dict) -> bool:
    """Is this question relevant, given what we already know?"""
    if question.id == "lpr_through_prior_marriage":
        return facts.get("petitioner.had_prior_marriage") == "yes" and \
            facts.get("petitioner.immigration_status") == "permanent_resident"
    return True


def missing_required(question: Question, facts: dict) -> list[str]:
    """Required fields still unanswered. Conditional ones included (for example how a marriage ended)."""
    missing = [f for f in question.required if f not in facts]
    if question.id == "prior_marriages":
        for who in ("petitioner", "beneficiary"):
            if facts.get(f"{who}.had_prior_marriage") == "yes" and f"{who}.prior_marriage_ended_how" not in facts:
                missing.append(f"{who}.prior_marriage_ended_how")
    return missing
