import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the API is proxied so the browser sees one origin: Django's session
// cookie and CSRF protection work unchanged. `vite preview` uses the same proxy. The
// end-to-end tests point it at their test server with API_TARGET.
// Vite runs this file in Node; declared here rather than adding @types/node for one line.
declare const process: { env: Record<string, string | undefined> };

const proxy = {
  "/api": { target: process.env.API_TARGET || "http://127.0.0.1:8000", changeOrigin: false },
};

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy },
  preview: { proxy },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    restoreMocks: true,
  },
});
