import { useRef, useState } from "react";
import { api } from "./api.js";

/** Questions and answers. Kept outside the tab, so switching tabs doesn't lose them. */
export function useAsk(matchId) {
  const [answers, setAnswers] = useState([]); // newest first
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const count = useRef(0);

  /** Returns whether it was answered. */
  async function ask(question) {
    setAsking(true);
    setError("");
    try {
      const data = await api(`/matches/${encodeURIComponent(matchId)}/ask`, { body: { question } });
      const id = ++count.current;
      setAnswers((old) => [{ id, question, ...data }, ...old]);
      return true;
    } catch (problem) {
      setError(problem.message);
      return false;
    } finally {
      setAsking(false);
    }
  }

  return { answers, asking, error, ask };
}
