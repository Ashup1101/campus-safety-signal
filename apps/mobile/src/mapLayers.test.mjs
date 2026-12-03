import assert from "node:assert/strict";
import { test } from "node:test";
import { LAYERS, WEATHER_EMPTY, warningLines, weatherSummary } from "./mapLayers.ts";
import { campusTime } from "./shared/api.ts";

const clock = (iso) => campusTime(iso, "America/Indiana/Indianapolis");

test("three layers in switch order, each with a spoken hint and no safety words", () => {
  assert.deepEqual(LAYERS.map((l) => l.label), ["Activity", "Busy now", "Weather"]);
  for (const { hint } of LAYERS) {
    assert.ok(hint.length > 10);
    assert.doesNotMatch(hint, /\b(safe|unsafe|risk|risky|danger)/i);
  }
});

const NOW = Date.parse("2026-12-05T23:00:00Z");
const WARNINGS = [
  { thread_id: "t1", event: "Tornado Warning", sender_name: "NWS Made-up", expires_at: "2026-12-05T23:45:00+00:00", polygons: [[[39.1, -86.6], [39.2, -86.6], [39.2, -86.5]]], test: false },
  { thread_id: "t2", event: "Severe Thunderstorm Warning", sender_name: null, expires_at: "2026-12-06T00:30:00+00:00", polygons: [], test: true },
  { thread_id: "t3", event: "Flash Flood Warning", sender_name: null, expires_at: "2026-12-05T22:59:00+00:00", polygons: [], test: false },
];

test("weather lines: in force only, end time in campus time, drills say so", () => {
  const lines = warningLines(WARNINGS, clock, NOW);
  assert.deepEqual(lines.map((l) => [l.title, l.until, l.test]), [
    ["Tornado Warning", "Until 6:45 PM", false],
    ["Severe Thunderstorm Warning (drill)", "Until 7:30 PM", true],
  ]);
  assert.equal(lines[0].polygons.length, 1);
});

test("weather summary: every warning in words, or the plain empty line", () => {
  const lines = warningLines(WARNINGS, clock, NOW);
  assert.equal(weatherSummary(lines), "Tornado Warning, until 6:45 pm. Severe Thunderstorm Warning (drill), until 7:30 pm.");
  assert.equal(weatherSummary([]), WEATHER_EMPTY);
});
