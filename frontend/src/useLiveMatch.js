import { useCallback, useEffect, useReducer, useState } from "react";
import { api } from "./api.js";
import { openFeed } from "./liveFeed.js";
import { addMessages } from "./chat.js";
import { addLines } from "./commentary.js";
import { addBalls, emptyMatch } from "./match.js";

/** Everything the screen needs to know about a match, kept up to date. */
export function useLiveMatch(matchId) {
  const [match, onBalls] = useReducer(addBalls, emptyMatch);
  const [status, setStatus] = useState("connecting");
  const [overResult, setOverResult] = useState(null); // how the last over went, with the new leaderboard
  const [messages, setMessages] = useState(null); // fan chat; null until loaded
  const onChat = useCallback((added) => setMessages((old) => addMessages(old ?? [], added)), []);
  const [commentary, setCommentary] = useState({}); // { seq: the AI's line }
  const onLines = useCallback((lines) => setCommentary((old) => addLines(old, lines)), []);
  const [summary, setSummary] = useState(null); // the AI's look back at the last finished innings
  const [info, setInfo] = useState(null); // team names and overs, which don't change

  // Opens the feed when the screen appears; React calls the returned function to close it.
  useEffect(() => {
    const onMessage = (message) => {
      if (message.type === "over_result") setOverResult(message);
      if (message.type === "chat") onChat([message]);
      if (message.type === "commentary") onLines(message.lines);
      if (message.type === "innings_summary") setSummary(message.summary);
    };
    return openFeed(matchId, { onBalls, onMessage, onStatus: setStatus });
  }, [matchId, onChat, onLines]);

  // Only balls are replayed after a reconnect. For chat and commentary we fetch the recent
  // ones and merge them in. Those we already have are recognised by their id or seq.
  useEffect(() => {
    if (status !== "live") return;
    let current = true;
    api(`/matches/${encodeURIComponent(matchId)}/chat`)
      .then((data) => current && onChat(data.messages))
      .catch(() => {});
    api(`/matches/${encodeURIComponent(matchId)}/commentary`)
      .then((data) => current && onLines(data.lines))
      .catch(() => {}); // the plain descriptions are still there
    api(`/matches/${encodeURIComponent(matchId)}/summary`)
      .then((data) => current && setSummary(data.summary))
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [matchId, status, onChat, onLines]);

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
    messages,
    onChat,
    commentary,
    summary,
    maxOvers: info?.maxOvers,
    name: info?.name,
    teamName: (code) => info?.teams[code] ?? code,
  };
}
