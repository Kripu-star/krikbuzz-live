import { useState } from "react";
import { nextOver } from "../match.js";

const BUCKETS = [
  { value: "0-5", label: "0–5" },
  { value: "6-10", label: "6–10" },
  { value: "11+", label: "11+" },
];
const labelOf = (bucket) => BUCKETS.find((b) => b.value === bucket).label;
const sameOver = (a, b) => a.innings === b.innings && a.over === b.over;

function NextOver({ match, predictions, user, onLogIn }) {
  const [error, setError] = useState(null); // { innings, over, text }
  const [sending, setSending] = useState(false);
  const next = nextOver(match.balls, match.maxOvers);

  if (!match.balls.length) return <p className="empty">Predictions open with the first ball.</p>;
  if (!next) return <p className="empty">That's the last over of this game. Predictions open again when the next one starts.</p>;

  const picked = predictions.mine.predictions.find((p) => sameOver(p, next));

  async function pick(bucket) {
    if (!user) return onLogIn();
    setSending(true);
    setError(null);
    try {
      await predictions.predict(next, bucket);
    } catch (problem) {
      setError({ ...next, text: problem.message });
    } finally {
      setSending(false);
    }
  }

  const title = next.innings === 2 && next.over === 1 ? "First over of the chase" : `Over ${next.over}`;
  const locks =
    next.ballsUntilLocked > 0
      ? `Locks in ${next.ballsUntilLocked} ${next.ballsUntilLocked === 1 ? "ball" : "balls"}`
      : "Locks on the next ball";
  return (
    <section className="next-over" aria-labelledby="next-over-title">
      <h3 id="next-over-title">{title}: how many runs?</h3>
      <p className="locks">{picked ? "Your pick is in." : `${locks}.`}</p>
      <div className="buckets" role="group" aria-label="Runs in the over">
        {BUCKETS.map((b) => (
          <button
            key={b.value}
            className={picked?.bucket === b.value ? "picked" : ""}
            aria-pressed={picked?.bucket === b.value}
            disabled={sending || Boolean(picked)}
            onClick={() => pick(b.value)}
          >
            {b.label}
          </button>
        ))}
      </div>
      <p className="form-error" role="alert">{error && sameOver(error, next) ? error.text : ""}</p>
      <p className="hint">
        {user ? "10 points for the right one, 3 for the one next to it." : "Log in to predict. 10 points for the right one, 3 for the one next to it."}
      </p>
    </section>
  );
}

function outcome(prediction, current) {
  if (prediction.points !== null) return `${prediction.points} pts`;
  // An over that was never bowled, because the innings ended early
  const passed = current && (prediction.innings < current.innings || (prediction.innings === current.innings && prediction.over < current.over));
  return passed ? "Not bowled" : "Waiting";
}

export default function Predict({ match, predictions, user, onLogIn }) {
  const { board, mine } = predictions;
  return (
    <>
      <NextOver match={match} predictions={predictions} user={user} onLogIn={onLogIn} />

      {user && (
        <section className="mine">
          <h3><span>Your predictions</span><span>{mine.totalPoints} pts in all</span></h3>
          {mine.predictions.length === 0 ? (
            <p className="empty small">None yet in this game.</p>
          ) : (
            <ul>
              {mine.predictions.toReversed().map((p) => (
                <li key={`${p.innings}-${p.over}`} className={p.points === 10 ? "right" : ""}>
                  <span>{p.innings === 1 ? "1st" : "2nd"} innings, over {p.over}</span>
                  <span>{labelOf(p.bucket)}</span>
                  <strong>{outcome(p, match.balls.at(-1))}</strong>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <section className="board-list">
        <h3>Leaderboard</h3>
        {board === null && <p className="empty small">Loading the leaderboard…</p>}
        {board?.length === 0 && <p className="empty small">Nobody has scored yet. The first over you predict could put you on top.</p>}
        {board?.length > 0 && (
          <table className="figures">
            <caption className="hidden">Top fans by points</caption>
            <thead>
              <tr><th scope="col">Fan</th><th scope="col">Right</th><th scope="col">Points</th></tr>
            </thead>
            <tbody>
              {board.map((row) => (
                <tr key={row.userId} className={row.userId === user?.id ? "me" : ""}>
                  <th scope="row">
                    <span className="rank">{row.rank}</span> {row.name}
                    {row.userId === user?.id && <span className="you"> (you)</span>}
                  </th>
                  <td>{row.correct} of {row.predictions}</td>
                  <td><strong>{row.points}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
