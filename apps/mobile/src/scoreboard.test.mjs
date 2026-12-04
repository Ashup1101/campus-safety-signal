import assert from "node:assert/strict";
import { test } from "node:test";
import { CHECKING, COULD_NOT_CHECK, NOT_ALL_CLEAR, UNKNOWN, loadOf, scoreboardCells, scoreboardLabel } from "./scoreboard.ts";

const label = (level) => ({ quiet: "Quiet", elevated: "Elevated", high: "High" })[level];
const EMPTY = { high: 0, elevated: 0, top: null, live: 0, lastMinutes: null };
const cells = (tonight, load) => scoreboardCells(tonight, "Late nights", load, label);
const values = (list) => list.map((c) => [c.value, c.note]);

test("the first load maps to the same three states as a map layer", () => {
  assert.equal(loadOf("loading"), "loading");
  assert.equal(loadOf("error"), "error");
  assert.equal(loadOf("done"), "ok");
});

test("loaded and calm: Quiet, nothing live, no alerts yet", () => {
  const found = cells(EMPTY, "ok");
  assert.deepEqual(values(found), [["Quiet", "No busy streets"], ["0", "Nothing live"], ["None", "No alerts yet"]]);
  assert.equal(found[0].label, "Busiest, late nights");
  assert.doesNotMatch(scoreboardLabel(found, "ok"), /not an all-clear/);
});

test("while loading or after a failed load it never says Quiet or Nothing live", () => {
  for (const [load, note] of [["loading", CHECKING], ["error", COULD_NOT_CHECK]]) {
    const found = cells(EMPTY, load);
    assert.deepEqual(values(found), [[UNKNOWN, note], [UNKNOWN, note], [UNKNOWN, note]]);
    const spoken = scoreboardLabel(found, load);
    assert.doesNotMatch(spoken, /Quiet|Nothing live|No alerts yet|No busy streets/);
    assert.doesNotMatch(spoken, /—/); // VoiceOver hears the words, not a dash
  }
  assert.ok(scoreboardLabel(cells(EMPTY, "error"), "error").endsWith(NOT_ALL_CLEAR));
  assert.doesNotMatch(scoreboardLabel(cells(EMPTY, "loading"), "loading"), /not an all-clear/);
});

test("a live alert that arrived over the socket still shows when the first load failed", () => {
  const found = cells({ ...EMPTY, live: 1, lastMinutes: 3 }, "error");
  assert.deepEqual(values(found), [[UNKNOWN, COULD_NOT_CHECK], ["1", "Alert in progress"], ["3 min", "ago"]]);
  assert.match(scoreboardLabel(found, "error"), /Live alerts: 1, Alert in progress/);
});

test("loaded with data: the busiest street, live count and how long ago", () => {
  const busy = { ...EMPTY, top: { name: "Kirkwood Ave", level: "high", reason: "Made up" }, live: 2, lastMinutes: 125 };
  assert.deepEqual(values(cells(busy, "ok")), [["High", "Kirkwood Ave"], ["2", "Alert in progress"], ["2 h", "ago"]]);
  assert.equal(cells({ ...EMPTY, lastMinutes: 3 * 1440 }, "ok")[2].value, "3 d");
});
