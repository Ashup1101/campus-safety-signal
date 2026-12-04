// Console page helpers (web only). Node runs the TypeScript file directly. Made-up numbers.
import assert from "node:assert/strict";
import { test } from "node:test";
import { alertName, busyHeadline, busyLevelWords, commentQueueWords, crowdSwitchWords, crowdedHeadline, crowdedPlaceWords, downSources, stateWords, cadenceWords, errorWords, listState, mapNight, monthlyTotals, outcomeWords, trendZones, WEATHER_REFRESH_MS, warningBounds, warningRow, weatherHeadline, weatherStale, zoneLevels } from "./console.ts";

const forecast = (tonight) => ({
  tonight: { night: tonight, zones: [] },
  outlook: {
    nights: [{ night: "2026-10-24" }, { night: "2026-10-25" }],
    zones: [{ zonecode: "LB101", nights: [{ night: "2026-10-25", expected: 3, level: "elevated" }] }],
  },
});

test("the map shows tonight when covered, else the first forecast night", () => {
  assert.deepEqual(mapNight(forecast("2026-10-25")), { night: "2026-10-25", tonight: true });
  assert.deepEqual(mapNight(forecast(null)), { night: "2026-10-24", tonight: false });
  assert.deepEqual([...zoneLevels(forecast(null), "2026-10-25")], [["LB101", { level: "elevated", expected: 3 }]]);
  assert.equal(zoneLevels(forecast(null), "2026-10-24").size, 0);
});

test("cross-check totals sum zones per month and category, newest months first", () => {
  const rows = [
    { month: "2026-09-01", zonecode: "A", category: "theft", iu_count: 1, bpd_count: 2 },
    { month: "2026-09-01", zonecode: "B", category: "theft", iu_count: 2, bpd_count: 5 },
    { month: "2026-10-01", zonecode: "A", category: "assault", iu_count: 0, bpd_count: 1 },
    { month: "2025-01-01", zonecode: "A", category: "theft", iu_count: 9, bpd_count: 9 },
  ];
  assert.deepEqual(monthlyTotals(rows, 2), [
    { month: "2026-10-01", category: "assault", iu: 0, bpd: 1 },
    { month: "2026-09-01", category: "theft", iu: 3, bpd: 7 },
  ]);
});

test("cadence and error kinds read as plain words", () => {
  assert.equal(cadenceWords(36), "every 36 hours");
  assert.equal(cadenceWords(72), "every 3 days");
  assert.equal(cadenceWords(8760), "every year");
  assert.equal(errorWords("parse_error"), "the newest copy could not be read");
  assert.equal(errorWords("http_503"), "the site answered with error 503");
  assert.equal(errorWords(null), null);
});

test("trend zones are busiest first", () => {
  const rows = [
    { week: "w1", zonecode: "B", calls: 1, calls_last_year: 0 },
    { week: "w1", zonecode: "A", calls: 5, calls_last_year: 0 },
    { week: "w2", zonecode: "B", calls: 2, calls_last_year: 0 },
  ];
  assert.deepEqual(trendZones(rows), ["A", "B"]);
});

test("family check-in outcomes read as counts in words", () => {
  assert.equal(outcomeWords({ answered: 3, unreachable: 1 }), "3 answered, 1 phone not reached");
  assert.equal(outcomeWords({}), "none yet");
});

test("alert source rows say why in words", async () => {
  const { alertSourceWords } = await import("./console.ts");
  const row = { name: "esu_feed", kind: "cap_rss", enabled: true, test_only: false, state: "on", status: "Fresh",
    last_checked: null, last_status: null, last_changed: null, last_error: null, rejected: {} };
  assert.deepEqual(alertSourceWords(row), { kind: "CAP / RSS feed", why: null });
  assert.equal(alertSourceWords({ ...row, state: "off" }).why, "live feeds are off");
  assert.equal(alertSourceWords({ ...row, state: "off", enabled: false }).why, "turned off in the campus config");
  assert.equal(alertSourceWords({ ...row, status: "Error", last_error: "robots_blocked" }).why, "its robots.txt does not allow us");
  assert.equal(alertSourceWords({ ...row, kind: "webhook", last_error: "odd" }).why, "the last check failed");
});

test("campus look: IU first, a campus's own colors, nothing unsafe", async () => {
  const { themeCss } = await import("./campus.ts");
  const { IU, withDefaults } = await import("../shared/campus.ts");
  assert.equal(withDefaults(null), IU);
  const older = withDefaults({ id: "iu_bloomington", name: "x", short_name: "IU Bloomington", institution: "IU", console_title: "IUPD demo console" });
  assert.deepEqual(older.theme, IU.theme);
  assert.deepEqual(older.map, IU.map);
  const esu = withDefaults({ ...IU, institution: "Example State", theme: { primary: "#1f4e79", primary_dark: "#8fb8de" } });
  assert.equal(esu.institution, "Example State");
  assert.match(themeCss(esu.theme), /--primary:#1f4e79;.*prefers-color-scheme: dark.*--primary:#8fb8de;/);
  assert.equal(themeCss({ primary: "red;}body{display:none", primary_dark: "#000000" }), "");
  const hostile = withDefaults({ ...IU, theme: { primary: "url(x)", primary_dark: "#000000" }, resources: [{ label: "x", url: "javascript:alert(1)" }] });
  assert.deepEqual(hostile.theme, IU.theme);
  assert.deepEqual(hostile.resources, IU.resources);
});

test("campus map: MapLibre order, IU unchanged", async () => {
  const { mapBounds, mapCenter } = await import("./campus.ts");
  const { IU } = await import("../shared/campus.ts");
  assert.deepEqual(mapCenter(IU), [-86.5245, 39.1678]);
  assert.deepEqual(mapBounds(IU), [-86.548, 39.15, -86.495, 39.188]);
  const esu = { ...IU, map: { ...IU.map, center: [41.5, -90.5], view: [[41.45, -90.6], [41.55, -90.4]] } };
  assert.deepEqual(mapCenter(esu), [-90.5, 41.5]);
  assert.deepEqual(mapBounds(esu), [-90.6, 41.45, -90.4, 41.55]);
});

test("campus police name for headings", async () => {
  const { policeName } = await import("./campus.ts");
  const { IU } = await import("../shared/campus.ts");
  assert.equal(policeName(IU), "IUPD");
  assert.equal(policeName({ ...IU, console_title: "Example State demo console", institution: "Example State" }), "Example State");
  assert.equal(policeName({ ...IU, console_title: "console", institution: "ESU" }), "ESU");
});

test("a list that has not answered yet is loading, never empty", () => {
  assert.equal(listState(false, 0), "loading");
  assert.equal(listState(true, 0), "empty");
  assert.equal(listState(true, 3), "ready");
});

test("the latency board names a weather warning and how it ended; other alerts keep their label", () => {
  assert.equal(alertName({ event: "Tornado Warning", status: "Extreme" }, "Official alert"), "Tornado Warning");
  assert.equal(alertName({ event: "Tornado Warning", status: "Expired" }, "Official alert"), "Tornado Warning · Expired");
  assert.equal(alertName({ event: "Flash Flood Warning", status: "Cancel" }, "Official alert"), "Flash Flood Warning · Cancelled");
  assert.equal(alertName({ event: null, status: "Severe" }, "Official alert"), "Official alert");
  assert.equal(alertName({ status: "Severe" }, "Drill"), "Drill");
});

const source = (name, status, extra = {}) => ({ name, kind: "ipaws", enabled: true, test_only: false, state: "on", status, since: null, last_checked: null, last_status: null, last_changed: null, last_error: null, rejected: {}, ...extra });

test("the overview banner lists only Down sources, with since and the reason in words", () => {
  const rows = [
    source("iu_rave_feed", "Down", { since: "2026-12-01T02:42:00Z", last_error: "fetch" }),
    source("fema_ipaws", "Late", { since: "2026-12-01T02:50:00Z" }),
    source("esu_hook", "Fresh"),
  ];
  assert.deepEqual(downSources(rows), [{ name: "iu_rave_feed", since: "2026-12-01T02:42:00Z", why: "could not reach it" }]);
  assert.deepEqual(downSources(null), []);
  assert.deepEqual(downSources([source("a", "Fresh"), source("b", "Off")]), []);
});

test("state words say since when for Late, Down and Error; Fresh and Off stand alone", () => {
  assert.match(stateWords({ status: "Down", since: "2026-12-01T02:42:00Z" }), /^Down since [A-Z][a-z]{2} \d{1,2}, \d{1,2}:42 (AM|PM)$/);
  assert.match(stateWords({ status: "Late", since: "2026-12-01T02:50:00Z" }), /^Late since /);
  assert.equal(stateWords({ status: "Fresh", since: "2026-12-01T02:50:00Z" }), "Fresh");
  assert.equal(stateWords({ status: "Off", since: null }), "Off");
  assert.equal(stateWords({ status: "Error", since: null }), "Error");
});

test("the comment queue says why, when and the role only", () => {
  assert.equal(
    commentQueueWords({ state: "held", minutes_ago: 3, role: "student", open: true }),
    "Held: alarming words. Posted 3 min ago by a student nearby (not shown).",
  );
  assert.equal(
    commentQueueWords({ state: "hidden", minutes_ago: 0, role: "student", open: false }),
    "Hidden: reports or a moderator. Posted just now by a student nearby (not shown). Comments are closed on this alert.",
  );
});

test("busy now in words: levels only, never a number under 5", () => {
  assert.equal(busyLevelWords("busy"), "Busy");
  assert.equal(busyLevelWords("very_busy"), "Very busy");
  assert.equal(busyLevelWords(null), "Fewer than 5 sharing");
  assert.equal(busyHeadline({ blocks: [], areas: [] }), "No place has 5 or more students sharing right now.");
  const one = { id: "a", name: "Made-up strip", level: "busy" };
  assert.equal(busyHeadline({ blocks: [], areas: [one] }), "1 place is busy now.");
  assert.equal(busyHeadline({ blocks: [one], areas: [one] }), "2 places are busy now.");
});

test("crowded reports in the console: place names and the switch state in words, no counts of people", () => {
  assert.equal(crowdedHeadline([]), "No place has 5 or more students saying it's crowded.");
  const strip = { id: "strip", name: "Made-up strip", kind: "area" };
  const block = { id: "third_100", name: "", kind: "block" };
  assert.equal(crowdedHeadline([strip]), "Students say 1 place is crowded.");
  assert.equal(crowdedHeadline([strip, block]), "Students say 2 places are crowded.");
  assert.equal(crowdedPlaceWords(strip), "Made-up strip (area)");
  assert.equal(crowdedPlaceWords(block), "third_100 (street block)");
  assert.equal(crowdSwitchWords({ reports_enabled: true, reports_configured: true }), "Crowded here reports are on.");
  assert.equal(
    crowdSwitchWords({ reports_enabled: false, reports_configured: true }),
    "Crowded here reports are off. Students can't report, and no place shows as crowded.",
  );
  assert.equal(
    crowdSwitchWords({ reports_enabled: false, reports_configured: false }),
    "Crowded here reports are off in the campus config, so they can't be turned on here.",
  );
  assert.equal(crowdSwitchWords({}), "This server doesn't have Crowded here reports.");
});

test("console weather: honest headline per state, Live or Drill rows, bounds for the map (v27)", () => {
  const ring = [[39.0, -86.6], [39.2, -86.6], [39.2, -86.4], [39.0, -86.4]];
  const live = { thread_id: "a", event: "Tornado Warning", source: "fema_ipaws", sender_name: "NWS Made-up", expires_at: "2026-12-05T23:30:00+00:00", polygons: [ring], test: false };
  const drill = { ...live, thread_id: "b", test: true, polygons: [[[38.0, -87.0], [38.1, -87.0], [38.1, -86.9]]] };
  assert.equal(weatherHeadline(null, "loading"), "Checking for weather warnings…");
  assert.equal(weatherHeadline(null, "error"), "Couldn't check for weather warnings, so this is not an all-clear.");
  assert.equal(weatherHeadline([], "ok"), "No weather warnings in force for this area.");
  assert.equal(weatherHeadline([live], "ok"), "1 weather warning in force.");
  assert.equal(weatherHeadline([live, drill], "error"), "2 weather warnings in force.");
  const row = warningRow(live, () => "6:30 PM");
  assert.deepEqual(row, { label: "Live", title: "Tornado Warning", until: "Until 6:30 PM", from: "NWS Made-up (FEMA IPAWS)" });
  assert.equal(warningRow(drill, () => "6:30 PM").label, "Drill");
  assert.equal(warningRow({ ...live, sender_name: null }, () => "x").from, "FEMA IPAWS");
  assert.deepEqual(warningBounds([live, drill]), [[-87.0, 38.0], [-86.4, 39.2]]);
  assert.equal(warningBounds([{ ...live, polygons: [] }]), null);
  assert.doesNotMatch(weatherHeadline([], "ok") + weatherHeadline(null, "error"), /\bsafe\b|risk/i);
});

test("console weather: a failed refresh keeps the list and says when it was last checked", () => {
  const clock = () => "6:30 PM";
  assert.equal(weatherStale("ok", Date.parse("2026-12-05T23:30:00Z"), clock), "");
  assert.equal(weatherStale("loading", null, clock), "");
  assert.equal(weatherStale("error", null, clock), "");
  assert.equal(weatherStale("error", Date.parse("2026-12-05T23:30:00Z"), clock), "Couldn't refresh. This list is from 6:30 PM.");
  assert.equal(WEATHER_REFRESH_MS, 60_000);
});
