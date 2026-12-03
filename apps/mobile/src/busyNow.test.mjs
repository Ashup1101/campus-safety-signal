import assert from "node:assert/strict";
import { test } from "node:test";
import { BUSY_EMPTY, CHECK_IN_EVERY_MS, areaLabelPoint, askBusyConsent, busyBlocks, busySummary, checkInDue } from "./busyNow.ts";

test("only a student opening Busy now who was never asked is asked", () => {
  assert.equal(askBusyConsent("student", "not_asked", "busy"), true);
  assert.equal(askBusyConsent("student", "not_asked", "activity"), false);
  assert.equal(askBusyConsent("student", "declined", "busy"), false);
  assert.equal(askBusyConsent("student", "withdrawn", "busy"), false);
  assert.equal(askBusyConsent("student", "granted", "busy"), false);
  assert.equal(askBusyConsent("parent", "not_asked", "busy"), false);
});

test("check-ins: consent and foreground only, at most one per 3 minutes", () => {
  const t = 1_000_000;
  assert.equal(checkInDue(true, "active", null, t), true);
  assert.equal(checkInDue(false, "active", null, t), false);
  assert.equal(checkInDue(true, "background", null, t), false);
  assert.equal(checkInDue(true, "inactive", null, t), false);
  assert.equal(checkInDue(true, "active", t, t + CHECK_IN_EVERY_MS - 1), false);
  assert.equal(checkInDue(true, "active", t, t + CHECK_IN_EVERY_MS), true);
});

const feature = (id, name) => ({ id, properties: { id, name }, geometry: { coordinates: [[[-86.53, 39.1666], [-86.528, 39.1665]]] } });
const BUSY = {
  blocks: [
    { id: "kirkwood_400", name: "E Kirkwood Ave, 400 block", level: "very_busy" },
    { id: "gone_block", name: "Not on this map", level: "busy" },
  ],
  areas: [
    { id: "stadium", name: "Made-up Stadium", level: "busy", circle: { lat: 39.18, lon: -86.525, radius_m: 300 } },
    { id: "strip", name: "Made-up strip", level: "very_busy", polygon: [[39.166, -86.532], [39.167, -86.532], [39.167, -86.527], [39.166, -86.527]] },
  ],
  updated: "2026-12-05T23:00:00+00:00",
};

test("only busy blocks on this map are drawn, with their level", () => {
  const drawn = busyBlocks([feature("kirkwood_400", "a"), feature("third_100", "b")], BUSY);
  assert.deepEqual(drawn.map((d) => [d.feature.id, d.level]), [["kirkwood_400", "very_busy"]]);
  assert.deepEqual(busyBlocks([feature("kirkwood_400", "a")], null), []);
});

test("area labels sit at a circle's center or a polygon's middle", () => {
  assert.deepEqual(areaLabelPoint(BUSY.areas[0]), { latitude: 39.18, longitude: -86.525 });
  const middle = areaLabelPoint(BUSY.areas[1]);
  assert.ok(Math.abs(middle.latitude - 39.1665) < 1e-9 && Math.abs(middle.longitude + 86.5295) < 1e-9);
  assert.equal(areaLabelPoint({ id: "x", name: "x", level: "busy" }), null);
});

test("the summary names the busiest places first, in words, or says plainly that none are", () => {
  assert.equal(
    busySummary(BUSY),
    "Very busy: Made-up strip, E Kirkwood Ave, 400 block. Busy: Made-up Stadium, Not on this map.",
  );
  assert.equal(busySummary(null), BUSY_EMPTY);
  assert.equal(busySummary({ blocks: [], areas: [], updated: "" }), BUSY_EMPTY);
  assert.doesNotMatch(busySummary(BUSY) + BUSY_EMPTY, /\b(safe|unsafe|risk|danger|\d+ (people|students))/i);
});
