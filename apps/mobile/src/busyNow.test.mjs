import assert from "node:assert/strict";
import { test } from "node:test";
import { BUSY_CHECKING, BUSY_EMPTY, BUSY_UNKNOWN, CHECK_IN_EVERY_MS, areaLabelPoint, askBusyConsent, busyBlocks, busySummary, checkInDue, labelCap, MAX_MAP_LABELS, reportedAreasOnly, reportedBlocks, reportedLabel } from "./busyNow.ts";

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

const area = (id, level) => ({ id, name: id, level, circle: { lat: 39.17, lon: -86.52, radius_m: 100 } });
const said = (id) => ({ id, name: id, kind: "area", circle: { lat: 39.17, lon: -86.52, radius_m: 100 } });

test("at most 6 area labels: Very busy first, then Busy, then crowded-only places", () => {
  const busy = {
    blocks: [],
    areas: [area("b1", "busy"), area("v1", "very_busy"), area("b2", "busy"), area("b3", "busy"), area("v2", "very_busy"), area("b4", "busy"), area("b5", "busy")],
    reported: [said("r1"), said("r2"), said("r3")],
    updated: "2026-12-05T04:00:00Z",
  };
  assert.equal(MAX_MAP_LABELS, 6);
  assert.deepEqual([...labelCap(busy)], ["v1", "v2", "b1", "b2", "b3", "b4"]);
});

test("crowded-only places fill the labels left after the busy ones; a busy and reported place counts once", () => {
  const busy = {
    blocks: [],
    areas: [area("v1", "very_busy"), area("b1", "busy")],
    reported: [said("b1"), said("r1"), said("r2"), said("r3"), said("r4"), said("r5")],
    updated: "2026-12-05T04:00:00Z",
  };
  assert.deepEqual([...labelCap(busy)], ["v1", "b1", "r1", "r2", "r3", "r4"]);
});

test("the cap hides labels only: every place is still named in the summary", () => {
  const busy = {
    blocks: [],
    areas: [1, 2, 3, 4, 5, 6, 7].map((i) => area(`busy${i}`, "busy")),
    reported: [said("crowd1")],
    updated: "2026-12-05T04:00:00Z",
  };
  assert.equal(labelCap(busy).size, 6);
  const summary = busySummary(busy);
  for (const name of ["busy1", "busy7", "crowd1"]) assert.ok(summary.includes(name), name);
  assert.deepEqual(reportedAreasOnly(busy).map((p) => p.id), ["crowd1"]);
});

test("no busy list means no labels", () => {
  assert.equal(labelCap(null).size, 0);
});
