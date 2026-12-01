import assert from "node:assert/strict";
import { test } from "node:test";
import { cardStyle } from "./cardStyle.ts";

test("default and calm differ; both use the card radius and the 16 pt inset", () => {
  const plain = cardStyle("default");
  const calm = cardStyle("calm");
  assert.notEqual(plain.container, calm.container);
  for (const look of [plain, calm]) {
    assert.match(look.container, /rounded-card/);
    assert.match(look.body, /p-4/);
  }
  assert.match(calm.container, /border-border/);
});

test("live always shows the stripe and the word Live, never colour alone", () => {
  const live = cardStyle("live");
  assert.equal(live.stripe, true);
  assert.equal(live.liveWord, "Live");
  for (const variant of ["default", "calm"]) {
    assert.equal(cardStyle(variant).stripe, false);
    assert.equal(cardStyle(variant).liveWord, null);
  }
});
