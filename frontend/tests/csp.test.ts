// Run with: npm test
// One source of truth: the policy the build puts in index.html must equal customHttp.yml minus frame-ancestors.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { addSecurityMeta, headerPolicy, metaPolicy, securityPolicyInPage } from "../csp.ts";

const YAML_PATH = new URL("../../customHttp.yml", import.meta.url);
const YAML = readFileSync(YAML_PATH, "utf8");
const INDEX = readFileSync(new URL("../index.html", import.meta.url), "utf8");

const directives = (policy: string) => policy.split(";").map((d) => d.trim().replace(/\s+/g, " ")).filter(Boolean);

test("the meta policy is customHttp.yml's policy, directive by directive, minus frame-ancestors", () => {
  const header = directives(headerPolicy(YAML));
  const meta = directives(metaPolicy(headerPolicy(YAML)));
  assert.ok(header.some((d) => d.startsWith("frame-ancestors ")), "customHttp.yml should still have frame-ancestors");
  assert.deepEqual(meta, header.filter((d) => !d.startsWith("frame-ancestors ")));
  assert.ok(meta.includes("default-src 'none'") && meta.includes("script-src 'self'"));
});

test("the plugin puts the CSP and no-referrer metas into the real index.html, before every link and script", () => {
  const plugin = securityPolicyInPage(YAML_PATH.pathname);
  assert.equal(plugin.apply, "build"); // never the dev server
  const html = plugin.transformIndexHtml(INDEX);

  const csp = html.match(/<meta http-equiv="Content-Security-Policy" content="([^"]*)" \/>/);
  assert.ok(csp, "no CSP meta in the built page");
  assert.deepEqual(directives(csp[1]), directives(headerPolicy(YAML)).filter((d) => !d.startsWith("frame-ancestors ")));
  assert.equal(html.match(/http-equiv="Content-Security-Policy"/g)?.length, 1);

  const referrer = html.indexOf('<meta name="referrer" content="no-referrer" />');
  assert.ok(referrer > 0, "no referrer meta in the built page");
  const lastTag = Math.max(csp.index!, referrer);
  assert.ok(html.indexOf("<meta charset") < csp.index!, "charset must stay first");
  for (const later of ["<link", "<script"]) assert.ok(html.indexOf(later) > lastTag, `${later} comes before the policy`);
});

test("the build stops if customHttp.yml has no CSP or index.html has no charset meta", () => {
  assert.throws(() => addSecurityMeta(INDEX, "applications: []\n"), /no Content-Security-Policy/);
  assert.throws(() => addSecurityMeta("<html><head></head></html>", YAML), /no <meta charset/);
});

test("a policy that would break out of the meta tag is refused", () => {
  assert.throws(() => metaPolicy(`default-src 'self'; img-src "x"`), /cannot go in a <meta> tag/);
});
