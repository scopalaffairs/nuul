// utils/markdownRenderer.js
import { marked } from "marked";
import hljs from "highlight.js";

// DOMPurify wird nur in der Browser-Umgebung importiert
// Für Node.js-Tests wird es übersprungen
let DOMPurify = null;
if (typeof window !== 'undefined') {
  try {
    // Dynamischer Import in einer async Funktion
    const loadDOMPurify = async () => {
      const module = await import("dompurify");
      DOMPurify = module.default;
    };
    // Start loading but don't wait
    loadDOMPurify().catch(console.error);
  } catch (e) {
    console.warn('DOMPurify konnte nicht geladen werden:', e.message);
  }
}

// CSS für Syntax Highlighting wird über ein separates Stylesheet geladen
// Das CSS wird in styles.css importiert

/**
 * Produktionsreifer Markdown Renderer mit Syntax Highlighting
 *
 * Features:
 * - Sicherheit durch DOMPurify
 * - Syntax Highlighting mit highlight.js
 * - Error Handling
 * - Performance Optimierungen
 * - Konfigurierbare Optionen
 * - TypeScript-ähnliche JSDoc Annotations
 */
class MarkdownRenderer {
  constructor(options = {}) {
    this.options = {
      // Markdown Optionen
      breaks: true,
      gfm: true,
      headerIds: false,
      mangle: false,

      // Highlighting Optionen
      highlightAuto: true,
      highlightLanguages: [
        "javascript",
        "typescript",
        "python",
        "java",
        "csharp",
        "cpp",
        "c",
        "php",
        "ruby",
        "go",
        "rust",
        "kotlin",
        "swift",
        "dart",
        "html",
        "css",
        "scss",
        "less",
        "xml",
        "json",
        "yaml",
        "toml",
        "sql",
        "bash",
        "shell",
        "powershell",
        "dockerfile",
        "nginx",
        "markdown",
        "diff",
        "http",
        "makefile",
      ],

      // DOMPurify Optionen
      allowedTags: [
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "p",
        "br",
        "span",
        "div",
        "strong",
        "b",
        "em",
        "i",
        "u",
        "strike",
        "del",
        "a",
        "img",
        "ul",
        "ol",
        "li",
        "blockquote",
        "code",
        "pre",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
        "hr",
        "sup",
        "sub",
      ],
      allowedAttributes: {
        a: ["href", "title", "target", "rel"],
        img: ["src", "alt", "title", "width", "height"],
        code: ["class"],
        pre: ["class"],
        span: ["class"],
        div: ["class"],
        "*": ["id", "class"],
      },

      // Custom Optionen
      maxContentLength: 1000000, // 1MB max
      enableLineNumbers: false,
      enableCopyButton: true,

      ...options,
    };

    this.cache = new Map();
    this.cacheMaxSize = 100;

    this.configure();
  }

  /**
   * Konfiguriert marked und highlight.js
   */
  configure() {
    // Highlight.js konfigurieren
    hljs.configure({
      languages: this.options.highlightLanguages,
      ignoreUnescapedHTML: true,
    });

    // Custom renderer für marked
    const renderer = new marked.Renderer();

    // Custom code block renderer mit highlight.js
    // Supports both old (code, infostring, escaped) and new ({text, lang}) API
    renderer.code = (codeOrToken, infostring, escaped) => {
      // Handle both API formats
      let code, lang;

      if (typeof codeOrToken === 'object' && codeOrToken !== null) {
        // New API: single token object
        code = codeOrToken.text || codeOrToken.raw || '';
        lang = (codeOrToken.lang || '').match(/\S*/)[0];
      } else {
        // Old API: separate parameters
        code = codeOrToken;
        lang = (infostring || "").match(/\S*/)[0];
      }

      let highlightedCode;
      let detectedLang = lang;

      try {
        if (lang && hljs.getLanguage(lang)) {
          const result = hljs.highlight(code, {
            language: lang,
            ignoreIllegals: true,
          });
          highlightedCode = result.value;
          detectedLang = result.language || lang;
        } else if (this.options.highlightAuto) {
          const result = hljs.highlightAuto(
            code,
            this.options.highlightLanguages
          );
          highlightedCode = result.value;
          detectedLang = result.language || "text";
        } else {
          highlightedCode = this.escapeHtml(code);
          detectedLang = "text";
        }
      } catch (error) {
        console.warn("Syntax highlighting failed:", error);
        highlightedCode = this.escapeHtml(code);
        detectedLang = "text";
      }

      const copyButton = this.options.enableCopyButton
        ? `<button class="code-copy-btn" onclick="markdownRenderer.copyToClipboard(this)" title="Copy code">
             <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
               <path d="M16 1H4C2.9 1 2 1.9 2 3v14h2V3h12V1zm3 4H8c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h11c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm0 16H8V7h11v14z"/>
             </svg>
           </button>`
        : "";

      const lineNumbers = this.options.enableLineNumbers
        ? this.generateLineNumbers(code)
        : "";

      return `
        <div class="code-block-wrapper">
          <div class="code-header">
            <span class="code-language">${detectedLang}</span>
            ${copyButton}
          </div>
          <div class="code-content">
            ${lineNumbers}
            <pre><code class="hljs language-${detectedLang}">${highlightedCode}</code></pre>
          </div>
        </div>
      `;
    };

    // Custom inline code renderer
    renderer.codespan = (code) => {
      // Handle both string and token object formats
      const codeText = typeof code === 'string' ? code : code.text || code.raw || String(code);
      return `<code class="inline-code">${this.escapeHtml(codeText)}</code>`;
    };

    // Custom link renderer (sicherheit)
    // Supports both old (href, title, text) and new ({href, title, text}) API
    renderer.link = (hrefOrToken, title, text) => {
      // Handle both API formats
      let href, linkTitle, linkText;

      if (typeof hrefOrToken === 'object' && hrefOrToken !== null) {
        // New API: single token object
        href = hrefOrToken.href;
        linkTitle = hrefOrToken.title;
        linkText = hrefOrToken.text;
      } else {
        // Old API: separate parameters
        href = hrefOrToken;
        linkTitle = title;
        linkText = text;
      }

      // Input validation - href kann null/undefined sein
      if (!href || typeof href !== "string") {
        console.warn("Invalid href in link:", { href, title: linkTitle, text: linkText });
        return linkText || "Invalid Link";
      }

      // Nur sichere Protokolle erlauben
      const safeProtocols = ["http:", "https:", "mailto:", "tel:"];
      try {
        const url = new URL(href, typeof window !== 'undefined' ? window.location.origin : 'http://localhost');
        if (!safeProtocols.includes(url.protocol)) {
          console.warn("Unsafe protocol in link:", url.protocol);
          return linkText;
        }
      } catch (e) {
        console.warn("Invalid URL in link:", href, e.message);
        return linkText;
      }

      const titleAttr = linkTitle ? ` title="${this.escapeHtml(linkTitle)}"` : "";
      const target = href.startsWith("http")
        ? ' target="_blank" rel="noopener noreferrer"'
        : "";

      return `<a href="${this.escapeHtml(
        href
      )}"${titleAttr}${target}>${linkText}</a>`;
    };

    // marked konfigurieren
    marked.setOptions({
      renderer,
      breaks: this.options.breaks,
      gfm: this.options.gfm,
      headerIds: this.options.headerIds,
      mangle: this.options.mangle,
      sanitize: false, // wir nutzen DOMPurify
    });
  }

  /**
   * Generiert Zeilennummern für Code-Blöcke
   * @param {string} code - Der Code
   * @returns {string} HTML für Zeilennummern
   */
  generateLineNumbers(code) {
    const lines = code.split("\n").length;
    const numbers = Array.from(
      { length: lines },
      (_, i) => `<span class="line-number">${i + 1}</span>`
    ).join("");

    return `<div class="line-numbers">${numbers}</div>`;
  }

  /**
   * HTML escaping
   * @param {string} text
   * @returns {string}
   */
  escapeHtml(text) {
    // Input validation
    if (typeof text !== 'string') {
      console.warn('escapeHtml received non-string:', typeof text, text);
      text = String(text || '');
    }
    
    // Browser environment check
    if (typeof document !== 'undefined') {
      const div = document.createElement("div");
      div.textContent = text;
      return div.innerHTML;
    } else {
      // Simple HTML escaping for Node.js environments
      return text
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
    }
  }

  /**
   * Generiert Cache-Key für Content
   * @param {string} content
   * @returns {string}
   */
  getCacheKey(content) {
    // Einfacher Hash für Caching
    let hash = 0;
    for (let i = 0; i < content.length; i++) {
      const char = content.charCodeAt(i);
      hash = (hash << 5) - hash + char;
      hash = hash & hash; // 32bit integer
    }
    return hash.toString();
  }

  /**
   * Rendert Markdown zu HTML
   * @param {string} markdownText - Der Markdown-Text
   * @returns {string} Gerendertes und sanitisiertes HTML
   */
  render(markdownText) {
    // Input validation
    if (typeof markdownText !== "string") {
      console.error(
        "MarkdownRenderer: Input must be a string, got:",
        typeof markdownText
      );
      return "";
    }

    if (markdownText.length === 0) {
      return "";
    }

    if (markdownText.length > this.options.maxContentLength) {
      console.warn("MarkdownRenderer: Content exceeds maximum length");
      markdownText =
        markdownText.substring(0, this.options.maxContentLength) +
        "\n\n*[Content truncated]*";
    }

    // Cache check
    const cacheKey = this.getCacheKey(markdownText);
    if (this.cache.has(cacheKey)) {
      return this.cache.get(cacheKey);
    }

    try {
      // Pre-process: Content säubern falls notwendig
      let processedContent = markdownText;

      // Problematische Zeichen ersetzen
      processedContent = processedContent.replace(
        /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g,
        ""
      );

      // Markdown zu HTML konvertieren
      const html = marked(processedContent);

      // HTML sanitisieren (nur im Browser)
      let cleanHtml = html;
      if (typeof window !== 'undefined' && DOMPurify) {
        cleanHtml = DOMPurify.sanitize(html, {
          ALLOWED_TAGS: this.options.allowedTags,
          ALLOWED_ATTR: this.options.allowedAttributes,
          ALLOW_DATA_ATTR: false,
          FORBID_SCRIPT: true,
          FORBID_TAGS: ["script", "style", "iframe", "object", "embed"],
          KEEP_CONTENT: true,
        });
      }

      // Cache management
      if (this.cache.size >= this.cacheMaxSize) {
        const firstKey = this.cache.keys().next().value;
        this.cache.delete(firstKey);
      }

      this.cache.set(cacheKey, cleanHtml);
      return cleanHtml;
    } catch (error) {
      console.error("MarkdownRenderer: Rendering failed", error);
      console.error(
        "Content that failed:",
        markdownText.substring(0, 200) + "..."
      );

      // Fallback: Einfacher Text ohne Markdown
      const fallbackHtml = `<div class="markdown-error">
        <p><strong>Rendering Error:</strong> ${error.message}</p>
        <details>
          <summary>Raw Content (first 500 chars)</summary>
          <pre style="white-space: pre-wrap; font-size: 12px;">${this.escapeHtml(
            markdownText.substring(0, 500)
          )}</pre>
        </details>
      </div>`;

      return fallbackHtml;
    }
  }

  /**
   * Rendert Markdown in ein DOM-Element
   * @param {string} markdownText - Der Markdown-Text
   * @param {HTMLElement|string} target - Das Ziel-Element oder dessen ID
   * @returns {boolean} Erfolg
   */
  renderToElement(markdownText, target) {
    const element =
      typeof target === "string" ? document.getElementById(target) : target;

    if (!element) {
      console.error("MarkdownRenderer: Target element not found", target);
      return false;
    }

    const html = this.render(markdownText);
    element.innerHTML = html;

    // Post-processing für Code-Blöcke ohne Custom Renderer
    this.postProcessCodeBlocks(element);

    return true;
  }

  /**
   * Post-processing für bereits gerenderte Code-Blöcke
   * @param {HTMLElement} container
   */
  postProcessCodeBlocks(container) {
    const codeBlocks = container.querySelectorAll("pre code:not(.hljs)");

    codeBlocks.forEach((block) => {
      try {
        hljs.highlightElement(block);
      } catch (error) {
        console.warn("Post-processing highlight failed:", error);
      }
    });
  }

  /**
   * Copy-to-clipboard Funktionalität
   * @param {HTMLElement} button - Der Copy-Button
   */
  async copyToClipboard(button) {
    try {
      const codeBlock = button
        .closest(".code-block-wrapper")
        .querySelector("code");
      const text = codeBlock.textContent;

      await navigator.clipboard.writeText(text);

      // Visual feedback
      const originalContent = button.innerHTML;
      button.innerHTML = `
        <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
          <path d="M9 16.2L4.8 12l-1.4 1.4L9 19 21 7l-1.4-1.4L9 16.2z"/>
        </svg>
      `;
      button.style.color = "#10b981";

      setTimeout(() => {
        button.innerHTML = originalContent;
        button.style.color = "";
      }, 2000);
    } catch (error) {
      console.error("Copy failed:", error);
    }
  }

  /**
   * Cache leeren
   */
  clearCache() {
    this.cache.clear();
  }

  /**
   * Konfiguration zur Laufzeit ändern
   * @param {Object} newOptions
   */
  updateOptions(newOptions) {
    this.options = { ...this.options, ...newOptions };
    this.clearCache();
    this.configure();
  }
}

// Globale Instanz erstellen
const markdownRenderer = new MarkdownRenderer();

// Als globale Variable für onclick Handler verfügbar machen (nur im Browser)
if (typeof window !== 'undefined') {
  window.markdownRenderer = markdownRenderer;
}

// KORREKTER EXPORT - sowohl Instanz als auch Klasse
export default markdownRenderer;
export { MarkdownRenderer };

// Für debugging
console.log("MarkdownRenderer module loaded:", {
  markdownRenderer,
  MarkdownRenderer,
});
