"""Turns stored balls into short sentences of fact. These are all the AI ever sees about a match.

All the arithmetic happens here, in ordinary code, because language models are bad at sums.
"""

from collections import defaultdict

from app.match_service import delivery_of, new_game
from app.models import Ball, Match
from app.scoring import BALLS_PER_OVER, MAX_WICKETS, Game, Innings, overs_text, run_rate
from app.teams import TEAMS

EXTRAS = {"wide": "wide", "noball": "no-ball", "bye": "bye", "legbye": "leg bye"}
HOW_OUT = {"bowled": "bowled", "caught": "caught", "lbw": "lbw", "stumped": "stumped", "runout": "run out"}


def count(n: int, word: str) -> str:
    """Fans see these sentences too, so "1 run", not "1 runs"."""
    plural = {"six": "sixes"}.get(word, word + "s")
    return f"{n} {word if n == 1 else plural}"


def outcome(b: Ball) -> str:
    if b.wicket:
        return f"WICKET, {b.batter} is out {HOW_OUT[b.wicket]}"
    if b.extra_type:
        return f"{EXTRAS[b.extra_type]}, {b.runs_bat + b.extra_runs} to the total"
    return {0: "no run", 4: "FOUR (4 runs)", 6: "SIX (6 runs)"}.get(b.runs_bat, count(b.runs_bat, "run"))


def needed(inn: Innings) -> str:
    runs, balls = inn.target - inn.runs, inn.max_overs * BALLS_PER_OVER - inn.legal_balls
    return f"{inn.batting_team} need {count(runs, 'run')} from {count(balls, 'ball')}"


def ball_facts(match: Match, balls: list[Ball]) -> dict[int, str]:
    """{seq: what happened}, for every ball of one game."""
    game, facts = new_game(match, balls[0].game), {}
    for b in balls:
        game.apply(delivery_of(b))
        inn, batter = game.current, game.current.batting[b.batter]
        facts[b.seq] = (
            f"{b.bowler} to {b.batter}: {outcome(b)}. {b.batter} has {batter.runs} from {count(batter.balls, 'ball')}. "
            f"{inn.batting_team} are {inn.runs}/{inn.wickets}."
        )
        if inn.target and not inn.is_complete:
            facts[b.seq] += f" {needed(inn)}."
    return facts


def match_facts(match: Match, balls: list[Ball], last_game: Game | None = None) -> list[str]:
    """Everything "Ask the match" may use: the current game, plus how the one before it ended."""
    game = replay(match, balls)
    a, b_ = (TEAMS[t] for t in (match.team_a, match.team_b))
    facts = [
        f"{match.team_a} means {a['name']}, {match.team_b} means {b_['name']}. Each side bats for {match.max_overs} overs at most.",
        f"{match.team_a} squad: {', '.join(a['players'])}.",
        f"{match.team_b} squad: {', '.join(b_['players'])}.",
    ]
    for number, inn in enumerate(game.innings, 1):
        facts += innings_facts(number, inn, balls)
    everyone = [p for inn in game.innings for p in inn.batting.values()]
    facts.append(
        f"Whole match so far, both teams together: {count(sum(i.runs for i in game.innings), 'run')}, "
        f"{count(sum(i.wickets for i in game.innings), 'wicket')}, {count(sum(p.fours for p in everyone), 'four')}, "
        f"{count(sum(p.sixes for p in everyone), 'six')}, {count(sum(i.extras for i in game.innings), 'extra')}."
    )
    top = max(p.runs for p in everyone)
    if top:
        facts.append(f"Whole match top scorer: {' and '.join(p.name for p in everyone if p.runs == top)} with {top}.")
    if game.is_complete:
        facts.append(f"This game is over. {result_text(game)}")
    else:
        inn = game.current
        facts.append("This game is still going on, so nobody has won it yet.")
        if not inn.is_complete:
            facts.append(f"At the crease now: {inn.striker} (on strike) and {inn.non_striker}. Bowling now: {inn.bowler}.")
        if inn.target and not inn.is_complete:
            left = inn.max_overs * BALLS_PER_OVER - inn.legal_balls
            facts.append(f"Chase: target {inn.target}. {needed(inn)}, a required run rate of {run_rate(inn.target - inn.runs, left)}.")
        if len(game.innings) == 1:
            facts.append(f"{inn.bowling_team} have not batted yet, so there is no target yet.")
    if balls:
        b = balls[-1]
        facts.append(f"The latest ball: over {b.over}, ball {b.ball}, {b.bowler} to {b.batter}: {outcome(b)}.")
    if last_game:
        one, two = last_game.innings
        facts.append(
            f"The previous game: {one.batting_team} {one.runs}/{one.wickets}, "
            f"{two.batting_team} {two.runs}/{two.wickets}. {result_text(last_game)}"
        )
    return facts


def replay(match: Match, balls: list[Ball]) -> Game:
    game = new_game(match, balls[0].game if balls else 1)
    for b in balls:
        game.apply(delivery_of(b))
    return game


def finished_innings_facts(match: Match, balls: list[Ball], number: int) -> list[str]:
    """What the innings summary may use: that one innings, and the result if it ended the game."""
    game = replay(match, [b for b in balls if b.innings <= number])
    inn = game.innings[number - 1]
    facts = [f"{code} means {TEAMS[code]['name']}." for code in (inn.batting_team, inn.bowling_team)]
    facts += innings_facts(number, inn, balls)
    if inn.target:
        facts.append(f"{inn.batting_team} were chasing a target of {inn.target}. {result_text(game)}")
    else:
        facts.append(f"{inn.bowling_team} need {count(inn.runs + 1, 'run')} to win.")
    return facts


def innings_facts(number: int, inn: Innings, balls: list[Ball]) -> list[str]:
    falls: list[str] = []
    overs: dict[int, list[Ball]] = defaultdict(list)
    for b in balls:
        if b.innings == number:
            overs[b.over].append(b)
            if b.wicket:
                falls.append(f"{b.batter} at {b.score_runs}/{b.score_wickets} in over {b.over}")
    team, name = inn.batting_team, f"Innings {number}"
    state = "finished" if inn.is_complete else "in progress"
    batters, bowlers = list(inn.batting.values()), list(inn.bowling.values())
    facts = [
        f"{name} ({state}): {team} {inn.runs}/{inn.wickets} in {overs_text(inn.legal_balls)} overs, "
        f"run rate {run_rate(inn.runs, inn.legal_balls)}, {count(inn.extras, 'extra')}.",
        f"{name}: {team} hit {count(sum(p.fours for p in batters), 'four')} and {count(sum(p.sixes for p in batters), 'six')}.",
    ]
    for p in batters:
        rate = f", strike rate {round(p.runs * 100 / p.balls, 1)}" if p.balls else ""
        facts.append(
            f"{name} batting: {p.name} {p.runs} from {count(p.balls, 'ball')}, {count(p.fours, 'four')}, {count(p.sixes, 'six')}{rate}, "
            f"{HOW_OUT[p.out] if p.out else 'not out'}."
        )
    for p in bowlers:
        facts.append(
            f"{name} bowling: {p.name} {count(p.wickets, 'wicket')} for {count(p.runs, 'run')} in {overs_text(p.legal_balls)} overs, "
            f"economy {run_rate(p.runs, p.legal_balls)}."
        )
    if bowlers:
        top, most = max(p.runs for p in batters), max(p.wickets for p in bowlers)
        facts.append(f"{name} top scorer: {' and '.join(p.name for p in batters if p.runs == top)} with {top}.")
        if most:
            facts.append(f"{name} most wickets: {' and '.join(p.name for p in bowlers if p.wickets == most)} with {most}.")
    facts.append(f"{name} wickets fell: {'; '.join(falls) if falls else 'none so far'}.")
    for over, bs in overs.items():
        marks = " ".join("W" if b.wicket else f"{b.runs_bat + b.extra_runs}{b.extra_type or ''}" for b in bs)
        wickets = sum(b.wicket is not None for b in bs)
        facts.append(
            f"{name} over {over}, bowled by {bs[0].bowler}: {count(sum(b.runs_bat + b.extra_runs for b in bs), 'run')}, "
            f"{count(wickets, 'wicket')} ({marks})."
        )
    return facts


def result_text(game: Game) -> str:
    result = game.result
    if result["unit"] == "tie":
        return "The game was tied."
    unit = result["unit"] if result["by"] != 1 else result["unit"][:-1]
    return f"{result['winner']} won by {result['by']} {unit}."
