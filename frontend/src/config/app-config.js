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

/**
 * The tusd base URL, chosen at runtime.
 *
 * Same-origin everywhere *except* localhost — the opposite proxy story from
 * `resolveApiBase`, but for the same reason it branches at all. In
 * production, nginx reverse-proxies `/api/uploads/tus/` to the `tusd`
 * container (see `frontend/nginx.conf`). `npm run dev` (the documented local
 * workflow, see this package's CLAUDE.md "Development" section) runs as a
 * bare host process, not inside `docker-compose.yml`'s `agentic-network`
 * bridge, so `vite.config.js`'s dev-proxy target `http://tusd:1080` cannot
 * resolve from there no matter what path hits it. `docker-compose.yml` maps
 * the `tusd` service's container port 1080 to the host's 1090
 * (`127.0.0.1:1090:1080`), so localhost bypasses the proxy entirely and hits
 * that host-forwarded port directly — mirroring exactly how
 * `resolveApiBase` bypasses the proxy for the API on `:8000`.
 */
export function resolveTusBaseUrl(hostname = window.location.hostname) {
  return hostname === "localhost" ? "http://localhost:1090/api/uploads/tus/" : "/api/uploads/tus/";
}

export const AppConfig = {
  api: {
    get baseUrl() {
      return resolveApiBase();
    },
    get tusBaseUrl() {
      return resolveTusBaseUrl();
    },
    timeout: 30000,
  },
};

export default AppConfig;
