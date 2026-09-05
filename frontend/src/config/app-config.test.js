/**
 * The API origin has to be resolved the same way everywhere.
 *
 * `file-upload-modal.js` reads `AppConfig.api.baseUrl`; every other module
 * inlines `hostname === "localhost" ? "http://localhost:8000" : ""`. Those two
 * disagreed: AppConfig hard-coded the localhost URL, so file import posted to
 * localhost:8000 regardless of where the app was actually served from. On the
 * Pi — which is how this app is normally used — the request left the device
 * and went nowhere, with no error at the call site.
 */
import { describe, it, expect } from "vitest";
import { resolveApiBase, resolveTusBaseUrl, AppConfig } from "./app-config.js";

describe("resolveApiBase", () => {
  it("uses the explicit dev port on localhost", () => {
    expect(resolveApiBase("localhost")).toBe("http://localhost:8000");
  });

  it("is same-origin everywhere else", () => {
    expect(resolveApiBase("scopallab")).toBe("");
    expect(resolveApiBase("100.64.0.1")).toBe("");
    expect(resolveApiBase("kb.example.com")).toBe("");
  });

  it("never hard-codes localhost for a non-localhost host (the bug)", () => {
    expect(resolveApiBase("scopallab")).not.toContain("localhost");
  });
});

describe("AppConfig.api.baseUrl", () => {
  it("resolves at access time rather than being frozen at import", () => {
    // jsdom serves as localhost by default.
    expect(AppConfig.api.baseUrl).toBe(resolveApiBase(window.location.hostname));
  });
});

describe("resolveTusBaseUrl", () => {
  it("bypasses the proxy on localhost, hitting tusd's host-forwarded port directly", () => {
    // npm run dev runs as a bare host process (frontend/CLAUDE.md's
    // "Development" section) — there is no dev-mode frontend service on the
    // agentic-network Docker bridge, so Vite's proxy target `http://tusd:1080`
    // (vite.config.js) can never resolve from here. docker-compose.yml maps
    // the tusd container's port 1080 to the host's 1090, so localhost must
    // bypass the proxy and hit that forwarded port directly — exactly how
    // resolveApiBase bypasses it for the API on :8000.
    expect(resolveTusBaseUrl("localhost")).toBe("http://localhost:1090/api/uploads/tus/");
  });

  it("is the same-origin path everywhere else, proxied to tusd by nginx", () => {
    expect(resolveTusBaseUrl("scopallab")).toBe("/api/uploads/tus/");
    expect(resolveTusBaseUrl("100.64.0.1")).toBe("/api/uploads/tus/");
    expect(resolveTusBaseUrl("kb.example.com")).toBe("/api/uploads/tus/");
  });
});

describe("AppConfig.api.tusBaseUrl", () => {
  it("resolves at access time rather than being frozen at import", () => {
    // jsdom serves as localhost by default.
    expect(AppConfig.api.tusBaseUrl).toBe(resolveTusBaseUrl(window.location.hostname));
  });
});
