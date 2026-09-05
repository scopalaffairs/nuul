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
import { resolveApiBase, AppConfig } from "./app-config.js";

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

describe("AppConfig.api.tusBaseUrl", () => {
  it("is always the same-origin path nginx/Vite proxy to tusd, regardless of host", () => {
    // Unlike baseUrl, tusBaseUrl never branches on hostname: there is no
    // FastAPI-side handler for tus traffic to hit directly on :8000, only
    // the web-server layer (nginx in prod, Vite's dev proxy locally)
    // reverse-proxies this exact path to tusd.
    expect(AppConfig.api.tusBaseUrl).toBe("/api/uploads/tus/");
  });
});
