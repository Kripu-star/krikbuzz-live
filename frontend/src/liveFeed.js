// Keeps one WebSocket open to the match and reconnects by itself. No React in here.

const FIRST_RETRY_MS = 500;
const MAX_RETRY_MS = 10_000;
// A ball comes at least every 3 seconds, so a long silence means the connection is dead
// even if the browser hasn't noticed (a phone leaving wifi, for example).
const SILENCE_MS = 10_000;
// Balls arriving together, as in a replay, are handed over together: one redraw, not hundreds.
const BATCH_MS = 50;
const MATCH_NOT_FOUND = 4404;

/**
 * onBalls(balls) gets new balls in order. onMessage gets everything else. onStatus gets "connecting", "live", "reconnecting"
 * or "not-found". Returns a function that stops everything.
 */
export function openFeed(matchId, { onBalls, onMessage, onStatus, WebSocketClass = WebSocket }) {
  let socket, retryTimer, silenceTimer, batchTimer;
  let batch = [];
  let lastSeq = 0; // the "start pointer": sent on every reconnect
  let failures = 0;

  function connect() {
    clearTimeout(retryTimer);
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocketClass(`${scheme}://${location.host}/ws?matchId=${encodeURIComponent(matchId)}&since=${lastSeq}`);
    socket.onmessage = (event) => receive(JSON.parse(event.data));
    socket.onclose = (event) => (event.code === MATCH_NOT_FOUND ? giveUp() : reconnect());
    watchForSilence();
  }

  function receive(message) {
    watchForSilence();
    if (message.type !== "ball") return onMessage(message);
    if (message.seq <= lastSeq) return;
    lastSeq = message.seq;
    failures = 0;
    batch.push(message);
    batchTimer ??= setTimeout(flush, BATCH_MS);
  }

  function flush() {
    batchTimer = undefined;
    onStatus("live");
    onBalls(batch);
    batch = [];
  }

  function watchForSilence() {
    clearTimeout(silenceTimer);
    silenceTimer = setTimeout(reconnect, SILENCE_MS);
  }

  function dropSocket() {
    clearTimeout(silenceTimer);
    clearTimeout(retryTimer);
    socket.onmessage = socket.onclose = null; // a dead socket can take minutes to say it closed
    socket.close();
  }

  function reconnect() {
    dropSocket();
    onStatus(lastSeq ? "reconnecting" : "connecting");
    // Wait longer after each failure, by a random amount. If a server restart drops every
    // fan at once, they come back spread out instead of all in the same instant.
    const longest = Math.min(MAX_RETRY_MS, FIRST_RETRY_MS * 2 ** failures++);
    retryTimer = setTimeout(connect, longest * (0.5 + Math.random() / 2));
  }

  function giveUp() {
    dropSocket();
    onStatus("not-found");
  }

  function backOnline() {
    dropSocket();
    connect();
  }

  onStatus("connecting");
  connect();
  window.addEventListener("online", backOnline);

  return () => {
    window.removeEventListener("online", backOnline);
    dropSocket();
    clearTimeout(batchTimer);
  };
}
