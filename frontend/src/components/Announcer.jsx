import { describe } from "../match.js";

/** Tells screen reader users the big moments. Reading out every ball, every 2.5 seconds, would never stop. */
export default function Announcer({ match }) {
  const ball = match.balls.at(-1);
  let text = "";
  if (ball) {
    const score = `${match.teamName(ball.battingTeam)} ${ball.score.runs} for ${ball.score.wickets}.`;
    if (ball.wicket) text = `${describe(ball).text}. ${ball.batter} is out. ${score}`;
    else if (ball.ball === 6 && ball.score.overs.endsWith(".0")) text = `End of over ${ball.over}. ${score}`;
  }
  return <p className="hidden" aria-live="polite">{text}</p>;
}
