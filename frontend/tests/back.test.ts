// Run with: npm test
// Stage 7h: the phone Back gesture. The logic is plain functions; these tests need no browser.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { close, depthOf, markFor, moved, open, startWalk, type Stack } from "../src/back.ts";

const src = (name: string) => readFileSync(new URL(`../src/${name}`, import.meta.url), "utf8");
const withoutComments = (code: string) => code.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
const none: Stack = [];

test("start page step 2 opens one step, and Back closes it (step 2 to step 1)", () => {
  const stack = open(none, "choice");
  assert.deepEqual(markFor(stack), { step: "choice", depth: 1 });
  assert.deepEqual(moved(stack, 0), { stack: [], closed: ["choice"], snap: 0 });
});

test("sign-up, then confirm code: Back goes confirm to sign-up to step 2", () => {
  let stack = open(open(open(none, "choice"), "signup"), "confirm");
  assert.equal(markFor(stack).depth, 3);
  let r = moved(stack, 2);
  assert.deepEqual(r.closed, ["confirm"]);
  stack = r.stack;
  r = moved(stack, 1);
  assert.deepEqual(r.closed, ["signup"]);
  assert.deepEqual(r.stack, ["choice"]);
});

test("opening the same step twice adds nothing (no double history entry)", () => {
  assert.deepEqual(open(["apply"], "apply"), ["apply"]);
});

test("the app closing a step itself walks the history back by the same amount", () => {
  assert.deepEqual(close(["choice"], "choice"), { stack: [], back: 1 });
  assert.deepEqual(close(["edit"], "nothing-here"), { stack: ["edit"], back: 0 });
});

test("closing a lower step takes the steps above it too (the 'I have an account' link from the code screen)", () => {
  assert.deepEqual(close(["choice", "signup", "confirm"], "signup"), { stack: ["choice"], back: 2 });
});

test("the walk the app asked for ends with 'nothing to do' (no second close, no loop)", () => {
  const after = close(["choice", "signup"], "signup");
  assert.deepEqual(moved(after.stack, 1), { stack: ["choice"], closed: [], snap: 0 });
});

test("several steps closed by one big Back: all close, top first", () => {
  assert.deepEqual(moved(["a", "b", "c"], 0).closed, ["c", "b", "a"]);
});

test("Forward onto a step that is gone: the app walks back, nothing opens", () => {
  assert.deepEqual(moved([], 2), { stack: [], closed: [], snap: -2 });
  assert.deepEqual(moved(["a"], 3), { stack: ["a"], closed: [], snap: -2 });
});

test("the first screen: no step is open, and a Back at depth 0 closes nothing (the browser leaves the app as normal)", () => {
  assert.deepEqual(moved([], 0), { stack: [], closed: [], snap: 0 });
});

test("after sign-in the start steps are all closed at once, so Back from the main screen never shows the sign-in form", () => {
  const signedIn = close(["choice", "signup", "confirm"], "choice");
  assert.deepEqual(signedIn, { stack: [], back: 3 });
  assert.deepEqual(moved(signedIn.stack, 0), { stack: [], closed: [], snap: 0 });
});

test("a reload in the middle of a step walks back to the first screen", () => {
  assert.equal(startWalk({ step: "edit:r1", depth: 2 }), -2);
  assert.equal(startWalk(null), 0);
  assert.equal(startWalk({}), 0);
});

test("history data we did not write is read as the first screen", () => {
  for (const odd of [null, undefined, "x", 5, {}, { depth: "3" }, { depth: -1 }, { depth: 1.5 }]) assert.equal(depthOf(odd), 0);
  assert.equal(depthOf({ step: "x", depth: 2 }), 2);
});

test("the history mark holds only a step name and a count, never a choice, email or role", () => {
  const mark = markFor(open(open(none, "choice"), "signup"));
  assert.deepEqual(Object.keys(mark).sort(), ["depth", "step"]);
  assert.deepEqual(mark, { step: "signup", depth: 2 });
  for (const file of ["App.tsx", "useBack.ts"]) {
    const code = withoutComments(src(file));
    assert.doesNotMatch(code, /pushState\([^)]*(email|password|role|choice|profile)/i, file);
    assert.doesNotMatch(code, /(location|history)\.[a-z]*\s*=.*(email|role|choice)/i, file);
  }
});

test("back.ts has no browser calls", () => {
  const code = withoutComments(src("back.ts"));
  assert.doesNotMatch(code, /\b(window|document|history|location|localStorage|sessionStorage|navigator)\b/);
  assert.doesNotMatch(code, /^import /m);
});

test("only useBack.ts touches history.pushState and popstate", () => {
  for (const file of ["App.tsx", "api.ts", "auth.ts", "start.ts", "Volunteer.tsx", "Shelter.tsx", "Keeper.tsx", "Admin.tsx", "Apply.tsx", "ui.tsx"]) {
    assert.doesNotMatch(withoutComments(src(file)), /pushState|popstate|history\.(go|back|replaceState)/, file);
  }
  assert.match(withoutComments(src("useBack.ts")), /pushState/);
  assert.match(withoutComments(src("useBack.ts")), /popstate/);
});
