import assert from "node:assert/strict";
import { test } from "node:test";
import { OFFLINE_AFTER_MS, SESSION_ENDED_NOTE, afterClose, connectionState, reconnectDelay, sessionCheckOf } from "./connection.ts";

test("online while connected; reconnecting for the first 3 s after a drop; then offline", () => {
  assert.equal(connectionState({ connected: true, lostAt: null, now: 10_000 }), "online");
  assert.equal(connectionState({ connected: false, lostAt: 10_000, now: 11_000 }), "reconnecting");
  assert.equal(connectionState({ connected: false, lostAt: 10_000, now: 10_000 + OFFLINE_AFTER_MS }), "offline");
  assert.equal(connectionState({ connected: false, lostAt: null, now: 5 }), "reconnecting"); // first connect
});

test("backoff doubles from 1 s and never waits more than 15 s", () => {
  assert.deepEqual([0, 1, 2, 3, 4, 5, 9].map(reconnectDelay), [1000, 2000, 4000, 8000, 15000, 15000, 15000]);
});

test("only 401 or 403 from the session check means the sign-in ended", () => {
  assert.equal(sessionCheckOf(401), "ended");
  assert.equal(sessionCheckOf(403), "ended");
  assert.equal(sessionCheckOf(200), "ok");
  for (const status of [null, 0, 404, 429, 500, 502, 503]) assert.equal(sessionCheckOf(status), "unknown", String(status));
});

test("a refused socket checks the sign-in; only an ended one signs out instead of retrying", () => {
  assert.equal(afterClose(true), "retry"); // an open socket dropped: the sign-in worked a moment ago
  assert.equal(afterClose(false), "check"); // never opened: refused, or no network?
  assert.equal(afterClose(false, "ended"), "sign_out");
  assert.equal(afterClose(false, "unknown"), "retry"); // server down or no network: keep trying
  assert.equal(afterClose(false, "ok"), "retry");
  assert.equal(afterClose(true, "ended"), "retry");
});

test("the sign-in screen says why in plain words", () => {
  assert.match(SESSION_ENDED_NOTE, /signed out/);
  assert.match(SESSION_ENDED_NOTE, /Sign in again/);
  assert.doesNotMatch(SESSION_ENDED_NOTE, /40[13]|token|session/i);
});
