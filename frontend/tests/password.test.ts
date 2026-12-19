import { test } from "node:test";
import assert from "node:assert/strict";
import { HIDDEN, passwordView } from "../src/password.ts";
import { setLang, t } from "../src/text.ts";

test("the password is hidden by default", () => {
  const view = passwordView(HIDDEN);
  assert.equal(view.type, "password");
  assert.equal(view.pressed, false);
  setLang("en");
  assert.equal(t(view.labelKey), "Show password");
});

test("a click shows it, a second click hides it again", () => {
  let shown = HIDDEN;
  shown = !shown; // first click, as the button does
  assert.deepEqual(passwordView(shown), { type: "text", pressed: true, labelKey: "auth.hidePassword" });
  setLang("en");
  assert.equal(t(passwordView(shown).labelKey), "Hide password");
  shown = !shown; // second click
  assert.deepEqual(passwordView(shown), { type: "password", pressed: false, labelKey: "auth.showPassword" });
});

test("the button's label is in Hindi on the Hindi screen", () => {
  setLang("hi");
  assert.equal(t(passwordView(HIDDEN).labelKey), "पासवर्ड दिखाएँ");
  assert.equal(t(passwordView(true).labelKey), "पासवर्ड छिपाएँ");
  setLang("en");
});
