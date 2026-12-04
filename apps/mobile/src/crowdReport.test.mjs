import assert from "node:assert/strict";
import { test } from "node:test";
import { EXPLAINER, canReport, canUndo, explainerNeeded, resultFromResponse, resultWords } from "./crowdReport.ts";

test("only students on the Busy now layer report, and only while reports are on", () => {
  assert.equal(canReport("student", "busy", true), true);
  assert.equal(canReport("student", "busy", undefined), true); // a server from before v26 says nothing
  assert.equal(canReport("student", "busy", false), false);
  assert.equal(canReport("student", "activity", true), false);
  assert.equal(canReport("parent", "busy", true), false);
});

test("every server answer becomes a result with plain words", () => {
  const sent = resultFromResponse(200, { place: "Kirkwood Avenue", until: "2026-12-05T23:20:00+00:00" });
  assert.deepEqual(sent, { kind: "sent", place: "Kirkwood Avenue", until: "2026-12-05T23:20:00+00:00" });
  assert.equal(resultWords(sent), "Thanks. Kirkwood Avenue is counted for 20 minutes. It shows once 5 students say so.");
  assert.equal(resultFromResponse(409, { detail: "x" }).kind, "not_near");
  const wait = resultFromResponse(429, { detail: "You already reported. You can report again in 2 minutes." });
  assert.equal(resultWords(wait), "You already reported. You can report again in 2 minutes.");
  assert.equal(resultFromResponse(403, { detail: "Crowded reports are switched off." }).kind, "switched_off");
  assert.equal(resultFromResponse(500, {}).kind, "failed");
  for (const kind of ["not_near", "switched_off", "no_permission", "offline", "failed"]) {
    const words = resultWords({ kind });
    assert.ok(words.endsWith("."), kind);
    assert.doesNotMatch(words, /\b(safe|unsafe|risk|danger)/i);
  }
  assert.match(resultWords({ kind: "no_permission" }), /Settings/);
  assert.match(resultWords({ kind: "offline" }), /nothing was sent/);
});

test("undo only while the report still counts", () => {
  const sent = { kind: "sent", place: "x", until: "2026-12-05T23:20:00Z" };
  assert.equal(canUndo(sent, Date.parse("2026-12-05T23:19:59Z")), true);
  assert.equal(canUndo(sent, Date.parse("2026-12-05T23:20:00Z")), false);
  assert.equal(canUndo({ kind: "failed" }, 0), false);
});

test("the explainer shows once and says the location is dropped", () => {
  assert.equal(explainerNeeded(null), true);
  assert.equal(explainerNeeded("yes"), false);
  assert.match(EXPLAINER.body, /used once/);
  assert.match(EXPLAINER.body, /5 students/);
  assert.doesNotMatch(Object.values(EXPLAINER).join(" "), /\b(safe|unsafe|risk|danger)/i);
});
