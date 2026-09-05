import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const shellCss = readFileSync(resolve(process.cwd(), "src/styles/shell.css"), "utf8")
  .replace(/\/\*[\s\S]*?\*\//g, "");
const liveEditorCss = ["src/styles/shell.css", "src/styles/focus-writer.css"]
  .map((path) => readFileSync(resolve(process.cwd(), path), "utf8"))
  .join("\n")
  .replace(/\/\*[\s\S]*?\*\//g, "");

function declarationsFor(selectorFragment) {
  return [...shellCss.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((match) => match[1].includes(selectorFragment))
    .map((match) => match[2])
    .join("\n");
}

describe("Full Focus shell layout", () => {
  it("hides every non-editor surface while focus fullscreen is active", () => {
    for (const selector of [
      ".app-header",
      ".bottom-nav",
      ".editor-toolbar",
      ".note-meta",
      ".work-binder",
      "#context-panel-container",
      ".bubble-menu",
    ]) {
      const declarations = declarationsFor(`[data-focus-fullscreen="true"] ${selector}`);
      expect(declarations, `${selector} remains visible in Full Focus`).toMatch(/display\s*:\s*none/);
    }
  });

  it("keeps the workspace available even when the preserved Sidebar state is open", () => {
    expect(declarationsFor('[data-focus-fullscreen="true"] #workspace-host'))
      .toMatch(/display\s*:\s*block/);
  });

  it("provides a touch-sized in-shell exit control without making the editor a fixed overlay", () => {
    const exit = declarationsFor(".focus-fullscreen-exit");
    expect(exit).toMatch(/min-width\s*:\s*var\(--touch-min\)/);
    expect(exit).toMatch(/min-height\s*:\s*var\(--touch-min\)/);
    expect(liveEditorCss).not.toMatch(/\.focus-writer[^{}]*\{[^{}]*position\s*:\s*fixed/);
  });
});
