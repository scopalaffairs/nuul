import { describe, it, expect } from "vitest";
import { escapeHtml, formatMessageContent, stepsLabel, renderTurn, renderSteps, renderDialog } from "./conversation-render.js";

const turn = (over = {}) => ({
  type: "turn", message_id: "m1", role: "user", kind: "human",
  created_at: "2026-10-12T09:14:00Z", content: "hi", ...over,
});

describe("conversation-render", () => {
  it("escapes before formatting", () => {
    expect(renderTurn(turn({ content: "<img src=x onerror=alert(1)>" }))).not.toMatch(/<img/);
    expect(formatMessageContent("**<b>x</b>**")).toBe("<p><strong>&lt;b&gt;x&lt;/b&gt;</strong></p>\n");
    expect(escapeHtml('"&<')).toBe("&quot;&amp;&lt;");
  });

  it("renders a GFM table as a real table, with its cells' markup kept", () => {
    const html = formatMessageContent("| Gerät | Preis |\n|---|---:|\n| **Steckdose** | 15–20 € |");
    expect(html).toContain("<table>");
    expect(html).toContain("<th>Gerät</th>");
    expect(html).toContain('<td align="right">15–20 €</td>');
    expect(html).toContain("<strong>Steckdose</strong>");
  });

  it("labels a tool run with counts, most used first", () => {
    expect(stepsLabel({ count: 12, kinds: { tool_call: 6 }, tools: { Bash: 5, Read: 7 } }))
      .toBe("12 Tool-Schritte (Read ×7, Bash ×5)");
  });

  it("falls back to a plain step count without tools", () => {
    expect(stepsLabel({ count: 3, kinds: { thinking: 3 }, tools: {} })).toBe("3 Schritte");
  });

  it("labels subagent runs with the task prompt", () => {
    const label = stepsLabel({ count: 9, agent_id: "a1", label: "subagent", samples: [{ kind: "human", summary: "Prüfe die Tests" }] });
    expect(label).toBe("Subagent · Prüfe die Tests");
  });

  it("renders human and assistant turns with distinguishable classes", () => {
    expect(renderTurn(turn())).toContain("conv-turn--human");
    expect(renderTurn(turn({ role: "assistant", kind: "assistant" }))).toContain("conv-turn--assistant");
  });

  it("renders a steps row as an escaped button carrying its ids", () => {
    const html = renderSteps({ count: 2, first_message_id: 'a"b', agent_id: null, tools: { "<x>": 2 } });
    expect(html).toContain('class="conv-steps"');
    expect(html).toContain('data-first="a&quot;b"');
    expect(html).not.toContain("<x>");
  });

  it("renders a mixed dialog in order", () => {
    const html = renderDialog([turn({ content: "one" }), { type: "steps", count: 1, first_message_id: "s" }, turn({ content: "two" })]);
    expect(html.indexOf("one")).toBeLessThan(html.indexOf("conv-steps"));
    expect(html.indexOf("conv-steps")).toBeLessThan(html.indexOf("two"));
  });

  it("gives every turn one edit button and steps none; the id stays escaped", () => {
    const html = renderDialog([turn({ message_id: 'a"b' }), turn({ role: "assistant", kind: "assistant" }), { type: "steps", count: 1, first_message_id: "s", tools: {} }]);
    expect(html.match(/class="conv-turn-edit"/g)).toHaveLength(2);
    expect(html).toContain('data-message-id="a&quot;b"');
  });
});
