// The pop-up opens once per alert message, newest live thread first; drills for test accounts only.
import assert from "node:assert/strict";
import { test } from "node:test";
import { popupFor } from "./popup.ts";
import { threadsOf } from "./shared/api.ts";

const NOW = Date.parse("2026-11-30T18:00:00Z");
const alert = (id, thread_id, minutesAgo, extra = {}) => ({
  id,
  source: "made_up",
  kind: "alert",
  status: "Alert",
  verification: "verified",
  text: `Made-up alert ${id}`,
  official_at: null,
  received_at: new Date(NOW - minutesAgo * 60_000).toISOString(),
  link: null,
  thread_id,
  area: [],
  ...extra,
});
const pick = (alerts, seen = [], isTest = false) =>
  popupFor(threadsOf(alerts, NOW), new Set(seen), isTest)?.latest.id ?? null;

test("newest live official thread, once per message; an update opens it again", () => {
  const alerts = [alert("a1", "t1", 30), alert("b1", "t2", 10)];
  assert.equal(pick(alerts), "b1");
  assert.equal(pick(alerts, ["b1"]), "a1");
  assert.equal(pick(alerts, ["a1", "b1"]), null);
  assert.equal(pick([...alerts, alert("b2", "t2", 1)], ["a1", "b1"]), "b2");
});

test("never for an all-clear, a quiet thread, or a reconstruction", () => {
  assert.equal(pick([alert("a1", "t1", 20), alert("a2", "t1", 5, { status: "Normal" })]), null);
  assert.equal(pick([alert("a1", "t1", 7 * 60)]), null);
  assert.equal(pick([alert("r1", "t1", 5, { verification: "reconstruction" })]), null);
});

test("drills open only for test accounts", () => {
  const drill = [alert("d1", "t1", 5, { verification: "drill" })];
  assert.equal(pick(drill, [], false), null);
  assert.equal(pick(drill, [], true), "d1");
});
