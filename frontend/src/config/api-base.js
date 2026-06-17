/**
 * Single source of truth for the API base URL.
 *
 * Faithfully mirrors the app's existing convention, so dev behavior is
 * unchanged:
 *   - hostname "localhost" -> "http://localhost:8000"  (absolute dev backend)
 *   - any other host       -> ""                        (relative / same-origin)
 *
 * Override explicitly by setting `window.AGENTIC_API_BASE` before the app loads
 * (e.g. in index.html or an injected config script) — this is the one place to
 * change for a non-default deployment, instead of editing call sites.
 */
function resolveApiBase() {
  if (typeof window !== "undefined") {
    if (window.AGENTIC_API_BASE != null) return window.AGENTIC_API_BASE;
    if (window.location && window.location.hostname === "localhost") {
      return "http://localhost:8000";
    }
  }
  return "";
}

export const API_BASE = resolveApiBase();

export default API_BASE;
