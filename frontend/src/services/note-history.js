/**
 * Pure back/forward history for note navigation. No DOM — safe to unit test
 * in plain node. `id` may be `null`, representing the blank/new-note state.
 */
export class NoteHistory {
  constructor(initial = null) {
    this._current = initial;
    this._back = [];
    this._forward = [];
  }

  current() {
    return this._current;
  }

  canGoBack() {
    return this._back.length > 0;
  }

  canGoForward() {
    return this._forward.length > 0;
  }

  /** Record a navigation to `id`. Clears forward history (new-navigation semantics). */
  navigate(id) {
    this._back.push(this._current);
    this._forward = [];
    this._current = id;
  }

  /** Replace the current entry in place without recording a navigation
   *  (e.g. once a brand-new note gets its id back from a save). */
  setCurrent(id) {
    this._current = id;
  }

  /** Move one entry back. Returns the new current id, or undefined if there's nothing to go back to. */
  goBack() {
    if (!this.canGoBack()) return undefined;
    this._forward.push(this._current);
    this._current = this._back.pop();
    return this._current;
  }

  /** Move one entry forward. Returns the new current id, or undefined if there's nothing to redo. */
  goForward() {
    if (!this.canGoForward()) return undefined;
    this._back.push(this._current);
    this._current = this._forward.pop();
    return this._current;
  }
}
