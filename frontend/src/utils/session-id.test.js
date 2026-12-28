/**
 * Session identity.
 *
 * These exist because the rule was duplicated: `main-focus.js` created a
 * missing id as `focus_YYYY-MM-DD` while `focus-writer.js` created it as
 * `focus_<epoch-ms>`, both writing the same localStorage key. On a fresh
 * browser the grouping of a day's notes therefore depended on which save path
 * happened to run first — invisible until you went looking for a day's notes
 * and found them split.
 */
import { describe, it, expect } from "vitest";
import {
  dailySessionId,
  freshSessionId,
  getOrCreateSessionId,
  startNewSession,
  SESSION_KEY,
} from "./session-id.js";

function fakeStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (k) => (map.has(k) ? map.get(k) : null),
    setItem: (k, v) => map.set(k, String(v)),
    _dump: () => Object.fromEntries(map),
  };
}

describe("session id formats", () => {
  it("mints the daily default as focus_YYYY-MM-DD", () => {
    expect(dailySessionId(new Date("2026-08-11T13:45:00Z"))).toBe("focus_2026-08-11");
  });

  it("is stable across times on the same day", () => {
    const morning = dailySessionId(new Date("2026-08-11T00:00:01Z"));
    const night = dailySessionId(new Date("2026-08-11T23:59:59Z"));
    expect(morning).toBe(night);
  });

  it("mints an explicit new session as focus_<epoch-ms>", () => {
    expect(freshSessionId(1754923000000)).toBe("focus_1754923000000");
  });

  it("keeps the two formats distinguishable", () => {
    expect(dailySessionId(new Date("2026-08-11T00:00:00Z"))).not.toBe(freshSessionId(0));
  });
});

describe("getOrCreateSessionId", () => {
  it("returns the stored id untouched when one exists", () => {
    const storage = fakeStorage({ [SESSION_KEY]: "focus_1700000000000" });
    expect(getOrCreateSessionId(storage)).toBe("focus_1700000000000");
  });

  it("creates the DAILY form when nothing is stored, not a timestamp", () => {
    const storage = fakeStorage();
    const id = getOrCreateSessionId(storage);
    expect(id).toMatch(/^focus_\d{4}-\d{2}-\d{2}$/);
    expect(storage.getItem(SESSION_KEY)).toBe(id);
  });

  it("is idempotent — a second call does not mint a second session", () => {
    const storage = fakeStorage();
    expect(getOrCreateSessionId(storage)).toBe(getOrCreateSessionId(storage));
  });

  it("agrees with itself no matter which caller gets there first (the bug)", () => {
    // main-focus.js and focus-writer.js both call this. Previously they
    // created different formats, so the winner decided the day's grouping.
    const storage = fakeStorage();
    const fromEditor = getOrCreateSessionId(storage);
    const fromApp = getOrCreateSessionId(storage);
    expect(fromApp).toBe(fromEditor);
  });
});

describe("startNewSession", () => {
  it("replaces the stored id with a timestamp session", () => {
    const storage = fakeStorage({ [SESSION_KEY]: "focus_2026-08-11" });
    const id = startNewSession(storage);
    expect(id).toMatch(/^focus_\d+$/);
    expect(storage.getItem(SESSION_KEY)).toBe(id);
  });

  it("does not return the daily id it replaced", () => {
    const storage = fakeStorage({ [SESSION_KEY]: "focus_2026-08-11" });
    expect(startNewSession(storage)).not.toBe("focus_2026-08-11");
  });
});
