"""Third unseen set for B5 and B14: written on 2026-12-24 before it was run once. Score it once.

The app never assumes that a child of 12 or older is unmarried, so "a girl, 14" must be asked about again (NO = not said).

    ~/miniconda3/envs/agent/bin/python docs/testing/new_checks/interview_replies_unseen_3.py --workers 6
"""
import interview_replies as base

base.CASES.clear()
add, NO = base.add, base.NO

q = "petitioner_status"
for r, v in [("I have the plastic green card, valid till 2031", "permanent_resident"), ("became citizen on July 4 2019", "us_citizen"), ("J-1 visa, research scholar", "other"),
             ("My status is permanent resident", "permanent_resident"), ("I am a refugee, no green card yet", "other")]:
    add("status", q, r, S=v)
add("status-not-said", q, "I drive a taxi in the Bronx", S=NO)

q = "marriage"
for r, w in [("19 October 2020 in Noakhali Bangladesh. Kazi registered it.", dict(D="2020-10-19", K="Bangladesh", R="yes")),
             ("We got married in Lahore, Pakistan on March 11, 2017 and it is registered", dict(D="2017-03-11", K="Pakistan", R="yes")),
             ("In 2021 in Dhaka, registered", dict(D=NO, K="Bangladesh", R="yes")),
             ("04/09/2020 Dhaka registered", dict(D=NO, K="Bangladesh", R="yes")),
             ("August 16 2023, Delhi, India, yes registered and I have the paper", dict(D="2023-08-16", K="India", R="yes"))]:
    add("marriage", q, r, **w)

q = "prior_marriages"
for r, w in [("She had a husband before, he passed away from covid. I had nobody before.", dict(PP="no", BP="yes", BE="death")),
             ("My first marriage was annulled in 2012, and she is first time married", dict(PP="yes", PE="annulment", BP="no")),
             ("no other marriage for either one", dict(PP="no", BP="no")),
             ("I divorced twice. My wife never married before me.", dict(PP="yes", PE="divorce", BP="no")),
             ("She was married, still waiting for the divorce. Me never.", dict(PP="no", BP="yes", BE="not_ended")),
             ("Me: no. Her: yes, divorced.", dict(PP="no", BP="yes", BE="divorce"))]:
    add("prior", q, r, **w)
for r, w in [("I had a husband, he divorced me in 2016. My husband now was never married.", dict(BP="yes", BE="divorce", PP="no")),
             ("This is first for the both of us", dict(PP="no", BP="no"))]:
    add("prior", q, r, who="beneficiary", **w)

q = "lpr_through_prior_marriage"
for r, v in [("my mother filed for me", "no"), ("yes, my ex was a citizen and she sponsored me", "yes"), ("asylum", "no"), ("Yes", "yes")]:
    add("lpr", q, r, L=v)

q = "immigration_history"
for r, v in [("The consular officer rejected her application in 2021", "yes"), ("she remained in Texas for one year after the visa was over", "yes"),
             ("She had a student visa but they revoked it", "yes"), ("At Dulles airport they did not let her enter", "yes"),
             ("I have to say she cleaned houses for money when she came as a tourist", "yes"), ("One time she was refused, second time she got it", "yes"),
             ("In 2009 she crossed from Mexico without papers", "yes"), ("I believe she got deported when she was a teenager with her parents", "yes"),
             ("Nothing like that happened to her", "no"), ("She has never been to America and never asked for a visa", "no"), ("no never", "no"),
             ("I want to inform you that her B2 visa was rejected twice", "yes")]:
    add("immigration", q, r, I=v)
for r, v in [("Yes the embassy did not give me the visa in 2019", "yes"), ("I overstayed because I was sick, 2 months", "yes"), ("No, my record is good", "no"),
             ("I worked in a restaurant in LA on my visit visa", "yes"), ("I must say I was sent home from New York airport", "yes")]:
    add("immigration", q, r, who="beneficiary", I=v)

q = "criminal_history"
for r, w in [("Police arrested me in 2003 in Dhaka, political case. My wife no.", dict(PC="yes", BC="no")),
             ("She has a pending case back home. I am clear.", dict(PC="no", BC="yes")),
             ("I would like to say honestly that I was found guilty of petty theft in 2006. My wife is innocent of anything.", dict(PC="yes", BC="no")),
             ("Neither one of us, ever", dict(PC="no", BC="no")),
             ("She spent a night in custody in 2014. Me never.", dict(PC="no", BC="yes")),
             ("I had handcuffs on once, they let me go without charge. Wife: nothing.", dict(PC="yes", BC="no")),
             ("yes, 1 misdemeanor for me, none for my wife", dict(PC="yes", BC="no")),
             ("My son was arrested, not us", dict(PC="no", BC="no")),
             ("I must tell you I was arrested in 2016 for domestic dispute, dismissed. She was never arrested.", dict(PC="yes", BC="no")),
             ("I got a criminal ticket for driving without license. Nothing for her", dict(PC="yes", BC="no")),
             ("We both were arrested at a protest in 2013", dict(PC="yes", BC="yes")),
             ("Clean, clean", dict(PC="no", BC="no"))]:
    add("criminal", q, r, **w)
for r, w in [("My husband did community service for something in 2010. I did nothing.", dict(PC="yes", BC="no")),
             ("She... I mean he, my husband, was arrested in 2019. I never.", dict(PC="yes", BC="no")),
             ("I had a case filed by my landlord, it was dropped. Husband no.", dict(PC="no", BC="yes")),
             ("he was locked up for a week in 2004, me no", dict(PC="yes", BC="no")),
             ("Never him, never me", dict(PC="no", BC="no"))]:
    add("criminal", q, r, who="beneficiary", **w)

q = "children"
for r, n in [("Two little ones, 2 and 4", 2), ("a girl, 14", NO), ("One son 20, single", 1), ("my wife has no kids", 0), ("4 kids: 3, 6, 9, 11", 4),
             ("a daughter 26 with her own family", 0), ("son 10, daughter 18 not married, daughter 22", 2)]:
    add("children", q, r, N=n)

q = "finances"
for r, w in [("Security guard, 3,100 a month, wife's sister and me", dict(W="employed", M=37200, H=2)),
             ("I run a small grocery, about 70k a year, 6 people in the house", dict(W="self_employed", M=70000, H=6)),
             ("no job now, zero income, I stay with my parents, 3 total", dict(W="unemployed", M=0, H=3))]:
    add("finances", q, r, **w)

q = "location_and_filing"
for r, w in [("Sylhet, Bangladesh, form not sent", dict(X="Bangladesh", U="no", F="no")), ("She is in Rome Italy. Sent the I-130 in June.", dict(X="Italy", U="no", F="yes")),
             ("here in Detroit with me since May. No I-130", dict(X="United States", U="yes", F="no")), ("in her village", dict(X=NO, F=NO))]:
    add("location", q, r, **w)

if __name__ == "__main__":
    base.main()
