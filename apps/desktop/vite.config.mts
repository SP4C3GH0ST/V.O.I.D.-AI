import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

/** The editor carries its own copy of DOMPurify. The one from the package gets its security fixes first. */
const freshSanitizer: Plugin = {
  name: "fresh-sanitizer",
  enforce: "pre",
  resolveId(source, importer) {
    if (source.endsWith("/dompurify/dompurify.js") && importer?.includes("monaco-editor")) return this.resolve("dompurify", importer, { skipSelf: true });
    return null;
  },
};

export default defineConfig({
  plugins: [react(), freshSanitizer],
  // Plain scripts: a module worker is not allowed from a file on disk.
  worker: { format: "iife" },
  base: "./",
  assetsInclude: ["**/*.bin"],
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: false,
    // Loaded from local disk by Electron, so the web-oriented 500 kB warning does not apply.
    chunkSizeWarningLimit: 9000,
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
  },
});
