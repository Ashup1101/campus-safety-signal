import assert from "node:assert/strict";
import { test } from "node:test";
import { BUSY_CHECKING, BUSY_EMPTY, BUSY_UNKNOWN, CHECK_IN_EVERY_MS, areaLabelPoint, askBusyConsent, busyBlocks, busySummary, checkInDue, reportedAreasOnly, reportedBlocks, reportedLabel } from "./busyNow.ts";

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

test("area labels sit at the top middle of the shape, never on top of it", () => {
  const top = areaLabelPoint(BUSY.areas[0]); // 300 m north of the circle's center
  assert.ok(Math.abs(top.latitude - (39.18 + 300 / 111_320)) < 1e-9 && top.longitude === -86.525);
  const edge = areaLabelPoint(BUSY.areas[1]);
  assert.ok(Math.abs(edge.latitude - 39.167) < 1e-9 && Math.abs(edge.longitude + 86.5295) < 1e-9);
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

test("Busy now says no place is busy only after the list came back", () => {
  assert.equal(busySummary(null, "loading"), BUSY_CHECKING);
  assert.equal(busySummary(null, "error"), BUSY_UNKNOWN);
  assert.equal(busySummary({ blocks: [], areas: [], updated: "" }, "ok"), BUSY_EMPTY);
  assert.match(busySummary(BUSY, "error"), /^Very busy: Made-up strip/);
});

test("reported places are named after the busy levels, and a switched-off list says so", () => {
  const reported = [
    { id: "strip", name: "Made-up strip", kind: "area", polygon: BUSY.areas[1].polygon },
    { id: "third_100", name: "W 3rd St, 100 block", kind: "block" },
  ];
  assert.equal(
    busySummary({ ...BUSY, reported, reports_enabled: true }),
    "Very busy: Made-up strip, E Kirkwood Ave, 400 block. Busy: Made-up Stadium, Not on this map. Students say crowded: Made-up strip, W 3rd St, 100 block.",
  );
  const onlyReported = { blocks: [], areas: [], reported, reports_enabled: true, updated: "" };
  assert.equal(busySummary(onlyReported), "Students say crowded: Made-up strip, W 3rd St, 100 block.");
  const off = { blocks: [], areas: [], reported: [], reports_enabled: false, updated: "" };
  assert.equal(busySummary(off), `${BUSY_EMPTY} Crowded reports are switched off.`);
  assert.equal(reportedLabel("Made-up strip", null), "Made-up strip · Students say crowded");
  assert.equal(reportedLabel("Made-up strip", "Very busy"), "Made-up strip · Very busy · Students say crowded");
  assert.doesNotMatch(busySummary({ ...BUSY, reported }), /\b(safe|unsafe|risk|danger)/i);
});

test("reported blocks on this map are found, and a busy area is never drawn twice", () => {
  const busy = {
    ...BUSY,
    reported: [
      { id: "strip", name: "Made-up strip", kind: "area", polygon: BUSY.areas[1].polygon },
      { id: "quad", name: "Made-up quad", kind: "area", circle: { lat: 39.17, lon: -86.52, radius_m: 100 } },
      { id: "third_100", name: "W 3rd St, 100 block", kind: "block" },
    ],
  };
  assert.deepEqual(reportedBlocks([feature("kirkwood_400", "a"), feature("third_100", "b")], busy).map((f) => f.id), ["third_100"]);
  assert.deepEqual(reportedAreasOnly(busy).map((p) => p.id), ["quad"]);
  assert.deepEqual(reportedBlocks([feature("third_100", "b")], BUSY), []);
});
