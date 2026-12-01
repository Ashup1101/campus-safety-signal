import assert from "node:assert/strict";
import { test } from "node:test";
import { Outbox } from "./outbox.ts";

let n = 0;
const ids = () => `id-${++n}`;

test("check-ins and Are you OK? answers wait while offline and go out once, in order", () => {
  const box = new Outbox(ids);
  const a = box.prepare({ type: "check_in", thread_id: "t", state: "safe" });
  const b = box.prepare({ type: "ok_answer", request_id: "r", answer: "ok" });
  assert.ok(a.client_id && b.client_id && a.client_id !== b.client_id);
  box.hold(a);
  box.hold(b);
  assert.deepEqual(box.drain().map((m) => m.type), ["check_in", "ok_answer"]);
  assert.deepEqual(box.drain(), []); // sent once
});

test("only answers are held; location and sharing are not replayed later", () => {
  const box = new Outbox(ids);
  for (const message of [{ type: "location", lat: 1, lon: 2 }, { type: "sharing", state: "on" }]) {
    assert.equal(box.queueable(message), false);
    assert.equal(box.prepare(message).client_id, undefined);
  }
});

test("at most 20 answers are kept; the oldest go first", () => {
  const box = new Outbox(ids);
  for (let i = 0; i < 25; i++) box.hold(box.prepare({ type: "ok_answer", request_id: `r${i}`, answer: "ok" }));
  const kept = box.drain();
  assert.equal(kept.length, 20);
  assert.equal(kept[0].request_id, "r5");
});
