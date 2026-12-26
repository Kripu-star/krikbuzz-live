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
# Words that show a clause is about the team or the match, not only the player in it
TEAM_TALK = re.compile(
    r"\b(MUM|BLR|Mumbai|Monsoons|Bengaluru|Bangalore|Blazers|total|score|scoreboard|team|need\w*|requir\w*|target|chas\w+|"
    r"overs?|innings|match)\b|\d+/\d+",
    re.IGNORECASE,
)
PLAYER_WORDS = {word for team in TEAMS.values() for name in team["players"] for word in name.split()}
PLAYER = re.compile(rf"\b(?:{'|'.join(PLAYER_WORDS)})\b(?: (?:{'|'.join(PLAYER_WORDS)})\b)?")


def numbers_in(text: str) -> set[float]:
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.lower())
    text = re.sub(rf"\b({TENS})[- ]({UNITS})\b", lambda m: str(WORDS[m[1]] + UNIT_VALUES[m[2]]), text)  # fifty-one -> 51
    found = {float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)}
    return found | {float(WORDS[w]) for w in re.findall(r"[a-z]+(?:-trick)?", text) if w in WORDS}


def names_in(text: str) -> set[str]:
    return PLAYER_WORDS & set(re.findall(r"\w+", text))  # capitals matter: "more runs" isn't Vihaan More


def is_grounded(text: str, facts: str) -> bool:
    """Every number and player in `text` must be in `facts`, and each number must belong to the right player."""
    if not (numbers_in(text) <= numbers_in(facts) and names_in(text) <= names_in(facts)):
        return False
    statements = [(names_in(s), numbers_in(s)) for s in re.split(r"[.;]\s+", facts)]
    return all(is_about(numbers, player, team, statements) for player, team, numbers in claims_in(text))


def is_about(numbers: set[float], player: set[str], team: bool, statements: list[tuple[set[str], set[float]]]) -> bool:
    """Do these numbers appear in statements about this player (or, in team talk, about no player)?"""
    allowed = set()
    for names, found in statements:
        if player <= names or (team and not names):
            allowed |= found
    return numbers <= allowed


def claims_in(text: str) -> list[tuple[set[str], bool, set[float]]]:
    """Splits a sentence into (player, is it team talk, numbers), so "Rane made 12 and Sathe 17" is two claims."""
    claims = []
    for clause in re.split(r"[.,;!?।]\s+|\s+(?:and|while|but|as|aur)\s+", text):
        team = bool(TEAM_TALK.search(clause))
        players = list(PLAYER.finditer(clause))
        if not players:
            claims.append([set(), team, numbers_in(clause)])
        # A number belongs to the player named just before it. Any before the first name belong to that one.
        for n, player in enumerate(players):
            start = 0 if n == 0 else player.start()
            end = players[n + 1].start() if n + 1 < len(players) else len(clause)
            claims.append([set(player[0].split()), team, numbers_in(clause[start:end])])

    # "Rane made 12, hitting 2 fours": a claim that names nobody is about the player before it.
    # "With 17 runs, Sathe leads": or, at the start, about the player after it.
    subject = next((player for player, team, _ in claims if player or team), set())
    for claim in claims:
        if claim[0] or claim[1]:
            subject = claim[0]
        else:
            claim[0] = subject
    return claims


# Things the ball data can't know. A sentence with any of these was made up.
INVENTED = re.compile(
    r"\b(covers?|mid-?wicket|mid-?on|mid-?off|square|fine leg|third man|long-?on|long-?off|(at|in|the|first|second) slips?|gully|point|"
    r"pull(s|ed)?|driv(e|es|en|ing)|drove|cuts?|sweeps?|swept|hook(s|ed)?|flick(s|ed)?|loft(s|ed)?|edge[sd]?|"
    r"defen(d|ds|ded|ce)|block(s|ed)?|yorker|bouncer|full toss|googly|spin(s|ner|ning)?|swing(s|ing)?|pace|crowd|stands|ropes?|div(e|es|ing)|"
    r"fielders?|keeper|stumps?|straight|ground)\b",
    re.IGNORECASE,
)
