import { inningsCard } from "../match.js";

const HOW_OUT = { bowled: "bowled", caught: "caught", lbw: "lbw", stumped: "stumped", runout: "run out" };

function Figures({ caption, columns, rows }) {
  return (
    <table className="figures">
      <caption>{caption}</caption>
      <thead>
        <tr>
          {columns.map(([label, short]) => (
            <th key={label} scope="col">{short ? <abbr title={label}>{short}</abbr> : label}</th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map(([name, ...cells]) => (
          <tr key={name.key ?? name}>
            <th scope="row">{name}</th>
            {cells.map((cell, i) => <td key={i}>{cell}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Innings({ card, teamName }) {
  return (
    <section className="innings">
      <h3>
        <span>{teamName(card.team)}</span>
        <span>{card.runs}/{card.wickets} <small>({card.overs})</small></span>
      </h3>
      <Figures
        caption="Batting"
        columns={[["Batter"], ["Runs", "R"], ["Balls", "B"], ["Fours", "4s"], ["Sixes", "6s"], ["Strike rate", "SR"]]}
        rows={card.batters.map((b) => [
          <span key={b.name}>{b.name}<small>{b.out ? HOW_OUT[b.out] : "not out"}</small></span>,
          <strong>{b.runs}</strong>, b.balls, b.fours, b.sixes, b.strikeRate,
        ])}
      />
      <p className="extras">Extras {card.extras}</p>
      <Figures
        caption="Bowling"
        columns={[["Bowler"], ["Overs", "O"], ["Runs", "R"], ["Wickets", "W"], ["Economy", "Econ"]]}
        rows={card.bowlers.map((b) => [b.name, b.overs, b.runs, <strong>{b.wickets}</strong>, b.economy])}
      />
    </section>
  );
}

function Summary({ summary, game, teamName }) {
  const which = summary.innings === 1 ? "first innings" : "chase";
  return (
    <section className="summary" aria-labelledby="summary-title">
      <h3 id="summary-title">
        {summary.game === game ? "The" : "Last game's"} {which}
      </h3>
      <p className="summary-score">{teamName(summary.battingTeam)} {summary.score}</p>
      <p>{summary.text}</p>
      <ul>{summary.highlights.map((text) => <li key={text}>{text}</li>)}</ul>
      <p className="summary-note">Written by AI from the ball data.</p>
    </section>
  );
}

export default function Scorecard({ match, started }) {
  if (!started) return <p className="empty">The scorecard starts with the first ball.</p>;
  return (
    <>
      {match.summary && <Summary summary={match.summary} game={match.balls.at(-1).game} teamName={match.teamName} />}
      {[2, 1]
        .map((number) => inningsCard(match.balls, number))
        .filter(Boolean)
        .map((card) => <Innings key={card.number} card={card} teamName={match.teamName} />)}
    </>
  );
}
