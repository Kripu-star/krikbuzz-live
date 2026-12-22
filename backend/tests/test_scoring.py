import pytest

from app.scoring import Delivery, Game, Innings, overs_text, run_rate

BAT = [f"bat{i}" for i in range(1, 12)]
BOWL = [f"bowl{i}" for i in range(1, 6)]

DOT = Delivery()
ONE = Delivery(runs_bat=1)
FOUR = Delivery(runs_bat=4)
OUT = Delivery(wicket="bowled")


def new_innings(max_overs=10, target=None):
    return Innings("A", "B", BAT, BOWL, max_overs, target)


def play(innings, *deliveries):
    for d in deliveries:
        innings.apply(d)
    return innings


def test_overs_count_legal_balls_only():
    inn = play(new_innings(), FOUR, Delivery(extra_type="wide", extra_runs=1), ONE,
               Delivery(runs_bat=2, extra_type="noball", extra_runs=1), DOT)
    assert (inn.runs, inn.wickets, overs_text(inn.legal_balls)) == (9, 0, "0.3")
    assert inn.extras == 2


@pytest.mark.parametrize("balls,text", [(0, "0.0"), (5, "0.5"), (6, "1.0"), (27, "4.3"), (60, "10.0")])
def test_overs_text(balls, text):
    assert overs_text(balls) == text


def test_run_rate_uses_balls_not_the_overs_decimal():
    assert run_rate(45, 27) == 10.0  # 4.3 overs is 4.5 overs of cricket
    assert run_rate(5, 0) == 0.0


def test_odd_runs_change_the_striker_and_so_does_the_end_of_an_over():
    inn = play(new_innings(), ONE)
    assert inn.striker == "bat2"
    play(inn, DOT, DOT, DOT, DOT)
    assert inn.striker == "bat2"
    play(inn, DOT)  # sixth legal ball
    assert (inn.striker, inn.over, inn.ball, inn.bowler) == ("bat1", 2, 1, "bowl2")


def test_single_off_the_last_ball_keeps_the_strike():
    inn = play(new_innings(), DOT, DOT, DOT, DOT, DOT, ONE)
    assert inn.striker == "bat1"


def test_wide_penalty_alone_does_not_change_ends_but_a_run_off_it_does():
    assert play(new_innings(), Delivery(extra_type="wide", extra_runs=1)).striker == "bat1"
    assert play(new_innings(), Delivery(extra_type="wide", extra_runs=2)).striker == "bat2"


def test_who_gets_charged_for_extras():
    inn = play(new_innings(), Delivery(extra_type="wide", extra_runs=1), Delivery(extra_type="legbye", extra_runs=2),
               Delivery(runs_bat=4, extra_type="noball", extra_runs=1))
    bat, bowl = inn.batting["bat1"], inn.bowling["bowl1"]
    assert (bat.runs, bat.balls, bat.fours) == (4, 2, 1)  # wide not faced
    assert (bowl.runs, bowl.legal_balls) == (6, 1)  # wide 1 + no-ball 5, leg byes free
    assert inn.runs == 8


def test_wicket_brings_the_next_batter_in_and_run_out_is_not_the_bowlers():
    inn = play(new_innings(), OUT, Delivery(wicket="runout"))
    assert inn.wickets == 2
    assert inn.striker == "bat4"
    assert inn.batting["bat1"].out == "bowled"
    assert inn.bowling["bowl1"].wickets == 1


def test_free_hit_lasts_until_a_legal_ball():
    inn = play(new_innings(), Delivery(extra_type="noball", extra_runs=1))
    assert inn.free_hit
    assert play(inn, Delivery(extra_type="wide", extra_runs=1)).free_hit
    assert not play(inn, DOT).free_hit


def test_innings_ends_all_out_or_out_of_overs_or_when_target_is_reached():
    assert play(new_innings(), *[OUT] * 10).is_complete
    assert play(new_innings(max_overs=1), *[DOT] * 6).is_complete
    chase = play(new_innings(target=5), FOUR)
    assert not chase.is_complete
    assert play(chase, ONE).is_complete
    with pytest.raises(ValueError):
        chase.apply(DOT)


@pytest.mark.parametrize("second_innings,expected", [
    ([FOUR, ONE], {"winner": "B", "by": 10, "unit": "wickets"}),
    ([DOT] * 6, {"winner": "A", "by": 4, "unit": "runs"}),
    ([FOUR] + [DOT] * 5, {"winner": None, "by": 0, "unit": "tie"}),
])
def test_game_result(second_innings, expected):
    game = Game("A", "B", {"A": BAT, "B": BAT}, max_overs=1)
    for d in [FOUR] + [DOT] * 5:
        game.apply(d)
    assert game.result is None
    for d in second_innings:
        game.apply(d)
    assert game.innings[1].target == 5
    assert game.result == expected
