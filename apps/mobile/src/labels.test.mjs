// Map labels never pile up: close "High" labels share one; far ones each keep theirs. Made-up points.
import assert from "node:assert/strict";
import { test } from "node:test";
import { thinLabels } from "./labels.ts";

const at = (id, latitude, longitude) => ({ id, latitude, longitude });

test("labels closer than one pill width plus a gap share one", () => {
  const kept = thinLabels([at("a", 39.1666, -86.5300), at("b", 39.1674, -86.5290)]); // about 125 m apart
  assert.deepEqual(kept.map((p) => p.id), ["a"]);
});

test("close labels share one, far labels stay", () => {
  const kept = thinLabels([at("kirkwood_400", 39.1666, -86.5300), at("kirkwood_500", 39.1666, -86.5295), at("tenth_100", 39.1720, -86.5200)]);
  assert.deepEqual(kept.map((p) => p.id), ["kirkwood_400", "tenth_100"]); // 43 m apart -> one label
});

test("order is stable whatever the input order", () => {
  const points = [at("b", 39.1, -86.5), at("a", 39.1, -86.5003), at("c", 39.2, -86.5)];
  assert.deepEqual(thinLabels(points).map((p) => p.id), ["a", "c"]);
  assert.deepEqual(thinLabels([...points].reverse()).map((p) => p.id), ["a", "c"]);
});

test("nothing to label stays empty", () => {
  assert.deepEqual(thinLabels([]), []);
});
