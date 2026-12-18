// Run with: npm test  (Node's built-in test runner, no extra library)
import assert from "node:assert/strict";
import { test } from "node:test";
import type { Notice, Run, Stop } from "../src/api.ts";
import { changeText, followStop, latestChange, openOffers, routeState, secondsLeft, startQty, timeLeftText } from "../src/route.ts";

const NOW = Date.parse("2026-12-18T10:00:00Z");
const at = (seconds: number) => new Date(NOW + seconds * 1000).toISOString();
const stop = (status: Stop["status"], qty: number, expires_at?: string): Stop =>
  ({ stop_id: `st_${status}${qty}`, load_id: "ld_a", request_id: "rq_1", shelter_name: "Lantern House", area: "Kankarbagh", qty, delivered_qty: 0, status, expires_at });
const run = (extra: Partial<Run>): Run => ({
  load_id: "ld_a", item: "blanket", size_label: "double", point_name: "Maidan Blanket Corner", size: 20, delivered: 0, assigned: 20,
  unassigned: 0, returned: 0, status: "IN_TRANSIT", created_at: at(0), stops: [], ...extra,
});
const notice = (data: Record<string, unknown>): Notice => ({ notice_id: "n_1", type: "ROUTE_CHANGED", read: false, created_at: at(0), data });

test("the time left counts down and never goes below zero", () => {
  assert.equal(secondsLeft(at(872), NOW), 872);
  assert.equal(secondsLeft(at(-5), NOW), 0);
  assert.equal(secondsLeft(undefined, NOW), 0);
  assert.equal(timeLeftText(872), "14 min 32 s");
  assert.equal(timeLeftText(605), "10 min 05 s");
  assert.equal(timeLeftText(45), "45 s");
});

test("an offer stays until it is answered or its 15 minutes run out", () => {
  const offered = run({ stops: [stop("CONFIRMED", 8), stop("PROPOSED", 12, at(600))] });
  assert.equal(openOffers(offered, NOW).length, 1);
  assert.equal(routeState(offered, NOW).kind, "offers");
  assert.equal(routeState(offered, NOW + 601 * 1000).kind, "none"); // the clock ran out, even before the server says so
});

test("after the offer ran out or was refused, the volunteer chooses what to do with the items", () => {
  const nothing = run({ assigned: 8, unassigned: 12, stops: [stop("CONFIRMED", 8)] });
  assert.deepEqual(routeState(nothing, NOW), { kind: "nothing", unassigned: 12 });
  assert.equal(routeState({ ...nothing, return_requested: true }, NOW).kind, "return");
  assert.equal(routeState(run({ stops: [stop("CONFIRMED", 20)] }), NOW).kind, "none");
  assert.equal(routeState({ ...nothing, status: "CLAIMED" }, NOW).kind, "none"); // before pickup the server matches again by itself
});

test("the card says what changed in plain words", () => {
  const reduced = notice({ load_id: "ld_a", shelter_name: "Asha Night Shelter", old_needed: 20, new_needed: 8, cancelled: false });
  assert.equal(changeText(reduced), "Asha Night Shelter now needs 8, not 20.");
  assert.equal(changeText(notice({ load_id: "ld_a", shelter_name: "Asha Night Shelter", cancelled: true })), "Asha Night Shelter cancelled its request.");
  assert.equal(changeText(undefined), "");
});

test("the newest notice of this load is the one that is shown", () => {
  const newest = notice({ load_id: "ld_a", new_needed: 5 });
  const other = notice({ load_id: "ld_zzz", new_needed: 1 });
  assert.equal(latestChange([other, newest, notice({ load_id: "ld_a", new_needed: 8 })], "ld_a"), newest);
  assert.equal(latestChange([other], "ld_a"), undefined);
});

test("the delivery form shows a new quantity at once, but a normal refresh never overwrites typing", () => {
  const form = startQty(12);
  assert.equal(form.text, "12");
  const typing = { ...form, text: "7" };
  assert.equal(followStop(typing, 12), typing); // the same object back: the 5-second refresh changed nothing
  assert.deepEqual(followStop(typing, 5), { text: "5", basis: 5 }); // the stop really changed
  assert.deepEqual(followStop(followStop(typing, 5), 5), { text: "5", basis: 5 });
});

// ----- Run complete -----
import { rememberDelivery, runSummary, summaryText } from "../src/route.ts";

const done = (shelter: string, qty: number, delivered: number, status: Stop["status"] = "DELIVERED"): Stop =>
  ({ ...stop(status, qty), stop_id: `st_${shelter}`, shelter_name: shelter, delivered_qty: delivered });

test("run complete uses the last deliver answer and adds up delivered_qty only", () => {
  const last = run({ status: "CLOSED", delivered: 20, assigned: 0, stops: [done("Lantern House", 8, 8), done("Asha Night Shelter", 12, 12)] });
  const saved = rememberDelivery("u_me", last);
  const summary = runSummary(saved, "u_me", { active: null, past: [] })!;
  assert.equal(summary.total, 20);
  assert.equal(summaryText(summary), "8 to Lantern House + 12 to Asha Night Shelter");
});

test("returned items are named, and part deliveries count only what was handed over", () => {
  const last = run({ status: "IN_TRANSIT", delivered: 13, assigned: 0, unassigned: 7, return_requested: true,
    stops: [done("Lantern House", 8, 8), done("Asha Night Shelter", 12, 5), done("Riverside Warm Home", 4, 0, "CANCELLED")] });
  const saved = rememberDelivery("u_me", last);
  assert.equal(runSummary(saved, "u_me", { active: null, past: [] }), null, "not complete until the keeper confirms the return");
  const summary = runSummary(saved, "u_me", { active: null, past: [{ load_id: "ld_a", status: "CLOSED", returned: 7 }] })!;
  assert.deepEqual([summary.delivered, summary.returned, summary.total], [13, 7, 20]);
  assert.equal(summaryText(summary), "8 + 5 delivered, 7 returned");
});

test("run complete is shown only to the volunteer who did the run, and not while the run is still active", () => {
  const saved = rememberDelivery("u_me", run({ status: "CLOSED", stops: [done("Lantern House", 20, 20)] }));
  assert.equal(runSummary(saved, "u_other", { active: null, past: [] }), null);
  assert.equal(runSummary(saved, "u_me", { active: { load_id: "ld_a" }, past: [] }), null);
  assert.equal(runSummary(null, "u_me", { active: null, past: [] }), null);
});
