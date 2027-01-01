import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// API is deliberately same-origin in deployed environments. Development uses
// only the separately authenticated PlanReader API, never a public demo server.
export default defineConfig({
  plugins: [react({ jsxImportSource: "@region" })],          // words, money and sizes follow the country: see src/region.ts
  resolve: { alias: { "@region": "/src/region-jsx" } },
  server: {
    host: "127.0.0.1",
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules/three")) return "vendor-three";
          if (id.includes("node_modules/react") || id.includes("node_modules/scheduler")) return "vendor-react";
          if (id.includes("/src/catalogue")) return "vr-catalogue";
          if (
            id.includes("/src/wallGraphTopology") ||
            id.includes("/src/connectedDraftShell") ||
            id.includes("/src/roofPresentation") ||
            id.includes("/src/buildPlacement")
          ) {
            return "vr-geometry-core";
          }
          return undefined;
        },
      },
    },
  },
});
