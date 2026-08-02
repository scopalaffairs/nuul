import { defineConfig } from "vite";

export default defineConfig({
  server: {
    host: "0.0.0.0",
    port: 5173,
    allowedHosts: ["scopallab", "scopallab.taild07e2d.ts.net"],
    watch: {
      usePolling: true, // Für Docker-Container wichtig
    },
    hmr: {
      port: 5173,
    },
    // Proxy API requests to backend
    proxy: {
      '/api': {
        target: 'http://api:8000',
        changeOrigin: true,
        secure: false,
      },
    },
  },
  build: {
    outDir: "dist",
    rollupOptions: {
      input: {
        main: "./index.html",
      },
      output: {
        manualChunks: {
          "vendor-tiptap": ["@tiptap/core", "@tiptap/starter-kit"],
          "vendor-d3": ["d3"],
          "vendor-katex": ["katex"],
          // Named only so the build output is readable: this is the chunk
          // focus-writer.js reaches through import(), and it is the only
          // static importer of vendor-katex. Without a name rollup emits it
          // as "index-<hash>.js" (the package's entry filename), which tells
          // a reader nothing about why 262 kB of katex is in the graph.
          "vendor-mathematics": ["@tiptap/extension-mathematics"],
          "vendor-highlight": ["highlight.js", "lowlight"],
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.js"],
  },
});
