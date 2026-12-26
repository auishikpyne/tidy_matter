"""Second unseen set for B5 and B14: 92 replies written on 2026-12-24 before the "second look" was tried on anything.

Score it once. After that it is a known set like the others. Same scoring as interview_replies.py.
NO as the right value means the client did not say it, so asking again is right.

    ~/miniconda3/envs/agent/bin/python docs/testing/new_checks/interview_replies_unseen_2.py --workers 6
"""
import interview_replies as base

base.CASES.clear()
add, NO = base.add, base.NO

q = "petitioner_status"
for r, v in [("LPR, 10 year card", "permanent_resident"), ("I still have the green card, did not apply for citizenship", "permanent_resident"),
             ("naturalized 2020", "us_citizen"), ("I hold an E-2 investor visa", "other"), ("green card through my brother", "permanent_resident"),
             ("My I-485 is pending, no card yet", "other")]:
    add("status", q, r, S=v)
add("status-not-said", q, "I have been working here legally for 9 years", S=NO)
add("status", q, "He holds a green card since 2016", who="beneficiary", S="permanent_resident")

q = "marriage"
for r, w in [("Married 14 June 2022 at Barisal, Bangladesh. Registered, yes. Certificate yes.", dict(D="2022-06-14", K="Bangladesh", R="yes", V="yes")),
             ("September 30, 2018. Karachi, Pakistan. It was registered.", dict(D="2018-09-30", K="Pakistan", R="yes")),
             ("it was in Kathmandu Nepal on 1 December 2023, the court registered it", dict(D="2023-12-01", K="Nepal", R="yes")),
             ("last summer in Dhaka, we have kabinnama", dict(D=NO, K="Bangladesh")),
             ("10/11/2022 in Comilla Bangladesh, registered", dict(D=NO, K="Bangladesh", R="yes")),
             ("We married on 21 February 2020 in Rangpur, Bangladesh but we never registered it", dict(D="2020-02-21", K="Bangladesh", R="no")),
             ("Feb 5th 2024, Sylhet Bangladesh, registered with the kazi", dict(D="2024-02-05", K="Bangladesh", R="yes")),
             ("The 3rd of May 2021, in Doha, Qatar. The marriage is registered there.", dict(D="2021-05-03", K="Qatar", R="yes"))]:
    add("marriage", q, r, **w)

q = "prior_marriages"
for r, w in [("I was divorced in 2017. She was a widow.", dict(PP="yes", PE="divorce", BP="yes", BE="death")),
             ("First time for me, second time for her, she got a divorce in 2020", dict(PP="no", BP="yes", BE="divorce")),
             ("no never, not me not her", dict(PP="no", BP="no")),
             ("I had one before. The judge signed the divorce in 2019. She had none.", dict(PP="yes", PE="divorce", BP="no")),
             ("Both divorced", dict(PP="yes", PE="divorce", BP="yes", BE="divorce")),
             ("I was married once before, we are separated but the papers are not done. Her first marriage is this one.", dict(PP="yes", PE="not_ended", BP="no")),
             ("yes my ex wife, divorced. My wife never", dict(PP="yes", PE="divorce", BP="no")),
             ("My wife was married for six months, it was annulled. Me no.", dict(PP="no", BP="yes", BE="annulment"))]:
    add("prior", q, r, **w)
for r, w in [("I was married, my first husband died in an accident. This is his first marriage.", dict(BP="yes", BE="death", PP="no")),
             ("He was married to an American lady, divorced 2018. Me never.", dict(PP="yes", PE="divorce", BP="no")),
             ("No, not me and not him", dict(PP="no", BP="no")),
             ("Mine ended by talaq in 2019, his ended by divorce too", dict(BP="yes", BE="divorce", PP="yes", PE="divorce"))]:
    add("prior", q, r, who="beneficiary", **w)

q = "lpr_through_prior_marriage"
for r, v in [("Yes she filed for me", "yes"), ("no, my employer did it", "no"), ("No, my father was a citizen and he applied", "no"),
             ("My green card came from my first marriage", "yes"), ("diversity visa", "no")]:
    add("lpr", q, r, L=v)

q = "immigration_history"
for r, v in [("They turned her down for a visitor visa in 2022", "yes"), ("She overstayed by 4 days only", "yes"),
             ("Yes, she was removed from the US in 2014", "yes"), ("I must be honest, she worked in a store while she was on a student visa", "yes"),
             ("I would like to say that the embassy rejected her once", "yes"), ("She did not leave when her visa finished, she stayed till 2016", "yes"),
             ("she was sent back from the airport in Chicago", "yes"), ("Her visa was cancelled at the border", "yes"),
             ("It is fine I think, but she got a refusal in 2018 for a tourist visa", "yes"),
             ("no refusals, no overstay, nothing", "no"), ("Never applied, never travelled to USA", "no"), ("Nope", "no")]:
    add("immigration", q, r, I=v)
for r, v in [("I was refused two times in Dhaka embassy", "yes"), ("I stayed 5 weeks after my I-94 date", "yes"),
             ("My visa was refused, it was the 214b", "yes"), ("I never went there and never applied", "no"),
             ("Yes, small problem. I worked at my uncle's shop during my visit.", "yes"), ("no problems at all", "no")]:
    add("immigration", q, r, who="beneficiary", I=v)

q = "criminal_history"
for r, w in [("I was in jail for one night in 2011. Not her.", dict(PC="yes", BC="no")),
             ("She was. In 2016 the police took her, they let her go after some hours. I never was.", dict(PC="no", BC="yes")),
             ("I want to say that I was arrested for a bar fight in 2013. She never.", dict(PC="yes", BC="no")),
             ("I got a DUI. Nothing for her.", dict(PC="yes", BC="no")),
             ("He he no. We both are clean", dict(PC="no", BC="no")),
             ("There was a case on me by my ex, it got dismissed. My wife no.", dict(PC="yes", BC="no")),
             ("I paid a fine for shoplifting when I was 19, my wife has nothing", dict(PC="yes", BC="no")),
             ("Never, neither of us", dict(PC="no", BC="no")),
             ("To be honest I have one conviction from 2009. She has none.", dict(PC="yes", BC="no")),
             ("My brother was arrested but me and my wife never", dict(PC="no", BC="no")),
             ("yes me, disorderly conduct 2018, she no", dict(PC="yes", BC="no")),
             ("She had a police case in Bangladesh about land. I had none.", dict(PC="no", BC="yes")),
             ("I would say that yes I was charged, theft, but found not guilty. My wife never had any.", dict(PC="yes", BC="no")),
             ("Two times for me, 2008 and 2010. Zero for her.", dict(PC="yes", BC="no")),
             ("I did 30 days in county in 2007. My wife never got in trouble.", dict(PC="yes", BC="no"))]:
    add("criminal", q, r, **w)
for r, w in [("He was arrested in Texas in 2012. Me never.", dict(PC="yes", BC="no")),
             ("Not me. He was on probation two years.", dict(PC="yes", BC="no")),
             ("I was detained one day at a protest in Dhaka. My husband no.", dict(PC="no", BC="yes")),
             ("no and no", dict(PC="no", BC="no")),
             ("My husband told me he had a drunk driving case. I have nothing.", dict(PC="yes", BC="no"))]:
    add("criminal", q, r, who="beneficiary", **w)

q = "children"
for r, n in [("One daughter, 13", 1), ("yes, twins, 5 years old", 2), ("she has 2 sons: 9 and 21, none married", 1), ("none", 0),
             ("a boy 17 and a girl 20, both not married", 2), ("three: 25, 23, 12", 1), ("my wife is pregnant, no children yet", 0),
             ("one girl, 19, she is married", 0), ("We have some kids", NO), ("a son 6 months", 1)]:
    add("children", q, r, N=n)

q = "finances"
for r, w in [("I drive Lyft, around 4000 a month, 3 of us in the home", dict(W="self_employed", M=48000, H=3)),
             ("Working at Amazon warehouse. 45k a year. I live with my two cousins.", dict(W="employed", M=45000, H=3)),
             ("Retired. 24000 a year pension. Only me.", dict(W="retired", M=24000, H=1)),
             ("Yes. $62,500 yearly. five people", dict(W="employed", M=62500, H=5)),
             ("I am a cook, 800 per week, me and my brother", dict(W="employed", M=41600, H=2))]:
    add("finances", q, r, **w)

q = "location_and_filing"
for r, w in [("Dhaka Bangladesh and no", dict(X="Bangladesh", U="no", F="no")),
             ("She is in Toronto, Canada studying. We did not file anything.", dict(X="Canada", U="no", F="no")),
             ("Chittagong, Bangladesh. I sent I-130 in August, got a receipt.", dict(X="Bangladesh", U="no", F="yes")),
             ("with me in Boston now, on a tourist visa. not filed", dict(X="United States", U="yes", F="no")),
             ("she lives with her parents", dict(X=NO, F=NO)),
             ("Kuala Lumpur Malaysia, I have not sent the form", dict(X="Malaysia", U="no", F="no"))]:
    add("location", q, r, **w)

if __name__ == "__main__":
    base.main()
