import { test } from "node:test";
import assert from "node:assert/strict";
import { backgroundRefresh } from "../src/refresh.ts";

const forbidden = Object.assign(new Error("Your account cannot do this."), { status: 403 });
const other = Object.assign(new Error("Something went wrong."), { status: 500 });

test("a 403 after the role changed: the profile is read again at once and no error is shown", async () => {
  const shown: unknown[] = [];
  let checks = 0;
  await backgroundRefresh(async () => { throw forbidden; }, async () => { checks++; return true; }, (e) => shown.push(e));
  assert.equal(checks, 1);
  assert.deepEqual(shown, []);
});

test("a 403 with the same role: the error is shown as now", async () => {
  const shown: unknown[] = [];
  await backgroundRefresh(async () => { throw forbidden; }, async () => false, (e) => shown.push(e));
  assert.deepEqual(shown, [forbidden]);
});

test("a 403 and the profile cannot be read: the error is shown", async () => {
  const shown: unknown[] = [];
  await backgroundRefresh(async () => { throw forbidden; }, async () => { throw other; }, (e) => shown.push(e));
  assert.deepEqual(shown, [forbidden]);
});

test("other errors are shown without reading the profile; success shows nothing", async () => {
  const shown: unknown[] = [];
  let checks = 0;
  await backgroundRefresh(async () => { throw other; }, async () => { checks++; return true; }, (e) => shown.push(e));
  await backgroundRefresh(async () => undefined, async () => { checks++; return true; }, (e) => shown.push(e));
  assert.equal(checks, 0);
  assert.deepEqual(shown, [other]);
});

test("the result says whether the refresh worked (pace.ts waits longer after false)", async () => {
  const quiet = () => undefined;
  assert.equal(await backgroundRefresh(async () => undefined, async () => true, quiet), true);
  assert.equal(await backgroundRefresh(async () => { throw other; }, async () => true, quiet), false);
  assert.equal(await backgroundRefresh(async () => { throw forbidden; }, async () => true, quiet), true);  // role changed: not an error
  assert.equal(await backgroundRefresh(async () => { throw forbidden; }, async () => false, quiet), false);
});
