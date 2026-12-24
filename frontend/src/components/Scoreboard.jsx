import { chase, describe, inningsCard, overs, resultText } from "../match.js";

export function Ball({ ball }) {
  const { mark, text, kind } = describe(ball);
  return (
    <span className={`ball ${kind}`} role="img" aria-label={text}>
      {mark}
    </span>
  );
}

export default function Scoreboard({ match, started }) {
  if (!started) {
    return (
      <section className="board" aria-label="Score" aria-busy="true">
        <p className="board-match">Getting the score</p>
        <div className="skeleton tall" />
        <div className="skeleton" />
        <div className="skeleton" />
      </section>
    );
  }

  const { balls, teamName } = match;
  const last = balls.at(-1);
  const card = inningsCard(balls, last.innings);
  const first = last.innings === 2 ? inningsCard(balls, 1) : null;
  const need = chase(balls, match.maxOvers);
  const inningsOver = !last.nextStriker;
  const atCrease = card.batters.filter((b) => b.name === last.nextStriker || b.name === last.nextNonStriker);
  const bowler = card.bowlers.find((b) => b.name === last.bowler);

  return (
    <section className="board" aria-label="Score">
      <p className="board-match">{match.name}</p>
      <h2 className="team">{teamName(card.team)}</h2>
      <p className="score">
        <span className="total">
          {card.runs}<span className="slash">/</span>{card.wickets}
        </span>
        <span className="overs">
          {card.overs}
          {match.maxOvers && <span className="of"> of {match.maxOvers}</span>} overs
        </span>
      </p>

      <dl className="rates">
        <div><dt>Run rate</dt><dd>{card.runRate.toFixed(2)}</dd></div>
        {need && <div><dt>Target</dt><dd>{need.target}</dd></div>}
        {need && need.runs > 0 && need.ballsLeft > 0 && <div><dt>Needed rate</dt><dd>{need.requiredRate}</dd></div>}
      </dl>
      {need && !inningsOver && (
        <p className="need">
          Need <strong>{need.runs}</strong> from <strong>{need.ballsLeft}</strong> balls
        </p>
      )}
      {first && <p className="previous">{teamName(first.team)} made {first.runs}/{first.wickets} in {first.overs} overs</p>}

      <div className="this-over">
        <h3>Over {last.over}</h3>
        <div className="balls">{overs(balls)[0].balls.map((b) => <Ball key={b.seq} ball={b} />)}</div>
      </div>

      <table className="crease">
        <caption className="hidden">At the crease</caption>
        <thead className="hidden">
          <tr><th scope="col">Player</th><th scope="col">Figures</th></tr>
        </thead>
        <tbody>
          {inningsOver && <tr><td colSpan="2">{last.innings === 1 ? "Innings break" : "Match over"}</td></tr>}
          {atCrease.map((b) => (
            <tr key={b.name}>
              <th scope="row">
                {b.name}
                {b.name === last.nextStriker && <span className="on-strike"> on strike</span>}
              </th>
              <td><strong>{b.runs}</strong> ({b.balls})</td>
            </tr>
          ))}
          <tr className="bowler">
            <th scope="row">{bowler.name}<span className="on-strike"> bowling</span></th>
            <td><strong>{bowler.wickets}/{bowler.runs}</strong> ({bowler.overs})</td>
          </tr>
        </tbody>
      </table>

      {match.lastResult && <p className="previous">Last game: {resultText(match.lastResult, teamName)}</p>}
    </section>
  );
}
