import assert from "node:assert/strict";
import { test } from "node:test";
import { buttonStyle } from "./buttonStyle.ts";

test("four variants, each with its own ground and text", () => {
  const looks = ["primary", "secondary", "quiet", "danger"].map((variant) => buttonStyle({ variant }));
  assert.equal(new Set(looks.map((l) => l.container)).size, 4);
  assert.match(looks[0].container, /bg-primary/);
  assert.match(looks[0].text, /text-primary-foreground/);
  assert.match(looks[2].container, /border-border/);
});

test("danger never uses red: red is kept for live official alerts", () => {
  const { container, text } = buttonStyle({ variant: "danger" });
  assert.doesNotMatch(`${container} ${text}`, /red|#dc2626|alert/);
  assert.match(container, /border-primary/);
});

test("every size keeps a 44 pt touch target", () => {
  for (const size of ["sm", "md", "lg"]) {
    const { container } = buttonStyle({ size });
    const height = Number(container.match(/min-h-(\d+)/)[1]);
    assert.ok(height >= 11, `${size}: min-h-${height} is under 44 pt`);
  }
});

test("disabled and loading dim the button and stop presses", () => {
  assert.equal(buttonStyle({}).pressable, true);
  for (const state of [{ disabled: true }, { loading: true }]) {
    const look = buttonStyle(state);
    assert.match(look.container, /opacity-50/);
    assert.equal(look.pressable, false);
  }
});

test("full width stretches; the default hugs its label", () => {
  assert.match(buttonStyle({ full: true }).container, /self-stretch/);
  assert.doesNotMatch(buttonStyle({}).container, /self-stretch/);
});
