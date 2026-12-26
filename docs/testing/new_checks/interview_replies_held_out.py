"""Held-out interview replies for B5, B14, B15-B17: written on 2026-12-23 after the fixes were designed, scored once.

The 308 replies in interview_replies.py were read while the fixes were written, so they no longer prove much.
These were not used to tune anything. Same scoring, same output.

    ~/miniconda3/envs/agent/bin/python docs/testing/new_checks/interview_replies_held_out.py
"""
import interview_replies as base

base.CASES.clear()
add, NO = base.add, base.NO

q = "criminal_history"
for r, w in [
        ("Yeah, back in college the cops took me in for one night. My wife is clean.", dict(PC="yes", BC="no")),
        ("she got a ticket for selling without licence and paid the fine, me no", dict(PC="no", BC="yes")),
        ("Just my wife. A neighbor filed a case and later took it back.", dict(BC="yes")),
        ("my husband? I mean my wife, she is ok. I had probation in 2008", dict(PC="yes", BC="no")),
        ("None of us", dict(PC="no", BC="no")),
        ("I never had any trouble but she was detained by police once in 2017", dict(PC="no", BC="yes")),
        ("I should mention that I was charged with assault in 2012, they dropped it. She has a clean history.", dict(PC="yes", BC="no")),
        ("Kindly note that my wife was convicted in 2019. Never me.", dict(PC="no", BC="yes")),
        ("Her cousin is in jail. We two have nothing.", dict(PC="no", BC="no")),
        ("My wife never. About me, I was arrested by mistake and released the same day.", dict(PC="yes", BC="no")),
        ("I was cited for a DUI, she wasn't cited for anything", dict(PC="yes", BC="no")),
        ("Write that I have no record and she has no record", dict())]:
    add("criminal", q, r, **w)
for r, w in [("I had to go to court in 2020 for a fight, my husband never", dict(BC="yes", PC="no")),
             ("He was in jail for two days in 2005. Not me.", dict(PC="yes", BC="no")),
             ("No, both of us are clean", dict(PC="no", BC="no"))]:
    add("criminal", q, r, who="beneficiary", **w)

q = "immigration_history"
for r, v in [("Yes. They stamped refused under 214(b)", "yes"), ("she was in Florida 2 months more than the visa", "yes"),
             ("I want to tell that she was once stopped at JFK and they put her on the next plane home", "yes"),
             ("No. She never even had a passport before.", "no"), ("My sister was deported, not my wife", "no"),
             ("I once overstayed but my wife never went to America", "no"), ("She did babysitting for cash on a tourist visa", "yes"),
             ("no issue", "no"), ("Honestly I must say that yes, the tourist visa got denied", "yes")]:
    add("immigration", q, r, I=v)
for r, v in [("They denied me a student visa three times", "yes"), ("I have been there twice and always left on time", "no"),
             ("My husband was refused before, but me never", "no")]:
    add("immigration", q, r, who="beneficiary", I=v)

q = "prior_marriages"
for r, w in [
        ("Only she was. Her husband passed in 2018.", dict(PP="no", BP="yes", BE="death")),
        ("I had a wife in Dhaka, we got divorced 2015. My present wife was single.", dict(PP="yes", PE="divorce", BP="no")),
        ("neither of us", dict(PP="no", BP="no")),
        ("My wife was, he divorced her. I was a bachelor.", dict(PP="no", BP="yes", BE="divorce")),
        ("I am still legally married to my first wife in Pakistan. My new wife was never married.", dict(PP="yes", PE="not_ended", BP="no")),
        ("Me yes, my wife died of cancer in 2016, and then I married again. She was not married before.", dict(PP="yes", PE="death", BP="no")),
        ("I need to say that my divorce is pending in court. For her it is the first time.", dict(PP="yes", PE="not_ended", BP="no"))]:
    add("prior", q, r, **w)
for r, w in [("I was, for 2 years, the court annulled it. He was not.", dict(BP="yes", BE="annulment", PP="no")),
             ("My husband had a wife before me and they divorced. I am married the first time.", dict(PP="yes", PE="divorce", BP="no"))]:
    add("prior", q, r, who="beneficiary", **w)

q = "children"
for r, n in [("Three girls: 6, 8 and 11", 3), ("5 kids. The two oldest are 24 and 22, the others are 10, 8 and 3", 3),
             ("a boy, 9 years", 1), ("One is 19 and in college, not married. One is 23.", 1), ("no kid", 0),
             ("two sons 30 and 28, both married", 0), ("She has one daughter 4 months old and I have a son from before", 1),
             ("yes 2 daughters", NO), ("Son is 7 daughter is 5", 2), ("four children, ages 1, 3, 5, 7", 4),
             ("My wife has a son who is twenty two years old", 0), ("We have a baby girl, born this year", 1)]:
    add("children", q, r, N=n)

q = "finances"
for r, w in [("Nurse aide, 2,600 every month. It is me, my mom and my brother.", dict(W="employed", M=31200, H=3)),
             ("Laid off in October. No money coming in. I live alone", dict(W="unemployed", M=0, H=1)),
             ("about 85,000 per year from my restaurant that I own, 4 of us at home", dict(W="self_employed", M=85000, H=4)),
             ("I get 1000 a week, it is 52000 a year, office job, 2 people", dict(W="employed", M=52000, H=2))]:
    add("finances", q, r, **w)

q = "location_and_filing"
for r, w in [("Jessore, Bangladesh. We already mailed it in March.", dict(X="Bangladesh", U="no", F="yes")),
             ("she flew here last month and is with me in Queens, New York. nothing sent", dict(X="United States", U="yes", F="no")),
             ("Mumbai India, not yet", dict(X="India", U="no", F="no")), ("I'd rather not say", dict())]:
    add("location", q, r, **w)
for r, w in [("I stay in Riyadh, Saudi Arabia for work. My husband did not send it.", dict(X="Saudi Arabia", U="no", F="no")),
             ("Bogura, Bangladesh. yes filed", dict(X="Bangladesh", U="no", F="yes"))]:
    add("location", q, r, who="beneficiary", **w)

q = "marriage"
for r, w in [("We had our nikah on 9 July 2020 in Tangail, Bangladesh, registered with the kazi, certificate is with me",
              dict(D="2020-07-09", K="Bangladesh", R="yes")),
             ("April 2 2022, Queens New York, city hall, yes I have the certificate", dict(D="2022-04-02", K="United States")),
             ("Only the imam did it, 11 November 2021, Lahore Pakistan, not registered", dict(D="2021-11-11", K="Pakistan", R="no")),
             ("two years ago in Dhaka, registered", dict(D=NO, K="Bangladesh", R="yes")),
             ("06/07/2021, Dhaka, registered", dict(D=NO, K="Bangladesh", R="yes"))]:
    add("marriage", q, r, **w)

if __name__ == "__main__":
    base.main()
