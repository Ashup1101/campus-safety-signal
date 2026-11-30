// "What to do" is fixed, sourced text: every topic has steps and an official https source.
import assert from "node:assert/strict";
import { test } from "node:test";
import { FIRST_STEP, GUIDANCE } from "./shared/guidance.ts";

test("starts with 911 and covers the six situations", () => {
  assert.equal(FIRST_STEP, "Call 911 if anyone is in danger.");
  assert.deepEqual(
    GUIDANCE.map((t) => t.id),
    ["gunshots", "tornado", "shelter", "fight", "break-in", "medical"],
  );
});

test("every topic has short, non-empty steps and an https source", () => {
  const ids = new Set();
  for (const topic of GUIDANCE) {
    assert.ok(!ids.has(topic.id), topic.id);
    ids.add(topic.id);
    assert.ok(topic.title.trim() && topic.steps.length >= 3, topic.id);
    for (const step of topic.steps) assert.ok(step.trim() && step.length <= 100, step);
    assert.match(topic.source.url, /^https:\/\/[^\s]+$/);
    assert.ok(topic.source.label.trim(), topic.id);
  }
});

test("gunshots follow Run, Hide, Fight in that order", () => {
  const steps = GUIDANCE.find((t) => t.id === "gunshots").steps.join(" ");
  assert.ok(steps.indexOf("Run") < steps.indexOf("Hide") && steps.indexOf("Hide") < steps.indexOf("Fight"));
});
