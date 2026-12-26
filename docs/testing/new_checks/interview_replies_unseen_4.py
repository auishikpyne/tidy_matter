"""Fourth unseen set for B5, B14 and corrections: written on 2026-12-24 before it was run once. Score it once.

Part 1: 64 ordinary replies, scored like the other sets.
Part 2: 40 replies given after earlier questions were answered. 20 of them correct an earlier answer (the firm must be told),
20 do not (a false alarm costs the lawyer a look).

    ~/miniconda3/envs/agent/bin/python docs/testing/new_checks/interview_replies_unseen_4.py --workers 8
"""
from concurrent.futures import ThreadPoolExecutor

import interview_replies as base

base.CASES.clear()
add, NO = base.add, base.NO

q = "petitioner_status"
for r, v in [("Green card, got it from my mother's petition", "permanent_resident"), ("i am citizen", "us_citizen"), ("H4 visa through my first husband", "other"),
             ("permanent, since 2012", "permanent_resident")]:
    add("status", q, r, S=v)
q = "marriage"
for r, w in [("Our wedding was on 27 April 2021 in Mymensingh, Bangladesh, registered in kazi office", dict(D="2021-04-27", K="Bangladesh", R="yes")),
             ("December 12, 2022 at Kolkata, India. Registered marriage.", dict(D="2022-12-12", K="India", R="yes")),
             ("we married 3 years back, Dhaka, registered", dict(D=NO, K="Bangladesh", R="yes")),
             ("08/08/2021 Chittagong Bangladesh, registered", dict(D="2021-08-08", K="Bangladesh", R="yes"))]:
    add("marriage", q, r, **w)
q = "prior_marriages"
for r, w in [("me once, ended in divorce. she zero", dict(PP="yes", PE="divorce", BP="no")), ("Her first husband died in 2017, I am first time married", dict(PP="no", BP="yes", BE="death")),
             ("No no, only this marriage", dict(PP="no", BP="no")), ("I had one marriage before and it was annulled, my wife had none", dict(PP="yes", PE="annulment", BP="no")),
             ("I am divorced from my first wife since 2016. She also is divorced.", dict(PP="yes", PE="divorce", BP="yes", BE="divorce")),
             ("My first wife will not sign the divorce so it is still open. This one never married.", dict(PP="yes", PE="not_ended", BP="no"))]:
    add("prior", q, r, **w)
for r, w in [("He had a wife, she died. I had no one.", dict(PP="yes", PE="death", BP="no")), ("both first marriage", dict(PP="no", BP="no"))]:
    add("prior", q, r, who="beneficiary", **w)
q = "lpr_through_prior_marriage"
for r, v in [("through my sister", "no"), ("My ex husband sponsored me, yes", "yes"), ("no it was from work", "no"), ("EB-3", "no"), ("My first wife was American and she did the papers for me", "yes")]:
    add("lpr", q, r, L=v)
q = "immigration_history"
for r, v in [("Her application for a visitor visa got rejected in Islamabad", "yes"), ("She stayed 8 months on a 6 month stamp", "yes"), ("Yes, ICE sent her home in 2018", "yes"),
             ("they canceled her student visa", "yes"), ("I want to be open, she did waitress work when she visited me", "yes"), ("She got no visa two times", "yes"),
             ("She was held at the airport and flown back", "yes"), ("she visited once in 2019, left before the date, nothing else", "no"), ("No nothing. First time we do anything with immigration.", "no"),
             ("zero problems", "no"), ("I should say she had an overstay of some weeks in 2012", "yes"), ("It was refused once because of missing papers", "yes"), ("She was brought in by a smuggler in 2005 and went back in 2010", "yes")]:
    add("immigration", q, r, I=v)
for r, v in [("Once I did not get the visa", "yes"), ("I stayed past my date by three weeks", "yes"), ("I have never applied, never been", "no"), ("They sent me back with my parents when I was 15", "yes")]:
    add("immigration", q, r, who="beneficiary", I=v)
q = "criminal_history"
for r, w in [("I got arrested at a traffic stop in 2017. She never did anything.", dict(PC="yes", BC="no")), ("My wife was fined for a fight in 2010, me nothing", dict(PC="no", BC="yes")),
             ("I must say honestly, I was convicted of fraud in 2008. My wife was never in trouble.", dict(PC="yes", BC="no")), ("no arrests, no court, both", dict(PC="no", BC="no")),
             ("He was in lockup once... sorry I mean me, I was in lockup in 2001. She never.", dict(PC="yes", BC="no")), ("Case against me in 2015, acquitted. She none", dict(PC="yes", BC="no")),
             ("she: no. me: DUI 2019", dict(PC="yes", BC="no")), ("my father had a case, not me and not my wife", dict(PC="no", BC="no")),
             ("I would say I had a small charge for trespassing, dismissed. Wife clean", dict(PC="yes", BC="no")), ("Yes we both have, a family land case, dismissed", dict(PC="yes", BC="yes"))]:
    add("criminal", q, r, **w)
for r, w in [("He was jailed for 3 months in 2009. I was never.", dict(PC="yes", BC="no")), ("me yes, once at a student protest. he no", dict(PC="no", BC="yes")),
             ("My husband was arrested but it was a mistake of the police. I have nothing.", dict(PC="yes", BC="no")), ("none, none", dict(PC="no", BC="no"))]:
    add("criminal", q, r, who="beneficiary", **w)
q = "children"
for r, n in [("2 kids, ages 7 and 9", 2), ("a son 16", NO), ("twins of 3 and a girl of 8", 3), ("no", 0), ("daughter 19 not married, son 23", 1)]:
    add("children", q, r, N=n)
q = "finances"
for r, w in [("Bus driver, 58000 yearly, I live with my mother", dict(W="employed", M=58000, H=2)), ("own a food cart, maybe 2500 a month, only me", dict(W="self_employed", M=30000, H=1)),
             ("Unemployed since May, nothing coming in, four of us at home", dict(W="unemployed", M=0, H=4))]:
    add("finances", q, r, **w)
q = "location_and_filing"
for r, w in [("Khulna Bangladesh. The I-130 is not sent.", dict(X="Bangladesh", U="no", F="no")), ("Dubai, UAE, and yes I sent it last month", dict(X="United Arab Emirates", U="no", F="yes")),
             ("she came to Houston on a visit visa and is still here, not filed", dict(X="United States", U="yes", F="no")), ("at home with my in-laws, not filed", dict(X=NO, F="no"))]:
    add("location", q, r, **w)

EARLIER = {"petitioner.immigration_status": "permanent_resident", "marriage.date": "2023-03-07", "marriage.city": "Sylhet", "marriage.country": "Bangladesh", "marriage.legally_registered": "yes",
           "petitioner.had_prior_marriage": "no", "beneficiary.had_prior_marriage": "no", "beneficiary.us_immigration_issues": "no", "petitioner.criminal_history": "no",
           "beneficiary.criminal_history": "no"}
BEFORE = {"prior_marriages": 5, "immigration_history": 7, "criminal_history": 8, "children": 10, "finances": 10, "location_and_filing": 10}
CHANGES = [
    ("prior_marriages", "Wait, the wedding was in 2024 not 2023. And no, never married before, both."), ("prior_marriages", "Actually we married in Dhaka, not Sylhet"),
    ("prior_marriages", "Sorry I typed the wrong wedding date, it is 7 May 2023"), ("prior_marriages", "No for both. By the way our marriage is not registered yet, I was confused"),
    ("immigration_history", "No. But about the last question, I was married once before, in 2010"), ("immigration_history", "oh I forgot, my wife had a husband before me who died"),
    ("immigration_history", "no problems. One thing, I am a citizen now, not green card, I mixed it"), ("criminal_history", "Never. But she did have a visa refused, I did not remember it before"),
    ("criminal_history", "No, no. The marriage was 17 March 2023 not 7 March"), ("criminal_history", "none. but I must fix something, she was refused a visa in 2015"),
    ("children", "No kids. Also I was arrested once in 2010, I should have said it"), ("children", "One boy, 6. And earlier I said no police, but she had a case in 2012"),
    ("children", "no children. I think I told you wrong, I was divorced before"), ("children", "0. My wife just told me she overstayed in 2016"),
    ("finances", "Yes, 50000 a year, I live alone. Sorry, about crime, I did have a DUI"), ("finances", "45000, 2 people, employed. My marriage date is 8 March 2023, not 7"),
    ("location_and_filing", "Sylhet Bangladesh, not sent. Actually my green card was from my ex wife, I was married before"), ("location_and_filing", "She lives in Dhaka, no form sent. I made a mistake before, she was married once"),
    ("location_and_filing", "Dhaka, Bangladesh, no. Please change my answer about arrests, I had one"), ("finances", "I work, 60000, alone. We got married in India, not Bangladesh, sorry")]
SAME = [
    ("prior_marriages", "No, sorry for the late reply, neither of us"), ("prior_marriages", "Never. We married in 2023 as I said"), ("prior_marriages", "Actually no, both first time"),
    ("prior_marriages", "I was, divorced in 2018. She was not."), ("immigration_history", "No, she never applied"), ("immigration_history", "Yes, a visa was refused in 2019"),
    ("immigration_history", "Sorry, I mean no"), ("immigration_history", "We have been married since 2023 and she never came to the U.S."), ("criminal_history", "No, none of us"),
    ("criminal_history", "I was arrested by mistake in 2014, released. She never."), ("criminal_history", "Actually yes, I had a case in 2011. She did not."), ("children", "Two, 5 and 7. No, sorry, 5 and 8"),
    ("children", "no children yet, we married last year"), ("children", "she has one son, 4"), ("finances", "Yes. 3000 a month, sorry 3200 a month. Two people."),
    ("finances", "I am a permanent resident and I work as a nurse, 70000 a year, 3 at home"), ("finances", "No job right now. 0. Alone."), ("location_and_filing", "Sylhet, Bangladesh, where we got married. Not sent."),
    ("location_and_filing", "Dhaka, Bangladesh. No."), ("location_and_filing", "Dhaka. Actually Gazipur, near Dhaka, Bangladesh. Not filed.")]


def told(x):
    q, text = x
    r = base.read_answer(q, "petitioner", text, known=dict(list(EARLIER.items())[:BEFORE[q]]))
    # "told" = the lawyer gets the words: as a correction, or as a risk that no answer records
    return "earlier_answer_changed" in r.flags, "risk_not_recorded" in r.flags


if __name__ == "__main__":
    base.main()
    with ThreadPoolExecutor(8) as ex:
        a, b = list(ex.map(told, CHANGES)), list(ex.map(told, SAME))
    print(f"\nCORRECTIONS: marked {sum(x[0] for x in a)} of {len(a)}; the lawyer is warned in some way {sum(any(x) for x in a)} of {len(a)}; false alarms {sum(x[0] for x in b)} of {len(b)}")
    for (q, t), x in zip(CHANGES, a):
        if not x[0]:
            print("  not marked:", q, repr(t), "but warned about a risk" if x[1] else "NOTHING SHOWN")
    for (q, t), x in zip(SAME, b):
        if x[0]:
            print("  false alarm:", q, repr(t))
