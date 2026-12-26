import json
from collections import Counter

import pytest

from app import llm, summary
from app.facts import finished_innings_facts
from app.summary import check_summary, write_summary
from tests.test_ai import FOUR, ai, play  # noqa: F401  (ai is a fixture)

FACTS = ["Dev Rane 23 from 14 balls, 2 fours.", "MUM 76/6 in 10.0 overs.", "Manoj Pai 2 wickets for 18 runs."]
GOOD = {
    "summary": "MUM reached 76/6, with 23 from Dev Rane.",
    "highlights": [
        {"facts": [1], "text": "Dev Rane made 23 from 14 balls."},
        {"facts": [3], "text": "Manoj Pai took 2 wickets for 18."},
        {"facts": [2], "text": "MUM finished on 76/6."},
    ],
}


def changed(n, **change):
    highlights = [h | change if i == n else h for i, h in enumerate(GOOD["highlights"])]
    return GOOD | {"highlights": highlights}


def test_a_supported_summary_passes():
    text, highlights = check_summary(f"```json\n{json.dumps(GOOD)}\n```", FACTS)
    assert text == GOOD["summary"] and len(highlights) == 3


@pytest.mark.parametrize("bad", [
    GOOD | {"summary": "MUM reached 86/6."},
    GOOD | {"highlights": GOOD["highlights"][:2]},
    changed(0, text="Dev Rane made 24 from 14 balls."),
    changed(0, facts=[2]),  # true, but not what the named fact says
    changed(0, facts=[]),
    changed(0, text="Dev Rane drove through the covers."),
    changed(0, text=""),
])
def test_one_bad_sentence_refuses_the_whole_summary(bad):
    with pytest.raises(ValueError):
        check_summary(json.dumps(bad), FACTS)


def test_first_innings_facts_know_nothing_of_the_chase():
    match, balls = play(*[FOUR] * 61)  # 60 balls end the innings, then one ball of the chase
    facts = "\n".join(finished_innings_facts(match, balls, 1))
    assert "MUM 240/0 in 10.0 overs" in facts and "BLR need 241 runs to win." in facts
    assert "Innings 2" not in facts


def an_answer(prompt):
    """A made-up but supported summary: every sentence is copied from a fact."""
    facts = [line.split(". ", 1)[1] for line in prompt.splitlines()]
    return json.dumps({"summary": facts[2], "highlights": [{"facts": [n], "text": facts[n - 1]} for n in (3, 4, 5)]})


async def test_each_innings_is_summarised_once(api, session, simulator, redis, ai):  # noqa: F811
    ai.reply, tries = an_answer, Counter()
    url = "/api/matches/demo/summary"
    assert (await api.get(url)).json() == {"summary": None}
    seen = []
    async with redis.pubsub() as listener:
        await listener.subscribe("match:demo")
        while simulator.game_no < 2:  # one whole game, and the first ball of the next
            ball = await simulator.bowl(session)
            if await write_summary(redis, "demo", tries):
                assert not await write_summary(redis, "demo", tries)
                seen.append((await api.get(url)).json()["summary"])
                last = ball
        messages = [m async for m in take(listener, 2)]
    assert [(s["game"], s["innings"]) for s in seen] == [(1, 1), (1, 2)]
    assert [m["type"] for m in messages] == ["innings_summary"] * 2 and messages[1]["summary"] == seen[1]
    assert seen[1]["score"].startswith(f"{last.score_runs}/{last.score_wickets} in ")
    assert len(ai.prompts) == 2


async def take(listener, n):
    while n:
        if message := await listener.get_message(ignore_subscribe_messages=True, timeout=1):
            n -= 1
            yield json.loads(message["data"])


async def test_a_summary_missed_at_the_end_of_a_game_is_written_in_the_next(session, simulator, redis, ai):  # noqa: F811
    while simulator.game_no < 2:
        await simulator.bowl(session)
    ai.reply = an_answer
    assert await write_summary(redis, "demo", Counter())
    assert "won by" in ai.prompts[0] or "tied" in ai.prompts[0]


async def test_gives_up_after_a_few_tries(session, simulator, redis, ai):  # noqa: F811
    while (await simulator.bowl(session)).next_striker:
        pass
    ai.reply, tries = (lambda prompt: "no"), Counter()
    for _ in range(6):
        llm.resting_until.clear()
        assert not await write_summary(redis, "demo", tries)
    assert len(ai.prompts) == summary.MAX_TRIES * len(summary.MODELS)
