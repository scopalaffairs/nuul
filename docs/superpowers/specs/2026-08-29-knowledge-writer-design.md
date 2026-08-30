# Knowledge Writer Design

**Date:** 2026-08-29  
**Status:** Approved  
**Initial audience:** research-driven long-form writers: essays, research papers and non-fiction.  
**Future profiles:** books and film scripts use the same composition model; their specialised metadata and output formats are outside the first release.

## 1. Product thesis

Nuul already owns the hard knowledge layer: stable note identities, immutable note revisions, semantic context, backlinks, Graph, Timeline and Canvas. The Writer adds the missing composition layer between independent notes and a deliverable manuscript.

The Writer is not a Scrivener clone. It combines three projections of the same references:

| Projection | Responsibility |
|---|---|
| Writer | Change note content. |
| Binder | Decide the linear, hierarchical order of a work. |
| Canvas | Explore spatial groupings and relationships. |

The governing rule is: **Canvas explores possibilities; Binder decides the linear edition; Writer changes content.**

## 2. Domain boundaries

Three identities remain separate:

- A **Session** records capture or conversation context.
- A **Note** is an independent knowledge and text object with a stable `message.id` and immutable `message_revisions`.
- A **Work** composes references to Notes into a versioned outline.

A Work never owns a Note. The same Note may appear in several Works or more than once in one Work. Removing a Work node never deletes its Note. If independent content is wanted, “branch as new note” creates a new stable Note with provenance to the source.

## 3. Persistence model

### 3.1 Stable work and immutable structure

`works` is the stable identity and current pointer:

- `id UUID PRIMARY KEY`
- `current_revision_id UUID NOT NULL`
- `created_at TIMESTAMPTZ NOT NULL`
- `deleted_at TIMESTAMPTZ NULL`

`work_revisions` is append-only:

- `id UUID PRIMARY KEY`
- `work_id UUID NOT NULL`
- `parent_revision_id UUID NULL`
- `title TEXT NOT NULL`
- `work_type VARCHAR(32) NOT NULL`: `research`, `essay`, `book`, `film`
- `status VARCHAR(32) NOT NULL`: `active`, `paused`, `complete`
- `content_hash VARCHAR(64) NOT NULL`
- `change_kind VARCHAR(32) NOT NULL`: `initial`, `structure`, `metadata`, `restore`
- `created_at TIMESTAMPTZ NOT NULL`

`work_revision_nodes` stores a complete immutable outline for one structure revision:

- `revision_id UUID NOT NULL`
- `node_id UUID NOT NULL`, stable across structure revisions
- `parent_node_id UUID NULL`
- `note_id UUID NULL`
- `position INTEGER NOT NULL`
- `kind VARCHAR(32) NOT NULL`: `section`, `chapter`, `scene`, `sequence`, `material`, `frontmatter`
- `title_override TEXT NULL`
- `synopsis TEXT NULL`
- `node_status VARCHAR(32) NOT NULL`: `idea`, `draft`, `revision`, `done`
- `target_words INTEGER NULL`
- `include_in_compile BOOLEAN NOT NULL`
- `metadata JSON NOT NULL`

The primary key is `(revision_id, node_id)`. Nodes with no `note_id` are structural containers. The API rejects duplicate node IDs, missing parents, cycles, duplicate sibling positions and references to missing Notes.

The canonical hash covers title, type, status and the ordered canonical node representation. A PUT whose hash equals the current revision is a no-op: opening, navigating and re-saving unchanged structure changes no timestamps and creates no revision.

All structural writes carry `base_revision_id`. A stale base returns HTTP 409 with `current_revision_id`, matching note-edit conflict semantics.

### 3.2 Frozen work snapshots

The live Work resolves every `note_id` to the Note's current revision. A `work_snapshot` freezes a deliverable edition:

- `id UUID PRIMARY KEY`
- `work_id UUID NOT NULL`
- `structure_revision_id UUID NOT NULL`
- `title TEXT NULL`
- `created_at TIMESTAMPTZ NOT NULL`

`work_snapshot_notes` maps every content-bearing `node_id` to the exact `note_revision_id`. A checkpoint or compile creates the snapshot in one transaction. An existing snapshot is never rewritten.

## 4. API contract

The `/api/works` router is required in the fail-fast registry.

- `POST /api/works` creates a Work and its empty initial revision.
- `GET /api/works` lists current Work summaries.
- `GET /api/works/{work_id}` returns the current revision and its flat ordered node list.
- `PUT /api/works/{work_id}` replaces the complete current document using optimistic concurrency and returns either an appended revision or `changed: false`.
- `DELETE /api/works/{work_id}` soft-deletes only the Work.
- `GET /api/works/references/note/{note_id}` lists current Work nodes that reference a Note.
- `POST /api/works/{work_id}/snapshots` freezes the current structure and note revisions.
- `GET /api/works/{work_id}/snapshots` lists frozen editions.
- `GET /api/works/{work_id}/snapshots/{snapshot_id}` returns a reproducible snapshot.
- `POST /api/works/{work_id}/compile/markdown` validates, snapshots and returns semantic Markdown plus warnings.

The first update contract replaces the whole outline. It keeps validation and revision creation atomic and matches the immutable full-snapshot model. Payload size is acceptable for the initial single-user research/essay scope.

## 5. Writer and Binder interaction

The Binder is a lazy-loaded navigation rail belonging to the Write workspace, not a fifth workspace and not a second Kontext panel. It is persistent and collapsible on desktop, a drawer on tablet and a full-screen sheet on phone. Opening the app without a Work preserves the current single-note experience and initial bundle budget.

Selecting one content node opens its Note in the existing `FocusWriter`. Selecting a container enters Composite mode and loads all included descendant Notes in Binder order.

Binder operations are explicit and accessible:

- create Work, container or Note-backed node;
- insert an existing Note;
- indent, outdent, move, reorder and remove;
- edit synopsis, status, kind, target and compile inclusion;
- show a node on the bound Canvas;
- create a frozen checkpoint.

Drag-and-drop has keyboard equivalents. A drop creates exactly one structure revision. Removing a node never calls the message DELETE endpoint.

## 6. Composite editing

Composite mode uses one Tiptap/ProseMirror editor document so native selection, copy and cursor movement cross section boundaries. A custom block node `workSection` carries `nodeId` and `noteId`; its content is the parsed Note document.

The save coordinator serialises each `workSection` independently, compares it to its loaded canonical Markdown, and calls the existing revision-aware message PUT only for changed Notes. It uses each Note's loaded `base_revision_id` and one edit-session ID. Duplicate references to the same Note are mirrored in the document and produce one save.

If one changed Note returns 409, successful sibling saves remain valid and the conflicting section stays marked. Navigating away flushes every dirty section and cancels the transition if any save fails.

## 7. Canvas interoperability

Canvas keeps reference membership and remains a spatial board. Its stored document may carry an optional `work_id`; card identity and geometry stay unchanged.

- “Show on Canvas” adds or focuses the Note card without changing Work structure.
- “Add to Work” explicitly inserts a Work node.
- Selecting a shared Note synchronises focus across Writer, Binder and Canvas.
- Canvas movement changes only Canvas persistence.
- Binder reorder changes only the Work revision.
- A Canvas group can become a Binder section only through an explicit conversion command.

No drag gesture in Canvas may call the Work update endpoint.

Deleting a referenced Note first returns a conflict carrying its Work references. After explicit confirmation the existing message DELETE may be forced; Work nodes retain the missing `note_id` and render as resolvable missing references. Reordering a Work with such a pre-existing dangling reference remains possible, but a client may not introduce a new nonexistent `note_id`.

## 8. Inspector, focus and compile

The existing right rail gains explicit modes rather than silently mixing concepts: Knowledge Context for Notes, Work Inspector for Work nodes, and Work Overview for the project. Only one right-hand instrument is open at a time.

Focus mode hides Binder, right rail and formatting toolbar. It supports typewriter scrolling and paragraph focus without changing document content.

Markdown compile is the first output. It walks the frozen structure in Binder order, excludes `material` and `include_in_compile=false`, applies headings from semantic nesting and returns warnings separately from fatal errors. Empty sections, duplicate headings, unresolved internal links, missing required sources and repeated Note references are warnings. Missing frozen Note revisions or a structurally invalid snapshot are fatal.

DOCX, PDF and ePub consume the same semantic snapshot tree in separate plans; they are not part of the foundation.

## 9. Delivery split

The approved design is implemented as three independently testable projects:

1. **Writer foundation:** immutable Work API, lazy Binder, explicit Canvas handshake and single-note editing.
2. **Composite Writer:** one-document multi-Note editing, duplicate reference mirroring and Focus mode.
3. **Snapshots and Markdown compile:** reproducible editions, validation, checkpoint UI and Markdown output.

Each project is deployable without requiring unfinished pieces from the next one.

## 10. Non-negotiable invariants

- No Note revision without a real content change.
- No Work revision without a real structure or project-metadata change.
- Opening and navigation are read-only.
- Stable `note_id`, `work_id` and `node_id` values survive revisions.
- Sessions and Works remain separate.
- Canvas spatial state never implicitly changes Binder order.
- Removing a Work node or Canvas card never deletes a Note.
- Every compile is based on an immutable snapshot.
- The initial JavaScript payload remains below the existing 700 KiB guard.
- Existing mobile-first breakpoints and monochrome local icon rules remain in force.
