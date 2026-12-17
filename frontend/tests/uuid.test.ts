// Run with: npm test. Phones open the local app on plain http, where crypto.randomUUID does not exist.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { test } from "node:test";
import { newId } from "../src/uuid.ts";

const V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const insecure = { getRandomValues: (bytes: Uint8Array) => globalThis.crypto.getRandomValues(bytes) }; // no randomUUID, like http

test("without randomUUID the id is still a valid, different version 4 UUID each time", () => {
  const ids = new Set(Array.from({ length: 200 }, () => newId(insecure)));
  assert.equal(ids.size, 200);
  for (const id of ids) assert.match(id, V4);
});

test("the version and variant bits are forced even when every random byte is 0xff or 0x00", () => {
  for (const fill of [0x00, 0xff]) {
    assert.match(newId({ getRandomValues: (b) => b.fill(fill) }), V4);
  }
});

test("when randomUUID exists (https, localhost) it is used", () => {
  assert.equal(newId({ randomUUID: () => "from-browser", getRandomValues: () => { throw new Error("not used"); } }), "from-browser");
});

test("no source file uses a browser feature that only works on https (outside the one fallback)", () => {
  const banned = /crypto\.randomUUID|crypto\.subtle|navigator\.(clipboard|geolocation|serviceWorker|mediaDevices|share|bluetooth|usb)|new Notification|Notification\.requestPermission|isSecureContext/;
  for (const file of readdirSync(new URL("../src/", import.meta.url)).filter((f) => /\.tsx?$/.test(f))) {
    const lines = readFileSync(new URL(`../src/${file}`, import.meta.url), "utf8").split("\n");
    lines.forEach((line, i) => {
      if (file === "uuid.ts" && /randomUUID/.test(line)) return; // the guarded call and its comment
      assert.ok(!banned.test(line), `${file}:${i + 1} uses an https-only browser feature: ${line.trim()}`);
    });
  }
});
