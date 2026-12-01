// Notification choices: five kinds, plain words, a second tap only to turn emergency alerts off.
import assert from "node:assert/strict";
import { test } from "node:test";
import { ALL_ON, choices, needsConfirm, prefsFrom } from "./notificationChoices.ts";

test("five kinds in order, each with a title and a plain description", () => {
  const list = choices("Example State");
  assert.deepEqual(list.map((c) => c.kind), ["emergency", "weather", "drill", "notes", "briefings"]);
  for (const c of list) assert.ok(c.title.trim() && c.detail.trim(), c.kind);
  assert.match(list[0].detail, /Example State/);
  assert.match(list.find((c) => c.kind === "notes").detail, /never sent as a push/);
});

test("only turning emergency alerts off asks first", () => {
  assert.equal(needsConfirm("emergency", false), true);
  assert.equal(needsConfirm("emergency", true), false);
  for (const kind of ["weather", "drill", "notes", "briefings"]) assert.equal(needsConfirm(kind, false), false);
});

test("server answers merge over all-on defaults", () => {
  assert.deepEqual(prefsFrom(null), ALL_ON);
  assert.deepEqual(prefsFrom({ weather: false, sports: false, drill: "no" }), { ...ALL_ON, weather: false });
});
