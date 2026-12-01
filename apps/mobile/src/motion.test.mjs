import assert from "node:assert/strict";
import { test } from "node:test";
import { MOTION, motionFor } from "./motion.ts";

test("springs are critically damped by default: no bounce on press or sheets", () => {
  for (const spring of Object.values(MOTION.spring)) {
    const ratio = spring.damping / (2 * Math.sqrt(spring.stiffness * spring.mass));
    assert.ok(ratio >= 0.99, `damping ratio ${ratio.toFixed(2)} would bounce`);
  }
});

test("with Reduce Motion on, nothing scales, slides or pulses", () => {
  const still = motionFor(true);
  assert.equal(still.pressScale, 1);
  assert.equal(still.sheet, "fade");
  assert.equal(still.pulse, false);
});

test("with Reduce Motion off: press scale 0.97, sheets slide, live dot pulses", () => {
  const moving = motionFor(false);
  assert.equal(moving.pressScale, 0.97);
  assert.equal(moving.sheet, "slide");
  assert.equal(moving.pulse, true);
});
