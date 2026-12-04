// The draft legal pages: versions match the consent records and every required topic is covered.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { DRAFT_BANNER, PRIVACY, TERMS } from "./legal.ts";

test("drafts say they need legal review and carry the consent version", () => {
  assert.match(DRAFT_BANNER, /needs legal review/);
  const server = readFileSync(new URL("../../../server/demo_server/consents.py", import.meta.url), "utf8");
  for (const doc of [PRIVACY, TERMS]) assert.ok(server.includes(`"${doc.version}"`), doc.title);
});

test("the privacy draft covers data held, retention, deletion, consent and contact", () => {
  const headings = PRIVACY.sections.map((s) => s.heading.toLowerCase()).join(" | ");
  for (const topic of ["hold", "keep", "deleting", "consent", "contact"]) assert.match(headings, new RegExp(topic));
});

test("the drafts cover the v19 features: notification choices, feedback and the alert screen", () => {
  const privacy = PRIVACY.sections.flatMap((s) => s.paragraphs).join(" ");
  const terms = TERMS.sections.flatMap((s) => s.paragraphs).join(" ");
  assert.match(privacy, /notification choices/);
  assert.match(privacy, /Feedback is deleted after 90 days/);
  assert.match(terms, /full screen/);
  assert.ok(TERMS.sections.some((s) => s.heading === "Feedback"));
});

test("the drafts describe live comments: what is kept, for how long, and the rules", () => {
  const privacy = JSON.stringify(PRIVACY);
  const terms = JSON.stringify(TERMS);
  assert.match(privacy, /Comments you post under a live alert/);
  assert.match(privacy, /comments, with any reports on them, are deleted 24 hours/);
  assert.match(terms, /Comments under an alert/);
  assert.match(terms, /unverified/);
  assert.match(terms, /safe before the official all-clear/);
});

test("the drafts describe Busy now and the weather layer (v25)", () => {
  const privacy = JSON.stringify(PRIVACY);
  const terms = JSON.stringify(TERMS);
  assert.match(privacy, /Busy now/);
  assert.match(privacy, /drops the point/);
  assert.match(privacy, /10 minutes/);
  assert.match(terms, /5 or more students/);
  assert.match(terms, /never names a business/);
  assert.match(terms, /Weather on the map/);
});

test("the drafts describe Crowded here reports (v26)", () => {
  const privacy = JSON.stringify(PRIVACY);
  const terms = JSON.stringify(TERMS);
  assert.match(privacy, /Crowded here/);
  assert.match(privacy, /used once to find the place/);
  assert.match(privacy, /20 minutes/);
  assert.match(privacy, /in memory/);
  assert.match(terms, /5 or more students report it/);
  assert.match(terms, /Campus police can switch Crowded here reports off/);
  assert.match(DRAFT_BANNER, /needs legal review/);
});
