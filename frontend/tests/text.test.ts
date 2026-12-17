// Run with: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import { TEXT, adoptLang, errorText, setEnglishOnly, setLang, sizeName, t, timeLeftWords } from "../src/text.ts";

const places = (line: string) => [...line.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
const BACKEND_CODES = ["INVALID", "NO_IDEMPOTENCY_KEY", "NO_TOKEN", "FORBIDDEN", "SUSPENDED", "NOT_FOUND", "DUPLICATE_ORG", "WRONG_STATUS",
  "TOO_MANY_STOPS", "NOT_ENOUGH_STOCK", "NOTHING_MATCHES", "NEED_BELOW_DELIVERED", "HAS_ACTIVE_LOAD", "CONFLICT", "APPLICANT_GONE",
  "ALREADY_CLAIMED", "ACTIVE_LOAD_EXISTS", "SERVER_ERROR"];

test("every Hindi line has the same blanks as its English line, and is not empty", () => {
  for (const key of Object.keys(TEXT.en) as (keyof typeof TEXT.en)[]) {
    assert.ok(TEXT.hi[key].trim().length > 0, `empty Hindi text for ${key}`);
    assert.deepEqual(places(TEXT.hi[key]), places(TEXT.en[key]), `blanks differ for ${key}`);
  }
});

test("every error code the server can send has a Hindi sentence", () => {
  for (const code of BACKEND_CODES) assert.ok(`error.${code}` in TEXT.hi, code);
});

test("errors are shown in Hindi by code, and in English with the server's own sentence", () => {
  setEnglishOnly(false);
  setLang("en");
  assert.equal(errorText("ALREADY_CLAIMED", "Another volunteer claimed this load."), "Another volunteer claimed this load.");
  setLang("hi");
  assert.equal(errorText("ALREADY_CLAIMED", "Another volunteer claimed this load."), TEXT.hi["error.ALREADY_CLAIMED"]);
  assert.equal(errorText("SOMETHING_NEW", "x"), TEXT.hi["error.ERROR"]); // an unknown code still gets a Hindi sentence
});

test("admin and keeper screens stay in English even when Hindi is chosen", () => {
  setLang("hi");
  assert.equal(t("auth.signout"), TEXT.hi["auth.signout"]);
  setEnglishOnly(true);
  assert.equal(t("auth.signout"), "Sign out");
  assert.equal(errorText("WRONG_STATUS", "Server words."), "Server words.");
  setEnglishOnly(false);
});

test("blanks are filled, and sizes and times follow the language", () => {
  adoptLang("hi");
  assert.match(t("vol.claim", { qty: 12 }), /12/);
  assert.equal(sizeName("double"), "डबल");
  assert.equal(sizeName("XL"), "XL");
  assert.equal(timeLeftWords(872), "14 मिनट 32 सेकंड");
  setLang("en");
  assert.equal(timeLeftWords(45), "45 s");
});

test("the name Blanket Run is the same in English and Hindi", () => {
  assert.equal(TEXT.en["app.name"], "Blanket Run");
  assert.equal(TEXT.hi["app.name"], "Blanket Run");
});
