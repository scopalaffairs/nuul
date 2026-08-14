# Conversation Modal Redesign Implementation Plan

> **STATUS: **COMPLETE (2026-07, PR #18, commits `2c544bb`…`b97f86a`).****
>
> The checkboxes below were never ticked — this project does not tick them.
> Do not treat the unchecked boxes as remaining work. The code is the record.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the unstyled "Full Conversation" modal in Focus Writer's Kontext panel and add a clickable table-of-contents sidebar so users can jump directly to any message in a long conversation.

**Architecture:** `ContextPanel` (`frontend/src/components/context-panel.js`, vanilla JS, no framework) gains a two-column modal body — a new TOC sidebar next to the existing message timeline — driven by a small pure helper module and a dedicated, correctly-linked stylesheet (the current one, `styles.css`, is never loaded by `index.html`).

**Tech Stack:** Vite + vanilla JS + Vitest on the frontend. No new dependencies (Font Awesome for the role icons is already loaded via the existing CDN `<link>` in `index.html`).

## Global Constraints

- No virtualization/lazy-rendering of the timeline — all messages render into the DOM at once, as today.
- No search/filter input inside the modal.
- No live scroll-position sync from timeline back to TOC (no `IntersectionObserver`); the TOC only reflects the initial highlighted target and whatever the user last clicked in the TOC.
- No change to the fetch logic in `showFullConversation` (message → conversation_id → conversation lookup stays as-is).
- Do not touch the dead rules in `frontend/src/styles/styles.css` — a new, correctly-linked stylesheet is added instead.
- New CSS is scoped under the `.conversation-modal` root class so it cannot collide with same-named classes elsewhere, even though `styles.css` is currently unloaded.

---

### Task 1: Pure TOC helper module + unit tests

**Files:**
- Create: `frontend/src/components/conversation-toc.js`
- Test: `frontend/src/components/conversation-toc.test.js`

**Interfaces:**
- Produces: `previewText(content, maxLen = 70)` → string (markdown-stripped, whitespace-collapsed, truncated with `…`, `""` for falsy input). `formatTocTimestamp(createdAt)` → string (zero-padded `"DD.MM. HH:MM"`, built manually — not via `toLocaleString`, see the post-implementation correction below — `""` for falsy/invalid input).

- [ ] **Step 1: Write the failing test file**

Create `frontend/src/components/conversation-toc.test.js`:

```javascript
import { describe, it, expect } from "vitest";
import { previewText, formatTocTimestamp } from "./conversation-toc.js";

describe("previewText", () => {
  it("returns short content unchanged", () => {
    expect(previewText("Hallo Welt")).toBe("Hallo Welt");
  });

  it("truncates long content with an ellipsis", () => {
    const long = "a".repeat(100);
    const result = previewText(long, 70);
    expect(result).toBe(`${"a".repeat(70)}…`);
    expect(result.length).toBe(71);
  });

  it("strips markdown heading markers", () => {
    expect(previewText("### Wichtiger Titel")).toBe("Wichtiger Titel");
  });

  it("strips bold and italic markers", () => {
    expect(previewText("**fett** und *kursiv*")).toBe("fett und kursiv");
  });

  it("collapses newlines and repeated whitespace into single spaces", () => {
    expect(previewText("Zeile eins\n\nZeile   zwei")).toBe(
      "Zeile eins Zeile zwei"
    );
  });

  it("returns empty string for falsy input", () => {
    expect(previewText(null)).toBe("");
    expect(previewText("")).toBe("");
  });
});

describe("formatTocTimestamp", () => {
  it("formats a timestamp as DD.MM. HH:MM (zero-padded, no comma)", () => {
    const iso = "2025-08-22T23:35:24Z";
    const date = new Date(iso);
    const pad = (n) => String(n).padStart(2, "0");
    const expected = `${pad(date.getDate())}.${pad(date.getMonth() + 1)}. ${pad(date.getHours())}:${pad(date.getMinutes())}`;

    const result = formatTocTimestamp(iso);
    expect(result).toBe(expected);
    expect(result).toMatch(/^\d{2}\.\d{2}\. \d{2}:\d{2}$/);
  });

  it("returns empty string for falsy input", () => {
    expect(formatTocTimestamp(null)).toBe("");
    expect(formatTocTimestamp(undefined)).toBe("");
  });

  it("returns empty string for an invalid date string", () => {
    expect(formatTocTimestamp("not-a-date")).toBe("");
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd frontend && npx vitest run src/components/conversation-toc.test.js`
Expected: FAIL — cannot find module `./conversation-toc.js`

- [ ] **Step 3: Write the implementation**

Create `frontend/src/components/conversation-toc.js`:

```javascript
/**
 * Pure helpers for the conversation modal's table-of-contents sidebar.
 * No DOM — safe to unit test in plain node.
 */

export function previewText(content, maxLen = 70) {
  if (!content) return "";

  const stripped = content
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/\*(.+?)\*/g, "$1")
    .replace(/\s+/g, " ")
    .trim();

  if (stripped.length <= maxLen) return stripped;
  return `${stripped.slice(0, maxLen).trimEnd()}…`;
}

export function formatTocTimestamp(createdAt) {
  if (!createdAt) return "";

  const date = new Date(createdAt);
  if (Number.isNaN(date.getTime())) return "";

  const pad = (n) => String(n).padStart(2, "0");
  return `${pad(date.getDate())}.${pad(date.getMonth() + 1)}. ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
```

> **Post-implementation correction:** the `toLocaleString("de-DE", ...)`
> version originally here produced `"DD.MM., HH:MM"` (ICU inserts a comma)
> instead of the documented `"DD.MM. HH:MM"`, and depends on the runtime's
> locale-data version. Found by task review, fixed in commit `a2ffb8f`. The
> code block above reflects the fixed, shipped version — build a manual,
> zero-padded string instead of relying on `toLocaleString`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `cd frontend && npx vitest run src/components/conversation-toc.test.js`
Expected: PASS (9 tests)

- [ ] **Step 5: Run the full frontend test suite to check for regressions**

Run: `cd frontend && npm test`
Expected: PASS (all test files, 33 tests total: 24 pre-existing + 9 new)

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/conversation-toc.js frontend/src/components/conversation-toc.test.js
git commit -m "feat(frontend): add pure conversation-toc helpers (previewText, formatTocTimestamp)"
```

---

### Task 2: New `conversation-modal.css` stylesheet + link it in `index.html`

**Files:**
- Create: `frontend/src/styles/conversation-modal.css`
- Modify: `frontend/index.html:20` (new stylesheet link)

**Interfaces:**
- Consumes: CSS custom properties already defined at `:root` in `frontend/src/styles/main.css` (`--primary-dark`, `--primary-medium`, `--primary-light`, `--text-primary`, `--text-secondary`, `--text-muted`, `--accent-blue`, `--accent-cyan`, `--surface-glass`, `--border-subtle`) — `main.css` is linked before this new file, so these resolve correctly.
- Produces: styling for `.conversation-modal` and all its descendants, including new classes `.conversation-toc`, `.toc-entry`, `.toc-entry-active`, `.toc-role`, `.toc-preview`, `.toc-time`, `.conversation-toc-toggle`, `.toc-open` that Task 3 will emit from `context-panel.js`.

- [ ] **Step 1: Create the stylesheet**

Create `frontend/src/styles/conversation-modal.css`:

```css
/* Conversation Modal — "Full Conversation" view with TOC sidebar.
   Rendered by ContextPanel.renderConversationModal (context-panel.js).
   Everything is scoped under .conversation-modal so it can never collide
   with same-named classes in other (currently unlinked) stylesheets. */

.conversation-modal {
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  z-index: 1000;
  display: none;
}

.conversation-modal .modal-overlay {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: rgba(0, 0, 0, 0.7);
  backdrop-filter: blur(4px);
}

.conversation-modal .conversation-modal-content {
  position: relative;
  max-width: 1200px;
  max-height: 85vh;
  margin: 5vh auto;
  background: var(--primary-dark);
  border: 1px solid var(--border-subtle);
  border-radius: 12px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.conversation-modal .modal-header {
  position: relative;
  padding: 1.5rem;
  border-bottom: 1px solid var(--border-subtle);
  background: var(--primary-medium);
}

.conversation-modal .modal-header h2 {
  margin: 0 0 0.5rem 0;
  color: var(--text-primary);
  font-size: 1.5rem;
}

.conversation-modal .modal-subtitle {
  margin: 0;
  color: var(--text-secondary);
  font-size: 0.9rem;
}

.conversation-modal .modal-close {
  position: absolute;
  top: 1rem;
  right: 1rem;
  background: none;
  border: none;
  color: var(--text-secondary);
  font-size: 1.5rem;
  cursor: pointer;
  padding: 0.5rem;
  transition: color 0.2s;
}

.conversation-modal .modal-close:hover {
  color: var(--text-primary);
}

.conversation-modal .conversation-toc-toggle {
  display: none;
  margin-top: 0.75rem;
  padding: 0.375rem 0.75rem;
  background: var(--surface-glass);
  border: 1px solid var(--border-subtle);
  border-radius: 4px;
  color: var(--text-secondary);
  font-size: 0.8rem;
  cursor: pointer;
}

.conversation-modal .modal-body {
  flex: 1;
  display: grid;
  grid-template-columns: 280px 1fr;
  overflow: hidden;
}

.conversation-modal .conversation-toc {
  overflow-y: auto;
  padding: 0.75rem;
  border-right: 1px solid var(--border-subtle);
  background: var(--primary-medium);
  display: flex;
  flex-direction: column;
  gap: 0.375rem;
}

.conversation-modal .toc-entry {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.5rem;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 6px;
  color: var(--text-secondary);
  font-size: 0.8rem;
  text-align: left;
  cursor: pointer;
  transition: all 0.2s;
  width: 100%;
}

.conversation-modal .toc-entry:hover {
  background: var(--surface-glass);
}

.conversation-modal .toc-entry.toc-entry-active {
  border-color: var(--accent-blue);
  background: rgba(59, 130, 246, 0.1);
  color: var(--text-primary);
}

.conversation-modal .toc-role {
  flex: 0 0 auto;
  color: var(--accent-cyan);
}

.conversation-modal .toc-preview {
  flex: 1 1 auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.conversation-modal .toc-time {
  flex: 0 0 auto;
  font-size: 0.7rem;
  color: var(--text-muted);
}

.conversation-modal .conversation-timeline {
  overflow-y: auto;
  padding: 1.5rem;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}

.conversation-modal .modal-footer {
  padding: 1rem 1.5rem;
  border-top: 1px solid var(--border-subtle);
  background: var(--primary-medium);
  display: flex;
  justify-content: flex-end;
  gap: 0.5rem;
}

.conversation-modal .modal-btn {
  padding: 0.5rem 1.5rem;
  border: none;
  border-radius: 6px;
  cursor: pointer;
  font-size: 0.95rem;
  transition: all 0.2s;
}

.conversation-modal .modal-btn.secondary {
  background: var(--primary-light);
  color: var(--text-primary);
}

.conversation-modal .modal-btn.secondary:hover {
  background: var(--surface-glass);
}

.conversation-modal .conversation-message {
  background: var(--primary-medium);
  border: 1px solid var(--border-subtle);
  border-radius: 8px;
  padding: 1rem;
  transition: all 0.2s;
}

.conversation-modal .conversation-message.message-highlighted {
  border-color: var(--accent-blue);
  background: rgba(59, 130, 246, 0.1);
  box-shadow: 0 0 0 2px rgba(59, 130, 246, 0.2);
}

.conversation-modal .message-header {
  display: flex;
  align-items: center;
  gap: 0.75rem;
  margin-bottom: 0.75rem;
  font-size: 0.85rem;
  color: var(--text-secondary);
}

.conversation-modal .message-role {
  font-weight: 600;
  color: var(--text-primary);
}

.conversation-modal .message-index {
  padding: 0.125rem 0.5rem;
  background: var(--surface-glass);
  border-radius: 4px;
  font-size: 0.75rem;
}

.conversation-modal .message-timestamp {
  margin-left: auto;
  font-size: 0.75rem;
}

.conversation-modal .message-content {
  color: var(--text-primary);
  line-height: 1.6;
  font-size: 0.95rem;
}

.conversation-modal .message-content h2,
.conversation-modal .message-content h3,
.conversation-modal .message-content h4 {
  margin: 0.5rem 0;
  color: var(--accent-blue);
}

.conversation-modal .message-content strong {
  color: var(--accent-cyan);
}

.conversation-modal .message-meta {
  margin-top: 0.75rem;
  padding-top: 0.75rem;
  border-top: 1px solid var(--border-subtle);
}

.conversation-modal .message-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 0.375rem;
}

/* Mobile: collapse the TOC behind a toggle button */
@media (max-width: 768px) {
  .conversation-modal .conversation-modal-content {
    max-width: 95%;
    max-height: 90vh;
    margin: 5vh 2.5%;
  }

  .conversation-modal .modal-header,
  .conversation-modal .modal-footer {
    padding: 1rem;
  }

  .conversation-modal .conversation-toc-toggle {
    display: inline-block;
  }

  .conversation-modal .modal-body {
    grid-template-columns: 1fr;
  }

  .conversation-modal .conversation-toc {
    display: none;
    border-right: none;
    border-bottom: 1px solid var(--border-subtle);
    max-height: 40vh;
  }

  .conversation-modal .conversation-toc.toc-open {
    display: flex;
  }

  .conversation-modal .conversation-timeline {
    padding: 1rem;
  }

  .conversation-modal .message-header {
    flex-wrap: wrap;
    font-size: 0.8rem;
  }

  .conversation-modal .message-timestamp {
    margin-left: 0;
    width: 100%;
  }
}
```

- [ ] **Step 2: Link the stylesheet in `index.html`**

In `frontend/index.html`, find:

```html
  <link rel="stylesheet" href="./src/styles/context-panel.css">
  <link rel="stylesheet" href="./src/styles/tiptap-extensions.css">
```

and change to:

```html
  <link rel="stylesheet" href="./src/styles/context-panel.css">
  <link rel="stylesheet" href="./src/styles/conversation-modal.css">
  <link rel="stylesheet" href="./src/styles/tiptap-extensions.css">
```

- [ ] **Step 3: Validate the build**

Run: `cd frontend && npm run build`
Expected: build succeeds with no errors (catches a malformed `<link>` or CSS file path typo).

- [ ] **Step 4: Commit**

```bash
git add frontend/src/styles/conversation-modal.css frontend/index.html
git commit -m "fix(frontend): add conversation-modal.css and link it (was dead in styles.css)"
```

---

### Task 3: Wire the TOC sidebar + role-icon bugfix into `context-panel.js`

**Files:**
- Modify: `frontend/src/components/context-panel.js` (import, `renderConversationModal`, new `renderConversationToc`, `renderConversationMessage`)

**Interfaces:**
- Consumes: `previewText`, `formatTocTimestamp` from Task 1 (`frontend/src/components/conversation-toc.js`); CSS classes from Task 2 (`frontend/src/styles/conversation-modal.css`).
- Produces: `ContextPanel.renderConversationToc(messages, highlightMessageId)` → HTML string (new method, sibling of `renderConversationMessage`).

- [ ] **Step 1: Import the TOC helpers**

In `frontend/src/components/context-panel.js`, find:

```javascript
import toast from "../utils/toast.js";
```

and change to:

```javascript
import toast from "../utils/toast.js";
import { previewText, formatTocTimestamp } from "./conversation-toc.js";
```

- [ ] **Step 2: Add `renderConversationToc`**

In `frontend/src/components/context-panel.js`, find the start of `renderConversationMessage`:

```javascript
  renderConversationMessage(msg, highlightMessageId, index) {
```

and insert a new method immediately before it:

```javascript
  renderConversationToc(messages, highlightMessageId) {
    return messages
      .map((msg) => {
        const isActive = msg.id === highlightMessageId;
        const roleIcon = msg.role === "user" ? "fa-user" : "fa-robot";
        return `
          <button class="toc-entry ${
            isActive ? "toc-entry-active" : ""
          }" data-message-id="${msg.id}">
            <span class="toc-role"><i class="fa-solid ${roleIcon}"></i></span>
            <span class="toc-preview">${this.escapeHtml(
              previewText(msg.content || "")
            )}</span>
            <span class="toc-time">${formatTocTimestamp(
              msg.created_at
            )}</span>
          </button>
        `;
      })
      .join("");
  }

  renderConversationMessage(msg, highlightMessageId, index) {
```

- [ ] **Step 3: Fix the role-icon duplicate-text bug**

In `frontend/src/components/context-panel.js`, find (inside `renderConversationMessage`):

```javascript
    const isHighlighted = msg.id === highlightMessageId;
    const roleIcon = msg.role === "user" ? "user" : "assistant";
    const timestamp = msg.created_at
```

and change to:

```javascript
    const isHighlighted = msg.id === highlightMessageId;
    const roleIcon = msg.role === "user" ? "fa-user" : "fa-robot";
    const timestamp = msg.created_at
```

Then find:

```javascript
        <div class="message-header">
          <span class="message-role">${roleIcon} ${msg.role}</span>
```

and change to:

```javascript
        <div class="message-header">
          <span class="message-role"><i class="fa-solid ${roleIcon}"></i> ${msg.role}</span>
```

- [ ] **Step 4: Add the TOC column and mobile toggle button to the modal markup**

In `frontend/src/components/context-panel.js`, find the body of `renderConversationModal`:

```javascript
    modal.innerHTML = `
      <div class="modal-overlay" onclick="this.parentElement.remove()"></div>
      <div class="modal-content conversation-modal-content">
        <div class="modal-header">
          <h2>Full Conversation</h2>
          <p class="modal-subtitle">Session: ${this.escapeHtml(sessionId)} • ${
      messages.length
    } messages</p>
          <button class="modal-close" onclick="this.closest('.conversation-modal').remove()">✕</button>
        </div>
        <div class="modal-body">
          <div class="conversation-timeline">
            ${messages
              .map((msg, index) =>
                this.renderConversationMessage(msg, highlightMessageId, index)
              )
              .join("")}
          </div>
        </div>
        <div class="modal-footer">
          <button class="modal-btn secondary" onclick="this.closest('.conversation-modal').remove()">
            Close
          </button>
        </div>
      </div>
    `;

    // Show modal
    modal.style.display = "block";

    // Scroll to highlighted message
    setTimeout(() => {
      const highlighted = modal.querySelector(".message-highlighted");
      if (highlighted) {
        highlighted.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 100);
  }
```

and change to:

```javascript
    modal.innerHTML = `
      <div class="modal-overlay" onclick="this.parentElement.remove()"></div>
      <div class="modal-content conversation-modal-content">
        <div class="modal-header">
          <h2>Full Conversation</h2>
          <p class="modal-subtitle">Session: ${this.escapeHtml(sessionId)} • ${
      messages.length
    } messages</p>
          <button class="conversation-toc-toggle">Übersicht</button>
          <button class="modal-close" onclick="this.closest('.conversation-modal').remove()">✕</button>
        </div>
        <div class="modal-body">
          <div class="conversation-toc">
            ${this.renderConversationToc(messages, highlightMessageId)}
          </div>
          <div class="conversation-timeline">
            ${messages
              .map((msg, index) =>
                this.renderConversationMessage(msg, highlightMessageId, index)
              )
              .join("")}
          </div>
        </div>
        <div class="modal-footer">
          <button class="modal-btn secondary" onclick="this.closest('.conversation-modal').remove()">
            Close
          </button>
        </div>
      </div>
    `;

    // Show modal
    modal.style.display = "block";

    // TOC entry click → scroll the matching timeline message into view and
    // move the active highlight (TOC + timeline) to it.
    modal.querySelectorAll(".toc-entry").forEach((entry) => {
      entry.addEventListener("click", () => {
        const messageId = entry.dataset.messageId;
        const target = modal.querySelector(
          `.conversation-message[data-message-id="${messageId}"]`
        );
        if (!target) return;

        modal
          .querySelectorAll(".message-highlighted")
          .forEach((el) => el.classList.remove("message-highlighted"));
        modal
          .querySelectorAll(".toc-entry-active")
          .forEach((el) => el.classList.remove("toc-entry-active"));

        target.classList.add("message-highlighted");
        entry.classList.add("toc-entry-active");
        target.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    });

    // Mobile: toggle the TOC sidebar
    const tocToggle = modal.querySelector(".conversation-toc-toggle");
    const toc = modal.querySelector(".conversation-toc");
    if (tocToggle && toc) {
      tocToggle.addEventListener("click", () => {
        toc.classList.toggle("toc-open");
      });
    }

    // Scroll to highlighted message (timeline + TOC) on open
    setTimeout(() => {
      const highlighted = modal.querySelector(".message-highlighted");
      if (highlighted) {
        highlighted.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      const activeTocEntry = modal.querySelector(".toc-entry-active");
      if (activeTocEntry) {
        activeTocEntry.scrollIntoView({ block: "center" });
      }
    }, 100);
  }
```

- [ ] **Step 5: Validate the module graph builds**

Run: `cd frontend && npm run build`
Expected: build succeeds with no errors (catches import typos / syntax errors; does not execute the app).

- [ ] **Step 6: Run the frontend test suite (regression check — no test touches this DOM-heavy file, but confirms Task 1's helpers still pass)**

Run: `cd frontend && npm test`
Expected: PASS (33 tests, unchanged from Task 1)

- [ ] **Step 7: Manual verification**

Start the stack (`docker compose up -d`, or `npm run dev` in `frontend/` against a running backend), open Focus Writer, and verify:

1. Save a note that has related content, so the Kontext panel shows a related item with a "Conversation" button.
2. Click "Conversation" → the modal opens with a visible dark backdrop and a bordered card (not raw unstyled text).
3. The left column lists every message as a compact row: role icon, one-line preview, short timestamp.
4. The message that was originally clicked is highlighted in both the TOC (blue border) and the timeline, and both are scrolled into view.
5. Click a different TOC entry → the timeline smooth-scrolls to that message, its border highlights, and the previous highlight is removed from both columns.
6. In the timeline, message role reads as an icon plus a single role word ("user"/"assistant"), not doubled ("User User").
7. Resize the browser below 768px width → the TOC hides and an "Übersicht" toggle button appears in the header; clicking it shows/hides the TOC without breaking the timeline.
8. Click ✕ or the backdrop → modal closes as before.

- [ ] **Step 8: Commit**

```bash
git add frontend/src/components/context-panel.js
git commit -m "feat(frontend): add TOC sidebar to Full Conversation modal, fix role-icon duplicate text"
```

---

### Task 4: Update the design spec status

**Files:**
- Modify: `docs/superpowers/specs/2026-07-03-conversation-modal-redesign-design.md:2` (status line)

- [ ] **Step 1: Mark the spec implemented**

Change:

```markdown
**Status:** Approved (design), pending implementation plan
```

to:

```markdown
**Status:** Implemented
```

- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/specs/2026-07-03-conversation-modal-redesign-design.md
git commit -m "docs: mark conversation-modal-redesign spec as implemented"
```
