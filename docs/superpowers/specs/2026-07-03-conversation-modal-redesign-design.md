# Conversation Modal Redesign — Design

**Date:** 2026-07-03
**Status:** Implemented
**Scope owner files:** `frontend/src/components/context-panel.js`, `frontend/src/styles/conversation-modal.css` (new), `frontend/index.html`

## Problem

In Focus Writer, clicking "Conversation" on a related note in the Kontext
panel opens a "Full Conversation" modal (`ContextPanel.showFullConversation`
→ `renderConversationModal`, `context-panel.js`). For long conversations
(e.g. 121 messages) this is a poor experience in three ways:

1. **Broken styling.** The modal renders essentially unstyled — no backdrop,
   no card boundaries, no spacing — text overlaps other page content.
2. **No overview.** All messages are dumped into one long scrolling column
   with nothing to scan.
3. **Poor "jump to message" UX.** The only navigation is a single
   `scrollIntoView` to the originally-clicked message on open; there is no
   way to jump anywhere else without manually scrolling through everything.

## Root cause

`renderConversationModal`/`renderConversationMessage` emit markup using
classes (`.conversation-modal`, `.modal-overlay`, `.conversation-modal-content`,
`.modal-header`, `.modal-subtitle`, `.modal-close`, `.modal-body`,
`.modal-footer`, `.conversation-timeline`, `.conversation-message`,
`.message-header`, `.message-role`, `.message-index`, `.message-timestamp`,
`.message-content`, `.message-meta`, `.message-tags`) whose only definitions
live in `frontend/src/styles/styles.css` (lines ~1036–1260). `styles.css` is
never `<link>`ed in `frontend/index.html` — the live stylesheet list is
`main.css`, `focus-writer.css`, `context-panel.css`, `tiptap-extensions.css`,
`drawing-modal.css`, `file-upload-modal.css`, `toast.css`. This is the same
dead-CSS-chain failure mode as the earlier file-upload-modal bug: the modal's
DOM is built correctly, but zero of its CSS ever loads. `context-panel.css`
*does* separately define `.item-actions`/`.item-action-btn`, which is why the
"Backlink"/"Conversation" buttons that open the modal are styled fine — only
the modal's own content is affected.

Separately, `renderConversationMessage` sets
`roleIcon = msg.role === "user" ? "user" : "assistant"` and renders
`${roleIcon} ${msg.role}`, i.e. the role name duplicated as plain text
("User User", "Assistant Assistant") rather than an icon + label.

A more capable `ConversationViewer` component (`conversation-viewer.js`, with
in-conversation search and a `scrollToMessage` API) exists in the codebase
but is only reachable through `app.js` → `search-panel.js`, which is **not**
the live entry point (`main-focus.js` is). It is not usable here without a
separate effort to wire it into the live app, and is out of scope.

## Goals

- Modal renders with correct styling (backdrop, card, spacing) using a
  stylesheet that is actually loaded.
- A compact table-of-contents (TOC) sidebar lists every message in the
  conversation; clicking an entry scrolls the timeline to that message.
- The message that was originally clicked to open the modal is highlighted
  and scrolled into view in both the TOC and the timeline on open, same as
  today's single-target behavior.
- Fix the "User User" / "Assistant Assistant" duplicate-text bug.

## Non-goals / constraints

- No virtualization / lazy-rendering of the timeline. All messages continue
  to render into the DOM at once, as today — this is the smallest change
  that fixes styling and navigation without taking on virtual-scroll
  complexity. Revisit only if a real conversation causes measured jank.
- No search/filter input inside the modal (that's the `ConversationViewer`
  pattern, explicitly not chosen for this redesign).
- No live scroll-position sync from timeline back to TOC (no
  `IntersectionObserver` tracking "currently visible message"). The TOC only
  reflects the initial highlighted target and whatever the user last
  clicked in the TOC itself.
- No change to the fetch logic in `showFullConversation` (message →
  conversation_id → conversation lookup stays as-is).
- Do not touch the dead rules in `styles.css` — out of scope for this pass;
  a new, correctly-linked stylesheet is added instead.

## Design

### 1. New stylesheet: `frontend/src/styles/conversation-modal.css`

All conversation-modal-related CSS moves here (adapted from the dead rules
in `styles.css`), scoped under `.conversation-modal …` — the outer container,
not `.conversation-modal-content` — so nothing collides with same-named
classes used elsewhere (e.g. `.message-content` is also used by the live
chat area in `styles.css`/other components — scoping avoids any ambiguity
even though that file isn't loaded today). The outer container is the
correct scoping root because `.modal-overlay` is a *sibling* of
`.conversation-modal-content`, not a descendant — scoping under content
would have left the backdrop unstyled. Linked in `frontend/index.html` next
to the existing `context-panel.css`:

```html
<link rel="stylesheet" href="./src/styles/context-panel.css">
<link rel="stylesheet" href="./src/styles/conversation-modal.css">
```

### 2. Layout: two-column grid inside the modal

`.conversation-modal-content` grows from `max-width: 900px` to `~1200px`
and its body becomes a CSS grid:

```
.conversation-modal-content .modal-body {
  display: grid;
  grid-template-columns: 280px 1fr;
  gap: 0;
  overflow: hidden; /* each column scrolls independently */
}
```

- **Left column — `.conversation-toc`**: its own `overflow-y: auto`, one
  entry per message.
- **Right column — `.conversation-timeline`**: existing scrolling column,
  unchanged behavior, wider now that the modal is wider.

At the existing `@media (max-width: 768px)` breakpoint, the grid collapses
to a single column (`grid-template-columns: 1fr`) and the TOC is hidden by
default behind a small toggle button ("Übersicht") in the modal header,
matching the existing mobile pattern of the file (modal already goes
full-width/full-height on mobile).

### 3. TOC rendering (`renderConversationModal` / new `renderConversationToc`)

For each message, a compact entry:

```html
<button class="toc-entry ${isHighlighted ? 'toc-entry-active' : ''}"
        data-message-id="${msg.id}">
  <span class="toc-role"><i class="fa-solid ${msg.role === 'user' ? 'fa-user' : 'fa-robot'}"></i></span>
  <span class="toc-preview">${preview}</span>
  <span class="toc-time">${shortTimestamp}</span>
</button>
```

- `preview`: `formatMessageContent`'s input content, stripped of markdown
  markup and truncated to ~70 chars with `…` — a new small helper
  `previewText(content, 70)` (strip `#`/`*`/newlines, then slice). Implemented
  in a separate pure module, `frontend/src/components/conversation-toc.js`
  (no DOM, unit-testable in plain node), alongside `formatTocTimestamp` —
  following the codebase's existing pattern for pure helpers (see
  `graph-semantics.js`) rather than adding to `context-panel.js` itself.
- `shortTimestamp`: `formatTocTimestamp(msg.created_at)`, also from
  `conversation-toc.js`. Builds a zero-padded `"DD.MM. HH:MM"` string
  manually from the `Date` object's local getters — deliberately not
  `toLocaleString`, whose `de-DE` output inserts a comma
  (`"DD.MM., HH:MM"`) and depends on the runtime's ICU/locale-data version.
- Click handler (delegated, same pattern as the existing
  `.view-conversation-btn` delegation in `attachEventListeners`): finds the
  matching `.conversation-message[data-message-id="…"]` in the timeline and
  calls `scrollIntoView({ behavior: "smooth", block: "center" })` on it, and
  moves `toc-entry-active`/`message-highlighted` from whatever was
  previously marked to the clicked one.
- On modal open, the entry matching `highlightMessageId` gets
  `toc-entry-active` and the TOC container scrolls it into view
  (`scrollIntoView({ block: "center" })`), mirroring the existing
  timeline-highlight-on-open behavior.

### 4. Bugfix: role icon

`renderConversationMessage`'s `message-role` span changes from
`${roleIcon} ${msg.role}` (literal duplicated word) to a Font Awesome icon
(`fa-user` / `fa-robot`, consistent with the TOC) followed by the role name
once: `<i class="fa-solid fa-user"></i> user`. Font Awesome is already
loaded globally via the CDN `<link>` in `index.html`, so no new dependency.

## Data flow

```
"Conversation" button click → showFullConversation(messageId)
  → GET /api/messages/{id} → conversation_id
  → GET /api/conversations/{conversation_id} → { messages, session_id }
  → renderConversationModal(conversation, messageId)
      ├─ renderConversationToc(messages, messageId)   (left column)
      └─ messages.map(renderConversationMessage)      (right column, unchanged data, fixed role markup)
  → highlight + scrollIntoView both the matching TOC entry and timeline message

TOC entry click → find `.conversation-message[data-message-id]` in same modal
  → scrollIntoView(center) + move highlight classes (TOC + timeline)
```

No new network calls — the TOC is derived from the same `messages` array
already fetched.

## Error handling

Unchanged from today: `showFullConversation`'s existing try/catch and
`toast.error(...)` on fetch failure covers both columns, since the TOC is
rendered from the same successfully-fetched `messages` array as the
timeline — there is no independent TOC fetch path that can fail on its own.

## Testing / verification

- **Manual (primary):** open Focus Writer → Kontext panel → click
  "Conversation" on a related note → verify: modal has a visible backdrop
  and card, left TOC lists all messages with role icon + preview +
  timestamp, right column shows full messages, the originally-clicked
  message is highlighted and in view on both sides.
- Click several TOC entries → verify the timeline scrolls to and highlights
  the corresponding message each time, and the TOC's own highlight moves
  with it.
- Resize below 768px → verify TOC collapses behind a toggle and the
  timeline remains usable full-width.
- Confirm role text reads "user"/"assistant" once each (icon + single
  label), not doubled.
- Regression: confirm `.item-action-btn` styling (Backlink/Conversation
  buttons in the Kontext panel itself, outside the modal) is unaffected —
  those come from `context-panel.css`, untouched by this change.

## Risks

- **Class name collisions with dead `styles.css`:** since `styles.css` is
  never loaded, there is no actual collision risk at runtime; the scoping
  under `.conversation-modal` is defensive/future-proofing only, in
  case `styles.css` (or a subset of it) is ever wired back in as part of a
  later cleanup pass.
- **DOM size:** rendering all messages plus a TOC entry per message roughly
  doubles the modal's DOM node count for very long conversations. Accepted
  per the non-goals section; revisit with real usage data if it becomes a
  problem.
