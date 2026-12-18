// Run with: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import type { Run, Stop } from "../src/api.ts";
import {
  MAX_WINDOWS, buildTown, deliverAllOf, loadHouse, oneAtATime, rememberWindows, requestHouse, ridePosition, runHouses, scaleCounts,
  totalsByKind, type WindowMemory,
} from "../src/town.ts";

const stop = (id: string, request: string, shelter: string, qty: number, status: Stop["status"], delivered_qty = 0): Stop =>
  ({ stop_id: id, load_id: "ld_a", request_id: request, shelter_name: shelter, area: "Kankarbagh", qty, delivered_qty, status });
const run = (stops: Stop[], extra: Partial<Run> = {}): Run => ({
  load_id: "ld_a", item: "blanket", size_label: "double", size: 20, delivered: 0, assigned: 0, unassigned: 0, returned: 0,
  status: "IN_TRANSIT", created_at: "", point_name: "Maidan Blanket Corner", stops, ...extra,
} as Run);
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);

test("one window is one blanket up to 40", () => {
  const town = buildTown([requestHouse("r", "Lantern House", { delivered: 8, reserved: 12, open: 20 })]);
  assert.equal(town.houses[0].windows.length, 40);
  assert.equal(town.perWindow, null);
  assert.deepEqual(town.houses[0].windows.filter((w) => w === "done").length, 8);
});

test("above 40 the windows are drawn in proportion, never more than 40, and no part disappears", () => {
  for (const counts of [[41], [500, 1], [300, 120, 80], [1, 1, 1, 497], [250, 250], [13, 17, 29, 3, 1, 100]]) {
    const scaled = scaleCounts(counts);
    assert.equal(sum(scaled), Math.min(MAX_WINDOWS, sum(counts)), String(counts));
    counts.forEach((c, i) => assert.ok(c === 0 ? scaled[i] === 0 : scaled[i] >= 1, `${counts}: part ${i}`));
  }
  assert.deepEqual(scaleCounts([300, 100]), [30, 10]);
  assert.deepEqual(scaleCounts([0, 5, 0]), [0, 5, 0]);
});

test("above 40 the key says how many blankets one window is, and keeps the real numbers", () => {
  const houses = [requestHouse("r", "Lantern House", { delivered: 120, reserved: 0, open: 80 })];
  const town = buildTown(houses);
  assert.equal(town.perWindow, 5);
  assert.equal(sum(town.houses.map((h) => h.windows.length)), 40);
  assert.deepEqual(totalsByKind(houses), [{ kind: "done", count: 120 }, { kind: "need", count: 80 }]);
});

test("My run: one house per shelter, offered and delivered windows, and the point for not assigned and returned", () => {
  const houses = runHouses(run([
    stop("a", "rq_l", "Lantern House", 8, "DELIVERED", 5), stop("b", "rq_a", "Asha Night Shelter", 12, "PROPOSED"),
    stop("c", "rq_x", "Gone", 4, "CANCELLED"),
  ], { unassigned: 3, returned: 2 }));
  assert.deepEqual(houses.map((h) => [h.name, h.type, h.parts.map((p) => `${p.kind}:${p.count}`)]), [
    ["Lantern House", "shelter", ["done:5"]], ["Asha Night Shelter", "shelter", ["offer:12"]],
    ["Maidan Blanket Corner", "point", ["free:3", "back:2"]],
  ]);
});

test("loads and requests map to the right kinds", () => {
  assert.deepEqual(totalsByKind([loadHouse("l", "x", { delivered: 1, assigned: 2, unassigned: 3, returned: 4 })]).map((p) => p.kind),
    ["done", "way", "free", "back"]);
  assert.deepEqual(totalsByKind([requestHouse("r", "x", { delivered: 0, reserved: 2, open: 3 })]).map((p) => p.kind), ["way", "need"]);
});

test("a window lights up once when its blankets are delivered, and a refresh never replays it", () => {
  const before = buildTown(runHouses(run([stop("a", "rq_l", "Lantern House", 8, "CONFIRMED"), stop("b", "rq_a", "Asha", 12, "CONFIRMED")]))).houses;
  let memory: WindowMemory = rememberWindows(null, before);
  assert.equal(memory.lit.size, 0, "nothing animates on the first drawing");
  const after = buildTown(runHouses(run([stop("a", "rq_l", "Lantern House", 8, "DELIVERED", 8), stop("b", "rq_a", "Asha", 12, "CONFIRMED")]))).houses;
  memory = rememberWindows(memory, after);
  assert.equal(memory.lit.size, 8);
  const again = rememberWindows(memory, after);
  assert.equal(again.lit.size, 8, "the class stays, so the browser does not start the animation again");
  assert.equal(again.split, false);
});

test("a new house next to old ones is a split (the route changed); the first drawing is not", () => {
  const one = buildTown(runHouses(run([stop("a", "rq_l", "Lantern House", 20, "CONFIRMED")]))).houses;
  const two = buildTown(runHouses(run([stop("a", "rq_l", "Lantern House", 8, "CONFIRMED"), stop("b", "rq_a", "Asha", 12, "PROPOSED")]))).houses;
  assert.equal(rememberWindows(null, two).split, false);
  const memory = rememberWindows(rememberWindows(null, one), two);
  assert.equal(memory.split, true);
  assert.equal(rememberWindows(memory, two).split, false);
});

test("the rickshaw starts at the point and moves one step per delivered stop", () => {
  assert.equal(ridePosition(run([stop("a", "r", "L", 20, "CONFIRMED")], { status: "CLAIMED" })), 2);
  const first = ridePosition(run([stop("a", "r", "L", 8, "CONFIRMED"), stop("b", "s", "A", 12, "CONFIRMED")]));
  const second = ridePosition(run([stop("a", "r", "L", 8, "DELIVERED", 8), stop("b", "s", "A", 12, "CONFIRMED")]));
  assert.ok(first < second && second < ridePosition(run([], { status: "CLOSED" })));
});

test("the one-tap delivery sends exactly the number shown on the button", () => {
  const shown = stop("a", "rq_l", "Lantern House", 8, "CONFIRMED");
  assert.deepEqual(deliverAllOf(shown), { stopId: "a", qty: 8 });
});

test("a double tap runs the action once", async () => {
  const once = oneAtATime();
  let calls = 0;
  let finish: () => void = () => undefined;
  const slow = () => new Promise<void>((resolve) => { calls++; finish = resolve; });
  const first = once(slow);
  const second = once(slow); // the second tap, before the first answer
  assert.equal(await second, undefined);
  finish();
  await first;
  assert.equal(calls, 1);
  await once(async () => { calls++; }); // after the answer, the next tap works again
  assert.equal(calls, 2);
});
