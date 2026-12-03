import assert from "node:assert/strict";
import { test } from "node:test";
import { CHECK_IN_EVERY_MS, askBusyConsent, checkInDue } from "./busyNow.ts";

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
