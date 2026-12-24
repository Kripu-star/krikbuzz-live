import { expect, test } from "vitest";
import game from "./fixtures/game.json"; // one full game, recorded from the real simulator
import { addBalls, chase, describe as describeBall, emptyMatch, gameResult, inningsCard, nextOver, overs } from "./match.js";

const { balls, scorecard } = game;

test("our scorecard matches the one the server works out", () => {
  scorecard.innings.forEach((server, i) => {
    const ours = inningsCard(balls, i + 1);
    expect(ours).toMatchObject({
      team: server.battingTeam, runs: server.runs, wickets: server.wickets, overs: server.overs, extras: server.extras,
    });
    expect(ours.batters.map(({ strikeRate, ...p }) => p)).toEqual(server.batters.map(({ strikeRate, ...p }) => p));
    expect(ours.bowlers.map((p) => [p.name, p.overs, p.runs, p.wickets, Number(p.economy)])).toEqual(
      server.bowlers.map((p) => [p.name, p.overs, p.runs, p.wickets, p.economy]),
    );
  });
  expect(gameResult(balls)).toMatchObject({ winner: scorecard.result.winner, by: scorecard.result.by });
});

test("repeated balls are ignored", () => {
  const once = addBalls(emptyMatch, balls.slice(0, 10));
  expect(addBalls(once, balls.slice(5, 10))).toBe(once); // same object, so React won't redraw
  expect(addBalls(once, balls.slice(5, 12)).balls.map((b) => b.seq)).toEqual(balls.slice(0, 12).map((b) => b.seq));
});

test("a new game clears the card and remembers who won", () => {
  const next = { ...balls[0], seq: balls.at(-1).seq + 1, game: 2 };
  // the change can come alone, or in the middle of a batch after a reconnect
  for (const batches of [[balls, [next]], [[...balls, next]]]) {
    const match = batches.reduce(addBalls, emptyMatch);
    expect(match.balls).toEqual([next]);
    expect(match.lastResult).toEqual(gameResult(balls));
  }
});

test("no result is claimed for a game that isn't finished", () => {
  expect(gameResult(balls.slice(0, -1))).toBeNull();
  expect(gameResult([])).toBeNull();
});

test("the chase counts legal balls only", () => {
  expect(chase(balls.filter((b) => b.innings === 1), 10)).toBeNull();
  const chasing = balls.slice(0, balls.findIndex((b) => b.innings === 2 && b.score.overs === "3.2") + 1);
  const target = scorecard.innings[0].runs + 1;
  expect(chase(chasing, 10)).toMatchObject({ target, runs: target - chasing.at(-1).score.runs, ballsLeft: 40 });
});

test("the next over to predict", () => {
  const after = (innings, oversText) =>
    nextOver(balls.slice(0, balls.findLastIndex((b) => b.innings === innings && b.score.overs === oversText) + 1), 10);
  expect(after(1, "0.4")).toEqual({ innings: 1, over: 2, ballsUntilLocked: 2 });
  expect(after(1, "1.0")).toEqual({ innings: 1, over: 2, ballsUntilLocked: 0 }); // the gap between overs
  expect(after(1, "9.2")).toEqual({ innings: 2, over: 1, ballsUntilLocked: 4 });
  expect(after(1, "10.0")).toEqual({ innings: 2, over: 1, ballsUntilLocked: 0 });
  expect(after(2, "9.1")).toBeNull();
  expect(nextOver([], 10)).toBeNull();
});

test("overs are grouped newest first and none are lost", () => {
  const groups = overs(balls);
  expect(groups.flatMap((g) => g.balls)).toHaveLength(balls.length);
  expect(groups[0].balls.at(-1)).toBe(balls.at(-1));
  expect(groups.reduce((sum, g) => sum + g.runs, 0)).toBe(scorecard.innings[0].runs + scorecard.innings[1].runs);
});

test.each([
  [{ wicket: "lbw", runs: 0, runsBat: 0 }, "W", "Wicket! LBW"],
  [{ extraType: "wide", runs: 1, runsBat: 0 }, "1wd", "Wide, 1 run"],
  [{ extraType: "noball", runs: 5, runsBat: 4 }, "5nb", "No-ball, 5 runs"],
  [{ runs: 4, runsBat: 4 }, "4", "Four!"],
  [{ runs: 0, runsBat: 0 }, "•", "No run"],
])("describes a ball %#", (ball, mark, text) => {
  expect(describeBall(ball)).toMatchObject({ mark, text });
});
