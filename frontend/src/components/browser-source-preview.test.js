import { afterEach, describe, expect, it } from "vitest";
import { BrowserSourcePreview } from "./browser-source-preview.js";
import { getEmbeddableUrl } from "../utils/browser-source-url.js";

afterEach(() => { document.body.replaceChildren(); });

describe("browser source boundary", () => {
  it.each([
    "http://localhost:8000/admin", "http://tools.localhost/", "http://localhost./",
    "http://127.0.0.1:5173/", "http://127.7.2.3/", "http://2130706433/",
    "http://0x7f000001/", "http://[::1]/", "http://[::ffff:127.0.0.1]/",
    "http://0.0.0.0/", "http://[::]/", "javascript:alert(1)", "file:///etc/passwd",
    "data:text/html,<script>alert(1)</script>", "/relative", "not a url",
  ])("does not create a frame target for %s", (url) => {
    expect(getEmbeddableUrl(url)).toBeNull();
  });

  it.each([
    "https://example.org/path?q=one#section",
    "http://scopallab:8123/",
    "http://100.100.20.10:8888/lab",
    "https://scopallab.taild07e2d.ts.net/notebook",
    "https://localhost.example.org/",
  ])("retains an online or tailnet URL byte for byte: %s", (url) => {
    expect(getEmbeddableUrl(url)).toBe(url);
  });
});

function mount(meta) {
  const host = document.createElement("section");
  document.body.append(host);
  const preview = new BrowserSourcePreview(host);
  preview.setSource(meta);
  return { host, preview };
}

describe("history preview", () => {
  it("renders the source separately from the editable note and preserves metadata", () => {
    const meta = Object.freeze({ type: "browsing", title: "<img onerror=alert(1)>", url: "https://example.org/a?q=1#part", ts: "2026-09-15T18:53:32.240505+00:00" });
    const { host } = mount(meta);
    expect(host.querySelector("iframe").getAttribute("src")).toBe(meta.url);
    expect(host.querySelector("a").getAttribute("href")).toBe(meta.url);
    expect(host.querySelector("strong").textContent).toBe(meta.title);
    expect(host.querySelector("img")).toBeNull();
    expect(host.querySelector("time").getAttribute("datetime")).toBe(meta.ts);
    expect(host.querySelector("iframe").getAttribute("sandbox")).not.toContain("allow-top-navigation");
    expect(meta.url).toBe("https://example.org/a?q=1#part");
  });

  it("shows the local source without requesting it", () => {
    const { host } = mount({ type: "browsing", title: "Notebook", url: "http://localhost:8888/lab" });
    expect(host.hidden).toBe(false);
    expect(host.querySelector("iframe")).toBeNull();
    expect(host.textContent).toContain("lokal");
    expect(host.querySelector("a").getAttribute("href")).toBe("http://localhost:8888/lab");
  });

  it("removes the previous frame when opening a different note or clearing", () => {
    const { host, preview } = mount({ type: "browsing", url: "https://example.org/one" });
    const oldFrame = host.querySelector("iframe");
    preview.setSource({ type: "browsing", url: "https://example.org/two" });
    expect(oldFrame.isConnected).toBe(false);
    expect(host.querySelector("iframe").getAttribute("src")).toBe("https://example.org/two");
    preview.setSource(null);
    expect(host.hidden).toBe(true);
    expect(host.querySelector("iframe")).toBeNull();
  });

  it("unloads a collapsed source and restores its original URL on reopen", () => {
    const { host } = mount({ type: "browsing", url: "https://example.org/source" });
    const toggle = host.querySelector("button");
    toggle.click();
    expect(host.querySelector("iframe")).toBeNull();
    toggle.click();
    expect(host.querySelector("iframe").getAttribute("src")).toBe("https://example.org/source");
  });

  it("keeps the exact Dundee source while embedding its panorama and camera", () => {
    const url = "https://www.google.com/maps/@34.0133659,-100.8188916,726a,75y,258.3h,88.07t/data=!3m7!1e1!3m5!1sMDzlLifNpOoBF4G5yLeZqQ!2e0!6shttps:%2F%2Fstreetviewpixels-pa.googleapis.com%2Fv1%2Fthumbnail%3Fcb_client%3Dmaps_sv.tactile%26w%3D900%26h%3D600%26pitch%3D1.9307596349107712%26panoid%3DMDzlLifNpOoBF4G5yLeZqQ%26yaw%3D258.3018282882929!7i16384!8i8192?entry=ttu";
    const { host } = mount({ type: "browsing", title: "512 Dundee Ave", url });
    expect(host.querySelector("a").getAttribute("href")).toBe(url);
    const frame = new URL(host.querySelector("iframe").getAttribute("src"));
    expect(frame.pathname).toBe("/maps/embed");
    expect(frame.searchParams.get("pb")).toContain("!1sMDzlLifNpOoBF4G5yLeZqQ");
    expect(frame.searchParams.get("pb")).toContain("!3f258.3018282882929!4f1.9307596349107712");
  });
});
