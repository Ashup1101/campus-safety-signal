// The app's Tailwind theme reads the shared design tokens (v20): colours, type scale and radii come
// from src/shared/tokens.json, so the app and the website cannot drift apart.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { test } from "node:test";

const require = createRequire(import.meta.url);
const tokens = require("./shared/tokens.json");
const theme = require("../tailwind.config.js").theme.extend;

test("surface colours come from the brand tokens, light and dark", () => {
  const pairs = { background: "surface", foreground: "ink", card: "card", border: "border" };
  for (const [name, token] of Object.entries(pairs)) {
    assert.equal(theme.colors[name].DEFAULT, tokens.brand[token].light, name);
    assert.equal(theme.colors[name].dark, tokens.brand[token].dark, name);
  }
  assert.equal(theme.colors.muted.foreground, tokens.brand.muted.light);
  assert.equal(theme.colors.muted["foreground-dark"], tokens.brand.muted.dark);
});

test("type roles carry size, leading and weight from the tokens", () => {
  for (const [role, spec] of Object.entries(tokens.type)) {
    const [size, rest] = theme.fontSize[role];
    assert.equal(size, `${spec.size}px`, role);
    assert.equal(rest.lineHeight, `${spec.line}px`, role);
    assert.equal(rest.fontWeight, spec.weight, role);
  }
});

test("radii and named spacing come from the tokens", () => {
  assert.equal(theme.borderRadius.card, `${tokens.radius.card}px`);
  assert.equal(theme.borderRadius.field, `${tokens.radius.field}px`);
  assert.equal(theme.spacing.gutter, `${tokens.space.lg}px`);
});
