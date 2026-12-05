import { getEmbeddableUrl, getBrowserFrameUrl } from "../utils/browser-source-url.js";
import { t } from "../i18n.js";

/** A view of immutable source metadata; never writes to the Tiptap document. */
export class BrowserSourcePreview {
  constructor(host, editor = null) {
    this.host = host;
    this.editor = editor;
  }

  setSource(meta) {
    this.host.replaceChildren();
    this.host.hidden = true;
    if (meta?.type !== "browsing" || typeof meta.url !== "string") return;

    this.host.hidden = false;
    const header = document.createElement("div");
    header.className = "browser-source-header";
    const title = document.createElement("strong");
    title.textContent = meta.title || t("conversations.visitedSource");
    header.append(title);

    const allowed = getEmbeddableUrl(meta.url);
    const controls = document.createElement("div");
    controls.className = "browser-source-controls";
    // Even a blocked loopback source can be explicitly opened by its owner.
    let webUrl;
    try { webUrl = new URL(meta.url); } catch { /* leave invalid sources inert */ }
    if (webUrl && ["http:", "https:"].includes(webUrl.protocol) && !webUrl.username && !webUrl.password) {
      const original = document.createElement("a");
      original.href = meta.url;
      original.target = "_blank";
      original.rel = "noopener noreferrer";
      original.textContent = t("conversations.openOriginal");
      controls.append(original);
    }

    const frameHost = document.createElement("div");
    const hint = document.createElement("p");
    hint.className = "browser-source-hint";
    hint.textContent = allowed
      ? t("conversations.embedHintAllowed")
      : t("conversations.embedHintBlocked");
    let collapse = () => {};
    if (allowed) {
      const toggle = document.createElement("button");
      toggle.type = "button";
      let expanded = true;
      const draw = () => {
        frameHost.replaceChildren();
        toggle.textContent = expanded ? t("conversations.hideView") : t("conversations.showView");
        toggle.setAttribute("aria-expanded", String(expanded));
        if (!expanded) return;
        const frame = document.createElement("iframe");
        frame.title = meta.title || t("conversations.visitedSource");
        frame.setAttribute("sandbox", "allow-same-origin allow-scripts allow-popups allow-forms");
        frame.setAttribute("referrerpolicy", "no-referrer");
        frame.setAttribute("allowfullscreen", "");
        frame.setAttribute("src", getBrowserFrameUrl(meta.url));
        frameHost.append(frame);
      };
      collapse = () => { expanded = false; draw(); };
      toggle.addEventListener("click", () => { expanded = !expanded; draw(); });
      controls.append(toggle);
      draw();
    }
    if (this.editor) {
      const annotate = document.createElement("button");
      annotate.type = "button";
      annotate.textContent = t("conversations.annotate");
      annotate.addEventListener("click", () => {
        const editor = this.editor;
        if (editor.isDestroyed) return;
        collapse();
        const doc = editor.state.doc;
        const chain = editor.chain();
        if (doc.lastChild?.type.name !== "paragraph" || doc.lastChild.content.size) {
          chain.insertContentAt(doc.content.size, { type: "paragraph" });
        }
        chain.focus("end").run();
        editor.view.dom.scrollIntoView?.({ block: "center", behavior: "smooth" });
      });
      controls.append(annotate);
    }
    header.append(controls);
    this.host.append(header);
    if (meta.ts && Number.isFinite(Date.parse(meta.ts))) {
      const time = document.createElement("time");
      time.dateTime = meta.ts;
      time.textContent = t("conversations.visitedAt", { date: new Date(meta.ts).toLocaleString("de-DE") });
      this.host.append(time);
    }
    this.host.append(frameHost, hint);
  }
}
