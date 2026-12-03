// Shared card logic used by the web and iPhone apps (api.ts is identical in both). Node's built-in
// runner loads the TypeScript file directly (type stripping, Node 24). Made-up alerts and streets.
import assert from "node:assert/strict";
import { test } from "node:test";
import { createHmac } from "node:crypto";
import { activeWindows, allowedTags, BAND_WORDS, bandResultText, okResultText, hmacSha256Hex, reachedHomeOnEventNight, signBand, THREAD_GAP_MS, areaSketch, bandOf, metersBetween, areaStreets, canOpenConsole, checkInText, daysLabel, hasTonight, pointText, threadsOf, tonightMethod, weatherWords, commentThread, minutesAgo, commentOutcome } from "./api.ts";

const NOW = Date.parse("2026-11-01T06:00:00Z");
const at = (minutesAgo) => new Date(NOW - minutesAgo * 60_000).toISOString();

function alert(id, thread, minutesAgo, extra = {}) {
  return {
    id,
    thread_id: thread,
    source: "feed",
    kind: "web_page",
    status: "Severe",
    verification: "official",
    text: `Made-up ${id}.`,
    official_at: at(minutesAgo),
    received_at: at(minutesAgo),
    link: null,
    area: [],
    ...extra,
  };
}

test("alerts group into one card per thread, newest card first, oldest update first", () => {
  const threads = threadsOf(
    [alert("b2", "B", 5), alert("a1", "A", 30), alert("b1", "B", 20), alert("a2", "A", 25)],
    NOW,
  );
  assert.deepEqual(
    threads.map((t) => [t.id, t.alerts.map((a) => a.id)]),
    [
      ["B", ["b1", "b2"]],
      ["A", ["a1", "a2"]],
    ],
  );
  assert.equal(threads[0].latest.id, "b2");
});

test("the source's all-clear closes the card; tone comes from the first alert", () => {
  const drill = { verification: "drill", kind: "drill", source: "drill" };
  const [thread] = threadsOf(
    [alert("d1", "D", 10, drill), alert("d2", "D", 2, { ...drill, status: "Normal" })],
    NOW,
  );
  assert.equal(thread.closed, true);
  assert.equal(thread.live, false);
  assert.equal(thread.tone, "drill");
  const [live] = threadsOf([alert("x", "X", 1, { closed: false })], NOW);
  assert.equal(live.closed, false);
  assert.equal(live.live, true);
  const [byFlag] = threadsOf([alert("y", "Y", 1, { closed: true })], NOW);
  assert.equal(byFlag.closed, true);
});

test("a thread quiet for longer than the gap is no longer live, and never called closed", () => {
  const gapMinutes = THREAD_GAP_MS / 60_000;
  const [quiet] = threadsOf([alert("q", "Q", gapMinutes + 1)], NOW);
  const [recent] = threadsOf([alert("r", "R", gapMinutes - 1)], NOW);
  assert.deepEqual([quiet.live, quiet.closed], [false, false]);
  assert.equal(recent.live, true);
});

test("alerts without a thread stand alone; areas are merged and sorted", () => {
  const threads = threadsOf(
    [
      alert("solo", undefined, 3),
      alert("k1", "K", 9, { area: ["seg_b"] }),
      alert("k2", "K", 8, { area: ["seg_a", "seg_b"] }),
    ],
    NOW,
  );
  assert.deepEqual(threads.map((t) => t.id), ["solo", "K"]);
  assert.deepEqual(threads[1].area, ["seg_a", "seg_b"]);
});

const FEATURES = [
  {
    type: "Feature",
    id: "kirk",
    properties: { id: "kirk", name: "E Kirkwood Ave, 400 block (Grant to Dunn)", levels: {} },
    geometry: { type: "MultiLineString", coordinates: [[[-86.53, 39.166], [-86.529, 39.166]]] },
  },
  {
    type: "Feature",
    id: "third",
    properties: { id: "third", name: "E 3rd St, Indiana Ave to Eagleson Ave", levels: {} },
    geometry: { type: "MultiLineString", coordinates: [[[-86.527, 39.163], [-86.52, 39.163]]] },
  },
];

test("the sketch draws every street, the alert's streets last, inside the box", () => {
  const paths = areaSketch(FEATURES, ["kirk"], 240, 120);
  assert.deepEqual(paths.map((p) => [p.id, p.inArea]), [
    ["third", false],
    ["kirk", true],
  ]);
  for (const p of paths) {
    for (const [x, y] of p.d.replace(/^M/, "").split(/[LM ]+/).filter(Boolean).map((pt) => pt.split(",").map(Number))) {
      assert.ok(x >= 0 && x <= 240 && y >= 0 && y <= 120, `${x},${y} outside the box`);
    }
  }
  assert.deepEqual(areaSketch(FEATURES, [], 240, 120), []);
  assert.deepEqual(areaSketch(FEATURES, ["unknown"], 240, 120), []);
  assert.deepEqual(areaStreets(FEATURES, ["kirk", "third"]), ["E Kirkwood Ave", "E 3rd St"]);
});

test("check-in text says only what the student chose", () => {
  assert.equal(checkInText({ state: "safe", place: null }), "I'm safe");
  assert.equal(checkInText({ state: "sheltering", place: "the library" }), "Sheltering at the library");
});

test("a dot says what, when and how precisely it is placed", () => {
  assert.equal(pointText({ category: "theft", day: "2026-11-03", precision: "block" }), "Theft, Nov 3, 2026: somewhere on this block");
  assert.equal(pointText({ category: "traffic incident", day: "2026-01-31", precision: "segment" }), "Traffic incident, Jan 31, 2026: somewhere on this street stretch");
  assert.equal(pointText({ category: "", day: "2025-12-01", precision: "address" }), "Incident, Dec 1, 2025: at this address");
  assert.deepEqual([30, 90, 365].map(daysLabel), ["30 days", "90 days", "1 year"]);
});

test("the sketch keeps to streets near the alert's area", () => {
  const far = {
    type: "Feature",
    id: "far",
    properties: { id: "far", name: "N Far Rd, 9000 block (A to B)", levels: {} },
    geometry: { type: "MultiLineString", coordinates: [[[-86.4, 39.3], [-86.39, 39.3]]] },
  };
  assert.deepEqual(areaSketch([...FEATURES, far], ["kirk"], 240, 120).map((p) => p.id), ["third", "kirk"]);
});

test("Tonight shows only when the server sent it, and names its method", () => {
  const seg = (levels) => ({ type: "Feature", id: "s", properties: { id: "s", name: "S", levels }, geometry: { type: "MultiLineString", coordinates: [] } });
  const none = { features: [seg({ late_night: { level: "quiet", reason: "x" } })] };
  assert.equal(hasTonight(none), false);
  assert.equal(tonightMethod(none), null);
  const rule = { features: [seg({ tonight: { level: "high", reason: "Expected much busier than usual (city calls for service, simple rule)" } })] };
  assert.equal(hasTonight(rule), true);
  assert.equal(tonightMethod(rule), "Simple rule");
  const model = { features: [seg({ tonight: { level: "quiet", reason: "About a usual night here (city calls for service, forecast model)" } })] };
  assert.equal(tonightMethod(model), "Forecast model");
});

test("only the console role opens the console", () => {
  assert.deepEqual(["console", "parent", "student"].map(canOpenConsole), [true, false, false]);
});

test("band: inside the home radius, nearby within twice it or on campus, else away", () => {
  const home = { lat: 39.0, lon: -86.0, radius_m: 200 }; // far from campus
  const north = (m) => ({ lat: 39.0 + m / 111_195, lon: -86.0 });
  assert.ok(Math.abs(metersBetween(home, north(200)) - 200) < 0.5);
  assert.equal(bandOf(north(199), home), "inside");
  assert.equal(bandOf(north(201), home), "nearby");
  assert.equal(bandOf(north(399), home), "nearby");
  assert.equal(bandOf(north(401), home), "away");
  assert.equal(bandOf({ lat: 39.1702, lon: -86.5164 }, home), "nearby"); // on campus
  assert.equal(BAND_WORDS.away, "away from home and campus");
});

test("HMAC-SHA256 matches Node's crypto, including the band signature the server checks", () => {
  const secret = "0f".repeat(32);
  for (const message of ["", "abc", "r1|nearby|2026-11-26T23:00:00+00:00", "x".repeat(200)]) {
    const expected = createHmac("sha256", Buffer.from(secret, "hex")).update(message).digest("hex");
    assert.equal(hmacSha256Hex(secret, message), expected);
  }
  const at = "2026-11-26T23:00:00+00:00";
  const expected = createHmac("sha256", Buffer.from(secret, "hex")).update(`r1|inside|${at}`).digest("hex");
  assert.equal(signBand(secret, "r1", "inside", at), expected);
});

test("arrived home only inside the home area on an event night", () => {
  const home = { lat: 39.0, lon: -86.0, radius_m: 200 };
  assert.equal(reachedHomeOnEventNight(home, home, ["late_night", "event_night"]), true);
  assert.equal(reachedHomeOnEventNight(home, home, ["late_night"]), false);
  assert.equal(reachedHomeOnEventNight({ lat: 39.01, lon: -86.0 }, home, ["event_night"]), false);
  assert.equal(reachedHomeOnEventNight(home, null, ["event_night"]), false);
});

test("heads-up windows add Tonight during late night when a forecast covers today", () => {
  const withTonight = { features: [{ properties: { levels: { tonight: { level: "high", reason: "x" } } } }] };
  const without = { features: [{ properties: { levels: {} } }] };
  assert.deepEqual(activeWindows(["late_night", "event_night"], withTonight), ["late_night", "event_night", "tonight"]);
  assert.deepEqual(activeWindows(["late_night"], without), ["late_night"]);
  assert.deepEqual(activeWindows([], withTonight), []);
});

test("parent check-in words never say away without a verified answer", () => {
  const now = Date.parse("2026-11-26T23:05:00Z");
  assert.equal(
    bandResultText("Sam", { state: "answered", band: "nearby", answered_at: "2026-11-26T23:00:00Z" }, now),
    "Sam is near home or on campus (5 min ago).",
  );
  for (const state of ["unverified", "declined", "unreachable"]) {
    assert.doesNotMatch(bandResultText("Sam", { state, band: "away" }, now), /away/);
  }
  assert.equal(bandResultText("Sam", { state: "unreachable" }), "Couldn't reach Sam's phone.");
  assert.equal(okResultText("Sam", "no_answer"), "No answer yet from Sam.");
  assert.equal(okResultText("Sam", "call_me"), "Sam asked you to call.");
});

test("note tags follow IU: safety tags while live, reopened only after the all-clear", () => {
  const settings = { tags: ["Police on scene", "Crowd gathering", "Area reopened"], safety_tags: ["Police on scene"], after_all_clear_tags: ["Area reopened"], text_limit: 140 };
  assert.deepEqual(allowedTags(settings, true, false), ["Police on scene"]);
  assert.deepEqual(allowedTags(settings, false, false), ["Police on scene", "Crowd gathering"]);
  assert.deepEqual(allowedTags(settings, false, true), settings.tags);
});

const wx = (status, extra = {}) => ({
  id: status,
  source: "fema_ipaws",
  kind: "ipaws",
  status,
  verification: "official",
  text: "Made-up warning.",
  official_at: "2026-04-02T19:05:00+00:00",
  received_at: `2026-04-02T19:${status === "Extreme" ? "05" : "50"}:00+00:00`,
  link: null,
  thread_id: "w",
  area: [],
  event: "Tornado Warning",
  sender_name: "NWS Indianapolis IN",
  expires_at: "2026-04-02T19:45:00+00:00",
  ...extra,
});

test("weather cards say the event, the end time in campus time and who sent it", () => {
  const [thread] = threadsOf([wx("Extreme")], Date.parse("2026-04-02T19:10:00Z"));
  assert.deepEqual(weatherWords(thread, "America/Indiana/Indianapolis"), {
    title: "Tornado Warning",
    until: "Until 3:45 PM",
    from: "From NWS Indianapolis IN via FEMA IPAWS",
    ended: null,
  });
  assert.equal(thread.live, true);
});

test("an expired or cancelled warning closes its card, even after a reload", () => {
  const expired = threadsOf([wx("Extreme"), wx("Expired")])[0];
  assert.equal(expired.closed, true);
  assert.equal(weatherWords(expired, "America/Indiana/Indianapolis").ended, "Expired");
  const cancelled = threadsOf([wx("Extreme"), wx("Cancel", { event: null })])[0];
  assert.equal(cancelled.closed, true);
  assert.equal(weatherWords(cancelled, "America/Indiana/Indianapolis").ended, "Cancelled");
});

test("other alerts have no weather words", () => {
  const [thread] = threadsOf([wx("Severe", { event: undefined, kind: "web_page" })]);
  assert.equal(weatherWords(thread, "UTC"), null);
});

test("live comment messages name their thread; other messages do not", () => {
  assert.equal(commentThread({ type: "comment", comment: { thread_id: "t1" } }), "t1");
  assert.equal(commentThread({ type: "comment_hidden", thread_id: "t2", id: 3 }), "t2");
  assert.equal(commentThread({ type: "comments_closed", thread_id: "t3", open: false }), "t3");
  assert.equal(commentThread({ type: "notes_changed", thread_id: "t1" }), null);
});

test("comment times and outcomes read as plain words", () => {
  assert.equal(minutesAgo(0), "just now");
  assert.equal(minutesAgo(1), "1 min ago");
  assert.equal(minutesAgo(12), "12 min ago");
  assert.equal(commentOutcome(201), "Posted.");
  assert.match(commentOutcome(202), /Held for review/);
  assert.match(commentOutcome(400, "not near this area"), /near the area named in the alert/);
  assert.equal(commentOutcome(422, "Please leave out phone numbers."), "Please leave out phone numbers.");
  assert.equal(commentOutcome(500), "Could not post right now.");
});
