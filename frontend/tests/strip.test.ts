// Run with: npm test
import assert from "node:assert/strict";
import { test } from "node:test";
import type { Stop } from "../src/api.ts";
import { rememberBands, runBands, type BandMemory } from "../src/strip.ts";

const WORDS = { delivered: "Delivered", moving: "On the way", offered: "Offered", notAssigned: "Not assigned", returned: "Returned" };
const stop = (id: string, shelter: string, qty: number, status: Stop["status"], delivered_qty = 0): Stop =>
  ({ stop_id: id, load_id: "ld_a", request_id: `rq_${id}`, shelter_name: shelter, area: "Kankarbagh", qty, delivered_qty, status });
const bands = (stops: Stop[], unassigned = 0, returned = 0) => runBands({ stops, unassigned, returned }, WORDS);

test("one band per stop, parts that are 0 are left out, delivered stops count delivered_qty", () => {
  const b = bands([stop("a", "Lantern House", 8, "DELIVERED", 5), stop("b", "Asha Night Shelter", 12, "PROPOSED"), stop("c", "X", 4, "CANCELLED")], 3);
  assert.deepEqual(b.map((x) => [x.key, x.kind, x.value]), [["a", "done", 5], ["b", "offered", 12], ["open", "open", 3]]);
  assert.equal(b[0].label, "Lantern House: Delivered");
});

test("the split from 20 into 8 and 12 animates once, and a refresh never replays it", () => {
  let memory: BandMemory = rememberBands(null, bands([stop("a", "Lantern House", 20, "CONFIRMED")]));
  assert.equal(memory.entered.size, 0, "nothing animates on the first drawing");
  memory = rememberBands(memory, bands([stop("a", "Lantern House", 8, "CONFIRMED"), stop("b", "Asha Night Shelter", 12, "PROPOSED")]));
  assert.deepEqual([...memory.entered], ["b"]);
  const again = rememberBands(memory, bands([stop("a", "Lantern House", 8, "CONFIRMED"), stop("b", "Asha Night Shelter", 12, "CONFIRMED")]));
  assert.deepEqual([...again.entered], ["b"], "the class stays, so the browser does not start the animation again");
  assert.equal(again.filled.size, 0);
});

test("a band fills once when its delivery is saved", () => {
  let memory = rememberBands(null, bands([stop("a", "Lantern House", 8, "CONFIRMED")]));
  memory = rememberBands(memory, bands([stop("a", "Lantern House", 8, "DELIVERED", 8)]));
  assert.deepEqual([...memory.filled], ["a"]);
  const fresh = rememberBands(null, bands([stop("a", "Lantern House", 8, "DELIVERED", 8)]));
  assert.equal(fresh.filled.size, 0, "an already delivered stop does not fill again after a page reload");
});
