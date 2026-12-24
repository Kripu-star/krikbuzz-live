import { useEffect, useReducer, useState } from "react";
import { api } from "./api.js";
import { openFeed } from "./liveFeed.js";
import { addBalls, emptyMatch } from "./match.js";

/** Everything the screen needs to know about a match, kept up to date. */
export function useLiveMatch(matchId) {
  const [match, onBalls] = useReducer(addBalls, emptyMatch);
  const [status, setStatus] = useState("connecting");
  const [overResult, setOverResult] = useState(null); // how the last over went, with the new leaderboard
  const [info, setInfo] = useState(null); // team names and overs, which don't change

  // Opens the feed when the screen appears; React calls the returned function to close it.
  useEffect(() => {
    const onMessage = (message) => message.type === "over_result" && setOverResult(message);
    return openFeed(matchId, { onBalls, onMessage, onStatus: setStatus });
  }, [matchId]);

  // Tried again on each reconnect if it failed. Until it works, team codes stand in for names.
  useEffect(() => {
    if (info || status === "not-found") return;
    let current = true;
    api(`/matches/${encodeURIComponent(matchId)}`)
      .then((data) => current && setInfo(data))
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [matchId, status, info]);

  return {
    ...match,
    id: matchId,
    status,
    overResult,
    maxOvers: info?.maxOvers,
    name: info?.name,
    teamName: (code) => info?.teams[code] ?? code,
  };
}
