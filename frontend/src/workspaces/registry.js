/**
 * The workspace registry — pure data.
 *
 * A WORKSPACE is a place: Write, Graph, Timeline, Canvas, and later PDF,
 * Audio, Kanban, Diff. You can *be* there.
 *
 * A PANEL is an instrument that lies over a place: Kontext, and later
 * Inspector, Metadata. You cannot be in it; you use it while you are
 * somewhere. When unsure which you are building, ask: can a user *be* there?
 *
 * These descriptors carry identity only — id, label, icon (a name in the icon
 * sprite, `icon()` renders it), and how to load the module. They must never grow behaviour fields. The moment a descriptor says
 * *what a workspace does*, the shell has to learn what that field means, and
 * the coupling this module exists to remove is back. Behaviour belongs in the
 * workspace class, which implements exactly three methods:
 *
 *   mount(host)     build DOM once, append it to host. Called at most once.
 *   show(noteId, target?)
 *                   add "is-active" to the root, SYNCHRONOUSLY, before any
 *                   await. `noteId` is the note currently being edited, or
 *                   null. The shell hands the same argument to every workspace
 *                   and each decides what it means: Graph centres its ego graph
 *                   on it, the editor and the timeline ignore it. A workspace
 *                   that does not care simply declares show() and drops it.
 *                   `target` is a navigation target a caller addressed to THIS
 *                   workspace through _setView(id, target), undefined for a
 *                   plain switch. Workspaces that take none ignore it.
 *   hide()          remove it; release listeners. Never destroy DOM or state.
 *
 * `load` absent means the workspace is on the boot path. Everything else stays
 * behind import() to keep the entry bundle small.
 */

import { t } from "../i18n.js";

export const WORKSPACES = [
  { id: "editor", label: t("misc.workspaceWrite"), icon: "pen" },
  {
    id: "graph",
    label: t("misc.workspaceGraph"),
    icon: "diagram-project",
    load: () => import("../components/graph-view.js").then((m) => m.GraphView),
  },
  {
    id: "timeline",
    label: t("misc.workspaceTimeline"),
    icon: "list-ul",
    load: () => import("../components/timeline-view.js").then((m) => m.TimelineView),
  },
  {
    id: "canvas",
    label: t("misc.workspaceCanvas"),
    icon: "vector-square",
    load: () => import("../components/canvas-view.js").then((m) => m.CanvasView),
  },
  {
    id: "conversations",
    label: t("misc.workspaceConversations"),
    icon: "message",
    load: () => import("../components/conversations-view.js").then((m) => m.ConversationsView),
  },
];

/**
 * Panels — instruments laid over whichever workspace you are in.
 *
 * **Exactly one panel is supported, and this is a list only because the nav
 * and the palette render it with the same loop they use for workspaces.**
 * It is not a plug-in point: `app-shell.js` derives the badge element from
 * `PANELS[0].id`, and `.app-container[data-panel-open]` is a single boolean
 * state, not a per-panel one. A second entry here would render a second nav
 * button that opens Kontext.
 *
 * Adding a real second panel is a design change — the open/closed state has to
 * become "which panel", and the rail has to decide whether two can be open at
 * once. Do that deliberately; do not just push an object onto this array.
 * `registry.test.js` fails if you do.
 */
export const PANELS = [{ id: "context", label: t("misc.sidebar"), icon: "bars" }];

export function workspaceById(id) {
  return WORKSPACES.find((w) => w.id === id);
}
