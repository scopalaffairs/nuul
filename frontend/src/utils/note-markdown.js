import { Marked, Tokenizer } from "marked";

// Imported chats carry heading lines indented 4+ spaces ("        1. Chemical
// Structure"). CommonMark reads those as code. The app's own serializer only
// ever writes fences, so a lone indented line is text.
const noteMarked = new Marked({
  tokenizer: {
    code(src) {
      const token = Tokenizer.prototype.code.call(this, src);
      if (!token || token.text.includes("\n")) return token;
      const tokens = this.lexer.blockTokens(token.text.trim(), []);
      if (tokens.length !== 1) return token;
      return { ...tokens[0], raw: token.raw };
    },
  },
});

export function noteMarkdownToHtml(markdown) {
  return noteMarked.parse(markdown || "");
}
