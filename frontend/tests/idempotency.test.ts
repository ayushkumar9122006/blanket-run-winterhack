// Run with: npm test  (Node's built-in test runner, no extra library)
import assert from "node:assert/strict";
import { test } from "node:test";
import { actionId, sendWithKey, type KeyBook } from "../src/idempotency.ts";

const counter = () => { let n = 0; return () => `key-${++n}`; };
const action = actionId("POST", "/loads/ld_1/claim");

async function attempt(book: KeyBook, newKey: () => string, outcome: number | "network") {
  const used: string[] = [];
  try {
    await sendWithKey(book, action, newKey, async (key) => {
      used.push(key);
      if (outcome === "network") throw new TypeError("Failed to fetch");
      return { status: outcome };
    });
  } catch { /* the failure is the point of the test */ }
  return used[0];
}

test("a network failure keeps the key for the retry", async () => {
  const book: KeyBook = new Map(), newKey = counter();
  const first = await attempt(book, newKey, "network");
  assert.equal(await attempt(book, newKey, "network"), first);
  assert.equal(await attempt(book, newKey, 200), first);
});

test("a 5xx answer keeps the key, because the change may already be saved", async () => {
  const book: KeyBook = new Map(), newKey = counter();
  const first = await attempt(book, newKey, 503);
  assert.equal(await attempt(book, newKey, 500), first);
  assert.equal(await attempt(book, newKey, 200), first);
});

for (const status of [200, 201, 400, 403, 404, 409]) {
  test(`a ${status} answer ends the action: the next try gets a new key`, async () => {
    const book: KeyBook = new Map(), newKey = counter();
    const first = await attempt(book, newKey, status);
    assert.notEqual(await attempt(book, newKey, 200), first);
  });
}

test("a different load or number is a different action with its own key", async () => {
  assert.notEqual(actionId("POST", "/loads/ld_1/claim"), actionId("POST", "/loads/ld_2/claim"));
  assert.notEqual(actionId("POST", "/stops/st_1/deliver", { qty: 5 }), actionId("POST", "/stops/st_1/deliver", { qty: 6 }));
  assert.equal(actionId("POST", "/stops/st_1/deliver", { qty: 5 }), actionId("POST", "/stops/st_1/deliver", { qty: 5 }));
});
