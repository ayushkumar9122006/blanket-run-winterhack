// Run with: npm test
// Stage 7d: "I am a..." before sign-in. The choice is only a screen choice and never goes to the server.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { CHOICES, change, linksFor, mismatchKey } from "../src/start.ts";
import { TEXT } from "../src/text.ts";

const src = (name: string) => readFileSync(new URL(`../src/${name}`, import.meta.url), "utf8");
const withoutComments = (code: string) => code.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");

test("nothing is chosen at first: step 1 comes first, and there are exactly four cards in order", () => {
  assert.deepEqual(CHOICES.map((c) => c.choice), ["volunteer", "shelter", "keeper", "admin"]);
  assert.match(src("App.tsx"), /useState<Choice \| null>\(null\)/);
  assert.doesNotMatch(src("App.tsx"), /useState<Choice \| null>\("/); // never preselected
});

test("every card has English and Hindi text", () => {
  for (const c of CHOICES) for (const key of [c.title, c.hint, c.signin]) {
    assert.ok(TEXT.en[key].length > 0 && TEXT.hi[key].length > 0, key);
  }
});

test("each choice shows the right links", () => {
  assert.deepEqual(linksFor("volunteer"), { signUp: true, applyForm: false, adminNote: false });
  assert.deepEqual(linksFor("shelter"), { signUp: false, applyForm: true, adminNote: false });
  assert.deepEqual(linksFor("keeper"), { signUp: false, applyForm: true, adminNote: false });
});

test("admin has no sign-up and no application link, only the note", () => {
  assert.deepEqual(linksFor("admin"), { signUp: false, applyForm: false, adminNote: true });
  assert.equal(TEXT.en["start.adminNote"], "Admin accounts are made by the team, not in the app.");
});

test("Change goes back to step 1 with nothing chosen", () => {
  assert.equal(change(), null);
  assert.match(src("App.tsx"), /setChoice\(change\(\)\)/);
});

test("the four cards use the planned English words, in order", () => {
  const words = CHOICES.map((c) => [TEXT.en[c.title], TEXT.en[c.hint]]);
  assert.deepEqual(words, [
    ["Volunteer", "I carry blankets to shelters"],
    ["Shelter", "We ask for blankets"],
    ["Collection point", "We store and hand out blankets"],
    ["Admin", "Team members only"],
  ]);
});

test("the application link opens the existing form and picks nothing: no card is passed to it", () => {
  const app = withoutComments(src("App.tsx"));
  assert.match(app, /links\?\.applyForm && <button[\s\S]{0,60}sessionStorage\.setItem\(WANTS_APPLY, "1"\); goTo\("signup"\)/);
});

test("the mismatch table: 4 cards x 4 real roles. Silent only on the card of the same role", () => {
  const roles = ["volunteer", "shelter", "keeper", "admin"] as const;
  for (const card of roles) for (const role of roles) {
    const expected = card === role ? null : `start.mismatch.${role}`;
    assert.equal(mismatchKey(card, role), expected, `${card} card, ${role} account`);
  }
  // a shelter account on the Collection point card and a keeper account on the Shelter card are mismatches now
  assert.equal(mismatchKey("keeper", "shelter"), "start.mismatch.shelter");
  assert.equal(mismatchKey("shelter", "keeper"), "start.mismatch.keeper");
  assert.equal(mismatchKey(null, "shelter"), null); // no choice made (local demo picker): say nothing
  assert.equal(mismatchKey("volunteer", "somethingnew"), null);
});

test("the mismatch line text", () => {
  assert.equal(TEXT.en["start.mismatch.shelter"], "This is a shelter account, so we opened the shelter screen.");
  assert.equal(TEXT.en["start.mismatch.volunteer"], "This is a volunteer account, so we opened the volunteer screen.");
  assert.equal(TEXT.en["start.mismatch.keeper"], "This is a collection point account, so we opened the collection point screen.");
  assert.equal(TEXT.en["start.mismatch.admin"], "This is an admin account, so we opened the admin screen.");
  for (const role of ["volunteer", "shelter", "keeper", "admin"]) assert.ok(TEXT.hi[`start.mismatch.${role}` as keyof typeof TEXT.hi].length > 10);
});

test("the choice logic never calls the network, storage, history or the address", () => {
  const touched: string[] = [];
  const spy = (name: string) => new Proxy(function () {}, {
    apply: () => { touched.push(name); },
    get: (_t, prop) => { touched.push(`${name}.${String(prop)}`); return () => touched.push(`${name}.${String(prop)}()`); },
    set: () => { touched.push(`${name} set`); return true; },
  });
  const names = ["fetch", "XMLHttpRequest", "localStorage", "sessionStorage", "history", "location", "document", "navigator"];
  const saved = new Map(names.map((n) => [n, Object.getOwnPropertyDescriptor(globalThis, n)]));
  for (const n of names) Object.defineProperty(globalThis, n, { value: spy(n), configurable: true, writable: true });
  try {
    for (const choice of ["volunteer", "shelter", "keeper", "admin"] as const) {
      linksFor(choice);
      for (const role of ["volunteer", "shelter", "keeper", "admin"]) mismatchKey(choice, role);
    }
    change();
  } finally {
    for (const [n, d] of saved) { if (d) Object.defineProperty(globalThis, n, d); else delete (globalThis as Record<string, unknown>)[n]; }
  }
  assert.deepEqual(touched, []);
});

test("in the source, the choice never reaches a request, a header, storage or the address", () => {
  // The two new files make no browser calls at all.
  const forbidden = /\b(fetch|XMLHttpRequest|sendBeacon|localStorage|sessionStorage|indexedDB|cookie|location|history|URLSearchParams|headers?)\b/;
  for (const file of ["start.ts", "ChooseRole.tsx"]) assert.doesNotMatch(withoutComments(src(file)), forbidden, file);
  // The files that talk to the server never import them.
  for (const file of ["api.ts", "auth.ts", "idempotency.ts", "refresh.ts", "mock.ts"]) {
    assert.doesNotMatch(src(file), /from "\.\/(start|ChooseRole)"/, file);
  }
  // In App.tsx, the choice is never an argument of a server or sign-in call, and never on a storage line.
  const app = withoutComments(src("App.tsx"));
  assert.doesNotMatch(app, /\b(signIn|signUp|confirm|resendCode|getMe|setLanguage|signOut)\([^)]*\b(choice|chosen)\b/);
  for (const line of app.split("\n")) {
    if (/(sessionStorage|localStorage|history\.|location\.)/.test(line)) assert.doesNotMatch(line, /\b(choice|chosen)\b/, line);
  }
  // The one flag that stays in sessionStorage is the old application-link flag, with the constant "1" and no role.
  assert.deepEqual([...app.matchAll(/sessionStorage\.setItem\(([^)]*)\)/g)].map((m) => m[1]), ['WANTS_APPLY, "1"']);
});
