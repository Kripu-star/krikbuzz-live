import { expect, test } from "vitest";
import { addMessages } from "./chat.js";

const ids = (messages) => messages.map((m) => m.id);
const make = (...numbers) => numbers.map((id) => ({ id }));

test("a message that arrives twice is shown once", () => {
  // your own message comes back from the POST and also over the WebSocket
  const once = addMessages(make(1, 2), make(3));
  expect(addMessages(once, make(3))).toBe(once);
});

test("messages fetched after a reconnect slot into place", () => {
  expect(ids(addMessages(make(1, 5), make(3, 4, 5)))).toEqual([1, 3, 4, 5]);
});

test("only the newest messages are kept", () => {
  const many = addMessages([], make(...Array.from({ length: 250 }, (_, i) => i)));
  expect(many).toHaveLength(200);
  expect(many.at(-1).id).toBe(249);
});
