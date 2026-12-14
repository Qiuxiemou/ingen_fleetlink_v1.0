import { defineConfig } from "vitest/config";
export default defineConfig({
  server: {
    watch: { ignored: ["**/.recordings/**", "**/test-results/**"] },
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/v1": {
        target: process.env.FLEET_API || "http://127.0.0.1:8000",
        ws: true,
      },
    },
  },
  test: { environment: "jsdom", include: ["*.test.tsx"] },
});
