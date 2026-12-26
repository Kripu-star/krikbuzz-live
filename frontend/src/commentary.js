const KEEP = 400; // more than one whole game

/** Merge new AI lines into { seq: text }. Forgets old games, so a page left open all day stays small. */
export function addLines(commentary, lines) {
  if (!lines.length) return commentary;
  const merged = { ...commentary };
  for (const { seq, text } of lines) merged[seq] = text;
  const oldest = Math.max(...Object.keys(merged).map(Number)) - KEEP;
  for (const seq of Object.keys(merged)) if (Number(seq) <= oldest) delete merged[seq];
  return merged;
}
