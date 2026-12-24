// The match as the screen sees it. Plain functions with no React, so they are easy to test.
//
// The server sends one small message per ball, and everything on screen is worked out
// from those. Asking the server for a fresh scorecard after every ball would mean one
// extra request per fan every 2.5 seconds.

export const emptyMatch = { balls: [], lastSeq: 0, lastResult: null };

/** Reducer: add newly received balls. Repeats are ignored, so it is safe to replay. */
export function addBalls(match, received) {
  let { balls, lastSeq, lastResult } = match;
  const added = [];
  for (const ball of received) {
    if (ball.seq <= lastSeq) continue;
    lastSeq = ball.seq;
    const previous = added.at(-1) ?? balls.at(-1);
    if (previous && ball.game !== previous.game) {
      // The demo match loops: a new game starts with a clean card.
      lastResult = gameResult([...balls, ...added]);
      balls = [];
      added.length = 0;
    }
    added.push(ball);
  }
  return added.length ? { balls: [...balls, ...added], lastSeq, lastResult } : match;
}

const isLegal = (ball) => ball.extraType !== "wide" && ball.extraType !== "noball";

/** 27 legal balls -> "4.3" */
export const oversText = (legalBalls) => `${Math.floor(legalBalls / 6)}.${legalBalls % 6}`;

/** "4.3" -> 27 legal balls */
export function legalBalls(overs) {
  const [full, extra] = overs.split(".").map(Number);
  return full * 6 + extra;
}

const rate = (runs, balls) => (balls ? ((runs * 6) / balls).toFixed(2) : "0.00");

/** Batting and bowling figures for one innings, or null if it hasn't started. */
export function inningsCard(balls, number) {
  const own = balls.filter((b) => b.innings === number);
  if (!own.length) return null;

  const batters = new Map();
  const bowlers = new Map();
  const batter = (name) => {
    if (!batters.has(name)) batters.set(name, { name, runs: 0, balls: 0, fours: 0, sixes: 0, out: null });
    return batters.get(name);
  };

  let extras = 0;
  for (const b of own) {
    const bat = batter(b.batter);
    bat.runs += b.runsBat;
    if (b.extraType !== "wide") bat.balls += 1;
    if (b.runsBat === 4) bat.fours += 1;
    if (b.runsBat === 6) bat.sixes += 1;
    if (b.wicket) bat.out = b.wicket;
    extras += b.extraRuns;

    if (!bowlers.has(b.bowler)) bowlers.set(b.bowler, { name: b.bowler, balls: 0, runs: 0, wickets: 0 });
    const bowl = bowlers.get(b.bowler);
    if (isLegal(b)) bowl.balls += 1;
    bowl.runs += isLegal(b) ? b.runsBat : b.runs; // byes and leg byes aren't the bowler's fault
    if (b.wicket && b.wicket !== "runout") bowl.wickets += 1;
  }

  const last = own.at(-1);
  for (const name of [last.nextStriker, last.nextNonStriker]) if (name) batter(name);

  return {
    number,
    team: last.battingTeam,
    ...last.score,
    extras,
    batters: [...batters.values()].map((p) => ({
      ...p,
      strikeRate: p.balls ? ((p.runs * 100) / p.balls).toFixed(1) : "0.0",
    })),
    bowlers: [...bowlers.values()].map((p) => ({ ...p, overs: oversText(p.balls), economy: rate(p.runs, p.balls) })),
  };
}

/** The line under the score in a chase: what they need, off how many balls. */
export function chase(balls, maxOvers) {
  const first = balls.findLast((b) => b.innings === 1);
  const last = balls.at(-1);
  if (!first || last?.innings !== 2 || !maxOvers) return null;
  const target = first.score.runs + 1;
  const runs = Math.max(0, target - last.score.runs);
  const ballsLeft = maxOvers * 6 - legalBalls(last.score.overs);
  return { target, runs, ballsLeft, requiredRate: rate(runs, ballsLeft) };
}

/** The next over a fan can still predict, or null when this game has none left. */
export function nextOver(balls, maxOvers) {
  const last = balls.at(-1);
  if (!last || !maxOvers) return null;
  if (last.nextStriker && last.over < maxOvers) {
    const bowled = legalBalls(last.score.overs) - (last.over - 1) * 6;
    return { innings: last.innings, over: last.over + 1, ballsUntilLocked: 6 - bowled };
  }
  // The last over of an innings, or a break: up next is the first over of the chase.
  if (last.innings === 2) return null;
  const ballsUntilLocked = last.nextStriker ? maxOvers * 6 - legalBalls(last.score.overs) : 0;
  return { innings: 2, over: 1, ballsUntilLocked };
}

/** Who won, or null if we didn't see the game through to its end. */
export function gameResult(balls) {
  const first = balls.findLast((b) => b.innings === 1);
  const last = balls.at(-1);
  if (!first || last?.innings !== 2 || last.nextStriker) return null;
  const lead = last.score.runs - first.score.runs;
  if (lead > 0) return { winner: last.battingTeam, by: 10 - last.score.wickets, unit: "wicket" };
  if (lead < 0) return { winner: first.battingTeam, by: -lead, unit: "run" };
  return { winner: null };
}

/** Balls grouped by over, newest first, for the feed. */
export function overs(balls) {
  const groups = [];
  for (const ball of balls) {
    const current = groups.at(-1);
    if (current?.innings === ball.innings && current.over === ball.over) {
      current.balls.push(ball);
      current.runs += ball.runs;
    } else {
      groups.push({ innings: ball.innings, over: ball.over, runs: ball.runs, balls: [ball] });
    }
  }
  return groups.reverse();
}

const WICKETS = { bowled: "Bowled", caught: "Caught", lbw: "LBW", stumped: "Stumped", runout: "Run out" };
const EXTRAS = { wide: "Wide", noball: "No-ball", bye: "Bye", legbye: "Leg bye" };
const SHORT = { wide: "wd", noball: "nb", bye: "b", legbye: "lb" };
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** How to show one ball: `mark` in its circle, `text` in words, `kind` for its colour. */
export function describe(ball) {
  if (ball.wicket) return { mark: "W", text: `Wicket! ${WICKETS[ball.wicket]}`, kind: "wicket" };
  if (ball.extraType) {
    const text = `${EXTRAS[ball.extraType]}, ${plural(ball.runs, "run")}`;
    return { mark: `${ball.runs}${SHORT[ball.extraType]}`, text, kind: "extra" };
  }
  if (ball.runsBat === 6) return { mark: "6", text: "Six!", kind: "six" };
  if (ball.runsBat === 4) return { mark: "4", text: "Four!", kind: "four" };
  if (ball.runsBat === 0) return { mark: "•", text: "No run", kind: "dot" };
  return { mark: String(ball.runsBat), text: plural(ball.runsBat, "run"), kind: "runs" };
}

export function resultText(result, teamName) {
  if (!result.winner) return "Match tied";
  return `${teamName(result.winner)} won by ${plural(result.by, result.unit)}`;
}
