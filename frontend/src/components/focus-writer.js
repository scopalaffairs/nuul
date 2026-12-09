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
import CodeBlock from "@tiptap/extension-code-block";
// CodeBlockLowlight, lowlight and the highlight.js grammars are NOT imported
// here on purpose — see lowlight-code-block.js, which _buildExtensions()
// reaches through import() and only off-phone. The extension's published
// bundle inlines the highlight.js engine, so importing it statically costs
// weight even before `lowlight` itself (67 kB) is counted.
// Mathematics is NOT imported here on purpose — it pulls katex, the second
// largest chunk in the build (259 kB), into the entry's static import set and
// therefore into index.html's modulepreloads. It is loaded on demand from
// _buildExtensions(), and only off-phone.
import Underline from "@tiptap/extension-underline";
import TextAlign from "@tiptap/extension-text-align";
import Color from "@tiptap/extension-color";
import TextStyle from "@tiptap/extension-text-style";
import Highlight from "@tiptap/extension-highlight";
// BubbleMenu (tippy + popper, 35 kB, never used on phone) and tiptap-markdown
// (markdown-it and friends, ~110 kB) are NOT imported here on purpose: both
// arrive through import() in _buildExtensions(), off the boot path.
// `marked` is NOT imported here on purpose — see setContent(), which reaches
// it through import(). It is 38 kB of the entry chunk and is only ever used
// to open an *existing* note, a path that already waits on a fetch.
import { Video } from "./tiptap-video-extension.js";
// Iframe joins the editor during asynchronous extension setup.
import { Audio } from "./tiptap-audio-extension.js";
// PDF joins the editor during asynchronous extension setup.
import { createCodeBlockNodeView } from "./tiptap-codeblock-nodeview.js";
import toast from "../utils/toast.js";
// DrawingModal (p5.brush), FileUploadModal and LookupCard are loaded on first
// use — see openDrawing(), openFileUpload() and _getLookupCard(). None of them
// is on the writing path, so they stay out of the entry chunk.
import { NoteLinkAutocomplete } from "./note-link-autocomplete.js";
import { hasSavableContent } from "../utils/has-savable-content.js";
import { confirmAction } from "../utils/confirm.js";
import { openSheet } from "./sheet.js";
import { OVERFLOW_ACTIONS } from "./toolbar-actions.js";
import viewport from "../services/viewport.js";
import { buildEditorPhoneConfig } from "./editor-phone-config.js";
import { icon } from "../assets/icons.js";
import { getOrCreateSessionId, startNewSession } from "../utils/session-id.js";
import { t } from "../i18n.js";

// The text colours the picker offers. They are the user's choice, not chrome.
const TEXT_COLORS = [
  ["focusWriter.colorRed", "#ef4444"],
  ["focusWriter.colorOrange", "#f59e0b"],
  ["focusWriter.colorGreen", "#10b981"],
  ["focusWriter.colorBlue", "#3b82f6"],
  ["focusWriter.colorViolet", "#8b5cf6"],
  ["focusWriter.colorPink", "#ec4899"],
];

/** Pasted pages bring their own theme's text colour (white from a dark
 *  Instagram), unreadable on ours. Copies within the editor keep theirs. */
export function stripPastedColors(html) {
  if (html.includes("data-pm-slice")) return html;
  const doc = new DOMParser().parseFromString(html, "text/html");
  doc.querySelectorAll("[style]").forEach((el) => el.style.removeProperty("color"));
  return doc.body.innerHTML;
}

export function noteNavigationMarkup() {
  return `
    <div class="note-navigation" role="group" aria-label="${t("focusWriter.noteNavigation")}">
      <button class="toolbar-btn" data-action="note-back" aria-label="${t("focusWriter.notePrev")}" title="${t("focusWriter.notePrev")}" disabled>
        <span class="mono-symbol" aria-hidden="true">←</span>
      </button>
      <button class="toolbar-btn" data-action="note-forward" aria-label="${t("focusWriter.noteNext")}" title="${t("focusWriter.noteNext")}" disabled>
        <span class="mono-symbol" aria-hidden="true">→</span>
      </button>
      <button class="toolbar-btn" data-action="new-session" aria-label="${t("focusWriter.newSession")}" title="${t("focusWriter.newSession")}">
        ${icon("file-circle-plus")}
      </button>
    </div>`;
}

export class FocusWriter {
  constructor(options = {}) {
    this.containerId = options.containerId || "ws-editor";
    this.onSave = options.onSave || null;
    this.onDelete = options.onDelete || null;
    this.onNavigateBack = options.onNavigateBack || null;
    this.onNavigateForward = options.onNavigateForward || null;
    this.onNewSession = options.onNewSession || null;
    this.onFocusFullscreen = options.onFocusFullscreen || null;
    this.onExportMarkdown = options.onExportMarkdown || null;
    this.onContentChange = options.onContentChange || null;
    this.autosaveDelay = options.autosaveDelay || 3000; // 3 seconds

    this.editor = null;
    this.bubbleMenuElement = null;
    this.autosaveTimer = null;
    this.currentNoteId = null;
    this.isDirty = false;
    this.changeVersion = 0;
    this._saveInFlight = null;
    this._flushOnHide();

    /**
     * Resolves once init() has finished — i.e. once `this.editor` exists.
     *
     * init() is asynchronous because off-phone it awaits the katex chunk
     * before `new Editor()` (see _buildExtensions()). The constructor cannot
     * await, so callers that touch the Tiptap editor go through _whenReady()
     * instead. The .catch() is deliberate: without it an init failure would
     * surface as an unhandled rejection on a promise nobody holds, instead of
     * the loud synchronous throw it used to be.
     */
    this.ready = this.init().catch((err) => {
      console.error("[FocusWriter] Initialisierung fehlgeschlagen:", err);
    });
  }

  /**
   * Awaits init() and reports whether there is an editor to talk to.
   *
   * Returns false when init() bailed out (no container) or threw, so every
   * public method can early-return instead of dereferencing null — the same
   * outcome the synchronous version produced by never being callable at all.
   */
  async _whenReady() {
    await this.ready;
    return !!this.editor;
  }

  async init() {
    const container = document.getElementById(this.containerId);
    if (!container) {
      console.error(`Container #${this.containerId} not found`);
      return;
    }

    // Create editor wrapper with modern redesigned toolbar
    container.innerHTML = `
      <div class="focus-writer">
        <div class="editor-toolbar workspace-bar">
          <div class="toolbar-left">
            <!-- History Controls -->
            <button class="toolbar-btn" data-action="undo" aria-label="${t("focusWriter.undo")}" title="${t("focusWriter.undo")}">
              ${icon("rotate-left")}
            </button>
            <button class="toolbar-btn" data-action="redo" aria-label="${t("focusWriter.redo")}" title="${t("focusWriter.redo")}">
              ${icon("rotate-right")}
            </button>

            <span class="toolbar-divider"></span>

            <!-- Text Formatting -->
            <button class="toolbar-btn" data-action="bold" aria-label="${t("focusWriter.bold")}" title="${t("focusWriter.bold")}">
              ${icon("bold")}
            </button>
            <button class="toolbar-btn" data-action="italic" aria-label="${t("focusWriter.italic")}" title="${t("focusWriter.italic")}">
              ${icon("italic")}
            </button>
            <button class="toolbar-btn" data-action="underline" aria-label="${t("focusWriter.underline")}" title="${t("focusWriter.underline")}">
              ${icon("underline")}
            </button>
            <button class="toolbar-btn" data-action="strike" aria-label="${t("focusWriter.strike")}" title="${t("focusWriter.strike")}">
              ${icon("strikethrough")}
            </button>

            <!-- Heading Dropdown -->
            <div class="toolbar-dropdown" data-dropdown="heading">
              <button class="toolbar-btn dropdown-toggle" aria-label="${t("focusWriter.heading")}" title="${t("focusWriter.heading")}">
                ${icon("heading")}
                ${icon("caret-down", { size: 10, className: "dropdown-icon" })}
              </button>
              <div class="dropdown-menu">
                <button data-action="paragraph">${t("focusWriter.headingNormal")}</button>
                <button data-action="heading-1">${t("focusWriter.heading1")}</button>
                <button data-action="heading-2">${t("focusWriter.heading2")}</button>
                <button data-action="heading-3">${t("focusWriter.heading3")}</button>
              </div>
            </div>

            <span class="toolbar-divider"></span>

            <!-- Lists -->
            <button class="toolbar-btn" data-action="bullet-list" aria-label="${t("focusWriter.bulletList")}" title="${t("focusWriter.bulletList")}">
              ${icon("list-ul")}
            </button>
            <button class="toolbar-btn" data-action="ordered-list" aria-label="${t("focusWriter.orderedList")}" title="${t("focusWriter.orderedList")}">
              ${icon("list-ol")}
            </button>
            <button class="toolbar-btn" data-action="task-list" aria-label="${t("focusWriter.taskList")}" title="${t("focusWriter.taskList")}">
              ${icon("list-check")}
            </button>

            <span class="toolbar-divider"></span>

            <!-- Text Alignment -->
            <button class="toolbar-btn" data-action="align-left" aria-label="${t("focusWriter.alignLeft")}" title="${t("focusWriter.alignLeft")}">
              ${icon("align-left")}
            </button>
            <button class="toolbar-btn" data-action="align-center" aria-label="${t("focusWriter.alignCenter")}" title="${t("focusWriter.alignCenter")}">
              ${icon("align-center")}
            </button>
            <button class="toolbar-btn" data-action="align-right" aria-label="${t("focusWriter.alignRight")}" title="${t("focusWriter.alignRight")}">
              ${icon("align-right")}
            </button>

            <span class="toolbar-divider"></span>

            <!-- Color & Highlight -->
            <div class="toolbar-dropdown" data-dropdown="color">
              <button class="toolbar-btn dropdown-toggle" aria-label="${t("focusWriter.textColor")}" title="${t("focusWriter.textColor")}">
                ${icon("palette")}
                ${icon("caret-down", { size: 10, className: "dropdown-icon" })}
              </button>
              <div class="dropdown-menu color-picker">
                <div class="color-grid">
                  <button class="color-btn" data-color="" aria-label="${t("focusWriter.colorDefault")}" title="${t("focusWriter.colorDefault")}" style="background: transparent; border: 1px solid var(--text-muted);">
                    ${icon("xmark", { size: 14 })}
                  </button>
                  ${TEXT_COLORS.map(([nameKey, hex]) => `<button class="color-btn" data-color="${hex}" aria-label="${t(nameKey)}" title="${t(nameKey)}" style="background: ${hex};"></button>`).join("")}
                </div>
                <div class="dropdown-divider"></div>
                <button class="dropdown-item" data-action="highlight">
                  ${icon("highlighter")} ${t("focusWriter.highlight")}
                </button>
              </div>
            </div>

            <!-- Insert Dropdown -->
            <div class="toolbar-dropdown" data-dropdown="insert">
              <button class="toolbar-btn dropdown-toggle" aria-label="${t("focusWriter.insert")}" title="${t("focusWriter.insert")}">
                ${icon("plus")}
                ${icon("caret-down", { size: 10, className: "dropdown-icon" })}
              </button>
              <div class="dropdown-menu">
                <button data-action="link">
                  ${icon("link")} ${t("focusWriter.link")}
                </button>
                <button data-action="image">
                  ${icon("image")} ${t("focusWriter.image")}
                </button>
                <button data-action="video">
                  ${icon("video")} ${t("focusWriter.video")}
                </button>
                <button data-action="audio">
                  ${icon("music")} ${t("focusWriter.audio")}
                </button>
                <button data-action="pdf">
                  ${icon("file-pdf")} ${t("focusWriter.pdf")}
                </button>
                <button data-action="drawing">
                  ${icon("pencil")} ${t("focusWriter.drawing")}
                </button>
                <div class="dropdown-divider"></div>
                <button data-action="code-block">
                  ${icon("code")} ${t("focusWriter.codeBlock")}
                </button>
                <button data-action="table">
                  ${icon("table")} ${t("focusWriter.table")}
                </button>
                <button data-action="math">
                  ${icon("square-root-variable")} ${t("focusWriter.formula")}
                </button>
              </div>
            </div>
          </div>

          <div class="toolbar-right">
            <button class="toolbar-btn" data-action="upload-files" aria-label="${t("focusWriter.uploadFiles")}" title="${t("focusWriter.uploadFiles")}">
              ${icon("file-arrow-up")}
            </button>
            ${noteNavigationMarkup()}
            <span class="toolbar-divider"></span>
            <button class="toolbar-btn" data-action="focus-fullscreen" aria-label="${t("focusWriter.fullFocus")}" title="${t("focusWriter.fullFocus")}">
              ${icon("expand")}
            </button>
            <button class="toolbar-btn" data-action="export-markdown" aria-label="${t("focusWriter.exportMarkdown")}" title="${t("focusWriter.exportMarkdown")}">
              ${icon("file-arrow-down")}
            </button>
            <button class="toolbar-btn primary" data-action="save" aria-label="${t("focusWriter.save")}" title="${t("focusWriter.save")}">
              ${icon("floppy-disk")}
            </button>
            <button class="toolbar-btn toolbar-overflow" data-action="overflow" aria-label="${t("focusWriter.moreTools")}" title="${t("focusWriter.moreTools")}">
              ${icon("ellipsis")}
            </button>
          </div>
        </div>

        <!-- Bubble Menu for text selection -->
        <div class="bubble-menu" id="bubbleMenu">
          <button class="bubble-btn" data-action="bold" aria-label="${t("focusWriter.boldPlain")}" title="${t("focusWriter.boldPlain")}">
            ${icon("bold")}
          </button>
          <button class="bubble-btn" data-action="italic" aria-label="${t("focusWriter.italicPlain")}" title="${t("focusWriter.italicPlain")}">
            ${icon("italic")}
          </button>
          <button class="bubble-btn" data-action="underline" aria-label="${t("focusWriter.underlinePlain")}" title="${t("focusWriter.underlinePlain")}">
            ${icon("underline")}
          </button>
          <button class="bubble-btn" data-action="strike" aria-label="${t("focusWriter.strike")}" title="${t("focusWriter.strike")}">
            ${icon("strikethrough")}
          </button>
          <span class="bubble-divider"></span>
          <button class="bubble-btn" data-action="link" aria-label="${t("focusWriter.link")}" title="${t("focusWriter.link")}">
            ${icon("link")}
          </button>
          <button class="bubble-btn" data-action="colors" aria-label="${t("focusWriter.textColor")}" title="${t("focusWriter.textColor")}" aria-expanded="false">
            ${icon("palette")}
          </button>
          <span class="bubble-divider"></span>
          <button class="bubble-btn" data-action="lookup" aria-label="${t("focusWriter.lookup")}" title="${t("focusWriter.lookup")}">
            ${icon("book-open")}
          </button>
          <button class="bubble-btn" data-action="recall" aria-label="${t("focusWriter.recall")}" title="${t("focusWriter.recall")}">
            ${icon("brain")}
          </button>
          <div class="bubble-colors">
            <button class="bubble-btn" data-action="color" data-color="" aria-label="${t("focusWriter.colorDefault")}" title="${t("focusWriter.colorDefault")}">
              ${icon("xmark")}
            </button>
            ${TEXT_COLORS.map(([nameKey, hex]) => `<button class="bubble-btn" data-action="color" data-color="${hex}" aria-label="${t(nameKey)}" title="${t(nameKey)}"><span class="bubble-swatch" style="background: ${hex};"></span></button>`).join("")}
            <button class="bubble-btn" data-action="highlight" aria-label="${t("focusWriter.highlight")}" title="${t("focusWriter.highlight")}">
              ${icon("highlighter")}
            </button>
          </div>
        </div>

        <div class="note-meta" id="noteMeta" hidden></div>

        <div class="editor-content">
          <section class="browser-source-preview" id="browserSourcePreview" hidden></section>
          <div id="tiptapEditor"></div>
        </div>
      </div>
    `;

    // Initialize Tiptap
    this.bubbleMenuElement = document.getElementById("bubbleMenu");

    // Every viewport.isPhone()-dependent decision for the Tiptap setup below
    // is centralized in this pure function (see editor-phone-config.js) so
    // it can be unit-tested without constructing a live Editor.
    this._phoneConfig = buildEditorPhoneConfig(viewport.isPhone());

    // On phone the bubble menu is not registered as a Tiptap extension (see
    // the BubbleMenu.configure() conditional below) — the same #bubbleMenu
    // element is reused as a bar docked above the software keyboard instead.
    if (this._phoneConfig.bubbleMenuElementClass) {
      this.bubbleMenuElement?.classList.add(this._phoneConfig.bubbleMenuElementClass);
    }

    this.editor = new Editor({
      element: document.getElementById("tiptapEditor"),
      // Awaited: off-phone this fetches the katex chunk before the Editor can
      // be built. See _buildExtensions() and `this.ready`.
      extensions: await this._buildExtensions(),
      content: "",
      // Phone: focus without a tap raises no keyboard on iOS but still swaps
      // the bottom nav for the format bar, leaving no way to navigate.
      autofocus: viewport.isPhone() ? false : "end",
      editorProps: {
        attributes: {
          class: "focus-writer-editor",
        },
        transformPastedHTML: stripPastedColors,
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
        this.changeVersion += 1;
        this.updateSaveIndicator("unsaved");
        this.scheduleAutosave();
        this._noteLinkAutocomplete?.checkTrigger();

        if (this.onContentChange) {
          const markdown = editor.storage.markdown.getMarkdown();
          this.onContentChange(markdown, editor.getText());
        }
      },
    });

    // Phone: the docked format bar only makes sense while the editor has
    // focus — otherwise it sits on top of the bottom nav (see the
    // AppShell#setEditorFocused wiring below, which keeps the two from ever
    // showing at the same time).
    //
    // Tapping a bar button would normally BLUR the editor first (the browser
    // shifts focus to the button on pointerdown, before our click handler
    // even runs), which used to force a "did focus really leave, or is this
    // just a tap on our own button?" guess via a 150ms timer + activeElement
    // check. That guess was Chrome/CDP-specific and untrustworthy — e.g. iOS
    // Safari does not focus <button> on tap at all, so the same check
    // resolves differently there.
    //
    // preventDefault() on pointerdown removes the guess instead of refining
    // it: it suppresses the browser's default "move focus to this element"
    // action for the gesture, so the editor's contenteditable NEVER loses
    // focus when a bar button is pressed, on any browser. The click event
    // (and therefore setupBubbleMenu()'s delegated handler) still fires
    // normally — preventDefault on pointerdown does not cancel the
    // subsequent click. This line is load-bearing: removing it brings back
    // the blur-on-every-tap problem this whole mechanism exists to avoid.
    if (viewport.isPhone()) {
      const bar = this.bubbleMenuElement;
      bar?.addEventListener("pointerdown", (e) => e.preventDefault());
      this.editor.on("focus", () => {
        bar?.classList.add("format-bar-on");
        window.appShell?.setEditorFocused(true);
      });
      this.editor.on("blur", () => {
        // No guessing needed anymore: since bar taps can no longer blur the
        // editor (see the pointerdown listener above), any blur reaching
        // here is a genuine focus loss (tapped elsewhere in the page).
        bar?.classList.remove("format-bar-on");
        window.appShell?.setEditorFocused(false);
      });
    }

    // Phone: long notes can scroll the caret under the software keyboard.
    // Nudge the editor content into view when the selection lands too close
    // to the bottom of the visible (keyboard-occluded) viewport.
    if (viewport.isPhone()) {
      this.editor.on("selectionUpdate", () => {
        clearTimeout(this._caretScrollTimer);
        this._caretScrollTimer = setTimeout(() => {
          const sel = window.getSelection();
          if (!sel || !sel.rangeCount) return;
          const rect = sel.getRangeAt(0).getBoundingClientRect();
          if (!rect || (!rect.top && !rect.height)) return;
          const safeBottom = window.innerHeight - viewport.keyboardHeight - this._formatBarClearance();
          if (rect.bottom > safeBottom) {
            document.querySelector(".editor-content")?.scrollBy({ top: rect.bottom - safeBottom, behavior: "smooth" });
          }
        }, 80);
      });
    }

    // "[[" autocomplete for internal note links — inserts via the existing
    // insertBacklink(), same as the "⊕ Backlink" button and LookupCard's
    // "In KB übernehmen" flow.
    const API_BASE = window.location.hostname === "localhost"
      ? "http://localhost:8000"
      : "";
    this._noteLinkAutocomplete = new NoteLinkAutocomplete({
      editor: this.editor,
      apiBase: API_BASE,
      onSelect: (title, id) => this.insertBacklink(title, id),
    });

    // Setup toolbar actions
    this.setupToolbar();

    // Setup bubble menu
    this.setupBubbleMenu();

    // Setup dropdown menus
    this.setupDropdowns();

    // Setup active state updates
    this.setupActiveStates();

    // Setup keyboard shortcuts
    this.setupKeyboardShortcuts();

    // Setup inline word lookup (glass card, "Nachschlagen")
    this.setupLookup();

    // Setup link opening (⌘/Strg-Klick öffnet, Klick editiert)
    this.setupLinkOpening();

  }

  /**
   * The Tiptap extension list, resolved asynchronously.
   *
   * Tiptap fixes an Editor's extensions at construction, so neither the
   * katex-backed Mathematics extension nor the lowlight-backed code block can
   * be loaded per node — each is registered before `new Editor()` or not at
   * all. That is why this returns a promise and why init() is async.
   *
   * Off-phone both arrive via `import()`. That is what keeps katex (259 kB)
   * and lowlight (67 kB, plus an extension bundle that inlines the
   * highlight.js engine) out of the entry chunk's static imports and out of
   * index.html's modulepreloads: they are fetched while the shell paints
   * rather than before it. Desktop behaviour is otherwise unchanged — same
   * options, same positions in the list, so extension precedence is untouched.
   *
   * On phone neither is fetched at all. The two flags come from _phoneConfig,
   * which is read once per Editor (see editor-phone-config.js): a tablet
   * rotated into phone width mid-session keeps whatever it booted with,
   * because the extension list cannot be rebuilt under a live Editor.
   */
  async _buildExtensions() {
    const [{ Iframe }, { PDF }, { Markdown }, bubbleMenu] = await Promise.all([
      import("./tiptap-iframe-extension.js"),
      import("./tiptap-pdf-extension.js"),
      import("tiptap-markdown"),
      this._phoneConfig.registerBubbleMenu ? import("@tiptap/extension-bubble-menu") : null,
    ]);
    const mathematics = this._phoneConfig.loadMathematics
      ? [(await import("./mathematics-extension.js")).createMathematics()]
      : [];

    /**
     * Phone falls back to the plain `CodeBlock` — the same node the highlighted
     * variant extends, and the same one StarterKit would have registered — so
     * fenced code still parses, edits, serialises to markdown and saves. It
     * keeps the node view too, so the language selector, the run button and
     * the block chrome are identical; only the token colouring is missing,
     * because that is the part lowlight paints as ProseMirror decorations.
     */
    const codeBlock = this._phoneConfig.loadLowlight
      ? (await import("./lowlight-code-block.js")).createLowlightCodeBlock(
          createCodeBlockNodeView
        )
      : CodeBlock.extend({
          addNodeView() {
            return createCodeBlockNodeView;
          },
        }).configure({
          defaultLanguage: null,
        });

    return [
      StarterKit.configure({
        heading: {
          levels: [1, 2, 3],
        },
        codeBlock: false, // Disable default code block, use CodeBlockLowlight instead
      }),
      Placeholder.configure({
        placeholder: "...",
      }),
      // New formatting extensions
      Underline,
      TextStyle,
      Color,
      Highlight.configure({
        multicolor: false,
      }),
      TextAlign.configure({
        types: ["heading", "paragraph"],
      }),
      // Media extensions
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
      // Bubble menu extension — floating popover, desktop/tablet only. On
      // phone it fights the native selection handles and system callout
      // menu (Copy/Look Up/Share), so it is not registered at all; the
      // #bubbleMenu element is reused as a docked bar instead (see
      // setupBubbleMenu() and the format-bar toggling in init()).
      ...(bubbleMenu
        ? [
            bubbleMenu.BubbleMenu.configure({
              element: this.bubbleMenuElement,
              tippyOptions: {
                duration: 100,
                placement: "top",
              },
            }),
          ]
        : []),
      // Table support — column-resize drag handles are a few px wide and
      // unusable (easy to trigger by accident while scrolling) by touch.
      Table.configure({
        resizable: this._phoneConfig.tableResizable,
      }),
      TableRow,
      TableHeader,
      TableCell,
      // Task lists
      TaskList,
      TaskItem.configure({
        nested: true,
      }),
      // Code blocks — highlighted off-phone, plain on phone (see above).
      codeBlock,
      // Mathematics with KaTeX — empty on phone (see above).
      ...mathematics,
      Markdown.configure({
        html: true, // Allow HTML in markdown
        transformPastedText: true, // Auto-convert pasted markdown
        transformCopiedText: true, // Copy as markdown
      }),
    ];
  }

  setupToolbar() {
    const toolbar = document.querySelector(".editor-toolbar");

    toolbar.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn) return;

      this.handleToolbarAction(btn.dataset.action);
    });
  }

  /**
   * Shared implementation for every action the toolbar's [data-action]
   * delegation can dispatch. Called both from the real toolbar buttons
   * (setupToolbar's click listener) and from the phone overflow sheet
   * (_openToolbarOverflow) so the two entry points can never drift apart
   * in behaviour.
   */
  handleToolbarAction(action) {
    switch (action) {
      // History
      case "undo":
        this.editor.chain().focus().undo().run();
        break;
      case "redo":
        this.editor.chain().focus().redo().run();
        break;

      // Text formatting
      case "bold":
        this.editor.chain().focus().toggleBold().run();
        break;
      case "italic":
        this.editor.chain().focus().toggleItalic().run();
        break;
      case "underline":
        this.editor.chain().focus().toggleUnderline().run();
        break;
      case "strike":
        this.editor.chain().focus().toggleStrike().run();
        break;

      // Headings
      case "paragraph":
        this.editor.chain().focus().setParagraph().run();
        break;
      case "heading-1":
        this.editor.chain().focus().toggleHeading({ level: 1 }).run();
        break;
      case "heading-2":
        this.editor.chain().focus().toggleHeading({ level: 2 }).run();
        break;
      case "heading-3":
        this.editor.chain().focus().toggleHeading({ level: 3 }).run();
        break;

      // Lists
      case "bullet-list":
        this.editor.chain().focus().toggleBulletList().run();
        break;
      case "ordered-list":
        this.editor.chain().focus().toggleOrderedList().run();
        break;
      case "task-list":
        this.editor.chain().focus().toggleTaskList().run();
        break;

      // Alignment
      case "align-left":
        this.editor.chain().focus().setTextAlign("left").run();
        break;
      case "align-center":
        this.editor.chain().focus().setTextAlign("center").run();
        break;
      case "align-right":
        this.editor.chain().focus().setTextAlign("right").run();
        break;

      // Highlight
      case "highlight":
        this.editor.chain().focus().toggleHighlight().run();
        break;

      // Insert actions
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
      case "video":
        this.addVideo();
        break;
      case "audio":
        this.addAudio();
        break;
      case "pdf":
        this.addPDF();
        break;
      case "drawing":
        this.openDrawing();
        break;

      // File upload
      case "upload-files":
        this.openFileUpload();
        break;

      // New session
      case "new-session":
        if (this.onNewSession) this.onNewSession();
        else this.newSession();
        break;

      case "note-back":
        this.onNavigateBack?.();
        break;

      case "note-forward":
        this.onNavigateForward?.();
        break;

      case "focus-fullscreen":
        this.onFocusFullscreen?.();
        break;

      case "export-markdown":
        this.onExportMarkdown?.();
        break;

      // Save
      case "save":
        this.save();
        break;

      // Overflow sheet (phone only — chrome, not an editing action)
      case "overflow":
        this._openToolbarOverflow();
        break;
    }
  }

  /** Phone-only overflow sheet: reuses handleToolbarAction so the sheet and
   *  the desktop toolbar buttons can never perform different actions. */
  async _openToolbarOverflow() {
    const items = OVERFLOW_ACTIONS.map((a) => ({
      id: a.id,
      iconName: a.iconName,
      label: a.label,
    }));
    const choice = await openSheet({ title: t("focusWriter.toolsSheetTitle"), items });
    if (!choice) return;
    this.handleToolbarAction(choice);
  }

  setupBubbleMenu() {
    const bubbleMenu = this.bubbleMenuElement;

    // The colour row replaces the buttons in place: a popover above the phone
    // bar would be clipped by its overflow-x scroll.
    const showColors = (on) => {
      bubbleMenu.classList.toggle("show-colors", on);
      bubbleMenu.querySelector('[data-action="colors"]').setAttribute("aria-expanded", String(on));
    };
    this.editor.on("selectionUpdate", () => showColors(false));

    bubbleMenu.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-action]");
      if (!btn) return;

      const action = btn.dataset.action;

      switch (action) {
        case "colors":
          showColors(true);
          break;
        case "color":
          if (btn.dataset.color) this.editor.chain().focus().setColor(btn.dataset.color).run();
          else this.editor.chain().focus().unsetColor().run();
          showColors(false);
          break;
        case "bold":
          this.editor.chain().focus().toggleBold().run();
          break;
        case "italic":
          this.editor.chain().focus().toggleItalic().run();
          break;
        case "underline":
          this.editor.chain().focus().toggleUnderline().run();
          break;
        case "strike":
          this.editor.chain().focus().toggleStrike().run();
          break;
        case "link":
          this.addLink();
          break;
        case "highlight":
          this.editor.chain().focus().toggleHighlight().run();
          showColors(false);
          break;
        case "lookup":
          this.lookupSelection();
          break;
        case "recall":
          import("./recall-panel.js").then((m) => m.recallSelection(this));
          break;
      }
    });
  }

  // --- Inline word lookup ("Nachschlagen") -------------------------------

  /**
   * The lookup card is a singleton built on first use: its module is a
   * deferred chunk, and constructing it registers document-level listeners and
   * fetches the known-term cache, so exactly one instance may exist.
   */
  async _getLookupCard() {
    if (!this._lookupCardPromise) {
      this._lookupCardPromise = import("./lookup-card.js").then(({ LookupCard }) => {
        this.lookupCard = new LookupCard({
          // After "In KB übernehmen": drop a backlink to the new lexicon note
          // at the cursor, so note and term are visibly linked.
          onSavedToKb: (term, messageId) => this.insertBacklink(term, messageId),
        });
        return this.lookupCard;
      });
    }
    return this._lookupCardPromise;
  }

  setupLookup() {
    // Listener wiring stays synchronous; only the card itself is deferred.
    // Hovering a highlighted word that has a cached lookup → instant card.
    const dom = this.editor.view.dom;
    dom.addEventListener("mouseover", async (e) => {
      const mark = e.target.closest("mark");
      if (!mark) return;
      const term = (mark.textContent || "").trim();
      if (term.length < 2 || term.length > 60) return;
      const anchorRect = mark.getBoundingClientRect();
      this._hoveredMark = mark;
      const card = await this._getLookupCard();
      // The pointer may have left while the chunk was in flight.
      if (this._hoveredMark !== mark) return;
      card.showForHover(term, anchorRect);
    });
    dom.addEventListener("mouseout", (e) => {
      if (e.target.closest("mark")) {
        this._hoveredMark = null;
        this.lookupCard?.cancelHover();
      }
    });
  }

  // --- Link opening (editierbar bleibt Klick, öffnen ist ⌘/Strg-Klick) ---

  setupLinkOpening() {
    const dom = this.editor.view.dom;
    const isMac = /mac/i.test(navigator.platform);
    this._modKeyLabel = isMac ? "⌘" : t("focusWriter.modKeyCtrl");

    // Styles: pointer while modifier held + the hover hint chip
    if (!document.getElementById("fw-link-styles")) {
      const st = document.createElement("style");
      st.id = "fw-link-styles";
      st.textContent = `
        .fw-mod-held a { cursor: pointer !important; }
        /* Near-opaque by default, translucent only where --blur-panel is a real
           blur (>= 1024px). At 0.7 with no blur the editor text underneath
           reads straight through the chip. */
        .fw-link-chip{position:fixed;z-index:var(--z-overlay);pointer-events:none;
          background:rgba(var(--panel-rgb),0.94);-webkit-backdrop-filter:var(--blur-panel);
          backdrop-filter:var(--blur-panel);border:1px solid var(--border-subtle);
          border-radius:var(--radius-md);padding:4px 10px;font-size:var(--text-2xs);color:var(--text-secondary);
          max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
          box-shadow:var(--shadow-subtle);opacity:0;transition:opacity .12s}
        @media (min-width:1024px){.fw-link-chip{background:rgba(var(--panel-rgb),0.7)}}
        .fw-link-chip.on{opacity:1}
        .fw-link-chip .hk{color:var(--text-muted);margin-left:6px}`;
      document.head.appendChild(st);
    }

    // Open on modifier-click; plain click keeps editing as before
    dom.addEventListener("click", (e) => {
      if (!(e.metaKey || e.ctrlKey)) return;
      const a = e.target.closest("a");
      if (!a) return;
      e.preventDefault();
      e.stopPropagation();
      this.openLink(a.getAttribute("href"));
    });

    // Cursor affordance while ⌘/Strg is held
    const setMod = (on) => dom.classList.toggle("fw-mod-held", on);
    window.addEventListener("keydown", (e) => {
      if (e.key === "Meta" || e.key === "Control") setMod(true);
    });
    window.addEventListener("keyup", (e) => {
      if (e.key === "Meta" || e.key === "Control") setMod(false);
    });
    window.addEventListener("blur", () => setMod(false));

    // Hover chip: shows target + hotkey hint
    this._linkChip = document.createElement("div");
    this._linkChip.className = "fw-link-chip";
    document.body.appendChild(this._linkChip);

    let chipTimer = null;
    dom.addEventListener("mouseover", (e) => {
      const a = e.target.closest("a");
      if (!a) return;
      clearTimeout(chipTimer);
      chipTimer = setTimeout(() => {
        const href = a.getAttribute("href") || "";
        const label = href.startsWith("#note/")
          ? t("focusWriter.openNote")
          : href.replace(/^https?:\/\//, "").slice(0, 60);
        this._linkChip.innerHTML =
          `${this._escapeChip(label)}<span class="hk">${t("focusWriter.modClickHint", { key: this._modKeyLabel })}</span>`;
        const r = a.getBoundingClientRect();
        this._linkChip.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - 360))}px`;
        this._linkChip.style.top = `${r.bottom + 6}px`;
        this._linkChip.classList.add("on");
      }, 250);
    });
    dom.addEventListener("mouseout", (e) => {
      if (!e.target.closest("a")) return;
      clearTimeout(chipTimer);
      this._linkChip.classList.remove("on");
    });
  }

  openLink(href) {
    if (!href) return;
    this._linkChip?.classList.remove("on");

    // Interne Backlinks: Notiz in-app laden statt Tab
    if (href.startsWith("#note/")) {
      const id = href.slice("#note/".length);
      if (window.focusApp && typeof window.focusApp.loadNote === "function") {
        window.focusApp.loadNote(id);
      } else {
        window.location.hash = href;
      }
      return;
    }

    // Externe Links: neuer Tab
    window.open(href, "_blank", "noopener");
  }

  _escapeChip(s) {
    const div = document.createElement("div");
    div.textContent = String(s == null ? "" : s);
    return div.innerHTML;
  }

  async lookupSelection() {
    const { from, to, empty } = this.editor.state.selection;
    if (empty) return;

    const term = this.editor.state.doc.textBetween(from, to, " ").trim();
    if (!term || term.length < 2) return;
    if (term.length > 80) {
      toast.warning(t("focusWriter.markTextToLookup"));
      return;
    }

    // Surrounding text disambiguates (Bank/Bank, Radotage bei Lacan, …)
    const docSize = this.editor.state.doc.content.size;
    const context = this.editor.state.doc
      .textBetween(Math.max(0, from - 120), Math.min(docSize, to + 120), " ")
      .replace(/\s+/g, " ")
      .trim();

    const start = this.editor.view.coordsAtPos(from);
    const end = this.editor.view.coordsAtPos(to);
    const anchorRect = {
      left: Math.min(start.left, end.left),
      top: Math.min(start.top, end.top),
      bottom: Math.max(start.bottom, end.bottom),
      width: Math.max(Math.abs(end.left - start.left), 4),
      height: Math.max(end.bottom - start.top, 16),
    };

    // Geometry is read before the await so the card anchors to where the
    // selection was when the user asked, not to where it drifted meanwhile.
    const card = await this._getLookupCard();
    card.show(term, { anchorRect, context });
  }

  setupDropdowns() {
    // Handle dropdown toggles
    document.querySelectorAll(".dropdown-toggle").forEach((toggle) => {
      toggle.addEventListener("click", (e) => {
        e.stopPropagation();
        const dropdown = toggle.closest(".toolbar-dropdown");
        const menu = dropdown.querySelector(".dropdown-menu");

        // Close other dropdowns
        document.querySelectorAll(".dropdown-menu.show").forEach((m) => {
          if (m !== menu) m.classList.remove("show");
        });

        // Toggle current dropdown
        menu.classList.toggle("show");
      });
    });

    // Handle color picker
    document.querySelectorAll(".color-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const color = btn.dataset.color;
        if (color) {
          this.editor.chain().focus().setColor(color).run();
        } else {
          this.editor.chain().focus().unsetColor().run();
        }
      });
    });

    // Close dropdowns when clicking outside
    document.addEventListener("click", () => {
      document
        .querySelectorAll(".dropdown-menu.show")
        .forEach((m) => m.classList.remove("show"));
    });
  }

  setupActiveStates() {
    // Update active states on selection change
    this.editor.on("selectionUpdate", () => {
      this.updateActiveStates();
    });
    this.editor.on("update", () => {
      this.updateActiveStates();
    });
  }

  updateActiveStates() {
    const toolbar = document.querySelector(".editor-toolbar");

    // Format buttons
    const formats = [
      "bold",
      "italic",
      "underline",
      "strike",
      "bulletList",
      "orderedList",
      "taskList",
    ];

    formats.forEach((format) => {
      const btn = toolbar.querySelector(`[data-action="${this.camelToKebab(format)}"]`);
      if (btn) {
        if (this.editor.isActive(format)) {
          btn.classList.add("is-active");
        } else {
          btn.classList.remove("is-active");
        }
      }
    });

    // Heading states
    for (let i = 1; i <= 3; i++) {
      const btn = toolbar.querySelector(`[data-action="heading-${i}"]`);
      if (btn) {
        if (this.editor.isActive("heading", { level: i })) {
          btn.classList.add("is-active");
        } else {
          btn.classList.remove("is-active");
        }
      }
    }

    // Alignment states
    ["left", "center", "right"].forEach((align) => {
      const btn = toolbar.querySelector(`[data-action="align-${align}"]`);
      if (btn) {
        if (this.editor.isActive({ textAlign: align })) {
          btn.classList.add("is-active");
        } else {
          btn.classList.remove("is-active");
        }
      }
    });

    // Highlight state
    const highlightBtn = toolbar.querySelector('[data-action="highlight"]');
    if (highlightBtn) {
      if (this.editor.isActive("highlight")) {
        highlightBtn.classList.add("is-active");
      } else {
        highlightBtn.classList.remove("is-active");
      }
    }

    // Link state
    const linkBtn = toolbar.querySelector('[data-action="link"]');
    if (linkBtn) {
      if (this.editor.isActive("link")) {
        linkBtn.classList.add("is-active");
      } else {
        linkBtn.classList.remove("is-active");
      }
    }
  }

  camelToKebab(str) {
    return str.replace(/([a-z0-9]|(?=[A-Z]))([A-Z])/g, "$1-$2").toLowerCase();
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

  async addLink() {
    const url = await toast.prompt(t("focusWriter.enterUrl"), "", "https://example.com");
    if (url) {
      this.editor.chain().focus().setLink({ href: url }).run();
      toast.success(t("focusWriter.linkInserted"));
    }
  }

  /**
   * Insert an internal backlink to another note at the cursor.
   * Called from the context rail ("⊕ Backlink").
   */
  async insertBacklink(title, id) {
    // Was `if (!this.editor) return;` — which silently dropped the link. Now
    // that init() is async it can actually be reached during boot, so defer
    // rather than discard; the null check survives as _whenReady()'s result
    // for the case where init() bailed out entirely.
    if (!(await this._whenReady())) return;

    const label = `↗ ${String(title || t("focusWriter.untitledNote")).slice(0, 40)}`;
    this.editor
      .chain()
      .focus()
      .insertContent([
        { type: "text", text: label, marks: [{ type: "link", attrs: { href: `#note/${id}` } }] },
        { type: "text", text: " " },
      ])
      .run();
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

  addVideo() {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "video/*";
    input.onchange = async (e) => {
      const file = e.target.files[0];
      if (file) {
        await this.uploadAndInsertVideo(file);
      }
    };
    input.click();
  }

  addAudio() {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "audio/*";
    input.onchange = async (e) => {
      const file = e.target.files[0];
      if (file) {
        await this.uploadAndInsertAudio(file);
      }
    };
    input.click();
  }

  addPDF() {
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "application/pdf";
    input.onchange = async (e) => {
      const file = e.target.files[0];
      if (file) {
        await this.uploadAndInsertPDF(file);
      }
    };
    input.click();
  }

  insertCodeBlock() {
    try {
      // Insert code block - language can be selected via dropdown in the block
      const inserted = this.editor
        .chain()
        .focus()
        .insertContent({
          type: "codeBlock",
          attrs: {
            language: "javascript",
          },
        })
        .run();

      if (inserted) {
        toast.success(t("focusWriter.codeBlockInserted"));
      } else {
        toast.error(t("focusWriter.codeBlockInsertFailed"));
      }
    } catch (error) {
      console.error("Code block insert error:", error);
      toast.error(t("focusWriter.codeBlockError", { message: error.message }));
    }
  }

  insertTable() {
    try {
      // Insert a default 3x3 table
      const inserted = this.editor
        .chain()
        .focus()
        .insertTable({ rows: 3, cols: 3, withHeaderRow: true })
        .run();

      if (inserted) {
        toast.success(t("focusWriter.tableInserted"));
      } else {
        console.error("insertTable returned false");
        toast.error(t("focusWriter.tableInsertFailed"));
      }
    } catch (error) {
      console.error("Table insert error:", error);
      toast.error(t("focusWriter.tableError", { message: error.message }));
    }
  }

  async insertMath() {
    // Prompt for LaTeX formula
    const formula = await toast.prompt(
      t("focusWriter.enterLatexFormula"),
      "E = mc^2",
      t("focusWriter.latexPlaceholder")
    );

    if (formula) {
      try {
        // Insert with KaTeX syntax
        const inserted = this.editor
          .chain()
          .focus()
          .insertContent(`$${formula}$`)
          .run();

        if (inserted) {
          toast.success(t("focusWriter.formulaInserted"));
        } else {
          console.error("insertContent returned false");
          toast.error(t("focusWriter.formulaInsertFailed"));
        }
      } catch (error) {
        console.error("Math insert error:", error);
        toast.error(t("focusWriter.formulaError", { message: error.message }));
      }
    }
  }

  async openDrawing() {
    const { DrawingModal } = await import("./drawing-modal.js");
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
      toast.success(t("focusWriter.imageUploaded"));
    } catch (error) {
      console.error("Image upload failed:", error);
      this.updateSaveIndicator("error");
      toast.error(t("focusWriter.imageUploadFailed", { message: error.message }));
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
      toast.success(t("focusWriter.fileUploaded"));
    } catch (error) {
      console.error("File upload failed:", error);
      this.updateSaveIndicator("error");
      toast.error(t("focusWriter.fileUploadFailed", { message: error.message }));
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
      toast.success(t("focusWriter.videoUploaded"));
      console.log("✅ Video uploaded and inserted:", videoUrl);
    } catch (error) {
      console.error("Video upload failed:", error);
      this.updateSaveIndicator("error");
      toast.error(t("focusWriter.videoUploadFailed", { message: error.message }));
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
      toast.success(t("focusWriter.pdfUploaded"));
      console.log("✅ PDF uploaded and inserted:", pdfUrl);
    } catch (error) {
      console.error("PDF upload failed:", error);
      this.updateSaveIndicator("error");
      toast.error(t("focusWriter.pdfUploadFailed", { message: error.message }));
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
      toast.success(t("focusWriter.audioUploaded"));
      console.log("✅ Audio uploaded and inserted:", audioUrl);
    } catch (error) {
      console.error("Audio upload failed:", error);
      this.updateSaveIndicator("error");
      toast.error(t("focusWriter.audioUploadFailed", { message: error.message }));
    }
  }

  scheduleAutosave() {
    clearTimeout(this.autosaveTimer);

    this.autosaveTimer = setTimeout(() => {
      if (this.isDirty) {
        this.save("autosave");
      }
    }, this.autosaveDelay);
  }

  // A phone freezes timers once the page is hidden, and closing a tab drops the
  // pending autosave timer: save what was typed since the last autosave now.
  _flushOnHide() {
    // save() already toasts a failure; there is nobody left to tell here.
    const flush = () => this.isDirty && this.flushAutosave().catch(() => {});
    const { signal } = (this._stopHide = new AbortController());
    document.addEventListener("visibilitychange", () => document.hidden && flush(), { signal });
    window.addEventListener("pagehide", flush, { signal });
  }

  async flushAutosave() {
    clearTimeout(this.autosaveTimer);
    this.autosaveTimer = null;
    if (this.isDirty) {
      const saved = await this.save("autosave");
      if (saved === false) {
        throw new Error("Autosave failed; note switch cancelled");
      }
    }
  }

  async save(saveKind = "checkpoint") {
    if (this._saveInFlight) {
      const previousResult = await this._saveInFlight;
      if (!this.isDirty) return previousResult;
    }

    const operation = this._saveOnce(saveKind);
    this._saveInFlight = operation;
    try {
      return await operation;
    } finally {
      if (this._saveInFlight === operation) this._saveInFlight = null;
    }
  }

  async _saveOnce(saveKind = "checkpoint") {
    if (!(await this._whenReady())) return false;

    if (!this.isDirty) {
      console.log("No changes to save");
      return true;
    }

    // Get Markdown content (best for semantic search)
    const markdown = this.editor.storage.markdown.getMarkdown();
    const plainText = this.editor.getText();
    const savedVersion = this.changeVersion;

    if (!hasSavableContent(this.editor)) {
      console.log("Empty content, skipping save");
      return false;
    }

    try {
      this.updateSaveIndicator("saving");

      if (this.onSave) {
        this.currentNoteId = await this.onSave(markdown, plainText, { saveKind });
      } else {
        // Default save to backend
        this.currentNoteId = await this.saveToBackend(markdown);
      }

      this.isDirty = this.changeVersion !== savedVersion;
      if (this.isDirty) this.scheduleAutosave();
      this.updateSaveIndicator("saved");

      console.log("✅ Note saved (Markdown):", this.currentNoteId);
      return true;
    } catch (error) {
      console.error("Save failed:", error);
      this.updateSaveIndicator("error");
      toast.error(t("focusWriter.saveFailed", { message: error.message }));
      return false;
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
    return getOrCreateSessionId();
  }

  async deleteNote() {
    if (this.onDelete) {
      await this.onDelete();
    }
  }

  setNavigationState({ canGoBack = false, canGoForward = false } = {}) {
    const root = document.getElementById(this.containerId);
    const back = root?.querySelector('[data-action="note-back"]');
    const forward = root?.querySelector('[data-action="note-forward"]');
    if (back) back.disabled = !canGoBack;
    if (forward) forward.disabled = !canGoForward;
  }

  async newSession() {
    if (!(await this._whenReady())) return false;

    if (this.isDirty) {
      const proceed = await confirmAction({
        title: t("focusWriter.unsavedChangesTitle"),
        message: t("focusWriter.unsavedChangesMessage"),
        confirmLabel: t("focusWriter.newSession"),
        danger: false,
      });
      if (!proceed) return false;
    }

    await this.setBrowserSource(null);
    startNewSession();

    this.currentNoteId = null;
    this.isDirty = false;
    this.editor.commands.clearContent();
    this.editor.commands.focus();
    this.setNoteDates(null);
    this.updateSaveIndicator("ready");

    toast.success(t("focusWriter.newSessionStarted"));
    return true;
  }

  async openFileUpload() {
    const { FileUploadModal } = await import("./file-upload-modal.js");
    new FileUploadModal().open();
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
        text.textContent = t("focusWriter.statusUnsaved");
        break;
      case "saving":
        indicator.classList.add("saving");
        text.textContent = t("focusWriter.statusSaving");
        break;
      case "saved":
        indicator.classList.add("saved");
        text.textContent = t("focusWriter.statusSaved");
        setTimeout(() => this.updateSaveIndicator("ready"), 2000);
        break;
      case "uploading":
        indicator.classList.add("saving");
        text.textContent = t("focusWriter.statusUploading");
        break;
      case "error":
        indicator.classList.add("error");
        text.textContent = t("focusWriter.statusError");
        setTimeout(() => this.updateSaveIndicator("unsaved"), 3000);
        break;
      default: // ready
        text.textContent = t("focusWriter.statusReady");
    }
  }

  /**
   * Show created/modified dates of the current note (dezente Zeile oben rechts).
   * Pass null (or an object without dates) to hide, e.g. for a new unsaved note.
   */
  setNoteDates(dates) {
    const el = document.getElementById("noteMeta");
    if (!el) return;

    const created = this.parseNoteDate(dates?.createdAt);
    const updated = this.parseNoteDate(dates?.updatedAt);

    const parts = [];
    const tips = [];
    if (created) {
      parts.push(t("focusWriter.createdOn", { date: this.formatNoteDate(created) }));
      tips.push(t("focusWriter.createdTooltip", { date: this.formatNoteDateTime(created) }));
    }
    // Only show "Geändert" when it meaningfully differs from creation
    if (updated && (!created || updated.getTime() - created.getTime() > 60000)) {
      parts.push(t("focusWriter.updatedOn", { date: this.formatNoteDate(updated) }));
      tips.push(t("focusWriter.updatedTooltip", { date: this.formatNoteDateTime(updated) }));
    }

    el.textContent = parts.join(" · ");
    el.title = tips.join("\n");
    el.hidden = parts.length === 0;
  }

  parseNoteDate(value) {
    if (!value) return null;
    // Backend serializes naive UTC timestamps without timezone suffix —
    // append "Z" so they convert to local time instead of being read as local
    const iso =
      typeof value === "string" && !/(Z|[+-]\d{2}:?\d{2})$/.test(value)
        ? value + "Z"
        : value;
    const d = new Date(iso);
    return isNaN(d.getTime()) ? null : d;
  }

  formatNoteDate(d) {
    return d.toLocaleDateString("de-DE", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    });
  }

  formatNoteDateTime(d) {
    return d.toLocaleString("de-DE", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  // Public API
  //
  // Everything below that touches the Tiptap editor awaits _whenReady()
  // first, because init() is async off-phone (it fetches katex). Each of
  // these is called for its effect and its return value is discarded, so
  // returning a promise instead of undefined changes nothing for callers;
  // getContent()/getHTML() are the exception and are documented at their
  // definitions.

  /**
   * Not awaited on purpose: the two accessors below return a value, so
   * gating them would change their contract from `string` to
   * `Promise<string>`. Neither has a caller anywhere in the live tree
   * (checked across src/ and index.html), so there is no boot-window race to
   * protect against. Any future caller must await `ready` itself.
   */
  getContent() {
    // Return markdown for portability
    return this.editor.storage.markdown.getMarkdown();
  }

  /**
   * Markdown in, editor content out.
   *
   * `marked` arrives through `import()` rather than a static import. It is
   * ~38 kB of the entry chunk, and nothing on the boot path calls this: a new
   * note starts empty, and the only caller (main-focus.js) is opening an
   * existing note, which is already waiting on `GET /api/messages/{id}`. The
   * chunk fetch overlaps that round trip. This method was already async and
   * already awaited editor readiness, so no caller changes.
   *
   * Tiptap's setContent expects HTML, not markdown — the Markdown extension is
   * for OUTPUT (getMarkdown), not input. Hence the conversion.
   */
  async setBrowserSource(meta) {
    const request = this._sourceRequest = (this._sourceRequest || 0) + 1;
    this._browserSource?.setSource(null);
    if (!meta || meta.type !== "browsing") return;
    if (!(await this._whenReady())) return;
    const { BrowserSourcePreview } = await import("./browser-source-preview.js");
    if (request !== this._sourceRequest) return;
    const host = document.getElementById("browserSourcePreview");
    if (!host) return;
    this._browserSource ||= new BrowserSourcePreview(host, this.editor);
    this._browserSource.setSource(meta);
  }

  async setContent(content) {
    await this.setBrowserSource(null);
    if (!(await this._whenReady())) return;

    try {
      const { noteMarkdownToHtml } = await import("../utils/note-markdown.js");
      const html = noteMarkdownToHtml(content);

      // Set the HTML content
      this.editor.commands.setContent(html);
    } catch (error) {
      console.error("[FocusWriter] Failed to parse markdown:", error);
      // Fallback: set as plain text
      this.editor.commands.setContent(content || "");
    }

    this.isDirty = false;
  }

  /** See the note on getContent(). */
  getHTML() {
    // For preview purposes
    return this.editor.getHTML();
  }

  async clear() {
    await this.setBrowserSource(null);
    if (!(await this._whenReady())) return;

    this.editor.commands.clearContent();
    this.currentNoteId = null;
    this.isDirty = false;
    this.setNoteDates(null);
    this.updateSaveIndicator("ready");
  }

  async focus() {
    if (!(await this._whenReady())) return;

    this.editor.commands.focus();
  }

  destroy() {
    this._sourceRequest = (this._sourceRequest || 0) + 1;
    this._browserSource?.setSource(null);
    if (this.editor) {
      this.editor.destroy();
    }
    clearTimeout(this.autosaveTimer);
    this._stopHide?.abort();
    // Without this, a pending 80ms caret-scroll timer (scheduled from
    // selectionUpdate, see the constructor) can fire after destroy() and
    // scroll a REPLACEMENT FocusWriter/editor instance via its global
    // `.editor-content` query, which has no relation to this instance.
    clearTimeout(this._caretScrollTimer);
  }

  /**
   * Vertical space to keep clear above the docked phone format bar so the
   * caret is never scrolled to a spot the bar then covers. Derived from the
   * bar's actual rendered height (it IS this.bubbleMenuElement once
   * setupBubbleMenu() has run and the "format-bar" class is applied) plus
   * the safe-area bottom inset it sits in (--safe-b, e.g. the iOS home
   * indicator), so this tracks the real layout instead of guessing a fixed
   * pixel count. Falls back to a conservative estimate if the bar isn't
   * currently in the DOM/rendered (e.g. called before setupBubbleMenu()).
   */
  _formatBarClearance() {
    const FALLBACK_BAR_HEIGHT = 48; // ~one row of touch-sized buttons
    const bar = this.bubbleMenuElement;
    const barHeight = bar?.offsetHeight || FALLBACK_BAR_HEIGHT;
    return barHeight + this._resolveSafeBottomInset();
  }

  /**
   * Resolves `--safe-b` (defined as `env(safe-area-inset-bottom, 0px)`, see
   * tokens.css) to an actual pixel number. `getComputedStyle(el)
   * .getPropertyValue("--safe-b")` would return the raw, unresolved token
   * text ("env(...)") rather than a length — unregistered custom properties
   * are not parsed until they're used as the value of a real CSS property.
   * So a throwaway probe element applies it to `paddingBottom`, which the
   * browser does resolve, and we read that back.
   */
  _resolveSafeBottomInset() {
    const probe = document.createElement("div");
    probe.style.cssText = "position:fixed; visibility:hidden; height:0; padding-bottom:var(--safe-b);";
    document.body.appendChild(probe);
    const value = parseFloat(getComputedStyle(probe).paddingBottom) || 0;
    probe.remove();
    return value;
  }
}

export default FocusWriter;
