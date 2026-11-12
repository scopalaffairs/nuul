import { Marked, Tokenizer } from "marked";

// Imported chats carry heading lines indented 4+ spaces ("        1. Chemical
// Structure"). CommonMark reads those as code. The app's own serializer only
// ever writes fences, so a lone indented line is text.
const noteMarked = new Marked({
  tokenizer: {
    code(src) {
      const token = Tokenizer.prototype.code.call(this, src);
      if (!token) return token;
      // Several such lines separated by blank lines arrive as one code token.
      // Adjacent lines mean real code; otherwise hand back only the first line.
      const paragraphs = token.text.split(/\n\s*\n/);
      if (paragraphs.some((p) => p.includes("\n"))) return token;
      const tokens = this.lexer.blockTokens(paragraphs[0].trim(), []);
      if (tokens.length !== 1) return token;
      const end = src.indexOf("\n");
      return { ...tokens[0], raw: end === -1 ? src : src.slice(0, end + 1) };
    },
  },
});

export function noteMarkdownToHtml(markdown) {
  return noteMarked.parse(markdown || "");
}
