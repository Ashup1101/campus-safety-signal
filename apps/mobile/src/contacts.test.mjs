// Call buttons: 911 always first, campus numbers as tel: links, read digit by digit. Made-up campus.
import assert from "node:assert/strict";
import { test } from "node:test";
import { callButtons } from "./contacts.ts";
import { IU, withDefaults } from "./shared/campus.ts";

test("911 first, then IU's numbers as tel: links", () => {
  const buttons = callButtons(IU);
  assert.deepEqual(
    buttons.map((b) => [b.label, b.url]),
    [
      ["Call 911", "tel:911"],
      ["Call IUPD", "tel:8128554111"],
      ["Call Sexual Assault Crisis Line", "tel:8128558900"],
      ["Call Crisis and Suicide Hotline", "tel:8128555711"],
    ],
  );
  assert.equal(buttons[1].spoken, "Call IUPD, 8 1 2, 8 5 5, 4 1 1 1");
  assert.equal(buttons[1].number, "812-855-4111");
});

test("a campus listing 911 itself does not get it twice; +1 numbers keep the plus", () => {
  const buttons = callButtons({
    contacts: [
      { label: "Emergency", tel: "911", source: "https://example.test" },
      { label: "Campus police", tel: "+1 (555) 010-0199", source: "https://example.test" },
    ],
  });
  assert.deepEqual(buttons.map((b) => b.url), ["tel:911", "tel:+15550100199"]);
});

test("another campus never inherits IU's numbers; bad numbers and links are dropped", () => {
  assert.deepEqual(callButtons(withDefaults({ id: "example_state" })).map((b) => b.label), ["Call 911"]);
  const found = withDefaults({
    id: "example_state",
    contacts: [
      { label: "Campus police", tel: "555-010-0199", source: "https://example.test/contacts" },
      { label: "Bad", tel: "javascript:alert(1)", source: "https://example.test" },
      { label: "Plain http", tel: "555-010-0100", source: "http://example.test" },
    ],
  });
  assert.deepEqual(found.contacts.map((c) => c.label), ["Campus police"]);
  assert.deepEqual(withDefaults({ name: "IU, older server" }).contacts, IU.contacts);
});
