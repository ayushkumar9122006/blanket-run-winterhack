import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `global` is needed by amazon-cognito-identity-js in `npm run dev` (the production build already works).
// The "localdev" build (scripts/local.py) always goes to dist-local, which is git-ignored, and never to dist
// (the folder Amplify publishes). The folder is fixed here so no command line option can point it at dist.
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  define: { global: "globalThis" },
  server: { port: 5173 },
  build: { outDir: mode === "localdev" ? "dist-local" : "dist" },
}));
