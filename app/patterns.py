"""
Key-moment detection for commentary and match-report text.

classify() looks at one piece of text. detect() runs over a whole commentary: it reads
neighbouring caption lines together, turns a goal into "disallowed_goal" when the next
few seconds say so, and merges repeated talk about the same moment.

These are hand-written rules. They are only as good as the lines they have been tried
on: see README.md "How accurate is it?" for what has and has not been measured.
"""

import re
from dataclasses import dataclass, field

from app.commentary import Cue

EVENT_TYPES = [
    "goal", "own_goal", "disallowed_goal", "penalty", "yellow_card", "red_card",
    "substitution", "shot", "save", "near_miss", "corner", "free_kick", "offside", "injury",
]

SURE, LIKELY, UNSURE = 0.9, 0.75, 0.5


def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(f"(?:{p})" for p in parts), re.I)


# Phrases that contain an event word but are not that event. They are blanked out first.
_NOT_EVENTS = _rx(
    r"\bgoal[- ]?(?:kicks?|line|lines|mouth|difference|posts?|scoring|scorers?|lead|advantage|deficit|cushion|threat|drought)\b",
    r"\bgoals? of the (?:season|month|week|year|round)\b",
    r"(?<=shot|hots|fort|orts|empt|mpts|ight|rike|ader|ance) (?:on|at|of|towards?) (?:the )?goal\b",
    r"\b(?:towards?|behind|in front of|wide of|over|across|at|on|in) (?:the (?:[\w-]+(?:'s?)? )?|his |their |her |an? open )?goal\b(?!!)",
    r"\b(?:a|an|one|two|three|four|five|\d+)[- ]goals? (?:up|down|behind|ahead|clear|from|away|in (?:his|her|their|the|\w+ (?:games|matches)))\b",
    r"\b(?:no|without|any|more|many|few|enough|of) goals\b",
    r"\bno goals?,? (?:yet|so far|as yet)\b|\bstill no goals?\b|\bnext goal\b|\bgoals? (?:for|and) against\b",
    r"\b(?:result(?:s|ed|ing) in|led to|leading to|since|after|before|from|of) (?:that|the|their|his|her) (?:\w+ )?goal\b(?!!)",
    r"\bthe scores?\b|\bscores? (?:is|are|line|lines|level|remains?|stays?|stands?|still)\b",
    r"\bin (?:the |all |their )*yellow\b(?! card)",
    r"\byellow (?:and (?:white|blue|black|green|red|gold|navy|maroon)|kits?|shirts?|strip|jerseys?|shorts|socks|team|side)\b",
    r"\b(?:already |is |he's |she's |was )?on a yellow(?: card)?\b",
    r"\bbooked (?:their|his|her|a|its|our|the) (?:place|spot|ticket|berth|date|trip)\b",
    r"\b(?:red|yellow) card (?:suspension|ban)\b",
    r"\bdismiss(?:ed|es) (?:the |his |her |their |those |any |all )?(?:\w+ )?(?:claims?|appeals?|shouts?|protests?|calls?|suggestions?)\b",
    r"\bsent off (?:target|the line|balance)\b",
    r"\bpenalty (?:area|box|arc|shoot-?out|record)\b",
    r"\b(?:around|near|towards|by|to) the penalty spot\b",
    r"\b(?:appeals?|appealing|shouts?|claims?|calls?|cries|screams?|screaming|want(?:s|ed|ing)?|looking|ask(?:s|ed|ing)?) (?:for )?(?:a |the )?(?:penalty|free[- ]kick|corner|offside|yellow(?: card)?|red(?: card)?)\b",
    r"\bcomes on (?:to (?:the|his|her|it|that|this)\b|strong)",
    r"\breplaces the (?:divot|ball|corner flag|turf)\b",
    r"\bsubstitutions? (?:left|remaining|available|window)\b",
    r"\b(?:top|bottom|near|far|left|right|this|that|own|tight)(?:[- ]hand)?(?: side)? corner (?=of\b|flag\b)",
    r"\bcorner (?:of|flag)\b",
    r"\bshot (?:clock|in the (?:arm|foot))\b|\blong shots? (?:for|to win)\b|\b(?:big|call the) shots?\b",
    r"\bsav(?:e|es|ed|ing) (?:time|energy|his|her|their|the best|the day|it for|(?:his|her|their) legs)\b",
    r"\bden(?:y|ies|ied) (?:a|the) (?:penalty|free[- ]kick|corner)\b",
    r"\b(?:beat|beats|beating|break|breaks|springs?|sprung) the offside(?: trap| line)?\b|\boffside (?:trap|line|rule)\b",
    r"\b(?:not|never|wasn't|isn't|nowhere near|was he|could be|is that|no) offside\b",
    r"\binjury[- ]time\b|\b(?:return(?:s|ed|ing)?|back|recover\w*|out|missing|absent) (?:from |with |through )?(?:an? |his |her |long[- ]term )*injur(?:y|ed|ies)\b",
    r"\binjury (?:list|crisis|news|worries|problems|record|lay-?off)\b",
    r"\bfree[- ]kick (?:specialist|routine)\b",
    r"\b(?:no|not an?|isn't an?|wasn't an?|never an?|without an?|not even an?) (?:yellow(?: card)?|red(?: card)?|booking|card|penalty|corner|free[- ]kick|substitutions?|injury|shots?|saves?)\b",
)

# "could have been a red", "lucky not to be booked": talk about a decision, not one given.
_HYPOTHETICAL = re.compile(
    r"\b(?:could|should|might|would|may|must|lucky|avoids?|escapes?|risk(?:s|ing)?|if|unless|deserves?|surely)\b[^.!?,;]{0,45}$",
    re.I,
)
_DECISIONS = {"yellow_card", "red_card", "penalty"}

# "Sends it wide" is a pass to the wing unless a shot is being described.
_PLAYED_WIDE = _rx(r"\b(?:sends|sent|sending|puts|put|goes|going|went) (?:it |the ball )?wide\b(?! of)")
_SHOOTING = _rx(r"\b(?:shoots?|shots?|header|heads|headed|effort|strikes?|volley\w*|chance|free[- ]kick|penalty|keeper|goal)\b")
# "Looks to the corner and finds it" is the corner of the net, or of the pitch.
_A_PLACE = re.compile(r"\b(?:to|towards?|into|in|find(?:s|ing)?|found|pick(?:s|ed)? out) $", re.I)

_HISTORY = _rx(
    r"\blast (?:week|weekend|season|year|month|round|time|game|match|start|outing)\b",
    r"\b(?:this|all|per|every|of the) season\b|\bearlier this (?:season|year|month)\b|\bthis (?:year|campaign)\b",
    r"\bin (?:his|her|their) (?:last|previous|past)\b|\breverse fixture\b|\bcareer\b|\bback in (?:round|20\d\d)\b",
)

_DISALLOWED = _rx(
    r"\b(?:no|not a|isn't a|wasn't a|never a) goal\b(?! (?:yet|so far))",
    r"\bgoal (?:is |has been |was |gets |'s )?(?:disallowed|ruled out|chalked off|cancelled|scrubbed)\b",
    r"\b(?:offside|flag|whistle)\b[^.!?]{0,30}\b(?:den(?:y|ies|ied)|rul(?:es|ed|ing) (?:it )?out|cuts?|cancel(?:s|led)) (?:\w+ ){0,2}(?:goal|effort|strike|celebrations)\b",
    r"\bcelebrations? (?:is |are |was |were )?cut short\b",
    r"\b(?:disallowed|ruled out for|ruled offside|chalked off|ruled it out)\b",
    r"\b(?:won't|doesn't|does not|will not|didn't|isn't going to|not going to) (?:count|stand)\b",
)
_GOAL_STANDS = _rx(r"\bgoal (?:stands|is given|will stand|counts)\b", r"\b(?:it|that) (?:stands|counts)\b")

_NOT_SCORED = re.compile(
    r"\b(?:could|should|would|might|may|can|nearly|almost|hasn't|haven't|not|never|didn't|yet|if|when|whoever|who|"
    r"whenever|within|inches|moments from|thought|believed|almost|until|before|to|unless|how|wants?|needs?|must|failed|trying|hoping|look\w*|search\w*|push\w*|"
    r"chasing|hunting|pressing|desperate|seeking|close|go(?:es|ing)?|hunt|search|push|look|without|deny|denied|cost)\b[^.!?;]{0,32}$",
    re.I,
)

# Plain statements that a goal was scored.
_GOAL_SURE = _rx(
    r"\bgo+a+l+!|\bgoo+a+l+\b|\bgoaa+l+\b|^\W*goal\b(?! (?:is|was|for|from|would|could|might|will|has))",
    r"\b(?:it's|it is|that's|that is|what|such) an? (?:\w+[ ,]+){0,3}goal\b",
    r"\bscores\b|\bscored\b",
    r"\bgets? (?:his|her|their) (?:first|second|third|\w+th) goal\b|\b(?:grabs?|bags?|nets) (?:his|her|a|the|their)\b",
    r"\b(?:open(?:s|ed)|opening) the scoring\b",
    r"\b(?:doubl(?:es|ed)|extend(?:s|ed)|restor(?:es|ed)|regain(?:s|ed)) (?:the|their|his|\w+'s) (?:\w+ )?(?:lead|advantage)\b",
    r"\b(?:takes?|took|taking|gives?|gave|hand(?:s|ed)) (?:\w+ ){0,4}(?:an early |an? |the )?lead\b",
    r"\bpull(?:s|ed)? (?:one|a goal) back\b|\bequalis(?:es|ed)\b|\bequaliz(?:es|ed)\b|\blevel(?:s|led) (?:the (?:scores?|match|game)|things|it up|proceedings|matters)\b",
    r"\b(?:br(?:eaks?|oke|oken)) the deadlock\b|\bdeadlock (?:is|was|has been|had been) broken\b",
    r"\b(?:halv(?:es?|ed)|reduc(?:es?|ed)|cut(?:s)?) the (?:deficit|arrears|margin)\b|\bhat[- ]trick goal\b|\bcomplet(?:es|ed) (?:his|her|the|an?) (?:[\w-]+ ){0,3}hat[- ]trick\b",
    r"\bput(?:s|ting)? (?:\w+ ){1,4}(?:ahead|in front|back in front)\b|\bma(?:kes?|de) it (?:two|three|four|five|six)\b(?! (?:in|from|games|wins))",
    r"\b(?:in|goes in|went in) off the (?:post|bar|crossbar|woodwork|upright)\b",
    r"\bma(?:kes?|king|de) it (?:\d|nil|one|two|three|four|five|six)[- –](?:\d|nil|all|one|two|three|four|five)\b",
)
# Likely a goal, unless the same words also say it was kept out.
_GOAL_LIKELY = _rx(
    r"\bequali[sz]er\b|\bleveller\b",
    r"\b(?:into|hits?|finds?|found|bulges|back of|roof of|ripples) the (?:back of the |roof of the )?net\b",
    r"\b(?:past|beyond|beats?|beating) (?:the |\w+ ){1,2}(?:keeper|goalkeeper)\b(?! (?:but|and wide))",
    r"\binto an? (?:empty|open|unguarded|gaping) (?:net|goal)\b|\b(?:header|shot|effort|finish|strike|volley) home\b|\binto the (?:\w+ )*corner of the net\b",
    r"\bfound (?:the|their|a|his|her) (?:\w+ )?(?:breakthrough|goal|winner)\b|\bbreakthrough (?:\w+ )?(?:arrived|came|arrives|comes)\b",
    r"\b(?:into|finds?|found|picks? out) the (?:\w+ )?(?:top|bottom)(?: \w+)? corner\b",
    r"\bit's in\b(?! (?:the|a|an|his|her|their|for|to|front|behind|between|and around))|\bit's there\b",
    r"\b(?:taps?|tapped|slots?|slotted|head(?:s|ed)|fir(?:es|ed)|sweeps?|swept|tuck(?:s|ed)|pok(?:es|ed)|nod(?:s|ded)|"
    r"volley(?:s|ed)|strok(?:es|ed)|drill(?:s|ed)|bundl(?:es|ed)|smash(?:es|ed)|slam(?:s|med)|knock(?:s|ed)|convert(?:s|ed)|steer(?:s|ed)|finish(?:es|ed))"
    r" (?:\w+ ){0,3}home\b",
    r"\b(?:tap|slot|head|tuck|poke|nod|knock)(?:s|ed|ped|ted|ded)? (?:it|the ball|that) in\b(?! (?:the|a|to|front|behind))",
    r"\bma(?:kes?|de) no mistake\b|\b(?:winning|opening) goal\b",
    r"\bcooly? finish|\bclinical(?:ly)? finish",
)
# Worth showing, marked as unsure.
_GOAL_UNSURE = _rx(
    r"\bgoals?\b",
    r"\b(?:brilliant|stunning|superb|great|lovely|wonderful|clinical|cool|composed|fantastic|sublime|tidy|what a|close[- ]range) (?:finish|strike|volley|header)\b",
    r"\bfinish(?:es|ed)? (?:it|past|low|high|into|calmly|coolly|superbly|brilliantly)\b",
    r"\b(?:it's|that's|he's put it|she's put it) in\W*$",
)
_KEPT_OUT = _rx(
    r"\bsav(?:e|es|ed|ing)\b|\bwide\b|\bover the\b|\bover(?= |$)(?! (?:the line|to))|\bposts?\b|\b(?:cross)?bar\b|\bwoodwork\b|\bblock(?:s|ed)?\b",
    r"\bmiss(?:es|ed)?\b|\bden(?:y|ies|ied)\b|\bclear(?:s|ed)\b|\bkeeper (?:holds|gathers|claims|catches|smothers)\b|\bparr(?:y|ies|ied)\b",
    r"\bsecond balls?\b|\bside[- ]netting\b|\bkept out\b|\binches\b",
)

_SIMPLE: dict[str, re.Pattern] = {
    "own_goal": _rx(
        r"\bown goal\b", r"\binto (?:his|her|their) own net\b", r"\bpast (?:his|her|their) own (?:goal)?keeper\b",
    ),
    "yellow_card": _rx(
        r"\byellow cards?\b",
        r"\b(?:a|an|another|first|his|her|the|shown|for|sees|straight to) yellow\b",
        r"^\W*yellow\b",
        r"\b(?:into|in) the (?:referee's )?(?:note)?book\b",
        r"\bbook(?:ed|ing)\b",
        r"\bcaution(?:ed|s)\b",
    ),
    "red_card": _rx(
        r"\bred cards?\b", r"\bsent off\b", r"\bstraight red\b", r"\b(?:a|the|his|her|shown|sees) red\b(?! (?:kit|shirt|and))",
        r"\bsecond (?:yellow|booking|bookable)\b", r"\b(?:is|been|was|he's|she's|gets|and) dismissed\b",
        r"\bmarching orders\b|\bdown to (?:ten|10|nine|9) (?:men|players)\b|\breduced to (?:ten|10|nine|9)\b",
    ),
    "substitution": _rx(
        r"\bsubstitutions?\b|\bdouble change\b|\btriple change\b|\bmak(?:es|ing) (?:a|another|their \w+) change\b",
        r"\breplac(?:es|ed by|ing)\b|\bto replace\b",
        r"\b(?:comes|coming|came) on\b|\bon comes\b|\b(?:is|are|he's|she's) on for\b",
        r"\bmak(?:es|ing) way\b|\bmade way\b|\bfresh legs\b",
    ),
    "penalty": _rx(
        r"\bpenalt(?:y|ies)\b", r"\bspot[- ]kick\b", r"\bfrom the spot\b", r"\bpoint(?:s|ed|ing) to the spot\b",
    ),
    "shot": _rx(
        r"\bshoots\b|\bshots?\b|\bheader\b|\bvolley(?:s|ed)?\b",
        r"\b(?:fires|fired|curls|curled|drills|drilled|blasts|blasted|smashes|smashed|unleashes|unleashed|lashes|hammers) (?:it|one|a|the|his|her|wide|over|at|low|towards|goalwards?|just|from)\b",
        r"\blets? (?:fly|rip)\b|\bhas a (?:go|crack|dig|pop)\b|\btries (?:his|her) luck\b",
        r"\b(?:stunning|gorgeous|fierce|low|long[- ]range|powerful|curling|great|brilliant|superb|lovely|first[- ]time) (?:strike|effort|attempt)\b",
        r"\bheads? (?:it |the ball |one )?(?:at|towards|goalwards?|wide|over|just)\b",
    ),
    "save": _rx(
        r"\bsav(?:e|es|ed)\b", r"\bparr(?:y|ies|ied)\b", r"\bkept out\b|\bkeeps? it out\b",
        r"\b(?:tip|push|palm|punche?)(?:s|ed|ped)? (?:it |the ball |that )?(?:over|wide|round|around|away|behind|past the post)\b",
        r"\bturn(?:s|ed) (?:it |the ball |that )?(?:over the bar|(?:a?round|past) the post|away by the (?:goal)?keeper)\b",
        r"\b(?:goal)?keeper (?:holds|gathers|claims|catches|smothers|gets down|makes|denies|is equal)\b",
        r"\bden(?:ies|ied) by the (?:goal)?keeper\b",
    ),
    "near_miss": _rx(
        r"\b(?:just|inches|narrowly|agonisingly|goes|went|going|fired|fires|headed|heads|flashes|flashed|drags|dragged|sends|sent|puts|put|curls|curled|shot|header|effort|drifts|whistles)"
        r" (?:it |his \w+ |her \w+ |the ball )?(?:just |narrowly |well |agonisingly |inches )?(?:wide|over)\b(?! (?:to|the top|on the|open|left|right))",
        r"\bwide of the (?:\w+ )?(?:post|target|mark|goal|upright)\b|\bover the (?:cross)?bar\b",
        r"\b(?:off|hits?|strikes|struck|rattles|rattled|against|onto|kisses|clips|clipped) the (?:\w+ )?(?:post|bar|crossbar|woodwork|upright|frame)\b",
        r"\boff the line\b|\bnear miss\b|\binches (?:away|wide|from|over)\b|\bside[- ]netting\b",
        r"\bso close\b|\b(?:came|comes|went|goes) (?:\w+ )?close\b|\bmiss(?:es|ed) (?:a |the |an )?(?:\w+ )?(?:chance|sitter|target|opportunity)\b",
    ),
    "corner": _rx(
        r"\bcorner[- ]kicks?\b",
        r"\b(?:a|the|another|for|wins?|won|takes?|taking|taken|concedes?|conceded|first|second|third|short|early|resulting|from|this) corner\b(?! (?:of|flag))",
        r"^\W*corner\b",
    ),
    "free_kick": _rx(r"\bfree[- ]kicks?\b"),
    "offside": _rx(
        r"\boffside\b", r"\bflag(?:'s| is| was| has gone| goes) up\b|\b(?:linesman|assistant)(?:'s)? (?:raises|puts|flag)\b",
    ),
    "injury": _rx(
        r"\binjur(?:y|ed)\b", r"\bphysio\b|\btrainers? (?:is|are|on|comes|run|out)\b|\bstretcher(?:ed)?\b|\bhamstring\b|\bcramp(?:ing)?\b",
        r"\b(?:receiv\w+|need\w*|getting|for|requires) (?:some |medical )?treatment\b|\bhead knock\b|\bconcussion\b",
        r"\blimp(?:s|ing) (?:off|away|on|around)\b|\bhobbl(?:es|ing)\b",
        r"\bhold(?:s|ing) (?:his|her) (?:\w+ )?(?:ankle|knee|head|shoulder|leg|calf|thigh|face|back|groin|hip|foot|arm|wrist)\b",
        r"\b(?:stays|still|is|he's|she's) down (?:injured|hurt|clutching|holding|and)\b|\bin (?:some |a lot of )?pain\b",
    ),
}


def _first(pattern: re.Pattern, text: str, blockers: re.Pattern | None = None) -> bool:
    """True if `pattern` matches somewhere `blockers` does not apply to the words before it."""
    for m in pattern.finditer(text):
        if blockers is None or not blockers.search(text[: m.start()]):
            return True
    return False


def score(text: str) -> dict[str, float]:
    """Event types found in `text`, each with a rough confidence."""
    text = text.replace("’", "'").replace("‘", "'")
    found: dict[str, float] = {}

    disallowed = bool(_DISALLOWED.search(text)) and not re.search(r"\bno goals?,? (?:yet|so far)|still no goal", text, re.I)
    clean = _NOT_EVENTS.sub(" ~ ", text)
    if not _SHOOTING.search(clean):
        clean = _PLAYED_WIDE.sub(" ~ ", clean)
    past = bool(_HISTORY.search(text))

    for event, pattern in _SIMPLE.items():
        if _first(pattern, clean, _HYPOTHETICAL if event in _DECISIONS else _A_PLACE if event == "corner" else None):
            found[event] = SURE
    if past:
        # "He was sent off last week" is background. "Scores his tenth of the season" is not.
        for event in _DECISIONS | {"own_goal"}:
            found.pop(event, None)

    if disallowed:
        found.pop("own_goal", None)
        found["disallowed_goal"] = SURE
    elif "own_goal" not in found:
        kept_out = [m.end() for m in _KEPT_OUT.finditer(clean)]
        # "Saved, and the rebound is tucked home" is a goal; "into the top corner, but saved" is not.
        likely = [
            m for m in _GOAL_LIKELY.finditer(clean)
            if not _NOT_SCORED.search(clean[: m.start()]) and not any(k > m.end() for k in kept_out)
        ]
        sure = [m for m in _GOAL_SURE.finditer(clean) if not _NOT_SCORED.search(clean[: m.start()])]
        if past:
            sure = [m for m in sure if m.group().lower() != "scored"]
        if sure:
            found["goal"] = SURE
        elif likely:
            found["goal"] = LIKELY
        elif not kept_out and not past and _first(_GOAL_UNSURE, clean, _NOT_SCORED):
            found["goal"] = UNSURE

    if "red_card" in found:
        found.pop("yellow_card", None)
    if {"goal", "own_goal"} & found.keys():
        found.pop("shot", None)
        found.pop("near_miss", None)
    return {e: found[e] for e in EVENT_TYPES if e in found}


def classify(text: str) -> list[str]:
    """Event types found in one piece of text."""
    return list(score(text))


# How long talk about one event keeps being the same event, in seconds.
_MERGE_SECONDS = {
    "goal": 45, "own_goal": 45, "disallowed_goal": 45, "penalty": 60, "yellow_card": 30,
    "red_card": 45, "substitution": 20, "injury": 45,
}
_MERGE_DEFAULT = 12
_MERGE_LIMIT = 120  # a moment never stretches further than this
_CANCEL_SECONDS = 25
_SCORE_SECONDS = 120  # the new score is often only read out after the replays
_FLAG_SECONDS = 8
_JOIN_SECONDS = 10


@dataclass
class Moment:
    event_type: str
    text: str
    start: float | None
    confidence: float
    cue_index: int
    minute: float | None = None
    mentions: int = 1
    last: float | None = field(default=None, repr=False)


_NUMBERS = {"nil": 0, "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
_NUMBER = r"\d|" + "|".join(_NUMBERS)
_SCORELINE = re.compile(rf"(?<![\w:-])({_NUMBER})(?: ?[-–] ?| to | )({_NUMBER}|all)(?![\w:]|-\d)", re.I)


def _scoreline(text: str) -> tuple[int, int] | None:
    """The score, if the line states one. "A one-two" is a pass, so words need a nil or an all."""
    if _HISTORY.search(text):
        return None
    for m in _SCORELINE.finditer(text):
        a, b = m[1].lower(), m[2].lower()
        if a.isdigit() != b.isdigit() and b != "all":
            continue
        if a.isdigit() and b.isdigit() and not re.search("[-–]", m[0]):
            continue
        if not a.isdigit() and not {a, b} & {"nil", "zero", "all"}:
            continue
        first = _NUMBERS.get(a, int(a) if a.isdigit() else 0)
        return first, first if b == "all" else _NUMBERS.get(b, int(b) if b.isdigit() else 0)
    return None


def _one_more(old: tuple[int, int] | None, new: tuple[int, int], text: str) -> bool:
    """Does this score mean a goal since the last one? Commentators give the two sides in either order."""
    if old is None:  # a clip can start at 1-0, so only a bare "One nil!" counts
        return sum(new) == 1 and len(re.findall(r"\w+", text)) <= 3
    return any(sorted(new) == sorted(more) for more in ((old[0] + 1, old[1]), (old[0], old[1] + 1)))


def _joined(a: Cue, b: Cue) -> bool:
    """Captions cut sentences in half. Treat two lines as one sentence when the first has
    no end punctuation and the second follows closely."""
    if a.start is None or b.start is None or a.text.rstrip()[-1:] in ".!?":
        return False
    return 0 <= b.start - a.start <= _JOIN_SECONDS


def _score_cues(cues: list[Cue]) -> list[dict[str, float]]:
    scores = [score(c.text) for c in cues]
    result = [dict(s) for s in scores]
    for i in range(len(cues) - 1):
        if not _joined(cues[i], cues[i + 1]):
            continue
        pair = score(f"{cues[i].text} {cues[i + 1].text}")
        # Read together, the words mean something else: "it's a goal" + "kick".
        for j in (i, i + 1):
            for event in scores[j]:
                if event not in pair:
                    result[j].pop(event, None)
        for event, confidence in pair.items():
            if event not in scores[i] and event not in scores[i + 1]:
                result[i][event] = confidence
    return result


def detect(cues: list[Cue]) -> list[Moment]:
    """Moments in a whole commentary, in order."""
    moments: list[Moment] = []
    open_moments: dict[str, Moment] = {}
    told: tuple[int, int] | None = None

    for i, (cue, scores) in enumerate(zip(cues, _score_cues(cues))):
        stated = _scoreline(cue.text) if cue.start is not None else None
        if stated:
            # A new score right after a goal is that goal. With no goal heard, it is how we know of one.
            if _one_more(told, stated, cue.text) and not scores.keys() & {"goal", "own_goal", "disallowed_goal"}:
                heard = [m.last for m in moments if m.event_type in ("goal", "own_goal") and m.last is not None]
                if not heard or cue.start - heard[-1] > _SCORE_SECONDS:
                    scores = {**scores, "goal": LIKELY}
            told = stated
        goal = open_moments.get("goal")
        since_goal = (
            cue.start - goal.last if goal and cue.start is not None and goal.last is not None else None
        )
        if since_goal is not None and since_goal >= 0:
            if "disallowed_goal" in scores and since_goal <= _CANCEL_SECONDS:
                goal.event_type, goal.confidence = "disallowed_goal", SURE
                open_moments["disallowed_goal"] = open_moments.pop("goal")
            elif "offside" in scores and "goal" not in scores and since_goal <= _FLAG_SECONDS:
                goal.event_type, goal.confidence = "disallowed_goal", UNSURE
                open_moments["disallowed_goal"] = open_moments.pop("goal")
            elif "own_goal" in scores and since_goal <= _MERGE_SECONDS["goal"]:
                goal.event_type = "own_goal"
                open_moments["own_goal"] = open_moments.pop("goal")

        ruled_out = open_moments.get("disallowed_goal")
        if (
            ruled_out and cue.start is not None and ruled_out.last is not None
            and 0 <= cue.start - ruled_out.last <= _CANCEL_SECONDS and _GOAL_STANDS.search(cue.text)
            and "disallowed_goal" not in scores
        ):
            ruled_out.event_type = "goal"
            open_moments["goal"] = open_moments.pop("disallowed_goal")
            scores.pop("goal", None)

        for event, confidence in scores.items():
            current = open_moments.get(event)
            # Later talk about an own goal or a ruled-out goal is not a new goal.
            if event == "goal" and not current:
                current = open_moments.get("own_goal") or open_moments.get("disallowed_goal")
            if current and _same_event(current, cue, event):
                current.mentions += 1
                current.last = cue.start
                if current.event_type == event:
                    current.confidence = max(current.confidence, confidence)
                continue
            moment = Moment(event, cue.text, cue.start, confidence, i, cue.minute, last=cue.start)
            moments.append(moment)
            open_moments[event] = moment
    return moments


def _same_event(current: Moment, cue: Cue, event: str) -> bool:
    if cue.start is not None and current.last is not None and current.start is not None:
        gap = cue.start - current.last
        return 0 <= gap <= _MERGE_SECONDS.get(event, _MERGE_DEFAULT) and cue.start - current.start <= _MERGE_LIMIT
    # Written reports: one goal described over two sentences shares its match minute.
    return cue.minute is not None and cue.minute == current.minute
