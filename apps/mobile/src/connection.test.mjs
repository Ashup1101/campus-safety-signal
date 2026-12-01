import assert from "node:assert/strict";
import { test } from "node:test";
import { OFFLINE_AFTER_MS, connectionState, reconnectDelay } from "./connection.ts";

test("online while connected; reconnecting for the first 3 s after a drop; then offline", () => {
  assert.equal(connectionState({ connected: true, lostAt: null, now: 10_000 }), "online");
  assert.equal(connectionState({ connected: false, lostAt: 10_000, now: 11_000 }), "reconnecting");
  assert.equal(connectionState({ connected: false, lostAt: 10_000, now: 10_000 + OFFLINE_AFTER_MS }), "offline");
  assert.equal(connectionState({ connected: false, lostAt: null, now: 5 }), "reconnecting"); // first connect
});

test("backoff doubles from 1 s and never waits more than 15 s", () => {
  assert.deepEqual([0, 1, 2, 3, 4, 5, 9].map(reconnectDelay), [1000, 2000, 4000, 8000, 15000, 15000, 15000]);
});
