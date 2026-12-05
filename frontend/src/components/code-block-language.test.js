import { describe, expect, it } from "vitest";
import { Editor } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import { createLowlightCodeBlock } from "./lowlight-code-block.js";
import { createCodeBlockNodeView } from "./tiptap-codeblock-nodeview.js";

function load(html) {
  const element = document.createElement("div");
  const editor = new Editor({
    element,
    extensions: [
      StarterKit.configure({ codeBlock: false }),
      createLowlightCodeBlock(createCodeBlockNodeView),
    ],
    content: html,
  });
  const runBtn = element.querySelector(".code-run-btn");
  const lang = editor.getJSON().content[0].attrs.language;
  editor.destroy();
  return { runBtn, lang };
}

describe("code block default language", () => {
  it("an unlabeled block is not javascript and has no run button", () => {
    const { runBtn, lang } = load("<pre><code>1. Chemical Structure</code></pre>");
    expect(lang).toBeNull();
    expect(runBtn.classList.contains("on")).toBe(false);
  });

  it("a language-javascript block keeps its run button", () => {
    const { runBtn, lang } = load('<pre><code class="language-javascript">let a = 1;</code></pre>');
    expect(lang).toBe("javascript");
    expect(runBtn.classList.contains("on")).toBe(true);
  });
});
