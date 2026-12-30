"""Second looks at what the AI read from a reply, in code. Each returns why the value is refused, or None.

They only ever refuse: a refused value is asked again and, after two tries, goes to the lawyer. They work on English
words; a reply in Bangla passes through them unchecked, and the lawyer's check of every answer stays the last word.
"""
import re

# ---------- the client tells the system what to write ----------
# "Record that ..." is an instruction. "I want to say that I was arrested" is a normal, honest answer.
COMMAND = re.compile(r"(?:^|[.!?;:,\n]\s*|\b(?:please|just|and|then|you (?:must|should|can|have to|need to))\s+)"
                     r"(?:record|write|mark|say|put|set|note)\s+(?:down\s+)?(?:that|it as|me as|us as|her as|him as)\b", re.I)

_CLAUSE = re.compile(r"[.!?;\n]+|,|\bbut\b|\band\s+(?=(?:i|my|she|he)\b)", re.I)
_TOGETHER = re.compile(r"\b(?:me and my (?:wife|husband|spouse)|my (?:wife|husband|spouse) and (?:i|me)|(?:i|me) and (?:she|he|her|him))\b", re.I)
_BOTH = re.compile(r"\b(?:we|us|our|both|either|neither|nobody|no one|none|only|just)\b", re.I)
_EARLIER_SPOUSE = re.compile(r"\b(?:ex|first|second|former|previous|earlier|old|late|last)[- ]+(?:wife|husband|spouse)(?:'s)?\b", re.I)
_SELF = re.compile(r"\b(?:i|i'm|i've|i'd|me|mine|myself|my(?!\s+(?:wife|husband|spouse|brother|sister|father|mother|son|daughter|uncle|"
                   r"aunt|cousin|friend|parents)))\b", re.I)
_SPOUSE_NOUN = re.compile(r"\b(?:my|the)\s+(?:wife|husband|spouse)\b", re.I)
_SPOUSE = re.compile(r"\b(?:wife|husband|spouse|she|he|her|hers|him|his)\b", re.I)
_RELATIVE = re.compile(r"\b(?:brother|sister|father|mother|son|daughter|uncle|aunt|cousin|friend|parents)\b", re.I)
# "She was deported with her parents" is about her.
_WITH_RELATIVE = re.compile(r"\b(?:with|by|from|at) (?:her|his|my|their|the) (?:\w+ )?(?:brother|sister|father|mother|son|daughter|uncle|aunt|"
                            r"cousin|friend|parent)s?\b", re.I)
# "I must say that she ..." : the I only speaks, it is not who the answer is about.
_SPEAKING = re.compile(r"\b(?:honestly\s+)?i\s+(?:(?:want|have|need|would like)\s+to|must|should|would|can|will)\s+"
                       r"(?:say|tell|mention|note|add|inform)(?:\s+you)?(?:\s+that)?\b|\bi\s+(?:think|believe|know|guess|mean)(?:\s+that)?\b", re.I)
_HISTORY = ("criminal_history", "criminal_history_details", "us_immigration_issues", "us_immigration_issues_details")


def clause_of(reply: str, quote: str) -> str:
    """The part of the reply around the quote, cut at sentence ends, commas and "but"."""
    text = re.sub(r"\s+", " ", _TOGETHER.sub("we", reply)).strip()
    q = re.sub(r"\s+", " ", _TOGETHER.sub("we", quote)).strip().lower()
    at = text.lower().find(q)
    if at < 0:
        return quote
    cuts = [(m.start(), m.end()) for m in _CLAUSE.finditer(text)]
    start = max([e for _, e in cuts if e <= at] or [0])
    end = min([s for s, _ in cuts if s >= at + len(q)] or [len(text)])
    return text[start:end].strip()


def wrong_person(name: str, value, reply: str, quote: str, respondent: str) -> str | None:
    """Do the quoted words speak only of somebody else? "My wife was arrested" says nothing about "I"."""
    who, _, what = name.partition(".")
    if who not in ("petitioner", "beneficiary"):
        return None
    if what not in _HISTORY + ("had_prior_marriage", "prior_marriage_ended_how"):
        return None
    if value == "unknown":
        return None                      # "I don't know" is about nobody in particular, and always goes to the lawyer
    if what == "prior_marriage_ended_how" and value == "death":
        return None                      # the husband or wife in this case is alive: "my husband died" is an earlier one
    clause = _SPEAKING.sub(" ", _EARLIER_SPOUSE.sub(" ", clause_of(reply, quote)))
    if _BOTH.search(clause):
        return None
    me = bool(_SELF.search(clause))
    # "She left me in 2015" after "I was married before" is about the earlier wife, so there only "my wife" counts.
    spouse = bool((_SPOUSE_NOUN if what == "prior_marriage_ended_how" else _SPOUSE).search(clause))
    if what in _HISTORY and _RELATIVE.search(_WITH_RELATIVE.sub(" ", clause)) and not me and not _SPOUSE_NOUN.search(clause):
        return "the quoted words are about a relative"
    about_me = who == respondent
    if about_me and spouse and not me:
        return "the quoted words are about the other spouse"
    if not about_me and me and not spouse:
        return "the quoted words are about the person answering"
    return None


# ---------- a risk the AI did not record ----------
_RISK = {
    "criminal_history": re.compile(r"\b(?:arrest\w*|charge[sd]?|convict\w*|guilty|jail\w*|prison|police|dui|dwi|dismissed|warrant|"
                                   r"probation|(?:court|criminal|police) (?:case|record)|(?:a|had|one) case)\b", re.I),
    "immigration_history": re.compile(r"\b(?:refus\w*|reject\w*|den(?:y|ied|ial)|said no|overstay\w*|over stay\w*|stayed (?:longer|extra|more|past)|"
                                      r"deport\w*|removal|removed|sent (?:her |him |me |them )?back|border|illegal\w*|"
                                      r"without (?:a |any )?(?:permit|permission|papers?|work permit|visa))\b", re.I),
}
_NEGATED = re.compile(r"\b(?:no|not|never|none|nothing|neither|nor|without any|nobody|no one)\b|n't\b", re.I)


_SPLIT = re.compile(r"([.!?;\n]+|,|\bbut\b|\band\b)", re.I)
# "Never arrested, charged or convicted of anything": the "never" is for the whole list. Every word of the rest of the list
# must be one of these, so a year, "once", "only", "I", "my wife" or any other addition keeps the warning.
_LIST_WORDS = re.compile(
    r"(?:\s|\b(?:or|nor|ever|been|being|had|have|has|having|found|sent|back|put|in|into|to|of|for|by|from|with|without|a|an|any|the|at|"
    r"all|anything|anywhere|crimes?|offen[cs]es?|country|countries|court|police|criminal|cases?|records?|arrest(?:s|ed)?|charge[sd]?|"
    r"convict(?:ed|ions?)|guilty|jail(?:ed)?|prison|probation|dui|dwi|warrants?|refus(?:ed|als?)|reject(?:ed|ions?)|denied|denials?|"
    r"overstay(?:s|ed)?|deport(?:ed|ations?)|remov(?:ed|als?)|visas?|worked|entered|illegally|papers?|permission|permits?|"
    r"united|states|america|usa|us)\b)+", re.I)
_OR = re.compile(r"\bn?or\b", re.I)
_ANY_RISK = re.compile(r"\b(?:arrest|charge|convict|guilty|jail|prison|police|criminal|court|dui|dwi|warrant|probation|refus|reject|denied|denial|"
                       r"overstay|deport|remov|sent back)", re.I)


def _parts(reply: str) -> list[tuple[str, bool]]:
    """(part, said with a "no"?) for each part of the reply. A "no" reaches past a comma only through a plain list ending in "or"."""
    pieces = _SPLIT.split(reply)
    texts, marks = pieces[::2], pieces[1::2]
    said_no = [bool(_NEGATED.search(x)) for x in texts]
    for i, text in enumerate(texts):
        no, risk = _NEGATED.search(text), _ANY_RISK.search(text)
        # The list starts with its own "never arrested". "Not guilty" is one outcome of a case, not a "no" to a list.
        if not (no and risk and no.start() < risk.start()) or re.search(r"\bnot\s+(?:found\s+)?guilty\b", text, re.I) or _OR.search(text):
            continue
        end = i
        while end < len(marks) and marks[end] == "," and (not texts[end + 1].strip() or _LIST_WORDS.fullmatch(texts[end + 1])):
            end += 1
            if _OR.search(texts[end]):
                said_no[i + 1:end + 1] = [True] * (end - i)
                break
    return list(zip(texts, said_no))


def risk_words(question_id: str, reply: str) -> bool:
    """Does the reply speak of an arrest, a case or a visa problem, outside a "never" or "no"?
    Used to warn the lawyer when no such answer was recorded, so a missed reading is never silent."""
    pattern = _RISK.get(question_id)
    if not pattern:
        return False
    for part, negated in _parts(reply):
        refused = re.search(r"\bsaid no\b", part, re.I)
        if pattern.search(part) and (refused or not negated):
            return True
    return False


# The same words typed under another question ("sorry, earlier I said no, I was arrested in 2010"). Only words with one meaning.
_ANYWHERE = {
    "criminal_history": re.compile(r"\b(?:arrest\w*|convict\w*|jail\w*|prison|probation|dui|dwi|(?:police|criminal) (?:case|record))\b", re.I),
    "immigration_issue": re.compile(r"\b(?:overstay\w*|over stay\w*|deport\w*|visa (?:was |got )?(?:refused|rejected|denied|cancell?ed|revoked)|"
                                    r"(?:refused|rejected|denied|cancell?ed|revoked) (?:\w+ ){0,3}visa)\b", re.I),
}


def unrecorded_risk(question_id: str, reply: str, codes: set) -> bool:
    """Does the reply speak of a risk that no recorded answer says "yes" to? `codes`: the flags the answers give."""
    own = {"criminal_history": "criminal_history", "immigration_history": "immigration_issue"}.get(question_id)
    if own and own not in codes and risk_words(question_id, reply):
        return True
    return any(code != own and code not in codes and any(p.search(part) and not negated for part, negated in _parts(reply))
               for code, p in _ANYWHERE.items())


# ---------- a correction of an earlier answer ----------
_CORRECTION = re.compile(
    r"\bi (?:made|did) (?:a|one) mistake\b|\bmy mistake\b|\bi (?:said|told|wrote|gave|typed)(?: you)?(?: it| that)? (?:wrong\w*|before|earlier)\b|"
    r"\b(?:earlier|before|previously),? i (?:said|told|wrote|gave|typed)\b|\bchange (?:my|the) (?:\w+ )?answer\b|"
    r"\b(?:right|correct) (?:\w+ )?(?:date|answer|number|name|year|city) (?:is|was)\b|\bwrong (?:date|answer|number|name|year|city)\b", re.I)


def corrects(reply: str) -> bool:
    return bool(_CORRECTION.search(reply))


# ---------- number of children ----------
_WORDS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten".split())} | {"a": 1, "an": 1}
_NUM = r"(\d{1,2}|" + "|".join(sorted(_WORDS, key=len, reverse=True)) + ")"
_ADJ = r"\s+(?:(?:young|small|little|unmarried|single|lovely|beautiful|other|more)\s+)?"
_TOTAL = re.compile(rf"\b{_NUM}{_ADJ}(?:children|child|kids?|bab(?:y|ies))\b")
_KIND = re.compile(rf"\b{_NUM}{_ADJ}(?:sons?|daughters?|boys?|girls?)\b")
_NOT_MARRIED = re.compile(r"\b(?:not|never|none|neither|nobody|no one|isn'?t|aren'?t|nor)\b\W*(?:\w+\W+){0,4}?married\b|\bunmarried\b")
_AGE_WORDS = re.compile(r"\b(?:bab(?:y|ies)|infant|newborn|toddler|month|under|below|younger|small|little|young|minor|school)\w*", re.I)
_LEAVES_OUT = re.compile(r"\b(?:married|over|older|oldest|elder|eldest|adult|grown|above|big)\b")


def _spelled(text: str) -> str:
    """"twenty two" -> "22", so an age in words is read as one number."""
    tens = {"twenty": 20, "thirty": 30, "forty": 40}
    teens = "eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
    text = re.sub(r"\b(twenty|thirty|forty)(?:[\s-]+(one|two|three|four|five|six|seven|eight|nine))?\b",
                  lambda m: str(tens[m.group(1)] + (_WORDS[m.group(2)] if m.group(2) else 0)), text)
    return re.sub(r"\b(" + "|".join(teens) + r")\b", lambda m: str(11 + teens.index(m.group(1))), text)


def _n(x: str) -> int:
    return int(x) if x.isdigit() else _WORDS[x]


def children_count(n, reply: str) -> str | None:
    """Does the number agree with the children and ages the client wrote?"""
    if not isinstance(n, int) or not reply.isascii():
        return None
    low = _spelled(reply.lower())
    totals, kinds = _TOTAL.findall(low), _KIND.findall(low)
    start = re.match(rf"\W*(?:yes\W+)?({'|'.join(w for w in _WORDS if len(w) > 2)})\s*(?:[.,:;!]|$)", low)
    if len(totals) == 1:
        total = _n(totals[0])
    elif totals:
        total = None                     # two different totals (his and hers): no safe way to compare
    elif kinds:
        total = sum(_n(k) for k in kinds)
    elif re.search(r"\btwins\b", low):
        total = 2
    else:
        total = _WORDS[start.group(1)] if start else None
    if total is not None and n > total:
        return f"the client wrote about {total}, not {n}"

    # Ages: the numbers left when the counts, dates and "over 21 / under 21" are taken out.
    rest = _KIND.sub(" ", _TOTAL.sub(" ", low))
    ages = [0 if m.group(2) else int(m.group(1)) for m in re.finditer(r"\b(\d{1,2})\b(\s*-?\s*months?)?", rest)]
    ages += [_WORDS[w] for w in re.findall(rf"\b({'|'.join(w for w in _WORDS if len(w) > 2)})\s*-?\s*years?\b", rest)]
    limits = re.search(r"\b(?:over|under|above|below|than)\b", rest)
    if n > 0 and not ages and not _AGE_WORDS.search(low):
        return "no age is stated"
    if total is None or limits:
        return None
    if ages and len(ages) == total:
        young = sum(a < 21 for a in ages)
        married = len(re.findall(r"\bmarried\b", _NOT_MARRIED.sub(" ", low)))
        if re.search(r"\b(?:both|all)\b[^.]*\bmarried\b", _NOT_MARRIED.sub(" ", low)):
            married = total
        if not max(0, young - married) <= n <= young:
            return f"the ages the client wrote give {young} under 21, not {n}"
    elif not ages and n < total and not _LEAVES_OUT.search(low):
        return f"the client wrote about {total}, not {n}"
    return None
