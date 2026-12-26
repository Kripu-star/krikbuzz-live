import { useState } from "react";
import Ask from "./components/Ask.jsx";
import AuthDialog from "./components/AuthDialog.jsx";
import Announcer from "./components/Announcer.jsx";
import BallFeed from "./components/BallFeed.jsx";
import Chat from "./components/Chat.jsx";
import Predict from "./components/Predict.jsx";
import Scoreboard from "./components/Scoreboard.jsx";
import Scorecard from "./components/Scorecard.jsx";
import Tabs from "./components/Tabs.jsx";
import { useAsk } from "./useAsk.js";
import { useAuth } from "./useAuth.js";
import { useLiveMatch } from "./useLiveMatch.js";
import { usePredictions } from "./usePredictions.js";

const STATUS_TEXT = { connecting: "Connecting", live: "Live", reconnecting: "Reconnecting" };

export default function App() {
  const match = useLiveMatch("demo");
  const auth = useAuth();
  const predictions = usePredictions(match, auth);
  const ask = useAsk(match.id);
  const [authOpen, setAuthOpen] = useState(false);

  if (match.status === "not-found") {
    return (
      <main className="notice">
        <h1>Match not found</h1>
        <p>This match doesn't exist, or it has been removed.</p>
      </main>
    );
  }

  const started = match.balls.length > 0;
  return (
    <>
      <header className="top">
        <h1>Krikbuzz Live</h1>
        <span className={`status ${match.status}`} role="status">
          {STATUS_TEXT[match.status]}
        </span>
        {auth.user ? (
          <div className="account">
            <span className="account-name">{auth.user.name}</span>
            <button className="quiet" onClick={auth.logOut}>Log out</button>
          </div>
        ) : (
          <button className="quiet" onClick={() => setAuthOpen(true)}>Log in</button>
        )}
      </header>

      {match.status === "reconnecting" && (
        <p className="banner">Connection lost. We'll catch you up on every ball when it's back.</p>
      )}

      <main className="layout">
        <Scoreboard match={match} started={started} />
        <Tabs
          tabs={[
            { id: "feed", label: "Balls", content: <BallFeed match={match} started={started} /> },
            {
              id: "predict",
              label: "Predict",
              content: <Predict match={match} predictions={predictions} user={auth.user} onLogIn={() => setAuthOpen(true)} />,
            },
            {
              id: "chat",
              label: "Chat",
              content: <Chat match={match} auth={auth} onLogIn={() => setAuthOpen(true)} />,
            },
            { id: "ask", label: "Ask", content: <Ask ask={ask} /> },
            { id: "card", label: "Card", content: <Scorecard match={match} started={started} /> },
          ]}
        />
      </main>

      <Announcer match={match} />
      <AuthDialog open={authOpen} onClose={() => setAuthOpen(false)} auth={auth} />
    </>
  );
}
