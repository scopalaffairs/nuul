import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * The shell never scrolls; only the active workspace does. A scrolling shell
 * produces the worst version of this UI — the header scrolls away, the bottom
 * nav drifts, and on iOS the whole page rubber-bands under the keyboard. It has
 * no failing symptom in a test run, only in a hand.
 *
 * What scrolls INSIDE a workspace is that workspace's business. A static test
 * cannot meaningfully count nested scroll regions and this one does not try.
 */

const read = (p) => readFileSync(resolve(process.cwd(), p), "utf8");
const shell = read("src/styles/shell.css").replace(/\/\*[\s\S]*?\*\//g, "");

const CHROME = [".app-container", ".app-header", "#workspace-host", ".bottom-nav"];

function blocksFor(css, selector) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css))) {
    if (m[1].split(",").map((s) => s.trim()).includes(selector)) out.push(m[2]);
  }
  return out;
}

describe("the shell never scrolls", () => {
  it("gives .app-container a viewport height and hides its overflow", () => {
    const decls = blocksFor(shell, ".app-container").join("\n");
    expect(decls, ".app-container must be exactly one viewport tall").toMatch(/height:\s*100dvh/);
    expect(decls, ".app-container must not scroll").toMatch(/overflow:\s*hidden/);
  });

  it("lets no shell chrome declare a scroll", () => {
    for (const sel of CHROME) {
      // A selector that matches no rule at all would pass this vacuously, and
      // the four names below are exactly the ones a rename would break.
      expect(
        blocksFor(shell, sel).length,
        `shell.css has no "${sel} { ... }" rule. Either it was renamed — in which case ` +
          `CHROME here is now checking nothing — or the shell lost a structural element.`
      ).toBeGreaterThan(0);
      const decls = blocksFor(shell, sel).join("\n");
      const scrolls = decls.match(/overflow(-[xy])?\s*:\s*(auto|scroll)/g) || [];
      expect(
        scrolls,
        `${sel} declares ${scrolls.join(", ")}. Only the active workspace scrolls; ` +
          `a scrolling shell takes the header and the bottom nav with it.`
      ).toEqual([]);
    }
  });

  it("keeps #workspace-host clipping its workspaces", () => {
    const decls = blocksFor(shell, "#workspace-host").join("\n");
    expect(
      decls,
      "#workspace-host must clip — a workspace taller than the pane would otherwise " +
        "push the bottom nav off screen instead of scrolling inside itself"
    ).toMatch(/overflow:\s*hidden/);
  });
});
