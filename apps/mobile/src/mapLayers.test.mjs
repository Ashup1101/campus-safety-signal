import assert from "node:assert/strict";
import { test } from "node:test";
import { BACK_WORDS, LAYERS, WEATHER_CHECKING, awayFromCampus, fitWords, focusRegion, focusWords, weatherFit, WEATHER_EMPTY, WEATHER_UNKNOWN, allInView, fitRegion, inView, warningLines, weatherLabelPoint, weatherSummary } from "./mapLayers.ts";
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

test("the Weather layer says no warnings only after it checked; a failed check is never an all-clear", () => {
  assert.equal(weatherSummary([], "loading"), WEATHER_CHECKING);
  assert.equal(weatherSummary([], "error"), WEATHER_UNKNOWN);
  assert.match(WEATHER_UNKNOWN, /not an all-clear/);
  assert.doesNotMatch(WEATHER_CHECKING + WEATHER_UNKNOWN, /^No weather warnings/);
  const kept = [{ title: "Tornado Warning", until: "Until 6:45 pm" }]; // a failed refresh keeps the last list
  assert.equal(weatherSummary(kept, "error"), "Tornado Warning, until 6:45 pm.");
});

// v27: fitting the map to weather warnings. Rings are [lat, lon] pairs, like the server sends.
const square = (lat, lon, d) => [[lat, lon], [lat + d, lon], [lat + d, lon + d], [lat, lon + d]];
const CAMPUS = { latitude: 39.168, longitude: -86.523 };

test("fitRegion holds every ring and dot, with room around them", () => {
  const one = fitRegion([square(39.0, -86.4, 0.2)], [], 1.2);
  assert.ok(Math.abs(one.latitude - 39.1) < 1e-9 && Math.abs(one.longitude + 86.3) < 1e-9);
  assert.ok(Math.abs(one.latitudeDelta - 0.24) < 1e-9 && Math.abs(one.longitudeDelta - 0.24) < 1e-9);
  const two = fitRegion([square(39.0, -86.6, 0.1), square(39.3, -86.3, 0.1)], [], 1);
  assert.ok(Math.abs(two.latitudeDelta - 0.4) < 1e-9 && Math.abs(two.longitudeDelta - 0.4) < 1e-9);
  const withDot = fitRegion([square(39.0, -86.4, 0.1)], [CAMPUS], 1);
  assert.ok(withDot.latitude + withDot.latitudeDelta / 2 >= CAMPUS.latitude - 1e-9);
  assert.ok(withDot.longitude - withDot.longitudeDelta / 2 <= CAMPUS.longitude + 1e-9);
  assert.ok(inView([square(39.0, -86.4, 0.1)], withDot) && allInView([square(39.0, -86.4, 0.1)], withDot));
});

test("a tiny ring still shows its streets, and a huge one is clamped toward campus", () => {
  const tiny = fitRegion([square(39.17, -86.52, 0.0001)], [], 1.2);
  assert.ok(tiny.latitudeDelta >= 0.01 && tiny.longitudeDelta >= 0.01);
  const huge = fitRegion([square(37.0, -88.0, 4)], [], 1.2, CAMPUS);
  assert.equal(huge.latitudeDelta, 1);
  assert.equal(huge.longitudeDelta, 1);
  assert.ok(Math.abs(huge.latitude - CAMPUS.latitude) < 1e-9 && Math.abs(huge.longitude - CAMPUS.longitude) < 1e-9);
  const farAway = fitRegion([square(30.0, -80.0, 3)], [], 1.2, CAMPUS); // campus is outside: nearest edge
  assert.ok(Math.abs(farAway.latitude - 33.0) < 1e-9 && Math.abs(farAway.longitude + 80.0) < 1e-9);
});

test("no rings and no dots: nothing to fit; inView needs an overlap, allInView every ring", () => {
  assert.equal(fitRegion([], [], 1.2), null);
  assert.equal(fitRegion([[]], [], 1.2), null);
  const view = { latitude: 39.168, longitude: -86.523, latitudeDelta: 0.016, longitudeDelta: 0.016 };
  assert.equal(inView([square(39.0, -86.4, 0.1)], view), false);
  assert.equal(inView([square(39.16, -86.53, 0.05)], view), true); // overlaps an edge
  assert.equal(allInView([square(39.16, -86.53, 0.05)], view), false);
  assert.equal(allInView([square(39.165, -86.525, 0.002)], view), true);
  assert.equal(inView([], view), false);
  assert.equal(allInView([], view), true);
});

test("a weather label sits at the top middle of its ring, never in the middle on the dot", () => {
  const top = weatherLabelPoint(square(39.0, -86.4, 0.2));
  assert.ok(Math.abs(top.latitude - 39.2) < 1e-9 && Math.abs(top.longitude + 86.3) < 1e-9);
  assert.equal(weatherLabelPoint([]), null);
});

test("Weather fits the warnings in force plus the dot, and stays put when none or all show", () => {
  const home = { ...CAMPUS, latitudeDelta: 0.016, longitudeDelta: 0.016 };
  const far = [{ thread_id: "a", polygons: [square(38.9, -86.3, 0.1)] }];
  const target = weatherFit(far, home, [CAMPUS], CAMPUS);
  assert.ok(target && allInView(far[0].polygons, target) && target.latitude + target.latitudeDelta / 2 >= CAMPUS.latitude);
  assert.equal(weatherFit([], home, [CAMPUS], CAMPUS), null);
  assert.equal(weatherFit([{ thread_id: "b", polygons: [] }], home, [], CAMPUS), null);
  assert.equal(weatherFit([{ thread_id: "c", polygons: [square(39.165, -86.525, 0.002)] }], home, [], CAMPUS), null);
});

// The top of the map holds the warning's label and "Back to campus" (about 60 of its 280 pt), so a
// Weather fit keeps the top quarter of the view clear above the highest ring.
const OFF_CAMPUS = [[39.1, -86.44], [39.09, -86.36], [39.03, -86.37], [39.04, -86.46], [39.1, -86.44]]; // the made-up replay
const roomAbove = (rings, view) => (view.latitude + view.latitudeDelta / 2 - Math.max(...rings.flat().map(([lat]) => lat))) / view.latitudeDelta;

test("the Weather fit and one focused warning leave the top quarter for the label and Back to campus", () => {
  const home = { ...CAMPUS, latitudeDelta: 0.016, longitudeDelta: 0.016 };
  const offCampus = OFF_CAMPUS;
  const lines = [{ thread_id: "a", title: "Tornado Warning", polygons: [offCampus] }];
  const fit = weatherFit(lines, home, [], CAMPUS);
  assert.ok(roomAbove([offCampus], fit) >= 0.25, `fit leaves ${roomAbove([offCampus], fit)}`);
  assert.ok(allInView([offCampus], fit));
  const one = focusRegion(lines, "a", CAMPUS);
  assert.ok(roomAbove([offCampus], one) >= 0.25, `focus leaves ${roomAbove([offCampus], one)}`);
  assert.ok(allInView([offCampus], one));
  const plain = fitRegion([offCampus], [], 1.3, CAMPUS); // other fits keep the ring centred
  assert.ok(Math.abs(roomAbove([offCampus], plain) - 0.5 + 0.5 / 1.3) < 1e-9);
});

test("a dot too far from the warnings to fit with them is left out, so the warning never shrinks to a speck", () => {
  const home = { ...CAMPUS, latitudeDelta: 0.016, longitudeDelta: 0.016 };
  const lines = [{ thread_id: "a", polygons: [OFF_CAMPUS] }];
  const farPhone = { latitude: 37.33, longitude: -122.01 }; // a phone far from campus
  assert.deepEqual(weatherFit(lines, home, [farPhone], CAMPUS), weatherFit(lines, home, [], CAMPUS));
  assert.deepEqual(weatherFit(lines, home, [farPhone, CAMPUS], CAMPUS), weatherFit(lines, home, [CAMPUS], CAMPUS));
  const withCampus = weatherFit(lines, home, [CAMPUS], CAMPUS); // a dot on campus still shows
  assert.ok(withCampus.latitude + withCampus.latitudeDelta / 2 >= CAMPUS.latitude);
});

test("away from campus: the centre is off screen or the map is zoomed far out", () => {
  const home = { ...CAMPUS, latitudeDelta: 0.016, longitudeDelta: 0.016 };
  assert.equal(awayFromCampus(home, home), false);
  assert.equal(awayFromCampus({ ...home, latitudeDelta: 0.004, longitudeDelta: 0.004 }, home), false);
  assert.equal(awayFromCampus({ ...home, latitude: 39.0 }, home), true);
  assert.equal(awayFromCampus({ ...home, latitudeDelta: 0.2, longitudeDelta: 0.2 }, home), true);
  assert.equal(fitWords(1), "Map moved to show the weather warning.");
  assert.equal(fitWords(2), "Map moved to show 2 weather warnings.");
  assert.equal(BACK_WORDS, "Map back on campus.");
});

test("focusing one warning fits only its rings, and says which", () => {
  const lines = [
    { thread_id: "a", title: "Tornado Warning", polygons: [square(38.9, -86.3, 0.1)] },
    { thread_id: "b", title: "Flood Warning", polygons: [square(39.5, -86.9, 0.1)] },
  ];
  const one = focusRegion(lines, "b", CAMPUS);
  assert.ok(one && allInView(lines[1].polygons, one) && !inView(lines[0].polygons, one));
  assert.equal(focusRegion(lines, "gone", CAMPUS), null);
  assert.equal(focusWords("Flood Warning"), "Map moved to show Flood Warning.");
});
