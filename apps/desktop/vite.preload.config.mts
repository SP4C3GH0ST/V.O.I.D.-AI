import { defineConfig } from "vite";

// Sandboxed preloads may only require "electron", so the preload is bundled into one CommonJS file.
export default defineConfig({
  build: {
    outDir: "dist-electron",
    emptyOutDir: false,
    minify: false,
    sourcemap: false,
    lib: {
      entry: "electron/preload.ts",
      formats: ["cjs"],
      fileName: () => "preload.js",
    },
    rollupOptions: {
      external: ["electron"],
    },
  },
});
