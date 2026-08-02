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
          // There is deliberately NO "vendor-highlight" entry, though there was
          // one until lowlight moved behind import(). A manual chunk claims the
          // listed packages *and their dependencies*, and highlight.js is
          // CommonJS: the walk swallowed rollup's shared `\0commonjsHelpers.js`
          // into vendor-highlight. markdown-it-task-lists in the entry needs
          // that same five-line interop helper, so the entry statically
          // imported vendor-highlight for it — dragging 67 kB of grammars onto
          // the boot path and into index.html's modulepreloads, which is
          // exactly what deferring lowlight was meant to prevent. Left
          // unassigned, highlight.js and lowlight land in the lazy
          // lowlight-code-block chunk that is their only importer, and the
          // helper lands in the entry where it is 200 bytes.
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.js"],
  },
});
