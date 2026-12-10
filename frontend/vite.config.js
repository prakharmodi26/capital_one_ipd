import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const API_TARGET = process.env.VITE_API_PROXY_TARGET ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // Same-origin in the browser, so session and CSRF cookies just work.
      // changeOrigin stays false on purpose: Django's CSRF check compares the
      // Origin header (localhost:5173) with the Host header, so both must match.
      "/api": { target: API_TARGET, changeOrigin: false },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.js",
    restoreMocks: true,
    // The page tests render the whole app in jsdom; 5 s is too short on a busy machine.
    testTimeout: 30000,
  },
});
