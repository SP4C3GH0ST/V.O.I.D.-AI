import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  base: "./",
  assetsInclude: ["**/*.bin"],
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: false,
    // Loaded from local disk by Electron, so the web-oriented 500 kB warning does not apply.
    chunkSizeWarningLimit: 3000,
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
  },
});
