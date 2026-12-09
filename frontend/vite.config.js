import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig({
  plugins: [
    VitePWA({
      // "prompt", not "autoUpdate": a knowledge base that silently swaps its
      // shell under an open editor is worse than one that asks. The toast in
      // src/utils/sw-register.js is the only path to activating a new version.
      registerType: "prompt",
      // We register by hand, so the update toast is ours to control.
      injectRegister: null,
      // site.webmanifest is hand-maintained and <link>ed from index.html.
      manifest: false,
      workbox: {
        // woff2 is in the list on purpose. The rest of katex's font formats
        // (.ttf, .woff — 800 kB between them) are not: every browser that can
        // run this app reads woff2, and precaching all three would cost more
        // than the whole rest of the shell. Without any of them the offline
        // build still renders formulas, but with fallback metrics — working
        // badly and silently, which is the worst of the options.
        globPatterns: ["**/*.{js,css,html,svg,png,ico,webmanifest,woff2}"],

        // mermaid is ~6 MB across ~80 chunks (one per diagram type, plus elk and
        // cytoscape), needed only when a note or conversation holds a diagram.
        // Precaching it would cost every install more than the rest of the shell
        // combined, so it is fetched on first use and kept by the "lazy-assets"
        // route below. The patterns are by name and need not be exact: a chunk
        // that slips through is merely precached, one ignored by mistake is just
        // fetched on first use.
        globIgnores: [
          "**/{mermaid.core,elk,cytoscape.esm,cose-bilkent,dagre,cynefin,swimlanes,sizeCapture,bpmnIcons,chunk}-*.js",
          "**/*{iagram,-definition}-*.js",
        ],

        // Serves a navigation request that matches nothing in the precache.
        //
        // It is NOT what makes "/" work offline, which is the surprising part:
        // workbox matches routes in registration order, precacheAndRoute comes
        // first, and "/" resolves to the precached index.html — so the shell
        // loads offline without this line ever running. Verified against a
        // real activated worker: "/" renders the app, "/anything-else" renders
        // offline.html, online and offline alike.
        //
        // Which means this catches exactly one case: a path this SPA does not
        // have. offline.html says so without claiming to know why.
        navigateFallback: "/offline.html",
        // API routes are never navigations, but an unmatched /api/ request
        // must fail as a request rather than resolve to an HTML document.
        navigateFallbackDenylist: [/^\/api\//],

        runtimeCaching: [
          {
            // Hashed filenames never change content, so the first copy stays good.
            urlPattern: ({ url }) => url.pathname.startsWith("/assets/") && url.pathname.endsWith(".js"),
            handler: "CacheFirst",
            options: {
              cacheName: "lazy-assets",
              expiration: { maxEntries: 120 },
            },
          },
          {
            // Notes and search results: always try the network first, fall back
            // to the last response only when the network is unreachable. The
            // method check keeps writes off this route entirely — workbox does
            // not cache non-GET, and saying so here means a POST that fails
            // fails loudly instead of looking like it worked.
            urlPattern: ({ url, request }) =>
              url.pathname.startsWith("/api/") && request.method === "GET",
            handler: "NetworkFirst",
            options: {
              cacheName: "api-get",
              networkTimeoutSeconds: 3,
              expiration: { maxEntries: 100, maxAgeSeconds: 60 * 60 * 24 },
            },
          },
        ],
      },
    }),
  ],
  server: {
    host: "0.0.0.0",
    port: 5173,
    allowedHosts: ["scopallab", ".ts.net"],
    watch: {
      usePolling: true, // Für Docker-Container wichtig
    },
    hmr: {
      port: 5173,
    },
    // Proxy API requests to backend
    proxy: {
      // More specific than '/api' below — must come first, or every
      // /api/uploads/tus/* request would match '/api' instead and land on
      // the api container rather than tusd. Mirrors frontend/nginx.conf's
      // production proxy; tusd's own -base-path (docker-compose.yml) is set
      // to this same path so its self-referential URLs stay valid here too.
      '/api/uploads/tus': {
        target: 'http://tusd:1080',
        changeOrigin: true,
        secure: false,
      },
      '/api': {
        target: 'http://api:8000',
        changeOrigin: true,
        secure: false,
      },
    },
  },
  build: {
    outDir: "dist",
    rolldownOptions: {
      input: {
        main: "./index.html",
      },
      output: {
        // Rolldown (vite 8) has no object form of manualChunks. Each group claims the
        // matched package and its dependencies (includeDependenciesRecursively, on by
        // default) like the object form did; where groups overlap, higher priority wins.
        codeSplitting: {
          groups: [
            // Not mermaid's own nested katex copy: that one stays with mermaid.
            { name: "vendor-katex", test: /(?<![\\/]mermaid)[\\/]node_modules[\\/]katex[\\/]/, priority: 4 },
            { name: "vendor-tiptap", test: /[\\/]node_modules[\\/]@tiptap[\\/](core|starter-kit)[\\/]/, priority: 3 },
            { name: "vendor-d3", test: /[\\/]node_modules[\\/]d3[\\/]/, priority: 2 },
            // Named only so the build output is readable: this is the chunk
            // focus-writer.js reaches through import(), and it is the only
            // static importer of vendor-katex. Without a name rolldown emits it
            // as "index-<hash>.js" (the package's entry filename), which tells
            // a reader nothing about why 262 kB of katex is in the graph.
            { name: "vendor-mathematics", test: /[\\/]node_modules[\\/]@tiptap[\\/]extension-mathematics[\\/]/, priority: 1 },
          ],
        },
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
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.js"],
    setupFiles: ["./src/test-setup.js"],
  },
});
