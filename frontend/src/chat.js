const KEEP = 200; // enough to scroll back through, without a long match filling the phone's memory

/** Merge new chat messages into the list: no repeats, oldest first. */
export function addMessages(messages, added) {
  const known = new Set(messages.map((m) => m.id));
  const fresh = added.filter((m) => !known.has(m.id));
  if (!fresh.length) return messages;
  return [...messages, ...fresh].sort((a, b) => a.id - b.id).slice(-KEEP);
}
