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
      const line = paragraphs[0].trim();
      // As text, `psql -h <your-ip>` would turn its placeholder into a tag and lose it.
      if (line.includes("<")) return token;
      const { lexer } = this;
      const queued = lexer.inlineQueue.length;
      const top = lexer.state.top;
      const tokens = lexer.blockTokens(line, []);
      lexer.state.top = top;
      // Resolve inline now: the lexer may merge the next token into a preceding
      // paragraph via the queue's last entry, which would otherwise be ours.
      for (const { src: s, tokens: t } of lexer.inlineQueue.splice(queued)) lexer.inlineTokens(s, t);
      // A link definition has no editor node; as text it would vanish.
      if (tokens.length !== 1 || tokens[0].type === "def") return token;
      const end = src.indexOf("\n");
      return { ...tokens[0], text: line, raw: end === -1 ? src : src.slice(0, end) };
    },
  },
});

export function noteMarkdownToHtml(markdown) {
  return noteMarked.parse(markdown || "");
}
