import asyncio
import json
import random
from collections import Counter

import httpx
import pytest
from sqlalchemy import func, select

from app import ask, commentary, llm
from app.commentary import check_lines, write_lines
from app.facts import ball_facts, match_facts
from app.grounding import is_grounded
from app.match_service import ball_json, new_game, record_ball
from app.models import Commentary, Match
from app.scoring import Delivery

ASK = "/api/matches/demo/ask"
FOUR, DOT, WIDE = Delivery(runs_bat=4), Delivery(), Delivery(extra_type="wide", extra_runs=1)


def play(*deliveries):
    match = Match(id="demo", name="Demo", team_a="MUM", team_b="BLR", max_overs=10)
    game = new_game(match, 1)
    return match, [record_ball("demo", game, 1, seq, d) for seq, d in enumerate(deliveries, 1)]


@pytest.fixture
def ai(monkeypatch):
    """A pretend AI: set ai.reply to a function from the prompt to an answer, or to an HTTP status."""

    class FakeAI:
        reply = 500
        prompts: list = []

    fake = FakeAI()
    fake.prompts = []

    def answer(request):
        body = json.loads(request.content)
        groq = "groq" in request.url.host
        prompt = body["messages"][1]["content"] if groq else body["contents"][0]["parts"][0]["text"]
        fake.prompts.append(prompt)
        if isinstance(fake.reply, int):
            return httpx.Response(fake.reply)
        text = fake.reply(prompt)
        if groq:
            return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})
        parts = [{"text": "let me think about 999", "thought": True}, {"text": text}]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": parts}}]})

    monkeypatch.setattr(llm, "client", httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(llm, "GROQ_API_KEY", "test")
    monkeypatch.setattr(llm, "GEMINI_API_KEY", "test")
    monkeypatch.setattr(llm, "resting_until", {})
    return fake


def answers(text, facts=(1,), answerable=True):
    return lambda prompt: json.dumps({"answerable": answerable, "facts": list(facts), "answer": text})


def fact_number(prompt, words):
    return next(int(line.split(".")[0]) for line in prompt.splitlines() if words in line)


# Facts


def test_ball_facts_carry_the_right_totals():
    match, balls = play(FOUR, WIDE, DOT, Delivery(wicket="bowled"))
    facts = ball_facts(match, balls)
    assert facts[1] == "Harsha Murthy to Aarav Kulkarni: FOUR (4 runs). Aarav Kulkarni has 4 from 1 ball. MUM are 4/0."
    assert "wide, 1 to the total. Aarav Kulkarni has 4 from 1 ball. MUM are 5/0." in facts[2]
    assert "WICKET, Aarav Kulkarni is out bowled. Aarav Kulkarni has 4 from 3 balls. MUM are 5/1." in facts[4]


def test_match_facts_have_the_sums_done():
    match, balls = play(FOUR, FOUR, Delivery(runs_bat=6), WIDE, DOT, Delivery(wicket="caught"), DOT)
    facts = "\n".join(match_facts(match, balls))
    assert "MUM 15/1 in 1.0 overs, run rate 15.0, 1 extra." in facts
    assert "hit 2 fours and 1 six." in facts
    assert "Aarav Kulkarni 14 from 5 balls, 2 fours, 1 six, strike rate 280.0, caught" in facts
    assert "over 1, bowled by Harsha Murthy: 15 runs, 1 wicket (4 4 6 1wide 0 W 0)" in facts
    assert "nobody has won it yet" in facts and "BLR have not batted yet" in facts


def test_match_facts_through_a_whole_game():
    """Every ball of a chase, right up to the result, without an error."""
    rng = random.Random(3)
    from app.simulator import next_delivery

    match = Match(id="demo", name="Demo", team_a="MUM", team_b="BLR", max_overs=10)
    game, balls = new_game(match, 1), []
    assert match_facts(match, [])
    while not game.is_complete:
        balls.append(record_ball("demo", game, 1, len(balls) + 1, next_delivery(game, rng)))
        facts = "\n".join(match_facts(match, balls))
        assert ("Chase: target" in facts) == (len(game.innings) == 2 and not game.is_complete)
    assert "This game is over." in facts
    total = lambda what: sum(what(b) for b in balls)
    assert (
        f"both teams together: {total(lambda b: b.runs_bat + b.extra_runs)} runs, {total(lambda b: b.wicket is not None)} wickets, "
        f"{total(lambda b: b.runs_bat == 4)} fours, {total(lambda b: b.runs_bat == 6)} sixes"
    ) in facts
    assert len(ball_facts(match, balls)) == len(balls)


# The grounding check


@pytest.mark.parametrize("text,ok", [
    ("Dev Rane has 23 from 14 balls", True),
    ("Rane moves to 23", True),
    ("Rane moves to 24", False),
    ("Rane hits three sixes", False),
    ("Dev Rane brings up his fifty", False),
    ("MUM move on to forty-five", True),
    ("MUM move on to forty-six", False),
    ("Kabir Sathe has 23", False),  # the right number for the wrong player
    ("more runs for Rane", True),  # not Vihaan More
    ("रन 23", True),
    ("Rane २४ पर", False),  # Hindi digits count too
])
def test_grounding(text, ok):
    assert is_grounded(text, "Dev Rane has 23 from 14 balls. MUM are 45/2.") is ok


TWO_PLAYERS = (
    "Innings 1 batting: Dev Rane 12 from 13 balls, 1 four, 0 sixes, run out. "
    "Innings 1 batting: Kabir Sathe 17 from 18 balls, 2 fours, 3 sixes, lbw. "
    "Innings 1 (finished): MUM 76/6 in 10.0 overs, run rate 7.6, 5 extras."
)


@pytest.mark.parametrize("text,ok", [
    ("Dev Rane made 12 and Kabir Sathe made 17.", True),
    ("Dev Rane made 17 and Kabir Sathe made 12.", False),  # both numbers are real, but swapped
    ("Kabir Sathe top scored with 17, hitting 3 sixes.", True),
    ("Dev Rane made 12, hitting 3 sixes.", False),
    ("With 17 runs, Kabir Sathe leads.", True),
    ("With 17 runs, Dev Rane leads.", False),
    ("Rane's 17 beat Sathe's 12.", False),
    ("Dev Rane made 76.", False),  # the team's score, not his
    ("Sathe's 17 helped MUM reach 76/6.", True),
    ("Dev Rane ne 17 run banaye.", False),
])
def test_a_number_must_belong_to_the_right_player(text, ok):
    assert is_grounded(text, TWO_PLAYERS) is ok


def test_bad_commentary_lines_are_dropped():
    facts = {n: "Karthik Reddy to Dev Rane: FOUR (4 runs). Dev Rane has 8 from 3 balls. MUM are 20/1." for n in range(1, 7)}
    reply = {
        "1": "Four more to Rane, and he's on 8!", "2": "Rane drives it through the covers for four",
        "3": "Rane races to 50!", "4": "Four for Kabir Sathe", "5": 7, "99": "Four!",
    }
    assert check_lines(f"```json\n{json.dumps(reply)}\n```", facts) == {1: "Four more to Rane, and he's on 8!"}
    assert check_lines('{"1": "What a yorker"}', facts) == {}
    assert check_lines('{"1": "Rane blocked it"}', facts) == {}
    assert check_lines('{"1": "Caught at slip!"}', facts) == {}
    assert check_lines('{"1": "MUM slip to 20/1"}', facts) == {1: "MUM slip to 20/1"}  # not a fielder this time
    for useless in ("no json here", '{"abc": "x"}', '{"1": '):
        with pytest.raises(ValueError):
            check_lines(useless, facts)


# Commentary


def a_line_for_each_ball(prompt):
    return json.dumps({line.split(":")[0]: "What a contest this is." for line in prompt.splitlines()})


async def test_every_ball_gets_one_line_newest_first(api, session, simulator, redis, ai):
    for _ in range(14):
        await simulator.bowl(session)
    ai.reply = a_line_for_each_ball
    tries = Counter()
    async with redis.pubsub() as listener:
        await listener.subscribe("match:demo")
        assert await write_lines(redis, "demo", tries) == 10
        async with asyncio.timeout(2):
            while (heard := await listener.get_message(ignore_subscribe_messages=True, timeout=1)) is None:
                pass
    message = json.loads(heard["data"])
    assert message["type"] == "commentary" and [x["seq"] for x in message["lines"]] == list(range(5, 15))
    assert "seq" not in message  # it must never be mistaken for a ball
    assert await write_lines(redis, "demo", tries) == 4  # then the older ones
    assert await write_lines(redis, "demo", tries) == 0
    lines = (await api.get("/api/matches/demo/commentary")).json()["lines"]
    assert [x["seq"] for x in lines] == list(range(1, 15))


async def test_the_match_goes_on_while_the_ai_is_down(session, simulator, redis, ai):
    await simulator.bowl(session)
    assert await write_lines(redis, "demo", Counter()) == 0
    assert (await simulator.bowl(session)).seq == 2
    before = len(ai.prompts)
    assert await write_lines(redis, "demo", Counter()) == 0
    assert len(ai.prompts) == before  # models that just failed are left alone for a while
    llm.resting_until.clear()
    ai.reply = a_line_for_each_ball
    assert await write_lines(redis, "demo", Counter()) == 2  # back again: both balls get their line


async def test_a_line_that_keeps_failing_is_given_up(session, simulator, redis, ai):
    for _ in range(2):
        await simulator.bowl(session)
    ai.reply = lambda prompt: json.dumps({"1": "Game on.", "2": "Through the covers!"})
    tries = Counter()
    assert await write_lines(redis, "demo", tries) == 1
    before = len(ai.prompts)
    ai.reply = lambda prompt: json.dumps({"2": "Through the covers!"})
    for _ in range(3):
        await write_lines(redis, "demo", tries)
    assert len(ai.prompts) - before == commentary.MAX_TRIES - 1
    assert await session.scalar(select(func.count()).select_from(Commentary)) == 1


# Ask the match


async def test_ask_answers_with_its_sources(api, session, simulator, ai):
    for _ in range(9):
        ball = await simulator.bowl(session)
    score = ball_json(ball)["score"]
    ai.reply = lambda prompt: answers(
        f"They have {score['runs']} runs.", [fact_number(prompt, "Innings 1 (in progress)")]
    )(prompt)
    data = (await api.post(ASK, json={"question": "What's the score?"})).json()
    assert data["answerable"] and data["answer"] == f"They have {score['runs']} runs."
    assert len(data["sources"]) == 1 and f" {score['runs']}/{score['wickets']} " in data["sources"][0]


@pytest.mark.parametrize("reply", [
    answers("Virat Kohli has 973 runs", [2]),  # an invented number
    answers("They made 250", []),  # no facts named
    answers("Dev Rane leads", [1]),  # a player the named fact doesn't mention
    answers("", [], answerable=False),  # the AI itself says it can't
])
async def test_ask_refuses_what_the_data_cant_support(api, session, simulator, ai, reply):
    await simulator.bowl(session)
    ai.reply = reply
    res = await api.post(ASK, json={"question": "How many runs did Kohli make?"})
    assert res.status_code == 200
    assert res.json() == {"answer": ask.REFUSAL, "answerable": False, "sources": []}


async def test_ask_when_every_ai_is_down(api, session, simulator, ai):
    await simulator.bowl(session)
    assert (await api.post(ASK, json={"question": "Score?"})).status_code == 503


async def test_ask_before_the_first_ball(api, simulator, ai):
    ai.reply = answers("", [], answerable=False)
    assert (await api.post(ASK, json={"question": "Score?"})).json()["answerable"] is False


async def test_ask_checks_its_input_and_limits_questions(api, simulator, ai):
    for bad in ({}, {"question": "  "}, {"question": "x" * 301}):
        assert (await api.post(ASK, json=bad)).status_code == 422
    assert (await api.post("/api/matches/nope/ask", json={"question": "hi"})).status_code == 404
    ai.reply = answers("", [], answerable=False)
    codes = [(await api.post(ASK, json={"question": "hi"})).status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]


async def test_previous_result_is_known(api, session, simulator, ai):
    while simulator.game_no == 1:
        await simulator.bowl(session)
    ai.reply = answers("", [], answerable=False)
    await api.post(ASK, json={"question": "Who won the last game?"})
    assert "The previous game: MUM" in ai.prompts[0]
