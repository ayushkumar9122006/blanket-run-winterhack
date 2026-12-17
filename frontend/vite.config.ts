import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `global` is needed by amazon-cognito-identity-js in `npm run dev` (the production build already works).
export default defineConfig({ plugins: [react()], define: { global: "globalThis" }, server: { port: 5173 } });
