// Run with: npm test
// Stage 7j: how often a screen refreshes. The rules are plain code, driven here by a fake clock (no browser).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { FAST_MS, MAX_BACKOFF_MS, SLOW_MS, createPacer, nextDelay } from "../src/pace.ts";

const src = (name: string) => readFileSync(new URL(`../src/${name}`, import.meta.url), "utf8");
const withoutComments = (code: string) => code.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");

/** A fake clock and a fake page. `answers` are what each refresh returns, in order (then true). */
function rig(opts: { answers?: boolean[]; visible?: boolean } = {}) {
  let now = 0;
  const timers: { at: number; fn: () => void; id: number }[] = [];
  let ids = 0;
  const state = { visible: opts.visible ?? true, stopped: false, calls: 0, active: 0, maxActive: 0, release: null as null | (() => void) };
  const answers = [...(opts.answers ?? [])];
  const pacer = createPacer({
    run: async () => {
      state.calls++; state.active++; state.maxActive = Math.max(state.maxActive, state.active);
      if (state.release === null) await Promise.resolve();
      else await new Promise<void>((resolve) => { const r = state.release!; state.release = () => { r(); resolve(); }; });
      state.active--;
      return answers.length ? answers.shift()! : true;
    },
    visible: () => state.visible, stopped: () => state.stopped,
    setTimer: (fn, ms) => { const id = ++ids; timers.push({ at: now + ms, fn, id }); return id; },
    clearTimer: (h) => { const i = timers.findIndex((t) => t.id === h); if (i >= 0) timers.splice(i, 1); },
  });
  const flush = async () => { for (let i = 0; i < 8; i++) await Promise.resolve(); };
  const advance = async (ms: number) => {
    const end = now + ms;
    for (;;) {
      timers.sort((a, b) => a.at - b.at);
      const next = timers[0];
      if (!next || next.at > end) break;
      timers.shift(); now = next.at; next.fn(); await flush();
    }
    now = end; await flush();
  };
  return { pacer, state, advance, flush, timers };
}

test("delays: 2 s visible, 15 s hidden, errors back off to 10 s and no further", () => {
  assert.equal(nextDelay(true, 0), FAST_MS);
  assert.equal(FAST_MS, 2000); assert.equal(SLOW_MS, 15000); assert.equal(MAX_BACKOFF_MS, 10000);
  assert.deepEqual([1, 2, 3, 4, 50].map((n) => nextDelay(true, n)), [4000, 8000, 10000, 10000, 10000]);
  assert.equal(nextDelay(false, 0), 15000);
  assert.equal(nextDelay(false, 3), 15000); // hidden is never faster than 15 s
});

test("refreshes at once, then every 2 seconds while visible", async () => {
  const r = rig();
  r.pacer.start(); await r.flush();
  assert.equal(r.state.calls, 1);
  await r.advance(1999); assert.equal(r.state.calls, 1);
  await r.advance(1); assert.equal(r.state.calls, 2);
  await r.advance(6000); assert.equal(r.state.calls, 5);
});

test("hidden page: every 15 seconds; it is shown again: refresh at once, then 2 seconds", async () => {
  const r = rig({ visible: false });
  r.pacer.start(); await r.flush();
  await r.advance(14999); assert.equal(r.state.calls, 1);
  await r.advance(1); assert.equal(r.state.calls, 2);
  r.state.visible = true; r.pacer.poke(); await r.flush();
  assert.equal(r.state.calls, 3);
  await r.advance(2000); assert.equal(r.state.calls, 4);
});

test("never two refreshes at the same time, however many pokes", async () => {
  const r = rig();
  r.state.release = () => undefined; // refreshes now wait until released
  r.pacer.start(); await r.flush();
  r.pacer.poke(); r.pacer.poke(); r.pacer.poke(); await r.flush();
  assert.equal(r.state.calls, 1);
  assert.equal(r.state.maxActive, 1);
  r.state.release!(); await r.flush();
  assert.equal(r.state.maxActive, 1);
});

test("after errors the wait grows 4, 8, 10, 10 seconds; one success and it is 2 seconds again", async () => {
  const r = rig({ answers: [false, false, false, false, true] });
  r.pacer.start(); await r.flush();           // call 1 fails
  await r.advance(3999); assert.equal(r.state.calls, 1);
  await r.advance(1); assert.equal(r.state.calls, 2);   // after 4 s, fails
  await r.advance(7999); assert.equal(r.state.calls, 2);
  await r.advance(1); assert.equal(r.state.calls, 3);   // after 8 s, fails
  await r.advance(9999); assert.equal(r.state.calls, 3);
  await r.advance(1); assert.equal(r.state.calls, 4);   // after 10 s, fails
  await r.advance(10000); assert.equal(r.state.calls, 5); // 10 s again; this one works
  await r.advance(2000); assert.equal(r.state.calls, 6);  // back to 2 s
});

test("a refresh that throws counts as an error, and the pacer keeps going", async () => {
  let n = 0;
  const timers: (() => void)[] = [];
  const p = createPacer({ run: async () => { n++; throw new Error("x"); }, visible: () => true, stopped: () => false,
    setTimer: (fn) => { timers.push(fn); return timers.length; }, clearTimer: () => undefined });
  p.start(); await Promise.resolve(); await Promise.resolve(); await Promise.resolve();
  assert.equal(n, 1); assert.equal(timers.length, 1);
});

test("stop (sign-out, screen closed): nothing more is scheduled, even by a refresh still in the air", async () => {
  const r = rig();
  r.state.release = () => undefined;
  r.pacer.start(); await r.flush();
  r.pacer.stop();
  r.state.release!(); await r.flush();
  assert.equal(r.timers.length, 0);
  await r.advance(60000); assert.equal(r.state.calls, 1);
  r.pacer.poke(); await r.flush(); assert.equal(r.state.calls, 1); // stays stopped
});

test("calls stopped (account deletion): no refresh starts, and it stays stopped", async () => {
  const r = rig();
  r.pacer.start(); await r.flush();
  r.state.stopped = true;
  await r.advance(10000);
  assert.equal(r.state.calls, 1);
  r.state.stopped = false; r.pacer.poke(); await r.flush();
  assert.equal(r.state.calls, 1); // a deleted account never polls again, even if the flag is cleared
});

test("pace.ts has no browser calls; only usePace.ts adds listeners and the five screens use it", () => {
  const logic = withoutComments(src("pace.ts"));
  assert.doesNotMatch(logic, /\b(window|document|navigator|setTimeout|setInterval|addEventListener)\b/);
  assert.doesNotMatch(logic, /^import /m);
  const hook = withoutComments(src("usePace.ts"));
  for (const event of ["visibilitychange", "focus", "online"]) assert.match(hook, new RegExp(`"${event}"`));
  assert.match(hook, /callsAreStopped/);
  for (const file of ["App.tsx", "Volunteer.tsx", "Shelter.tsx", "Keeper.tsx", "Admin.tsx"]) {
    const code = withoutComments(src(file));
    assert.match(code, /usePace\(refresh\)/, file);
    assert.doesNotMatch(code, /setInterval\([^)]*refresh/, file); // no private 5-second timer left
  }
});
