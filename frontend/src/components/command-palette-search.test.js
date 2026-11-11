import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { CommandPalette } from "./command-palette.js";

/**
 * The note search runs a substring match on message content. The server's
 * trigram index only helps from three characters on; a one- or two-character
 * pattern scans every message (about 12 s on the Pi), and an aborted request
 * does not stop the database query. So the palette does not start it.
 */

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
  it("does not search notes for one or two characters, and says why", async () => {
    const provider = vi.fn().mockResolvedValue([]);
    const palette = openPalette(provider);
    palette._onQuery("k");
    palette._onQuery("ka");
    await vi.advanceTimersByTimeAsync(500);
    expect(provider).not.toHaveBeenCalled();
    expect(palette.list.textContent).toMatch(/mindestens 3 Zeichen/);
  });

  it("searches once, after the pause, from three characters on", async () => {
    const provider = vi.fn().mockResolvedValue([]);
    const palette = openPalette(provider);
    palette._onQuery("kab");
    await vi.advanceTimersByTimeAsync(500);
    expect(provider).toHaveBeenCalledTimes(1);
    expect(provider.mock.calls[0][0]).toBe("kab");
  });

  it("does not count surrounding spaces as characters", async () => {
    const provider = vi.fn().mockResolvedValue([]);
    const palette = openPalette(provider);
    palette._onQuery("  ka  ");
    await vi.advanceTimersByTimeAsync(500);
    expect(provider).not.toHaveBeenCalled();
  });
});
