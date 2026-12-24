import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { openFeed } from "./liveFeed.js";

let sockets, received, messages, statuses, stop;
class FakeSocket {
  constructor(url) {
    this.url = url;
    this.close = vi.fn();
    sockets.push(this);
  }
  ball(seq) {
    this.onmessage({ data: JSON.stringify({ type: "ball", seq }) });
  }
}
const since = (socket) => new URL(socket.url).searchParams.get("since");

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("location", { protocol: "https:", host: "example.com" });
  vi.stubGlobal("window", new EventTarget());
  sockets = [];
  received = [];
  messages = [];
  statuses = [];
  stop = openFeed("demo", {
    onBalls: (balls) => received.push(balls.map((b) => b.seq)),
    onMessage: (m) => messages.push(m),
    onStatus: (s) => statuses.push(s),
    WebSocketClass: FakeSocket,
  });
});
afterEach(() => {
  stop();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("a new fan starts from 0 and a replay arrives as one batch", () => {
  expect(sockets[0].url).toBe("wss://example.com/ws?matchId=demo&since=0");
  [1, 2, 3].forEach((seq) => sockets[0].ball(seq));
  vi.advanceTimersByTime(60);
  expect(received).toEqual([[1, 2, 3]]);
  expect(statuses).toEqual(["connecting", "live"]);
});

test("after a drop it reconnects with the last seq and ignores repeats", () => {
  sockets[0].ball(41);
  sockets[0].onclose({ code: 1006 });
  expect(statuses.at(-1)).toBe("reconnecting");
  vi.advanceTimersByTime(500);
  expect(since(sockets[1])).toBe("41");
  [41, 42, 43].forEach((seq) => sockets[1].ball(seq));
  vi.advanceTimersByTime(60);
  expect(received.flat()).toEqual([41, 42, 43]);
});

test("ten silent seconds count as a dead connection", () => {
  sockets[0].ball(1);
  vi.advanceTimersByTime(9_000);
  sockets[0].ball(2);
  vi.advanceTimersByTime(9_000);
  expect(sockets).toHaveLength(1);
  vi.advanceTimersByTime(1_600);
  expect(sockets[0].close).toHaveBeenCalled();
  expect(since(sockets[1])).toBe("2");
});

test("it backs off while the server is down, but never waits over 10 seconds", () => {
  for (let i = 0; i < 12; i++) {
    sockets.at(-1).onclose({ code: 1006 });
    vi.advanceTimersByTime(10_000 - 1);
    expect(sockets).toHaveLength(i + 2);
  }
});

test("it doesn't retry a match that doesn't exist", () => {
  sockets[0].onclose({ code: 4404 });
  vi.advanceTimersByTime(60_000);
  expect(sockets).toHaveLength(1);
  expect(statuses.at(-1)).toBe("not-found");
});

test("messages that aren't balls are passed on", () => {
  sockets[0].onmessage({ data: '{"type":"over_result","over":3}' });
  expect(messages).toEqual([{ type: "over_result", over: 3 }]);
  expect(received).toEqual([]);
});

test("stopping cancels everything", () => {
  sockets[0].ball(1);
  stop();
  vi.advanceTimersByTime(60_000);
  expect(sockets).toHaveLength(1);
  expect(received).toEqual([]);
});
