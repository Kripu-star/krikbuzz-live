import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";

const nothing = { game: null, predictions: [], totalPoints: 0 };

/** The leaderboard, and the logged-in fan's own predictions. */
export function usePredictions(match, auth) {
  const { id, overResult, status } = match;
  const { token, user } = auth;
  const game = match.balls.at(-1)?.game;
  const [board, setBoard] = useState(null);
  const [mine, setMine] = useState(nothing);

  // Fetched on arrival and after each reconnect. In between, every over's result brings a new one.
  useEffect(() => {
    if (status !== "live") return;
    let current = true;
    api(`/matches/${id}/leaderboard`)
      .then((data) => current && setBoard(data.leaderboard))
      .catch(() => {});
    return () => {
      current = false;
    };
  }, [id, status]);

  useEffect(() => {
    if (overResult) setBoard(overResult.leaderboard);
  }, [overResult]);

  const loadMine = useCallback(
    () => api(`/matches/${id}/predictions`, { token }).then(setMine).catch(() => {}),
    [id, token],
  );

  // Reload when the fan, the game or the connection changes
  useEffect(() => {
    if (user && status === "live") loadMine();
    if (!user) setMine(nothing);
  }, [user, game, status, loadMine]);

  // The result says how many points each bucket earned, so only fans who predicted ask for more
  useEffect(() => {
    const waiting = mine.predictions.some(
      (p) => overResult?.innings === p.innings && overResult.over === p.over && overResult.game === p.game && p.points === null,
    );
    if (waiting) loadMine();
  }, [overResult, mine, loadMine]);

  async function predict({ innings, over }, bucket) {
    const { prediction } = await api(`/matches/${id}/predictions`, { token, body: { innings, over, bucket } });
    setMine((m) => ({ ...m, game: prediction.game, predictions: [...m.predictions, prediction] }));
  }

  return { board, mine: { ...mine, predictions: mine.predictions.filter((p) => p.game === game) }, predict };
}
