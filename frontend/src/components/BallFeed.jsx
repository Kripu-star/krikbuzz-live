import { describe, overs } from "../match.js";
import { Ball } from "./Scoreboard.jsx";

export default function BallFeed({ match, started }) {
  if (!started) return <p className="empty">Every ball will appear here as it's bowled.</p>;

  const feed = overs(match.balls).map((over) => {
    const { score, battingTeam } = over.balls.at(-1);
    return (
      <section key={`${over.innings}-${over.over}`} className="over">
        <h3>
          <span>Over {over.over}</span>
          <span className="over-sum">
            {over.runs} {over.runs === 1 ? "run" : "runs"} · {battingTeam} {score.runs}/{score.wickets}
          </span>
        </h3>
        <ol>
          {over.balls.toReversed().map((ball) => {
            const { text, kind } = describe(ball);
            return (
              <li key={ball.seq} className={kind}>
                <span className="when">{ball.over - 1}.{ball.ball}</span>
                <Ball ball={ball} />
                <span className="what">
                  <strong>{text}</strong>
                  <span>{ball.bowler} to {ball.batter}</span>
                  {match.commentary[ball.seq] && <em>{match.commentary[ball.seq]}</em>}
                </span>
              </li>
            );
          })}
        </ol>
      </section>
    );
  });
  return (
    <>
      <p className="ai-note">Lines in italics are written by AI from the ball data.</p>
      {feed}
    </>
  );
}
