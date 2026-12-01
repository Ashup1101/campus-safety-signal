import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { test } from "node:test";
import { toneColors } from "./alertTone.ts";

const tokens = createRequire(import.meta.url)("./shared/tokens.json");

test("label text uses the AA text shade; the border and icon keep the accent", () => {
  for (const [name, entry] of Object.entries(tokens.alert)) {
    const light = toneColors(entry, false);
    const dark = toneColors(entry, true);
    assert.equal(light.text, entry.textLight, name);
    assert.equal(dark.text, entry.textDark, name);
    assert.equal(light.accent, entry.light, name);
    assert.equal(light.soft, entry.softLight, name);
    assert.equal(dark.soft, entry.softDark, name);
  }
});
