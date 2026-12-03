import assert from "node:assert/strict";
import { test } from "node:test";
import { LAYERS } from "./mapLayers.ts";

test("three layers in switch order, each with a spoken hint and no safety words", () => {
  assert.deepEqual(LAYERS.map((l) => l.label), ["Activity", "Busy now", "Weather"]);
  for (const { hint } of LAYERS) {
    assert.ok(hint.length > 10);
    assert.doesNotMatch(hint, /\b(safe|unsafe|risk|risky|danger)/i);
  }
});
