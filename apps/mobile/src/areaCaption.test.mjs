// The area caption stays short and readable at card size. Made-up street names.
import assert from "node:assert/strict";
import { test } from "node:test";
import { areaCaption } from "./areaCaption.ts";

test("one, two and many streets", () => {
  assert.equal(areaCaption(["Kirkwood Ave"]), "Kirkwood Ave");
  assert.equal(areaCaption(["Kirkwood Ave", "Indiana Ave"]), "Kirkwood Ave and Indiana Ave");
  assert.equal(areaCaption(["Kirkwood Ave", "Indiana Ave", "Dunn St", "4th St"]), "Kirkwood Ave, Indiana Ave and 2 more");
});

test("repeats and blanks are dropped", () => {
  assert.equal(areaCaption(["Dunn St", "Dunn St", " "]), "Dunn St");
  assert.equal(areaCaption([]), "");
});
