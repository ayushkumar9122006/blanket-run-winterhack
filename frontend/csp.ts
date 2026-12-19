// The security policy for the built page, read from customHttp.yml (the one source of truth).
// The new AWS Amplify ignores customHttp.yml and a static single-page site there cannot set response headers,
// so the built index.html carries the policy itself, as <meta> tags. Only the production build gets them:
// `npm run dev` needs inline scripts. Node built-ins only, no new package.
import { readFileSync } from "node:fs";

// A browser ignores these directives in a <meta> CSP, so they stay only in customHttp.yml.
// frame-ancestors: framing cannot be blocked from inside the page, it needs a response header.
const HEADER_ONLY = ["frame-ancestors", "report-uri", "sandbox"];

/** The Content-Security-Policy value in customHttp.yml. Same small pattern as scripts/local.py. */
export function headerPolicy(yamlText: string): string {
  const match = yamlText.match(/- key: 'Content-Security-Policy'\s*\n\s*value: "([^"]*)"/);
  if (!match) throw new Error("customHttp.yml has no Content-Security-Policy. Restore it before building.");
  return match[1];
}

/** The policy as a <meta> tag can carry it: the header policy without the header-only directives. */
export function metaPolicy(policy: string): string {
  const kept = policy
    .split(";")
    .map((d) => d.trim())
    .filter((d) => d && !HEADER_ONLY.includes(d.split(/\s+/)[0].toLowerCase()));
  const result = kept.join("; ");
  // The value goes inside content="...", so a double quote or angle bracket would break the tag.
  if (/["<>]/.test(result)) throw new Error("The Content-Security-Policy has a character that cannot go in a <meta> tag.");
  return result;
}

const CHARSET = '<meta charset="UTF-8" />';

/** The two tags as HTML. A policy has only single quotes, so it goes inside content="..." as it is. */
export function securityMetaHtml(yamlText: string): string {
  return (
    `\n    <meta http-equiv="Content-Security-Policy" content="${metaPolicy(headerPolicy(yamlText))}" />` +
    `\n    <meta name="referrer" content="no-referrer" />`
  );
}

/** index.html with the two tags right after <meta charset>, so they come before every link and script. */
export function addSecurityMeta(html: string, yamlText: string): string {
  const at = html.indexOf(CHARSET);
  if (at < 0) throw new Error(`index.html has no ${CHARSET}. The security tags go right after it.`);
  const end = at + CHARSET.length;
  return html.slice(0, end) + securityMetaHtml(yamlText) + html.slice(end);
}

/** Vite plugin. apply "build": `npm run build` and `npm run build:local` only, never the dev server. */
export function securityPolicyInPage(yamlPath: string) {
  return {
    name: "security-policy-in-page",
    apply: "build" as const,
    transformIndexHtml: (html: string) => addSecurityMeta(html, readFileSync(yamlPath, "utf8")),
  };
}
