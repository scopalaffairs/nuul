import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { CommandPalette } from "./command-palette.js";

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  document.querySelectorAll(".cmdp-scrim").forEach((node) => node.remove());
});

function openPalette(searchProvider) {
  const palette = new CommandPalette({ commands: [], searchProvider });
  palette.open();
  return palette;
}

describe("CommandPalette note search", () => {
  it("does not search notes for a single character, and says why", async () => {
    const provider = vi.fn().mockResolvedValue([]);
    const palette = openPalette(provider);
    palette._onQuery("k");
    await vi.advanceTimersByTimeAsync(500);
    expect(provider).not.toHaveBeenCalled();
    expect(palette.list.textContent).toMatch(/mindestens 2 Zeichen/);
  });

  it("searches once, after the pause, from two characters on", async () => {
    const provider = vi.fn().mockResolvedValue([]);
    const palette = openPalette(provider);
    palette._onQuery("ki");
    await vi.advanceTimersByTimeAsync(500);
    expect(provider).toHaveBeenCalledTimes(1);
    expect(provider.mock.calls[0][0]).toBe("ki");
  });

  it("does not count surrounding spaces as characters", async () => {
    const provider = vi.fn().mockResolvedValue([]);
    const palette = openPalette(provider);
    palette._onQuery("  k  ");
    await vi.advanceTimersByTimeAsync(500);
    expect(provider).not.toHaveBeenCalled();
  });
});
