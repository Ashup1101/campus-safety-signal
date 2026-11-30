// Turning alerts on and off on this phone, with fake phone services. Made-up push address.
import assert from "node:assert/strict";
import { test } from "node:test";
import { NOTES, turnOff, turnOn } from "./pushFlow.ts";

function fakes(over = {}) {
  const log = [];
  const state = { stored: null };
  const steps = {
    consent: async (granted) => log.push(`consent:${granted}`),
    permission: async () => ({ granted: true }),
    address: async () => "ExponentPushToken[made-up]",
    register: async (a) => (log.push(`register:${a}`), { ok: true, status: 201 }),
    unregister: async (a) => log.push(`unregister:${a}`),
    stored: async () => state.stored,
    remember: async (a) => { state.stored = a; },
    forget: async () => { state.stored = null; },
    ...over,
  };
  return { steps, log, state };
}

test("on: consent, permission, address, register, remember", async () => {
  const { steps, log, state } = fakes();
  assert.deepEqual(await turnOn(steps), { on: true, note: NOTES.on });
  assert.deepEqual(log, ["consent:true", "register:ExponentPushToken[made-up]"]);
  assert.equal(state.stored, "ExponentPushToken[made-up]");
});

test("each refusal explains itself and keeps nothing", async () => {
  const cases = [
    [{ permission: async () => ({ granted: false }) }, NOTES.denied],
    [{ address: async () => { throw new Error("simulator"); } }, NOTES.noAddress],
    [{ register: async () => ({ ok: false, status: 409 }) }, NOTES.tooMany],
    [{ register: async () => ({ ok: false, status: 500 }) }, NOTES.failed],
  ];
  for (const [over, note] of cases) {
    const { steps, state } = fakes(over);
    assert.deepEqual(await turnOn(steps), { on: false, note });
    assert.equal(state.stored, null);
  }
});

test("off forgets the address; withdraw also withdraws consent; errors never block", async () => {
  const { steps, log, state } = fakes({ unregister: async () => { throw new Error("offline"); } });
  state.stored = "ExponentPushToken[made-up]";
  await turnOff(steps, true);
  assert.equal(state.stored, null);
  assert.deepEqual(log, ["consent:false"]);
  const quiet = fakes();
  await turnOff(quiet.steps, false);
  assert.deepEqual(quiet.log, []);
});
