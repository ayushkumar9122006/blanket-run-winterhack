// Run with: npm test
// Stage 7i: the start page is for any shelter. No invented building names, and the numbers say "Example".
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { TEXT } from "../src/text.ts";

const src = (name: string) => readFileSync(new URL(`../src/${name}`, import.meta.url), "utf8");
const welcome = () => src("ui.tsx").match(/export function Welcome[\s\S]*?\n}\n/)![0];

test("the start page picture names no building: the labels come from text.ts", () => {
  const code = welcome();
  assert.doesNotMatch(code, /Lantern|Asha|Riverside/);
  assert.match(code, /t\("welcome\.houseA"\)/);
  assert.match(code, /t\("welcome\.houseB"\)/);
  assert.equal(TEXT.en["welcome.houseA"], "Shelter");
  assert.equal(TEXT.en["welcome.houseB"], "Night shelter");
});

test("the two labels and the example badge have Hindi too", () => {
  for (const key of ["welcome.houseA", "welcome.houseB", "welcome.exampleKey"] as const) {
    assert.ok(TEXT.hi[key].length > 0 && TEXT.hi[key] !== TEXT.en[key], key);
  }
});

test("the start page badge is an example, not a count: 'Example: 20 delivered'", () => {
  assert.match(welcome(), /<Scene tall=\{!short\} example /);
  assert.equal(TEXT.en["welcome.exampleKey"].replace("{n}", "20"), "Example: 20 delivered");
  assert.match(TEXT.en["welcome.exampleKey"], /^Example: /);
  assert.match(TEXT.hi["welcome.exampleKey"], /^उदाहरण: .*\{n\}/);
});

test("only the start page asks for the example wording; real screens still show real numbers", () => {
  for (const file of ["Volunteer.tsx", "Shelter.tsx", "Keeper.tsx", "Admin.tsx"]) assert.doesNotMatch(src(file), /<(Scene|Key)\b[^>]*\bexample\b/, file);
});

test("the footer sentence is kept", () => {
  assert.equal(TEXT.en["app.footer"], "Prototype with simulated shelters and volunteers.");
});
