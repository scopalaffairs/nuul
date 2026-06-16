# Focus Writer - Knowledge Base Edition

## Overview

The Focus Writer is the primary note-taking and knowledge capture interface. It is built on **Tiptap** with **markdown storage**, designed for distraction-free writing with automatic context discovery.

**File**: `src/components/focus-writer.js`

---

## Features

### Writing

- Focus mode — minimalist, uninterrupted editing
- Autosave (3 seconds after last change)
- Manual save (`Ctrl+S`)
- Formatting toolbar: Bold, Italic, Headings, Lists
- Link insert button
- Image insert button and Drag & Drop upload
- Markdown storage for optimal semantic search performance

### Context Discovery

- After save → Context Panel loads automatically (1s delay for backend processing)
- Three parallel requests: related notes, semantic search, knowledge graph
- Deduplication across all three sources
- Click a related note to load it into the editor

### Session Management

- Default session: one per day, format `focus_YYYY-MM-DD`
- "Neue Session" button creates a timestamp-based session: `focus_${Date.now()}`
  - Use this for multiple sessions per day, or to start a new topic thread
  - Warns if there are unsaved changes before resetting
  - Clears the editor and resets all state
- Session ID stored in localStorage as `agentic_session_id`
- All notes saved under the current session ID

### Edit Mode

- CREATE mode: new note → `POST /api/messages`
- UPDATE mode: editing existing note → `PUT /api/messages/{id}`
- Header indicates current mode (new vs. editing existing note)
- `Ctrl+N` starts a new note within the current session (does not reset session)

---

## Layout

```
┌──────────────────────────────────────────────┐
│  Header: Title + Search bar (Ctrl+K)         │
├──────────────────────────────────────────────┤
│  Toolbar:                                    │
│  [B] [I] [H1] [H2] [ul] [ol] | [link][img]  │
│  | [✨ New] [neue session]                   │
├──────────────────────────────────────────────┤
│                                              │
│  Focus Writer Editor                         │
│  - Markdown + Rich Text                      │
│  - Drag & Drop Files                         │
│  - Autosave                                  │
│                                              │
├──────────────────────────────────────────────┤
│  Context Panel                               │
│  Related Notes | Images | Tags | Links       │
└──────────────────────────────────────────────┘
```

---

## Toolbar Buttons

| Group | Button | Action |
|-------|--------|--------|
| Formatting | Bold | Toggle bold |
| Formatting | Italic | Toggle italic |
| Formatting | H1 | Heading level 1 |
| Formatting | H2 | Heading level 2 |
| Formatting | Bullet list | Unordered list |
| Formatting | Ordered list | Numbered list |
| Insert | Link (link icon) | Insert/edit link |
| Insert | Image (image icon) | Insert image or open upload |
| Actions | New note (✨) | New note within current session |
| Actions | Neue Session (file-circle-plus) | Reset session, clear editor |

Dividers separate each group visually.

---

## Keyboard Shortcuts

| Shortcut | Action |
|----------|--------|
| `Ctrl+S` | Save note (CREATE or UPDATE depending on mode) |
| `Ctrl+N` | New note within current session |
| `Ctrl+K` | Focus search bar |
| `Ctrl+B` | Bold |
| `Ctrl+I` | Italic |
| `Esc` | Clear search |

---

## Session Management

### Default Session (Daily)

A new session is auto-created each day:

```
focus_YYYY-MM-DD
```

All notes written that day are grouped under this session.

### New Session (Timestamp-Based)

The "Neue Session" toolbar button (file-circle-plus icon) creates:

```javascript
`focus_${Date.now()}`
```

**Behavior:**
1. If there are unsaved changes, shows a confirm dialog before proceeding
2. Generates a new timestamp-based session ID
3. Stores the new ID in `localStorage.setItem('agentic_session_id', newId)`
4. Clears the editor content
5. Resets all editor state (mode, current note ID, etc.)

Use this when you want to start a fresh topic thread without waiting for the next day.

### localStorage Key

```
agentic_session_id
```

Inspect or reset in browser DevTools → Application → Local Storage.

---

## Context Panel

File: `src/components/context-panel.js`

### Trigger

Fires 1 second after a successful save (delay allows backend processing to complete).

### Query Construction

```javascript
// Take first 200 chars of content
// Strip markdown headings (lines starting with #)
// Normalize whitespace
const query = content
  .replace(/^#+\s+/gm, '')
  .trim()
  .slice(0, 200);
```

### API Calls (Parallel)

```javascript
// Three requests fire simultaneously
Promise.all([
  GET /api/kb/{id}/related,          // Related notes via KB edges
  GET /api/analytics/search?query=...,  // Semantic search
  GET /api/kb/{id}/ego-graph         // Knowledge graph subgraph
])
```

Search type used: `hybrid`

### Result Handling

- Results are deduplicated by note ID across all three sources
- Clicking a result loads that note into the editor in UPDATE mode

---

## Backend Integration

All verified working endpoints:

| Method | Endpoint | Purpose |
|--------|----------|---------|
| `POST` | `/api/messages` | Create new note |
| `PUT` | `/api/messages/{id}` | Update existing note |
| `POST` | `/api/media/upload` | Upload image or file |
| `GET` | `/api/kb/{id}/related` | Related notes via KB edges |
| `GET` | `/api/analytics/search?query=...&search_type=hybrid` | Semantic search |
| `GET` | `/api/kb/{id}/ego-graph` | Knowledge graph subgraph |

Note: updates use `PUT`, not `PATCH`.

---

## Storage Format

Notes are stored as **markdown** (not HTML).

Benefits:
- Better semantic search performance (no HTML tag noise in embeddings)
- Structured content preserved (headings, lists remain semantic)
- Portable and human-readable
- Bidirectional conversion via Tiptap Markdown extension

---

## Workflow

### Create a New Note

1. Type in the editor (or press `Ctrl+N` / click ✨ New button)
2. Autosave fires 3 seconds after last keystroke, or press `Ctrl+S`
3. Context Panel loads 1 second after save — shows related content
4. Click any related item to load it for editing

### Edit an Existing Note

1. Click a note in the Context Panel (or search for it via `Ctrl+K`)
2. Note loads in UPDATE mode (header indicates "editing")
3. Autosave pushes changes via `PUT /api/messages/{id}`
4. Press `Ctrl+N` or ✨ New to return to new note mode

### Start a New Session

1. Click the "Neue Session" button (file-circle-plus icon) in the toolbar
2. Confirm if there are unsaved changes
3. Editor clears, new session ID generated (`focus_${Date.now()}`)
4. All subsequent notes are grouped under the new session

---

## Drag & Drop

- **Images**: Uploaded to `/api/media/upload` and inserted inline
- **PDFs / other files**: Uploaded and inserted as links
- Drop zone is the full editor area

---

## Styling

- Dark mode (midnight theme)
- Glassmorphism effects
- Smooth transitions
- Responsive (mobile-ready)

---

## Running Locally

```bash
# Frontend dev server
npm run dev
# Access at http://localhost:5173
```
