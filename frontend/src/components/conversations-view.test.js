import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { ConversationsView } from "./conversations-view.js";

const OVERVIEW = {
  items: [
    { id: "c1", title: "Audit <b>der</b> Startseite", provider: "claude", project: "house", last_message_at: "2026-10-12T09:14:00Z" },
    { id: "c2", title: "Zweites", provider: "chatgpt", project: null, last_message_at: "2025-11-09T10:00:00Z" },
  ],
  total: 2, limit: 50, offset: 0,
};
const turn = (i, content = `msg ${i}`) => ({ type: "turn", message_id: `m${i}`, role: i % 2 ? "user" : "assistant", kind: i % 2 ? "human" : "assistant", created_at: "2026-10-12T09:14:00Z", content });
const STEPS_ITEM = { type: "steps", count: 2, kinds: { tool_call: 1 }, tools: { Bash: 2 }, agent_id: null, first_message_id: "s1", last_message_id: "s2", samples: [] };

let calls;
function stubFetch(handler) {
  calls = [];
  globalThis.fetch = vi.fn(async (url) => {
    calls.push(String(url));
    const body = handler(String(url));
    return { ok: true, status: 200, json: async () => body };
  });
}
const flush = () => new Promise((r) => setTimeout(r, 0));

let view;
function make(deps = {}) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  view = new ConversationsView({ apiBase: "", ...deps });
  view.mount(host);
  view.show();
  return host;
}

beforeEach(() => { document.body.innerHTML = ""; });
afterEach(() => { vi.useRealTimers(); });

describe("ConversationsView", () => {
  it("lists dialogues and opens one chronologically", async () => {
    stubFetch((u) => (u.includes("/dialog") ? { title: "Audit", next_offset: null, items: [turn(1), STEPS_ITEM, turn(2)] } : OVERVIEW));
    const host = make();
    await flush();
    expect(host.querySelectorAll(".cv-row")).toHaveLength(2);
    host.querySelector(".cv-row").click();
    await flush();
    expect(calls.filter((u) => u.includes("/api/conversations/c1/dialog"))).toHaveLength(1);
    const order = [...host.querySelectorAll(".conv-turn, .conv-steps")].map((e) => e.className.split(" ")[0] + (e.textContent.includes("msg") ? e.textContent.match(/msg \d/)[0] : ""));
    expect(order).toEqual(["conv-turnmsg 1", "conv-steps", "conv-turnmsg 2"]);
    expect(host.querySelector(".cv-reader-title").textContent).toBe("Audit");
  });

  it("expands a steps row lazily and only once", async () => {
    stubFetch((u) => {
      if (u.includes("/steps")) return { items: [{ message_id: "s1", kind: "tool_call", role: "assistant", preview: "ls -la", truncated: false }], next_after: null };
      if (u.includes("/dialog")) return { next_offset: null, items: [STEPS_ITEM] };
      return OVERVIEW;
    });
    const host = make();
    await flush();
    host.querySelector(".cv-row").click();
    await flush();
    const btn = host.querySelector(".conv-steps");
    expect(calls.some((u) => u.includes("/steps"))).toBe(false);
    btn.click();
    await flush();
    expect(host.querySelector(".cv-step-preview").textContent).toBe("ls -la");
    expect(host.querySelector(".cv-step-open").getAttribute("href")).toBe("/api/messages/s1");
    btn.click(); // collapse
    btn.click(); // expand again
    await flush();
    expect(calls.filter((u) => u.includes("/steps"))).toHaveLength(1);
  });

  it("passes the title search and provider filter to /overview", async () => {
    vi.useFakeTimers();
    stubFetch(() => OVERVIEW);
    const host = make();
    await vi.advanceTimersByTimeAsync(0);
    const input = host.querySelector(".cv-search");
    input.value = "audit";
    input.dispatchEvent(new Event("input"));
    const sel = host.querySelector(".cv-provider");
    sel.value = "claude";
    sel.dispatchEvent(new Event("change"));
    host.querySelector(".cv-all-toggle").click();
    await vi.advanceTimersByTimeAsync(400);
    const last = new URL(calls[calls.length - 1], "http://x");
    expect(last.searchParams.get("q")).toBe("audit");
    expect(last.searchParams.get("provider")).toBe("claude");
    expect(last.searchParams.get("all")).toBe("true");
  });

  it("renders nothing from titles or message content as HTML", async () => {
    stubFetch((u) => (u.includes("/dialog")
      ? { next_offset: null, items: [turn(1, "<img src=x onerror=alert(1)><script>x</script>")] }
      : OVERVIEW));
    const host = make();
    await flush();
    expect(host.querySelector(".cv-row-title").textContent).toBe("Audit <b>der</b> Startseite");
    host.querySelector(".cv-row").click();
    await flush();
    expect(host.querySelector(".cv-reader img, .cv-reader script, .cv-row b")).toBeNull();
    expect(host.querySelector(".conv-turn-body").textContent).toContain("<img");
  });

  it("renders one page on open and grows only on 'Mehr laden'", async () => {
    const page = (from) => Array.from({ length: 40 }, (_, i) => turn(from + i));
    stubFetch((u) => {
      if (u.includes("offset=40")) return { next_offset: null, items: page(41) };
      if (u.includes("/dialog")) return { next_offset: 40, items: page(1) };
      return OVERVIEW;
    });
    const host = make();
    await flush();
    host.querySelector(".cv-row").click();
    await flush();
    expect(host.querySelectorAll(".conv-turn")).toHaveLength(40);
    expect(host.querySelector(".cv-dialog-more").hidden).toBe(false);
    host.querySelector(".cv-dialog-more").click();
    await flush();
    expect(host.querySelectorAll(".conv-turn")).toHaveLength(80);
    expect(host.querySelector(".cv-dialog-more").hidden).toBe(true);
  });

  it("show() activates synchronously and hide() releases the debounce", () => {
    vi.useFakeTimers();
    stubFetch(() => OVERVIEW);
    const host = make();
    expect(host.querySelector(".conv-root").classList.contains("is-active")).toBe(true);
    host.querySelector(".cv-search").dispatchEvent(new Event("input"));
    view.hide();
    expect(host.querySelector(".conv-root").classList.contains("is-active")).toBe(false);
    const before = calls.length;
    vi.advanceTimersByTime(1000);
    expect(calls.length).toBe(before);
  });

  describe("content search", () => {
    const hit = (cid, content, mid = "m") => ({ conversation_id: cid, message_id: mid, content, created_at: "2026-10-12T09:14:00Z" });
    async function search(host, q) {
      const input = host.querySelector(".cv-search");
      input.value = q;
      input.dispatchEvent(new Event("input"));
      await vi.advanceTimersByTimeAsync(400);
    }
    const isSearch = (u) => u.includes("/api/analytics/search");

    it("shows deduplicated content hits under a heading and opens them", async () => {
      vi.useFakeTimers();
      stubFetch((u) => {
        if (isSearch(u)) return { results: [hit("c1", "schon als Titel"), hit("c9", "erster Treffer"), hit("c9", "zweiter Treffer")] };
        if (u.includes("/dialog")) return { title: "Neun", next_offset: null, items: [turn(1)] };
        return OVERVIEW;
      });
      const host = make();
      await vi.advanceTimersByTimeAsync(0);
      await search(host, "treffer");
      expect(host.querySelector(".cv-section").textContent).toBe("Im Inhalt gefunden");
      expect(calls.find(isSearch)).toContain("limit=50");
      const rows = [...host.querySelectorAll(".cv-row")];
      expect(rows.map((r) => r.dataset.id)).toEqual(["c1", "c2", "c9"]);
      expect(rows[2].querySelector(".cv-row-title").textContent).toBe("erster Treffer");
      rows[2].click();
      await vi.advanceTimersByTimeAsync(0);
      expect(host.querySelector(".cv-reader-title").textContent).toBe("Neun");
      await search(host, "");
      expect(host.querySelector(".cv-section")).toBeNull();
    });

    it("sends no content search below 3 characters", async () => {
      vi.useFakeTimers();
      stubFetch(() => OVERVIEW);
      const host = make();
      await vi.advanceTimersByTimeAsync(0);
      await search(host, "ab");
      expect(calls.some(isSearch)).toBe(false);
    });

    it("still shows content hits when the list is paged before they arrive", async () => {
      vi.useFakeTimers();
      let answer;
      globalThis.fetch = vi.fn(async (u) => {
        if (isSearch(String(u))) return new Promise((resolve) => { answer = resolve; });
        return { ok: true, status: 200, json: async () => OVERVIEW };
      });
      const host = make();
      await vi.advanceTimersByTimeAsync(0);
      await search(host, "treffer");
      host.querySelector(".cv-list-more").click();
      await vi.advanceTimersByTimeAsync(0);
      answer({ ok: true, status: 200, json: async () => ({ results: [hit("c9", "später Treffer")] }) });
      await vi.advanceTimersByTimeAsync(0);
      expect(host.querySelector('.cv-row[data-id="c9"]')).not.toBeNull();
    });

    it("keeps title rows when the content search fails", async () => {
      vi.useFakeTimers();
      globalThis.fetch = vi.fn(async (u) => {
        if (isSearch(String(u))) throw new Error("boom");
        return { ok: true, status: 200, json: async () => OVERVIEW };
      });
      const host = make();
      await vi.advanceTimersByTimeAsync(0);
      await search(host, "audit");
      expect(host.querySelectorAll(".cv-row")).toHaveLength(2);
      expect(host.querySelector(".cv-section")).toBeNull();
    });

    it("escapes injected HTML in a snippet", async () => {
      vi.useFakeTimers();
      stubFetch((u) => (isSearch(u) ? { results: [hit("c9", "<img src=x onerror=alert(1)>")] } : OVERVIEW));
      const host = make();
      await vi.advanceTimersByTimeAsync(0);
      await search(host, "audit");
      expect(host.querySelector(".cv-list img")).toBeNull();
      expect(host.querySelectorAll(".cv-row")[2].querySelector(".cv-row-title").textContent).toBe("<img src=x onerror=alert(1)>");
    });
  });

  describe("opening at a message", () => {
    const at = (over = {}) => ({ conversation_id: "c1", title: "Tief", offset: 0, next_offset: null, items: [turn(50), turn(51)], ...over });
    const route = (pages) => (u) => {
      for (const [needle, body] of Object.entries(pages)) if (u.includes(needle)) return body;
      return OVERVIEW;
    };

    it("fetches the at-route, highlights only the first element and offers both directions", async () => {
      stubFetch(route({ "/at/m50/dialog": at({ offset: 120, next_offset: 160 }), "before=120": { offset: 80, next_offset: 120, items: [turn(49)] } }));
      const host = make();
      await flush();
      view.show(null, { messageId: "m50" });
      await flush();
      expect(calls.some((u) => u.includes("/api/conversations/at/m50/dialog?limit=40"))).toBe(true);
      expect(host.querySelector(".conv-root").dataset.screen).toBe("reader");
      expect(host.querySelectorAll(".is-target")).toHaveLength(1);
      expect(host.querySelector(".cv-dialog-more").hidden).toBe(false);
      expect(host.querySelector(".cv-dialog-earlier").hidden).toBe(false);
    });

    it("loads the earlier page by itself exactly once and keeps the target where it was", async () => {
      stubFetch(route({ "/at/m50/dialog": at({ offset: 40, next_offset: null }), "before=40": { offset: 0, next_offset: 40, items: [turn(48), turn(49)] } }));
      const host = make();
      await flush();
      const pane = host.querySelector(".cv-reader-pane");
      Object.defineProperty(pane, "scrollHeight", { get: () => 300 * host.querySelectorAll(".conv-turn").length });
      view.show(null, { messageId: "m50" });
      await flush();
      expect(calls.filter((u) => u.includes("before=40"))).toHaveLength(1);
      const ids = [...host.querySelectorAll(".conv-turn")].map((t) => t.dataset.messageId);
      expect(ids).toEqual(["m48", "m49", "m50", "m51"]);
      expect(host.querySelector(".is-target").dataset.messageId).toBe("m50");
      expect(pane.scrollTop).toBe(600);
      expect(host.querySelector(".cv-dialog-earlier").hidden).toBe(true);
    });

    it("a double click on Mehr laden makes one request", async () => {
      stubFetch(route({ "offset=40": { offset: 40, next_offset: null, items: [turn(41)] }, "/dialog": at({ next_offset: 40 }) }));
      const host = make();
      await flush();
      host.querySelector(".cv-row").click();
      await flush();
      const more = host.querySelector(".cv-dialog-more");
      more.click();
      more.click();
      await flush();
      expect(calls.filter((u) => u.includes("offset=40"))).toHaveLength(1);
    });

    it("does not expand a highlighted steps item", async () => {
      stubFetch(route({ "/at/s1/dialog": at({ items: [STEPS_ITEM, turn(2)] }) }));
      const host = make();
      await flush();
      view.show(null, { messageId: "s1" });
      await flush();
      const steps = host.querySelector(".conv-steps");
      expect(steps.classList.contains("is-target")).toBe(true);
      expect(steps.getAttribute("aria-expanded")).toBe("false");
      expect(calls.some((u) => u.includes("/steps"))).toBe(false);
    });

    it("renders nothing of a superseded open", async () => {
      let release;
      globalThis.fetch = vi.fn(async (u) => {
        const body = String(u).includes("/at/ma/") ? await new Promise((r) => { release = r; }) : { conversation_id: "cb", title: "B", offset: 0, next_offset: null, items: [turn(2)] };
        return { ok: true, status: 200, json: async () => (String(u).includes("overview") ? OVERVIEW : body) };
      });
      const host = make();
      await flush();
      view.show(null, { messageId: "ma" });
      await flush();
      view.show(null, { messageId: "mb" });
      await flush();
      release({ conversation_id: "ca", title: "A", offset: 7, next_offset: null, items: [turn(1)] });
      await flush();
      expect(host.querySelector(".cv-reader-title").textContent).toBe("B");
      expect([...host.querySelectorAll(".conv-turn")].map((t) => t.dataset.messageId)).toEqual(["m2"]);
    });

    it("says so when the message belongs to no conversation", async () => {
      globalThis.fetch = vi.fn(async (u) => (String(u).includes("/at/")
        ? { ok: false, status: 404, json: async () => ({}) }
        : { ok: true, status: 200, json: async () => OVERVIEW }));
      const host = make();
      await flush();
      view.show(null, { messageId: "weg" });
      await flush();
      expect(host.querySelector(".cv-reader .cv-empty").textContent).toBe("Diese Nachricht gehört zu keinem Gespräch.");
    });

    it("back returns to the writer after a jump and to the list otherwise", async () => {
      stubFetch(route({ "/dialog": at() }));
      const onLeave = vi.fn();
      const host = make({ onLeave });
      await flush();
      const root = host.querySelector(".conv-root");
      view.show(null, { messageId: "m50" });
      await flush();
      expect(root.dataset.from).toBe("writer");
      host.querySelector(".cv-back").click();
      expect(onLeave).toHaveBeenCalledTimes(1);
      expect(root.dataset.screen).toBe("reader");
      host.querySelector(".cv-row").click();
      await flush();
      expect(root.dataset.from).toBe("list");
      host.querySelector(".cv-back").click();
      expect(root.dataset.screen).toBe("list");
      expect(onLeave).toHaveBeenCalledTimes(1);
    });

    it("opens a content hit at its message", async () => {
      vi.useFakeTimers();
      stubFetch((u) => {
        if (u.includes("/api/analytics/search")) return { results: [{ conversation_id: "c9", message_id: "m77", content: "Treffer" }] };
        if (u.includes("/dialog")) return at({ items: [turn(77)] });
        return OVERVIEW;
      });
      const host = make();
      await vi.advanceTimersByTimeAsync(0);
      const input = host.querySelector(".cv-search");
      input.value = "treffer";
      input.dispatchEvent(new Event("input"));
      await vi.advanceTimersByTimeAsync(400);
      host.querySelector('.cv-row[data-id="c9"]').click();
      await vi.advanceTimersByTimeAsync(0);
      expect(calls.some((u) => u.includes("/api/conversations/at/m77/dialog"))).toBe(true);
      expect(host.querySelectorAll(".is-target")).toHaveLength(1);
    });

    it("opens a turn in the writer and shows the saved text on the next plain show", async () => {
      stubFetch(route({ "/api/messages/m1": { content: "neu **fett**" }, "/dialog": at({ items: [turn(1, "alt"), turn(2)] }) }));
      const onOpenNote = vi.fn();
      const host = make({ onOpenNote });
      await flush();
      host.querySelector(".cv-row").click();
      await flush();
      host.querySelector('[data-message-id="m2"] .conv-turn-edit').click();
      expect(onOpenNote).toHaveBeenCalledWith("m2", { leave: true });
      host.querySelector('[data-message-id="m1"] .conv-turn-edit').click();
      expect(onOpenNote).toHaveBeenLastCalledWith("m1", { leave: true });
      view.show(null);
      await flush();
      expect(host.querySelector('[data-message-id="m1"] .conv-turn-body').innerHTML).toBe("<p>neu <strong>fett</strong></p>\n");
    });
  });
});
