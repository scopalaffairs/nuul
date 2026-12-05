/**
 * Merges every component's string table into one flat `key -> {de, en}` map.
 * Add a new namespace file under ./strings/ and import it here.
 */
import work from "./strings/work.js";
import canvas from "./strings/canvas.js";
import graph from "./strings/graph.js";
import contextPanel from "./strings/context-panel.js";
import conversations from "./strings/conversations.js";
import focusWriter from "./strings/focus-writer.js";
import misc from "./strings/misc.js";
import shell from "./strings/shell.js";
import timelineView from "./strings/timeline-view.js";
import widgets from "./strings/widgets.js";

export const strings = {
  ...work,
  ...canvas,
  ...graph,
  ...contextPanel,
  ...conversations,
  ...focusWriter,
  ...misc,
  ...shell,
  ...timelineView,
  ...widgets,
};
