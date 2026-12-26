"""Checks an AI's sentence against the facts it was given. Asking a model not to invent things
is only a request; this is the part that enforces it."""

import re

from app.teams import TEAMS

# "one" is left out: "one of the best" isn't a statistic.
WORDS = {w: n for n, w in enumerate(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split(), 2)} | {
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
    "century": 100, "duck": 0, "zero": 0, "twice": 2, "hat-trick": 3,
}
UNIT_VALUES = {"one": 1} | {w: n for w, n in WORDS.items() if 2 <= n <= 9 and w not in ("twice", "hat-trick")}
UNITS, TENS = "|".join(UNIT_VALUES), "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety"
PLAYER_WORDS = {word for team in TEAMS.values() for name in team["players"] for word in name.split()}


def numbers_in(text: str) -> set[float]:
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower())
    text = re.sub(rf"\b({TENS})[- ]({UNITS})\b", lambda m: str(WORDS[m[1]] + UNIT_VALUES[m[2]]), text)  # fifty-one -> 51
    found = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    return found | {float(WORDS[w]) for w in re.findall(r"[a-z]+(?:-trick)?", text) if w in WORDS}


def names_in(text: str) -> set[str]:
    return PLAYER_WORDS & set(re.findall(r"\w+", text))  # capitals matter: "more runs" isn't Vihaan More


def is_grounded(text: str, facts: str) -> bool:
    """Every number and every player in `text` must also be in `facts`."""
    return numbers_in(text) <= numbers_in(facts) and names_in(text) <= names_in(facts)


# Things the ball data can't know. A sentence with any of these was made up.
INVENTED = re.compile(
    r"\b(covers?|mid-?wicket|mid-?on|mid-?off|square|fine leg|third man|long-?on|long-?off|(at|in|the|first|second) slips?|gully|point|"
    r"pull(s|ed)?|driv(e|es|en|ing)|drove|cuts?|sweeps?|swept|hook(s|ed)?|flick(s|ed)?|loft(s|ed)?|edge[sd]?|"
    r"defen(d|ds|ded|ce)|block(s|ed)?|yorker|bouncer|full toss|googly|spin(s|ner|ning)?|swing(s|ing)?|pace|crowd|stands|ropes?|div(e|es|ing)|"
    r"fielders?|keeper|stumps?|straight|ground)\b",
    re.IGNORECASE,
)
