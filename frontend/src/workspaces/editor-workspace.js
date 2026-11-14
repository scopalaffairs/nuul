/**
 * The editor as a workspace.
 *
 * The editor is the boot core — it is never lazy and its DOM exists before any
 * view switch happens. But it is *treated* identically to Graph and Timeline,
 * because a shell that gives the other workspaces an architecture while
 * keeping the editor a special case leaves the special case at the centre.
 *
 * This adapter is deliberately thin. It owns no state; the FocusWriter does.
 */
import viewport from "../services/viewport.js";

export class EditorWorkspace {
  constructor({ editor }) {
    this.editor = editor;
    this.root = null;
  }

  /** #ws-editor already exists in index.html — the FocusWriter mounted into it
   *  during boot, before any workspace switch. `host` is asserted rather than
   *  used so a future move of that element fails loudly here instead of
   *  silently rendering nothing. */
  mount(host) {
    this.root = host.querySelector("#ws-editor");
    if (!this.root) throw new Error("EditorWorkspace: #ws-editor not found in the workspace host");
  }

  /** The shell passes the current note id to every workspace; the editor does
   *  not need it — the FocusWriter already holds that note — so it is dropped
   *  here rather than declared and ignored. See registry.js for the contract. */
  show() {
    this.root.classList.add("is-active");
    // Phone: see the autofocus note in focus-writer.js. A tap into the text focuses.
    if (!viewport.isPhone()) this.editor?.focus?.();
  }

  hide() {
    this.root.classList.remove("is-active");
  }
}
