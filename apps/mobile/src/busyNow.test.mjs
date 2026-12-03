import assert from "node:assert/strict";
import { test } from "node:test";
import { askBusyConsent } from "./busyNow.ts";

test("only a student opening Busy now who was never asked is asked", () => {
  assert.equal(askBusyConsent("student", "not_asked", "busy"), true);
  assert.equal(askBusyConsent("student", "not_asked", "activity"), false);
  assert.equal(askBusyConsent("student", "declined", "busy"), false);
  assert.equal(askBusyConsent("student", "withdrawn", "busy"), false);
  assert.equal(askBusyConsent("student", "granted", "busy"), false);
  assert.equal(askBusyConsent("parent", "not_asked", "busy"), false);
});
