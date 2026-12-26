import { useLayoutEffect, useRef, useState } from "react";
import { api } from "../api.js";

const time = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

export default function Chat({ match, auth, onLogIn }) {
  const { messages, onChat } = match;
  const { user, token } = auth;
  const list = useRef(null);
  const atBottom = useRef(true);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  // Follow new messages, unless the fan has scrolled up to read older ones
  useLayoutEffect(() => {
    if (atBottom.current && list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [messages]);

  function onScroll({ target }) {
    atBottom.current = target.scrollHeight - target.scrollTop - target.clientHeight < 60;
  }

  async function send(event) {
    event.preventDefault();
    if (!user) return onLogIn();
    if (!text.trim() || sending) return;
    setSending(true);
    setError("");
    try {
      const { message } = await api(`/matches/${match.id}/chat`, { token, body: { text } });
      atBottom.current = true;
      onChat([message]);
      setText("");
    } catch (problem) {
      setError(problem.message); // the text stays in the box, so it can be fixed or sent again
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="chat" aria-label="Fan chat">
      <ol className="messages" ref={list} onScroll={onScroll} role="log" aria-label="Messages" tabIndex={0}>
        {messages === null && <li className="empty">Loading the chat…</li>}
        {messages?.length === 0 && <li className="empty">No messages yet. Say something about the last ball.</li>}
        {messages?.map((m) => (
          <li key={m.id} className={m.userId === user?.id ? "own" : ""}>
            <span className="who">
              <strong>{m.name}</strong>
              <time dateTime={m.at}>{time.format(new Date(m.at))}</time>
            </span>
            {m.text}
          </li>
        ))}
      </ol>
      <form onSubmit={send}>
        <p className="form-error" role="alert">{error}</p>
        <div className="chat-row">
          {user ? (
            <>
              <input
                value={text}
                onChange={(e) => setText(e.target.value)}
                maxLength={300}
                placeholder="Message other fans"
                aria-label="Message other fans"
                autoComplete="off"
              />
              <button className="primary" disabled={sending || !text.trim()}>{sending ? "Sending" : "Send"}</button>
            </>
          ) : (
            <button className="primary">Log in to chat</button>
          )}
        </div>
      </form>
    </section>
  );
}
