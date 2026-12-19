import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { securityPolicyInPage } from "./csp.ts";

// The built index.html carries the CSP of customHttp.yml as a <meta> tag (minus frame-ancestors, which a meta tag
// cannot carry) and a no-referrer meta. See csp.ts. The dev server gets neither: it needs inline scripts.
const HEADERS_FILE = fileURLToPath(new URL("../customHttp.yml", import.meta.url));

// `global` is needed by amazon-cognito-identity-js in `npm run dev` (the production build already works).
// The "localdev" build (scripts/local.py) always goes to dist-local, which is git-ignored, and never to dist
// (the folder Amplify publishes). The folder is fixed here so no command line option can point it at dist.
export default defineConfig(({ mode }) => ({
  plugins: [react(), securityPolicyInPage(HEADERS_FILE)],
  define: { global: "globalThis" },
  server: { port: 5173 },
  build: { outDir: mode === "localdev" ? "dist-local" : "dist" },
}));
