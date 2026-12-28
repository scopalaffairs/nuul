if (!window.matchMedia) {
  window.matchMedia = (query) => ({
    matches: false, media: query, onchange: null,
    addEventListener() {}, removeEventListener() {},
    addListener() {}, removeListener() {}, dispatchEvent() { return false; },
  });
}

import { describe, it, expect } from "vitest";

describe("jsdom environment", () => {
  it("provides a document", () => {
    const el = document.createElement("div");
    el.textContent = "ok";
    document.body.appendChild(el);
    expect(document.body.querySelector("div").textContent).toBe("ok");
  });

  it("provides matchMedia", () => {
    expect(typeof window.matchMedia).toBe("function");
  });
});
