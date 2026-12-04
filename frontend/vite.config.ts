import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the API is proxied so the browser sees one origin: Django's session
// cookie and CSRF protection work unchanged.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: false },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    restoreMocks: true,
  },
});
