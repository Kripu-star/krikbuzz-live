"""Cricket scoring rules. Pure Python: no database, no network, no randomness.

The score is never edited by hand. It is always the result of applying balls in
order, so the simulator, the API and a restart all arrive at the same scorecard.
"""

from dataclasses import dataclass, field

BALLS_PER_OVER = 6
MAX_WICKETS = 10
BOWLERS_PER_TEAM = 5


@dataclass(frozen=True)
class Delivery:
    """What happened on one ball."""

    runs_bat: int = 0  # runs credited to the batter
    extra_type: str | None = None  # "wide" | "noball" | "bye" | "legbye"
    extra_runs: int = 0  # includes the 1-run penalty for a wide or no-ball
    wicket: str | None = None  # "bowled" | "caught" | "lbw" | "stumped" | "runout"

    @property
    def total(self) -> int:
        return self.runs_bat + self.extra_runs

    @property
    def is_legal(self) -> bool:
        # Wides and no-balls add runs but must be bowled again.
        return self.extra_type not in ("wide", "noball")

    @property
    def runs_run(self) -> int:
        """Runs that made the batters change ends: the penalty run doesn't count."""
        return self.total if self.is_legal else self.total - 1


@dataclass
class Batter:
    name: str
    runs: int = 0
    balls: int = 0
    fours: int = 0
    sixes: int = 0
    out: str | None = None


@dataclass
class Bowler:
    name: str
    legal_balls: int = 0
    runs: int = 0
    wickets: int = 0


def overs_text(legal_balls: int) -> str:
    """27 legal balls -> "4.3" (4 overs and 3 balls, not a decimal)."""
    return f"{legal_balls // BALLS_PER_OVER}.{legal_balls % BALLS_PER_OVER}"


def run_rate(runs: int, legal_balls: int) -> float:
    return round(runs * BALLS_PER_OVER / legal_balls, 2) if legal_balls else 0.0


@dataclass
class Innings:
    batting_team: str
    bowling_team: str
    batting_order: list[str]
    bowlers: list[str]
    max_overs: int
    target: int | None = None  # runs needed to win; None in the first innings

    runs: int = 0
    wickets: int = 0
    legal_balls: int = 0
    extras: int = 0
    free_hit: bool = False
    batting: dict[str, Batter] = field(default_factory=dict)
    bowling: dict[str, Bowler] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.striker, self.non_striker = self.batting_order[0], self.batting_order[1]
        for name in (self.striker, self.non_striker):
            self.batting[name] = Batter(name)

    @property
    def over(self) -> int:
        """The over the next ball belongs to, counting from 1."""
        return self.legal_balls // BALLS_PER_OVER + 1

    @property
    def ball(self) -> int:
        """1-6. A wide or no-ball doesn't move this on."""
        return self.legal_balls % BALLS_PER_OVER + 1

    @property
    def bowler(self) -> str:
        # Bowlers take turns, so nobody bowls two overs in a row.
        return self.bowlers[(self.over - 1) % len(self.bowlers)]

    @property
    def is_complete(self) -> bool:
        return (
            self.wickets == MAX_WICKETS
            or self.legal_balls == self.max_overs * BALLS_PER_OVER
            or (self.target is not None and self.runs >= self.target)
        )

    def apply(self, d: Delivery) -> None:
        if self.is_complete:
            raise ValueError("innings is already complete")
        if d.wicket and d.runs_run:
            raise ValueError("runs taken on a wicket ball are not supported")

        batter = self.batting[self.striker]
        bowler = self.bowling.setdefault(self.bowler, Bowler(self.bowler))

        self.runs += d.total
        self.extras += d.extra_runs

        batter.runs += d.runs_bat
        batter.balls += d.extra_type != "wide"  # a no-ball counts as faced, a wide doesn't
        batter.fours += d.runs_bat == 4
        batter.sixes += d.runs_bat == 6

        # Byes and leg byes are not the bowler's fault.
        bowler.runs += d.runs_bat if d.is_legal else d.total

        if d.runs_run % 2 == 1:
            self._swap_ends()

        if d.wicket:
            self.wickets += 1
            batter.out = d.wicket
            bowler.wickets += d.wicket != "runout"  # a run out is a fielder's wicket
            if self.wickets < MAX_WICKETS:
                self.striker = self.batting_order[self.wickets + 1]
                self.batting[self.striker] = Batter(self.striker)

        if d.is_legal:
            self.legal_balls += 1
            bowler.legal_balls += 1
            self.free_hit = False
            if self.legal_balls % BALLS_PER_OVER == 0:
                self._swap_ends()
        elif d.extra_type == "noball":
            self.free_hit = True  # stays on if the next ball is a wide

    def _swap_ends(self) -> None:
        self.striker, self.non_striker = self.non_striker, self.striker


class Game:
    """One full game: two innings. The demo match plays these back to back forever."""

    def __init__(self, first: str, second: str, squads: dict[str, list[str]], max_overs: int):
        self.first, self.second = first, second
        self.squads = squads
        self.max_overs = max_overs
        self.innings = [self._new_innings(first, second)]

    def _new_innings(self, batting: str, bowling: str, target: int | None = None) -> Innings:
        bowlers = self.squads[bowling][-BOWLERS_PER_TEAM:]
        return Innings(batting, bowling, self.squads[batting], bowlers, self.max_overs, target)

    @property
    def current(self) -> Innings:
        return self.innings[-1]

    @property
    def is_complete(self) -> bool:
        return len(self.innings) == 2 and self.current.is_complete

    def start_next_innings_if_due(self) -> None:
        if len(self.innings) == 1 and self.current.is_complete:
            self.innings.append(self._new_innings(self.second, self.first, self.current.runs + 1))

    def apply(self, d: Delivery) -> None:
        self.start_next_innings_if_due()
        self.current.apply(d)

    @property
    def result(self) -> dict | None:
        """Who won and by how much, or None while the game is on."""
        if not self.is_complete:
            return None
        one, two = self.innings
        if two.runs > one.runs:
            return {"winner": self.second, "by": MAX_WICKETS - two.wickets, "unit": "wickets"}
        if one.runs > two.runs:
            return {"winner": self.first, "by": one.runs - two.runs, "unit": "runs"}
        return {"winner": None, "by": 0, "unit": "tie"}
