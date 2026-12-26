import { useState } from "react";

const IDEAS = ["Who is the top scorer?", "How many sixes so far?", "Who has the most wickets?"];

export default function Ask({ ask }) {
  const [text, setText] = useState("");

  async function submit(event) {
    event.preventDefault();
    const question = text.trim();
    if (question && !ask.asking && (await ask.ask(question))) setText("");
  }

  return (
    <>
      <section className="ask" aria-labelledby="ask-title">
        <h3 id="ask-title">Ask the match</h3>
        <p>Answers come only from this match's data.</p>
        <form className="ask-row" onSubmit={submit}>
          <input
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={300}
            placeholder="How many did over 3 go for?"
            aria-label="Your question"
            autoComplete="off"
          />
          <button className="primary" disabled={ask.asking || !text.trim()}>{ask.asking ? "Asking" : "Ask"}</button>
        </form>
        <div className="ideas" role="group" aria-label="Questions to try">
          {IDEAS.map((idea) => (
            <button key={idea} disabled={ask.asking} onClick={() => ask.ask(idea)}>{idea}</button>
          ))}
        </div>
        <p className="form-error" role="alert">{ask.error}</p>
      </section>

      <ol className="answers" aria-live="polite" aria-label="Answers">
        {ask.answers.map((a) => (
          <li key={a.id}>
            <p className="question">{a.question}</p>
            <p className="answer">{a.answer}</p>
            {a.sources.length > 0 && (
              <details>
                <summary>Where this comes from</summary>
                <ul>{a.sources.map((source) => <li key={source}>{source}</li>)}</ul>
              </details>
            )}
          </li>
        ))}
      </ol>
    </>
  );
}
