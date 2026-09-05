/**
 * App configuration.
 *
 * `api.baseUrl` and `api.tusBaseUrl` are consumed today, both by
 * `components/file-upload-modal.js`.
 *
 * Trimmed 2026-08-11. This file used to carry an `endpoints` map, feature
 * flags, UI constants, default settings and a message catalogue — none of it
 * read by anything, and the endpoint map had drifted: three of its entries
 * pointed at `/api/analytics/stats`, which does not exist (the real routes are
 * `/api/analytics/stats/overview` and siblings). Config nobody reads cannot be
 * wrong loudly, so it just rots.
 */

/**
 * The API origin, chosen at runtime.
 *
 * This MUST match how the rest of the app resolves it — localhost gets the
 * explicit dev port, everything else is same-origin. The value here used to be
 * the constant "http://localhost:8000", which meant file import posted to
 * localhost no matter where the app was served from: on the Pi, over Tailscale,
 * from any device that was not the dev machine, the upload silently went
 * nowhere.
 */
export function resolveApiBase(hostname = window.location.hostname) {
  return hostname === "localhost" ? "http://localhost:8000" : "";
}

export const AppConfig = {
  api: {
    get baseUrl() {
      return resolveApiBase();
    },
    get tusBaseUrl() {
      // Always same-origin: nginx (production) and Vite's dev-server proxy
      // (local, npm run dev) both reverse-proxy this exact path to tusd —
      // unlike plain API calls, there is no FastAPI-side handler for tus
      // traffic to hit directly on :8000, only the web-server layer proxies
      // it. See frontend/nginx.conf and vite.config.js's server.proxy.
      return "/api/uploads/tus/";
    },
    timeout: 30000,
  },
};

export default AppConfig;
