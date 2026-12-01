import assert from "node:assert/strict";
import { test } from "node:test";
import { splitThreads } from "./homeOrder.ts";

const t = (id, live) => ({ id, live });

test("live threads come first on the home, the rest go to earlier alerts, order kept", () => {
  const { live, past } = splitThreads([t("a", false), t("b", true), t("c", false), t("d", true)]);
  assert.deepEqual(live.map((x) => x.id), ["b", "d"]);
  assert.deepEqual(past.map((x) => x.id), ["a", "c"]);
});

test("no threads: both lists empty", () => {
  assert.deepEqual(splitThreads([]), { live: [], past: [] });
});
