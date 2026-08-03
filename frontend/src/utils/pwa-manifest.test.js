import { describe, it, expect } from "vitest";
import { readFileSync, existsSync } from "node:fs";
import { resolve } from "node:path";

const manifest = JSON.parse(readFileSync(resolve(process.cwd(), "site.webmanifest"), "utf8"));
const html = readFileSync(resolve(process.cwd(), "index.html"), "utf8");

describe("web app manifest", () => {
  it("declares a scope and start_url so the installed app opens at the root", () => {
    expect(manifest.start_url).toBe("/");
    expect(manifest.scope).toBe("/");
  });

  it("uses the app's dark chrome, not white", () => {
    expect(manifest.theme_color).toBe("#18181b");
    expect(manifest.background_color).toBe("#18181b");
  });

  it("declares standalone display", () => {
    expect(manifest.display).toBe("standalone");
  });

  it("declares German as the app language", () => {
    expect(manifest.lang).toBe("de");
  });

  it("ships a maskable icon so Android does not letterbox it", () => {
    const maskable = manifest.icons.filter((i) => (i.purpose || "").includes("maskable"));
    expect(maskable.length).toBeGreaterThan(0);
    expect(maskable.some((i) => i.sizes === "512x512")).toBe(true);
  });

  /**
   * A manifest that names an icon the server does not have installs an app with
   * no icon, and nothing anywhere says so — the JSON is valid, the file is in
   * the repo, and the dev server happily serves it from the project root.
   *
   * The build is the only place this shows. Vite rewrites asset URLs it finds
   * in index.html, but it does not parse a .webmanifest, so these absolute
   * paths are copied verbatim and resolve only if the files are in public/.
   * All three sat at the project root and reached dist as nothing at all;
   * requesting one returned index.html, 200, text/html.
   *
   * Hence: assert against dist, not against the source tree.
   */
  it("names only icon files that reach the build", () => {
    const dist = resolve(process.cwd(), "dist");
    if (!existsSync(dist)) {
      throw new Error("dist missing — run `npm run build` before this test");
    }
    const missing = manifest.icons
      .map((i) => i.src)
      .filter((src) => !existsSync(resolve(dist, src.replace(/^\//, ""))));
    expect(
      missing,
      `the manifest names icons that are not in dist: ${missing.join(", ")}. ` +
        `Files under public/ are copied to the dist root with their paths intact; ` +
        `files at the project root are not copied at all.`
    ).toEqual([]);
  });
});

describe("iOS installability meta", () => {
  it("declares the standalone capability and title", () => {
    expect(html).toMatch(/name="apple-mobile-web-app-capable"\s+content="yes"/);
    expect(html).toMatch(/name="apple-mobile-web-app-title"/);
  });

  it("uses a translucent status bar so the app paints under it", () => {
    expect(html).toMatch(/name="apple-mobile-web-app-status-bar-style"\s+content="black-translucent"/);
  });

  it("declares theme-color for both schemes", () => {
    expect(html).toMatch(/name="theme-color"[^>]*prefers-color-scheme:\s*light/);
    expect(html).toMatch(/name="theme-color"[^>]*prefers-color-scheme:\s*dark/);
  });
});
