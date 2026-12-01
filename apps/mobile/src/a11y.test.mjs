// Screen readers: every button on the main screens says it is a button, and a button without
// visible text says what it does. A static check of the source files (no phone needed).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const FILES = [
  "screens/StudentHome.tsx",
  "screens/ParentHome.tsx",
  "screens/Settings.tsx",
  "components/AlertCard.tsx",
  // v19: the alert pop-up, call buttons, What to do and feedback.
  "components/AlertPopup.tsx",
  "components/EmergencyContacts.tsx",
  "components/WhatToDo.tsx",
  "components/Feedback.tsx",
  // v20: the shared Button.
  "components/ui/Button.tsx",
];

function pressables(source) {
  const found = [];
  for (const match of source.matchAll(/<Pressable\b/g)) {
    let i = match.index + match[0].length;
    let depth = 0;
    let quote = null;
    for (; i < source.length; i++) {
      const c = source[i];
      if (quote) {
        if (c === quote) quote = null;
      } else if ('"\'`'.includes(c)) quote = c;
      else if (c === "{") depth++;
      else if (c === "}") depth--;
      else if (c === ">" && depth === 0 && source[i - 1] !== "=") break;
    }
    const tag = source.slice(match.index, i + 1);
    const selfClosing = source[i - 1] === "/";
    const end = selfClosing ? i + 1 : source.indexOf("</Pressable>", i);
    const line = source.slice(0, match.index).split("\n").length;
    found.push({ tag, body: source.slice(i + 1, end), line });
  }
  return found;
}

for (const file of FILES) {
  test(`${file}: buttons are announced as buttons with a label`, () => {
    const source = readFileSync(new URL(file, import.meta.url), "utf8");
    const buttons = pressables(source);
    assert.ok(buttons.length > 0);
    for (const { tag, body, line } of buttons) {
      assert.match(tag, /accessibilityRole=/, `${file}:${line} has no accessibilityRole`);
      if (!body.includes("<Text")) assert.match(tag, /accessibilityLabel=/, `${file}:${line} has no text or accessibilityLabel`);
    }
  });
}

test("a live alert is announced as live", () => {
  const source = readFileSync(new URL("components/AlertCard.tsx", import.meta.url), "utf8");
  assert.match(source, /accessibilityLabel=\{`\$\{live \? "Live\. " : ""\}/);
});
