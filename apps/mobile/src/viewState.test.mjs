// viewState: loading wins, then error, then empty; a skeleton holds still under Reduce Motion.
import assert from "node:assert/strict";
import { test } from "node:test";
import { motionFor } from "./motion.ts";
import { viewState } from "./viewState.ts";

test("loading is never shown as empty, and an error is never shown as empty", () => {
  assert.equal(viewState({ loading: true, error: false, empty: true }), "loading");
  assert.equal(viewState({ loading: true, error: true, empty: true }), "loading");
  assert.equal(viewState({ loading: false, error: true, empty: true }), "error");
  assert.equal(viewState({ loading: false, error: false, empty: true }), "empty");
  assert.equal(viewState({ loading: false, error: false, empty: false }), "ready");
});

test("skeletons pulse only when Reduce Motion is off", () => {
  assert.equal(motionFor(false).pulse, true);
  assert.equal(motionFor(true).pulse, false);
});
