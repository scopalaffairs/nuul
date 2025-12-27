/**
 * FocusWriter - Tiptap-based Markdown Editor for Knowledge Base
 *
 * Focus Writer style: Minimalistisch, ungestört, mit intelligentem Context
 */

import { Editor } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import Placeholder from "@tiptap/extension-placeholder";
import Image from "@tiptap/extension-image";
import Link from "@tiptap/extension-link";
import Table from "@tiptap/extension-table";
import TableRow from "@tiptap/extension-table-row";
import TableHeader from "@tiptap/extension-table-header";
import TableCell from "@tiptap/extension-table-cell";
import TaskList from "@tiptap/extension-task-list";
import TaskItem from "@tiptap/extension-task-item";
import CodeBlockLowlight from "@tiptap/extension-code-block-lowlight";
import Mathematics from "@tiptap/extension-mathematics";
import { Markdown } from "tiptap-markdown";
import { marked } from "marked";
import { createLowlight } from "lowlight";
import { Video } from "./tiptap-video-extension.js";
import { Iframe } from "./tiptap-iframe-extension.js";
import { Audio } from "./tiptap-audio-extension.js";
import { PDF } from "./tiptap-pdf-extension.js";
import { DrawingModal } from "./drawing-modal.js";

// Import common languages for syntax highlighting
import javascript from "highlight.js/lib/languages/javascript";
import python from "highlight.js/lib/languages/python";
import typescript from "highlight.js/lib/languages/typescript";
import css from "highlight.js/lib/languages/css";
import xml from "highlight.js/lib/languages/xml"; // HTML
import json from "highlight.js/lib/languages/json";
import bash from "highlight.js/lib/languages/bash";
import sql from "highlight.js/lib/languages/sql";
import markdown from "highlight.js/lib/languages/markdown";

// Create lowlight instance with languages
const lowlight = createLowlight();
lowlight.register("javascript", javascript);
lowlight.register("python", python);
lowlight.register("typescript", typescript);
lowlight.register("css", css);
lowlight.register("html", xml);
lowlight.register("xml", xml);
lowlight.register("json", json);
lowlight.register("bash", bash);
lowlight.register("shell", bash);
lowlight.register("sql", sql);
lowlight.register("markdown", markdown);

export class FocusWriter {
  constructor(options = {}) {
    this.containerId = options.containerId || "focus-writer-container";
    this.onSave = options.onSave || null;
    this.onContentChange = options.onContentChange || null;
    this.autosaveDelay = options.autosaveDelay || 3000; // 3 seconds

    this.editor = null;
    this.autosaveTimer = null;
    this.currentNoteId = null;
    this.isDirty = false;

    this.init();
  }

  init() {
    const container = document.getElementById(this.containerId);
    if (!container) {
      console.error(`Container #${this.containerId} not found`);
      return;
    }

    // Create editor wrapper
    container.innerHTML = `
      <div class="focus-writer">
        <div class="editor-toolbar">
          <div class="toolbar-left">
            <button class="toolbar-btn" data-action="bold" title="Bold (Ctrl+B)">
              <strong>B</strong>
            </button>
            <button class="toolbar-btn" data-action="italic" title="Italic (Ctrl+I)">
              <em>I</em>
            </button>
            <button class="toolbar-btn" data-action="heading" title="Heading">
              H1
            </button>
            <span class="toolbar-divider"></span>
            <button class="toolbar-btn" data-action="bullet-list" title="Bullet List">
              •
            </button>
            <button class="toolbar-btn" data-action="ordered-list" title="Numbered List">
              1.
            </button>
            <button class="toolbar-btn" data-action="task-list" title="Task List">
              ☑
            </button>
            <span class="toolbar-divider"></span>
            <button class="toolbar-btn" data-action="code-block" title="Code Block">
              &lt;/&gt;
            </button>
            <button class="toolbar-btn" data-action="table" title="Insert Table">
              ⊞
            </button>
            <button class="toolbar-btn" data-action="math" title="Math Formula (KaTeX)">
              ∑
            </button>
            <span class="toolbar-divider"></span>
            <button class="toolbar-btn" data-action="link" title="Link">
              🔗
            </button>
            <button class="toolbar-btn" data-action="image" title="Image">
              🖼️
            </button>
            <button class="toolbar-btn" data-action="drawing" title="Zeichnen">
              <i class="fa-solid fa-pencil"></i>
            </button>
          </div>
          <div class="toolbar-right">
            <span class="save-indicator" id="saveIndicator">
              <span class="status-dot"></span>
              <span class="status-text">Bereit</span>
            </span>
            <button class="toolbar-btn primary" data-action="save" title="Save (Ctrl+S)">
              <i class="fa-solid fa-floppy-disk"></i>
            </button>
          </div>
        </div>
        <div class="editor-content" id="tiptapEditor"></div>
      </div>
    `;

    // Initialize Tiptap
    this.editor = new Editor({
      element: document.getElementById("tiptapEditor"),
      extensions: [
        StarterKit.configure({
          heading: {
            levels: [1, 2, 3],
          },
          codeBlock: false, // Disable default code block, use CodeBlockLowlight instead
        }),
        Placeholder.configure({
          placeholder: "...",
        }),
        Image.configure({
          inline: true,
          allowBase64: true,
        }),
        Video, // Custom video extension for .mp4, .mov, .webm
        Audio, // Custom audio extension for .mp3, .wav, .aif, etc.
        PDF, // Custom PDF extension with clickable preview
        Iframe, // Custom iframe extension for other embeds
        Link.configure({
          openOnClick: false,
          linkOnPaste: true,
        }),
        // Table support
        Table.configure({
          resizable: true,
        }),
        TableRow,
        TableHeader,
        TableCell,
        // Task lists
        TaskList,
        TaskItem.configure({
          nested: true,
        }),
        // Code blocks with syntax highlighting
        CodeBlockLowlight.configure({
          lowlight,
          defaultLanguage: "javascript",
        }),
        // Mathematics with KaTeX
        Mathematics.configure({
          katexOptions: {
            throwOnError: false,
            displayMode: false,
          },
        }),
        Markdown.configure({
          html: true, // Allow HTML in markdown
          transformPastedText: true, // Auto-convert pasted markdown
          transformCopiedText: true, // Copy as markdown
        }),
      ],
      content: "",
      autofocus: "end",
      editorProps: {
        attributes: {
          class: "focus-writer-editor",
        },
        handleDrop: (view, event, slice, moved) => {
          if (
            !moved &&
            event.dataTransfer &&
            event.dataTransfer.files &&
            event.dataTransfer.files.length > 0
          ) {
            event.preventDefault();
            this.handleFileDrop(event.dataTransfer.files);
            return true;
          }
          return false;
        },
      },
      onUpdate: ({ editor }) => {
        this.isDirty = true;
        this.updateSaveIndicator("unsaved");
        this.scheduleAutosave();

        if (this.onContentChange) {
          const markdown = editor.storage.markdown.getMarkdown();
          this.onContentChange(markdown, editor.getText());
        }
      },
    });

    // Setup toolbar actions
    this.setupToolbar();

    // Setup keyboard shortcuts
    this.setupKeyboardShortcuts();

    console.log("✅ FocusWriter initialized with Tiptap");
  }

  setupToolbar() {
    const toolbar = document.querySelector(".editor-toolbar");

    toolbar.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn) return;

      const action = btn.dataset.action;

      switch (action) {
        case "bold":
          this.editor.chain().focus().toggleBold().run();
          break;
        case "italic":
          this.editor.chain().focus().toggleItalic().run();
          break;
        case "heading":
          this.editor.chain().focus().toggleHeading({ level: 2 }).run();
          break;
        case "bullet-list":
          this.editor.chain().focus().toggleBulletList().run();
          break;
        case "ordered-list":
          this.editor.chain().focus().toggleOrderedList().run();
          break;
        case "task-list":
          this.editor.chain().focus().toggleTaskList().run();
          break;
        case "code-block":
          this.insertCodeBlock();
          break;
        case "table":
          this.insertTable();
          break;
        case "math":
          this.insertMath();
          break;
        case "link":
          this.addLink();
          break;
        case "image":
          this.addImage();
          break;
        case "drawing":
          this.openDrawing();
          break;
        case "save":
          this.save();
          break;
      }
    });
  }

  setupKeyboardShortcuts() {
    document.addEventListener("keydown", (e) => {
      // Ctrl+S / Cmd+S - Save
      if ((e.ctrlKey || e.metaKey) && e.key === "s") {
        e.preventDefault();
        this.save();
      }
    });
  }

  insertMediaNode(type, attrs) {
    /**
     * Insert media node robustly - handles NodeSelection (doesn't replace!)
     *
     * Problem: setImage() etc. REPLACE selected nodes instead of inserting
     * Solution: insertContentAt at proper position (after NodeSelection or at cursor)
     */
    const editor = this.editor;
    const { selection } = editor.state;

    // Position: if NodeSelection, insert AFTER the node, else at cursor
    const pos = selection?.node ? selection.to : selection.from;

    // Insert media node
    const ok = editor
      .chain()
      .focus()
      .insertContentAt(pos, { type, attrs })
      .run();

    if (!ok) {
      console.warn(`[FocusWriter] insertContentAt failed for type="${type}".`);
      console.warn("Available nodes:", Object.keys(editor.schema.nodes));
      console.warn("Tried to insert:", { type, attrs });
      return false;
    }

    // Add spacing based on whether node is inline or block
    const isInline = editor.schema.nodes[type]?.isInline ?? false;

    if (isInline) {
      // Inline nodes (like image with inline: true) - add space
      editor.chain().focus().insertContent(" ").run();
    } else {
      // Block nodes (pdf, video, audio) - add line break
      editor.chain().focus().enter().run();
    }

    return true;
  }

  addLink() {
    const url = prompt("URL eingeben:");
    if (url) {
      this.editor.chain().focus().setLink({ href: url }).run();
    }
  }

  addImage() {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/*";
    input.onchange = async (e) => {
      const file = e.target.files[0];
      if (file) {
        await this.uploadAndInsertImage(file);
      }
    };
    input.click();
  }

  insertCodeBlock() {
    // Prompt for language
    const language = prompt(
      "Sprache eingeben (z.B. javascript, python, html):",
      "javascript"
    );

    // Insert code block with language
    this.editor
      .chain()
      .focus()
      .insertContent({
        type: "codeBlock",
        attrs: {
          language: language || "javascript",
        },
      })
      .run();
  }

  insertTable() {
    // Insert a default 3x3 table
    this.editor
      .chain()
      .focus()
      .insertTable({ rows: 3, cols: 3, withHeaderRow: true })
      .run();
  }

  insertMath() {
    // Prompt for LaTeX formula
    const formula = prompt(
      "LaTeX-Formel eingeben (z.B. E = mc^2):",
      "E = mc^2"
    );

    if (formula) {
      // Insert inline math
      this.editor
        .chain()
        .focus()
        .insertContent({
          type: "mathematics",
          attrs: {
            latex: formula,
          },
        })
        .run();
    }
  }

  openDrawing() {
    const modal = new DrawingModal({
      onSave: async (dataURL) => {
        // Convert data URL to blob
        const blob = await this.dataURLToBlob(dataURL);
        const file = new File([blob], "drawing.png", { type: "image/png" });

        // Upload and insert
        await this.uploadAndInsertImage(file);
      },
    });

    modal.open();
  }

  dataURLToBlob(dataURL) {
    return fetch(dataURL).then((res) => res.blob());
  }

  async handleFileDrop(files) {
    for (const file of files) {
      if (file.type.startsWith("image/")) {
        await this.uploadAndInsertImage(file);
      } else if (file.type.startsWith("video/")) {
        await this.uploadAndInsertVideo(file);
      } else if (file.type === "application/pdf") {
        await this.uploadAndInsertPDF(file);
      } else if (file.type.startsWith("audio/")) {
        await this.uploadAndInsertAudio(file);
      } else {
        // Fallback for other file types
        await this.uploadAndInsertFile(file);
      }
    }
  }

  async uploadAndInsertImage(file) {
    try {
      this.updateSaveIndicator("uploading");

      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      const formData = new FormData();
      formData.append("file", file);

      const response = await fetch(`${API_BASE}/api/media/upload`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) throw new Error("Upload failed");

      const data = await response.json();
      const imageUrl = `${API_BASE}/api/media/render/${data.media_id}`;

      console.log("✅ Image uploaded:", imageUrl);

      // Insert image using robust helper (handles NodeSelection)
      const ok = this.insertMediaNode("image", { src: imageUrl });

      console.log("Image insert result:", ok);

      this.updateSaveIndicator("saved");
    } catch (error) {
      console.error("Image upload failed:", error);
      this.updateSaveIndicator("error");
      alert("Bild-Upload fehlgeschlagen: " + error.message);
    }
  }

  async uploadAndInsertFile(file) {
    try {
      this.updateSaveIndicator("uploading");

      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      const formData = new FormData();
      formData.append("file", file);

      const response = await fetch(`${API_BASE}/api/media/upload`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) throw new Error("Upload failed");

      const data = await response.json();
      const fileUrl = `${API_BASE}/api/media/render/${data.media_id}`;

      // Insert as link
      this.editor
        .chain()
        .focus()
        .insertContent(`<a href="${fileUrl}">${file.name}</a>`)
        .run();

      this.updateSaveIndicator("saved");
    } catch (error) {
      console.error("File upload failed:", error);
      this.updateSaveIndicator("error");
      alert("Datei-Upload fehlgeschlagen: " + error.message);
    }
  }

  async uploadAndInsertVideo(file) {
    try {
      this.updateSaveIndicator("uploading");

      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      const formData = new FormData();
      formData.append("file", file);

      const response = await fetch(`${API_BASE}/api/media/upload`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) throw new Error("Upload failed");

      const data = await response.json();
      const videoUrl = `${API_BASE}/api/media/render/${data.media_id}`;

      // Insert video using robust helper (handles NodeSelection)
      this.insertMediaNode("video", { src: videoUrl });

      this.updateSaveIndicator("saved");
      console.log("✅ Video uploaded and inserted:", videoUrl);
    } catch (error) {
      console.error("Video upload failed:", error);
      this.updateSaveIndicator("error");
      alert("Video-Upload fehlgeschlagen: " + error.message);
    }
  }

  async uploadAndInsertPDF(file) {
    try {
      this.updateSaveIndicator("uploading");

      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      const formData = new FormData();
      formData.append("file", file);

      const response = await fetch(`${API_BASE}/api/media/upload`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) throw new Error("Upload failed");

      const data = await response.json();
      const pdfUrl = `${API_BASE}/api/media/render/${data.media_id}`;

      // Insert PDF using robust helper (handles NodeSelection)
      this.insertMediaNode("pdf", { src: pdfUrl, filename: file.name });

      this.updateSaveIndicator("saved");
      console.log("✅ PDF uploaded and inserted:", pdfUrl);
    } catch (error) {
      console.error("PDF upload failed:", error);
      this.updateSaveIndicator("error");
      alert("PDF-Upload fehlgeschlagen: " + error.message);
    }
  }

  async uploadAndInsertAudio(file) {
    try {
      this.updateSaveIndicator("uploading");

      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      const formData = new FormData();
      formData.append("file", file);

      const response = await fetch(`${API_BASE}/api/media/upload`, {
        method: "POST",
        body: formData,
      });

      if (!response.ok) throw new Error("Upload failed");

      const data = await response.json();
      const audioUrl = `${API_BASE}/api/media/render/${data.media_id}`;

      // Insert audio using robust helper (handles NodeSelection)
      this.insertMediaNode("audio", { src: audioUrl });

      this.updateSaveIndicator("saved");
      console.log("✅ Audio uploaded and inserted:", audioUrl);
    } catch (error) {
      console.error("Audio upload failed:", error);
      this.updateSaveIndicator("error");
      alert("Audio-Upload fehlgeschlagen: " + error.message);
    }
  }

  scheduleAutosave() {
    clearTimeout(this.autosaveTimer);

    this.autosaveTimer = setTimeout(() => {
      if (this.isDirty) {
        this.save();
      }
    }, this.autosaveDelay);
  }

  async save() {
    if (!this.isDirty) {
      console.log("No changes to save");
      return;
    }

    // Get Markdown content (best for semantic search)
    const markdown = this.editor.storage.markdown.getMarkdown();
    const plainText = this.editor.getText();

    if (!plainText.trim()) {
      console.log("Empty content, skipping save");
      return;
    }

    try {
      this.updateSaveIndicator("saving");

      if (this.onSave) {
        this.currentNoteId = await this.onSave(markdown, plainText);
      } else {
        // Default save to backend
        this.currentNoteId = await this.saveToBackend(markdown);
      }

      this.isDirty = false;
      this.updateSaveIndicator("saved");

      console.log("✅ Note saved (Markdown):", this.currentNoteId);
    } catch (error) {
      console.error("Save failed:", error);
      this.updateSaveIndicator("error");
      alert("Speichern fehlgeschlagen: " + error.message);
    }
  }

  async saveToBackend(content) {
    const API_BASE =
      window.location.hostname === "localhost" ? "http://localhost:8000" : "";

    const response = await fetch(`${API_BASE}/api/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: this.getSessionId(),
        content: content,
        role: "user",
      }),
    });

    if (!response.ok) {
      const error = await response.text();
      throw new Error(`Save failed: ${response.status} - ${error}`);
    }

    const data = await response.json();
    return data.message_id || data.id;
  }

  getSessionId() {
    // Get or create session ID
    let sessionId = localStorage.getItem("agentic_session_id");
    if (!sessionId) {
      sessionId = `focus_${Date.now()}`;
      localStorage.setItem("agentic_session_id", sessionId);
    }
    return sessionId;
  }

  updateSaveIndicator(status) {
    const indicator = document.getElementById("saveIndicator");
    if (!indicator) return;

    const dot = indicator.querySelector(".status-dot");
    const text = indicator.querySelector(".status-text");

    indicator.className = "save-indicator";

    switch (status) {
      case "unsaved":
        indicator.classList.add("unsaved");
        text.textContent = "Nicht gespeichert";
        break;
      case "saving":
        indicator.classList.add("saving");
        text.textContent = "Speichern...";
        break;
      case "saved":
        indicator.classList.add("saved");
        text.textContent = "Gespeichert";
        setTimeout(() => this.updateSaveIndicator("ready"), 2000);
        break;
      case "uploading":
        indicator.classList.add("saving");
        text.textContent = "Uploading...";
        break;
      case "error":
        indicator.classList.add("error");
        text.textContent = "Fehler";
        setTimeout(() => this.updateSaveIndicator("unsaved"), 3000);
        break;
      default: // ready
        text.textContent = "Bereit";
    }
  }

  // Public API
  getContent() {
    // Return markdown for portability
    return this.editor.storage.markdown.getMarkdown();
  }

  setContent(content) {
    // Set content from markdown
    // Convert markdown to HTML using marked, then set as HTML
    // This is necessary because Tiptap's setContent expects HTML, not Markdown
    // The Markdown extension is for OUTPUT (getMarkdown), not INPUT

    try {
      // Convert markdown to HTML
      const html = marked.parse(content || "");

      // Set the HTML content
      this.editor.commands.setContent(html);
    } catch (error) {
      console.error("[FocusWriter] Failed to parse markdown:", error);
      // Fallback: set as plain text
      this.editor.commands.setContent(content || "");
    }

    this.isDirty = false;
  }

  getHTML() {
    // For preview purposes
    return this.editor.getHTML();
  }

  clear() {
    this.editor.commands.clearContent();
    this.currentNoteId = null;
    this.isDirty = false;
    this.updateSaveIndicator("ready");
  }

  focus() {
    this.editor.commands.focus();
  }

  destroy() {
    if (this.editor) {
      this.editor.destroy();
    }
    clearTimeout(this.autosaveTimer);
  }
}

export default FocusWriter;
