// Erinnert shows stored text only. These tests pin what a user can see: own text
// before assistant text, the reason for each hit, an honest notice when a search
// leg failed, and that quoting inserts the passage exactly as stored.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { quoteIntoNote, recallSelection } from "./recall-panel.js";

const hit = (over = {}) => ({
  message_id: "11111111-1111-1111-1111-111111111111",
  role: "user",
  family: "chatgpt",
  title: "Samstage besprochen",
  date: "2026-03-18",
  date_reliable: true,
  passage: "Eher Handke trifft Asiapalast.",
  truncated: false,
  similarity: null,
  words: ["asiapalast"],
  ...over,
});

function writer(text) {
  const calls = [];
  const chain = { focus: () => chain, insertContentAt: (at, content) => (calls.push({ at, content }), chain), run: () => true };
  return {
    calls,
    editor: {
      state: { selection: { from: 1, to: 1 + text.length, empty: !text, $to: { after: () => 99 } }, doc: { textBetween: () => text } },
      chain: () => chain,
    },
  };
}

function respond(body, ok = true, status = 200) {
  global.fetch = vi.fn(async () => ({ ok, status, json: async () => body }));
}

const PARAGRAPH = "Der Triumph in ihrer Person, hier im Asiapalast.";

beforeEach(() => {
  document.body.innerHTML = '<div id="knowledge-context-instrument"><div id="contextContent">Assoziationen</div></div>';
  window.app = { currentEditingNoteId: "note-1", handleContextItemClick: vi.fn() };
  window.contextPanel = { showFullConversation: vi.fn() };
});

afterEach(() => {
  document.querySelector('[data-recall="close"]')?.click();
  delete window.app;
  delete window.contextPanel;
});

describe("Erinnert", () => {
  it("sends the marked paragraph with the note it comes from", async () => {
    respond({ own: [], assistant: [], legs: { similar: "ok", mentions: "ok" } });
    await recallSelection(writer(PARAGRAPH));
    const [url, options] = global.fetch.mock.calls[0];
    expect(url).toMatch(/\/api\/recall$/);
    expect(JSON.parse(options.body)).toMatchObject({ text: PARAGRAPH, source_message_id: "note-1" });
  });

  it("lists the user's own passages before the assistant's and says why each was found", async () => {
    respond({
      own: [hit()],
      assistant: [hit({ message_id: "2", role: "assistant", family: "llm", passage: "Du beschreibst Häme.", similarity: 0.62, words: [] })],
      legs: { similar: "ok", mentions: "ok" },
    });
    await recallSelection(writer(PARAGRAPH));
    const headings = [...document.querySelectorAll(".recall-group h5")].map((h) => h.textContent.replace(/\s+/g, " ").trim());
    expect(headings).toEqual(["Von dir 1", "Vom Assistenten 1"]);
    const [own, assistant] = document.querySelectorAll(".recall-item");
    expect(own.textContent).toContain("18.03.2026 · ChatGPT · Samstage besprochen");
    expect(own.textContent).toContain("nennt: asiapalast");
    expect(own.querySelector("mark").textContent).toBe("Asiapalast");
    expect(assistant.textContent).toContain("klingt ähnlich · 62 %");
  });

  it("shows the stored passage as text, never as markup", async () => {
    respond({ own: [hit({ passage: '<img src=x onerror="alert(1)"> roh', words: [] })], assistant: [], legs: {} });
    await recallSelection(writer(PARAGRAPH));
    expect(document.querySelector(".recall-passage img")).toBeNull();
    expect(document.querySelector(".recall-passage").textContent).toBe('<img src=x onerror="alert(1)"> roh');
  });

  it("does not pretend an import date is when something was written", async () => {
    respond({ own: [hit({ date_reliable: false })], assistant: [], legs: {} });
    await recallSelection(writer(PARAGRAPH));
    expect(document.querySelector(".recall-meta").textContent).toContain("Datum unsicher");
    expect(document.querySelector(".recall-meta").textContent).not.toContain("18.03.2026");
  });

  it("says so when one search leg failed instead of looking complete", async () => {
    respond({ own: [hit()], assistant: [], legs: { similar: "failed: TimeoutError", mentions: "ok" } });
    await recallSelection(writer(PARAGRAPH));
    expect(document.querySelector(".recall-note").textContent).toContain("Ähnlichkeitssuche ist gerade ausgefallen");
  });

  it("says plainly when nothing was found", async () => {
    respond({ own: [], assistant: [], legs: { similar: "ok", mentions: "no rare words" } });
    await recallSelection(writer(PARAGRAPH));
    expect(document.querySelector(".context-empty").textContent).toContain("noch nichts in deinem Bestand");
  });

  it("keeps a server failure visible and retryable", async () => {
    respond({}, false, 500);
    await recallSelection(writer(PARAGRAPH));
    expect(document.querySelector(".context-error").textContent).toContain("500");
    respond({ own: [hit()], assistant: [], legs: {} });
    document.querySelector('[data-recall="retry"]').click();
    await vi.waitFor(() => expect(document.querySelector(".recall-item")).not.toBeNull());
  });

  it("asks for more than a word and sends nothing", async () => {
    respond({});
    await recallSelection(writer("Trance"));
    expect(global.fetch).not.toHaveBeenCalled();
    expect(document.getElementById("contextRecall")).toBeNull();
  });

  it("quotes the stored passage verbatim after the marked block, with a link to its source", async () => {
    respond({ own: [hit({ passage: "Erster Absatz.\n\nZweiter Absatz." })], assistant: [], legs: {} });
    const w = writer(PARAGRAPH);
    await recallSelection(w);
    document.querySelector('[data-recall="quote"]').click();
    const [{ at, content }] = w.calls;
    expect(at).toBe(99);
    expect(content[0].type).toBe("blockquote");
    expect(content[0].content.map((p) => p.content[0].text)).toEqual(["Erster Absatz.", "Zweiter Absatz."]);
    expect(content[1].content[0].marks[0].attrs.href).toBe("#note/11111111-1111-1111-1111-111111111111");
  });

  it("opens the conversation around a hit without leaving the note", async () => {
    respond({ own: [hit()], assistant: [], legs: {} });
    await recallSelection(writer(PARAGRAPH));
    document.querySelector('[data-recall="conversation"]').click();
    expect(window.contextPanel.showFullConversation).toHaveBeenCalledWith("11111111-1111-1111-1111-111111111111");
    expect(window.app.handleContextItemClick).not.toHaveBeenCalled();
  });

  it("closes when the user moves to another note, and stays through a first save", async () => {
    respond({ own: [hit()], assistant: [], legs: {} });
    await recallSelection(writer(PARAGRAPH));
    window.dispatchEvent(new CustomEvent("agentic:note-current"));
    expect(document.getElementById("contextRecall").hidden).toBe(false);
    window.app.currentEditingNoteId = "note-2";
    window.dispatchEvent(new CustomEvent("agentic:note-current"));
    expect(document.getElementById("contextRecall").hidden).toBe(true);
  });

  it("omits an unreliable date from the quote's source line", () => {
    const w = writer(PARAGRAPH);
    quoteIntoNote(w.editor, hit({ date_reliable: false }), 5);
    expect(w.calls[0].content[1].content[0].text).toBe("↗ Samstage besprochen");
  });
});
