import { t } from "../i18n.js";

/** Present a note's source and own thought without treating RRF scores as confidence. */
export function noteResultPresentation(result) {
  const source = result.source;
  const date = source?.visited_at || result.updated_at || result.created_at;
  const parsed = date ? new Date(date) : null;
  const time = parsed && Number.isFinite(parsed.getTime())
    ? parsed.toLocaleString("de-DE", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "";
  const compact = text => String(text || "").replace(/\s+/g, " ").trim();
  if (source?.kind === "browser_history") {
    const thought = compact(source.annotation);
    const title = compact(source.title) || t("misc.visitedSource");
    const provider = { brave_history: "Brave", chrome_history: "Chrome", firefox_history: "Firefox", safari_history: "Safari" }[source.provider] || "";
    return {
      title: (thought || title).slice(0, 100),
      subtitle: [thought ? title : "", t("misc.browserHistory"), provider, time].filter(Boolean).join(" · "),
    };
  }
  return {
    title: compact(result.content).replace(/^[👤🤖]\s*/u, "").slice(0, 100) || t("misc.note"),
    subtitle: [result.excerpt, (result.content || "").startsWith("🤖") ? t("misc.assistant") : t("misc.note"), time].filter(Boolean).join(" · "),
  };
}
