/**
 * Main Focus Writer Application
 *
 * Minimalistischer Entry Point für Knowledge Base mit Focus Writer
 */

import { FocusWriter } from './components/focus-writer.js';
import { ContextPanel } from './components/context-panel.js';
import wsService from './services/ws-service.js';
import { CommandPalette } from './components/command-palette.js';
import toast from './utils/toast.js';
import { NoteHistory } from './services/note-history.js';
import viewport from './services/viewport.js';
import { confirmAction } from './utils/confirm.js';
import { openSheet } from './components/sheet.js';
import { AppShell } from './components/app-shell.js';
import { registerServiceWorker } from './utils/sw-register.js';
import { WORKSPACES, PANELS, workspaceById } from './workspaces/registry.js';
import { EditorWorkspace } from './workspaces/editor-workspace.js';
import { getOrCreateSessionId } from './utils/session-id.js';
import { t } from './i18n.js';

/**
 * The workspace the app boots into: whichever one the registry lists first.
 *
 * Derived rather than written down, because app-shell.js already derives its
 * initial nav highlight the same way (`WORKSPACES[0].id`). A literal here would
 * be a second source of truth for one fact, and the failure is silent: reorder
 * WORKSPACES and the nav highlights Graph while the editor is the thing
 * mounted and shown. index.html seeds the same value a third time in markup —
 * HTML cannot read a module, so that one is documented at the seed instead.
 */
const DEFAULT_WORKSPACE = WORKSPACES[0].id;

function newEditSessionId() {
  return globalThis.crypto?.randomUUID?.()
    || `edit-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

class FocusWriterApp {
  constructor() {
    this.editor = null;
    this.contextPanel = null;
    this.currentEditingNoteId = null; // Track which note we're editing
    this.currentRevisionId = null;
    this.currentEditSessionId = newEditSessionId();
    this._history = new NoteHistory(null); // Back/forward stack for note navigation
    this._noteTransitionInFlight = false;
    this._live = new Map();      // id -> workspace instance
    this._mounting = new Map();  // id -> Promise<instance>
    this._activeView = DEFAULT_WORKSPACE;
    this._workBinder = null;
    this._workStore = null;
    this._workInspector = null;
    this._activeWorkNodeId = null;
    this._activeWorkNode = null;
    this._rightInstrument = 'context';
    this._workOpening = null;
    this._pendingWorkNoteStore = null;
    this.root = document.querySelector('.app-container');

    this.init();
  }

  async init() {
    viewport.start();

    // Initialize Focus Writer
    this.editor = new FocusWriter({
      containerId: 'ws-editor',
      autosaveDelay: 3000, // 3 seconds
      onSave: async (content, plainText, options) => {
        return await this.handleSave(content, plainText, options);
      },
      onDelete: async () => {
        await this.deleteCurrentNote();
      },
      onNavigateBack: () => this._goBack(),
      onNavigateForward: () => this._goForward(),
      onNewSession: () => this.newSession(),
      onFocusFullscreen: () => this._toggleFocusFullscreen(),
      onExportMarkdown: () => this._exportMarkdown(),
      onContentChange: () => {
        this._setSave('dirty');
      }
    });

    // Initialize Context Panel
    this.contextPanel = new ContextPanel({
      containerId: 'context-panel-container',
      onItemClick: (type, id) => {
        this.handleContextItemClick(type, id);
      },
      onInstrumentChange: (mode) => this.setRightInstrument(mode),
    });

    // Boot is the second place data-panel-open and the rail can disagree (the
    // first is a workspace switch — see _setView). ContextPanel restores its
    // collapsed state from localStorage while the attribute starts absent, so
    // from 640px up an already-open rail has to be announced here; otherwise
    // the first Kontext click writes the state the panel is already in and the
    // button does nothing. On phone the panel exists only as an overlay, and
    // booting into it would hide the workspace, so an absent attribute is right.
    if (!viewport.isPhone() && !this.contextPanel.isCollapsed) {
      this.root.setAttribute('data-panel-open', 'context');
    }

    // Setup keyboard shortcuts
    this.setupKeyboardShortcuts();

    // Global command palette (⌘K / Ctrl+K)
    this.commandPalette = new CommandPalette({
      commands: this._buildCommands(),
      searchProvider: (q, onPartial, signal) => this._searchNotes(q, onPartial, signal),
      recentProvider: () => this._recentNotes(),
    });
    window.commandPalette = this.commandPalette;

    // Graph and Timeline are built on first switch — see _mount(). Both drag
    // d3 in, and neither is on the writing path, so they stay out of the entry
    // chunk; only their registry descriptors are statically reachable.

    this.shell = new AppShell({
      onViewChange: (view) => this._setView(view),
      onPanelToggle: (id) => this._togglePanel(id),
      onCommand: (id) => this._runShellCommand(id),
    });
    window.appShell = this.shell;
    this._syncNavigationState();
    this.updateEditIndicator();

    // The boot workspace is live from boot, not from the first switch.
    this._mount(DEFAULT_WORKSPACE);

    document.getElementById('cmdPill')?.addEventListener('click', () => this.commandPalette?.open());
    document.getElementById('toggleRail')?.addEventListener('click', () => this._togglePanel('context'));
    this._setupThemeSwitch();
    this._setupFocusFullscreen();

    // Expose to window for debugging
    window.focusWriter = this.editor;
    window.contextPanel = this.contextPanel;
    window.app = this;

    // Last, and after the UI exists: the update toast needs a toast container
    // to land in, and a failed registration must not delay anything above it.
    registerServiceWorker();

  }

  async handleSave(content, plainText, { saveKind = 'checkpoint' } = {}) {
    const isEditing = !!this.currentEditingNoteId;
    this._setSave('saving');

    try {
      const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:8000'
        : '';

      let noteId;
      let unchanged = false;

      if (isEditing) {
        // UPDATE existing note
        const body = JSON.stringify({
          content: content,
          base_revision_id: this.currentRevisionId,
          edit_session_id: this.currentEditSessionId,
          save_kind: saveKind,
        });
        const response = await fetch(`${API_BASE}/api/messages/${this.currentEditingNoteId}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body,
          // keepalive lets a save finish after the page is gone (tab closed, phone
          // locked). Browsers cap such a body at 64 KiB and throw above it; a string
          // shorter than 20k UTF-16 units is at most 60 KB. Longer notes go without.
          keepalive: body.length < 20000,
        });

        if (!response.ok) {
          const error = await response.json().catch(() => ({}));
          if (response.status === 409) {
            throw new Error(
              error.detail?.message || t('misc.noteChangedMeanwhile')
            );
          }
          throw new Error(`Update failed: ${response.statusText}`);
        }

        const data = await response.json();
        noteId = data.message_id || data.id || this.currentEditingNoteId;
        this.currentRevisionId = data.revision_id || this.currentRevisionId;
        unchanged = data.status === 'unchanged';

        if (!unchanged) {
          this._noteDates = {
            createdAt: this._noteDates?.createdAt || null,
            updatedAt: new Date().toISOString(),
          };
        }
        if (unchanged) {
          await this._attachPendingWorkNote(noteId);
          this._setSave('saved');
          return noteId;
        }

      } else {
        // CREATE new note
        const body = JSON.stringify({
          session_id: this.getSessionId(),
          content: content,
          role: 'user',
        });
        const response = await fetch(`${API_BASE}/api/messages`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body,
          keepalive: body.length < 20000,
        });

        if (!response.ok) {
          throw new Error(`Save failed: ${response.statusText}`);
        }

        const data = await response.json();
        noteId = data.message_id || data.id;
        this.currentRevisionId = data.revision_id || null;

        this._noteDates = {
          createdAt: new Date().toISOString(),
          updatedAt: null,
        };

      }

      // Update edit state
      this.currentEditingNoteId = noteId;
      this._signal('note-current');
      this._history.setCurrent(noteId); // keep history in sync even when creating a brand-new note
      this._syncNavigationState();
      this.updateEditIndicator();
      this.editor.setNoteDates(this._noteDates);
      await this._attachPendingWorkNote(noteId);
      this._setSave('saved');
      this._signal('note-saved');

      await this._syncManualLinks(noteId, content);

      // Not awaited: the wait can take up to 10 s, and while this save is in
      // flight the next autosave queues behind it — typing would stay unsaved.
      this._refreshContext(noteId);

      return noteId;

    } catch (error) {
      console.error('❌ Save failed:', error);
      throw error;
    }
  }

  // After a save the backend embeds the note and builds its edges; its
  // `context_ready` WS event says Kontext has something to show (10 s fallback
  // if the WebSocket is down). Only the latest save of the note that is still
  // open may touch the panel.
  async _refreshContext(noteId) {
    const seq = (this._ctxSeq = (this._ctxSeq || 0) + 1);
    try {
      await new Promise((resolve) => {
        const done = () => { clearTimeout(timer); unsub(); resolve(); };
        const timer = setTimeout(done, 10000);
        const unsub = wsService.on('context_ready', (msg) => msg.note_id === noteId && done());
      });
      if (seq !== this._ctxSeq || noteId !== this.currentEditingNoteId) return;

      await this.contextPanel.loadContext(noteId);
      this.shell.setContextBadge(this.contextPanel.shownCount());
    } catch (error) {
      console.warn('Context refresh failed', error);
    }
  }

  // Extracts every "#note/{uuid}" link from the saved markdown (inserted via
  // insertBacklink — the "⊕ Backlink" button, LookupCard's save flow, or the
  // new "[[" autocomplete) and syncs them as manual kb_edge rows, so they
  // become real, queryable backlinks instead of just cosmetic links.
  async _syncManualLinks(noteId, content) {
    const idRe = /#note\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/gi;
    const targetIds = [...new Set(
      [...(content || "").matchAll(idRe)].map((m) => m[1].toLowerCase())
    )].filter((id) => id !== noteId);

    try {
      const response = await fetch(`${this._apiBase()}/api/kb/${noteId}/manual-links`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_ids: targetIds }),
      });
      if (!response.ok) {
        console.warn('Manual link sync failed:', response.statusText);
      }
    } catch (error) {
      console.warn('Manual link sync failed:', error);
    }
  }

  async deleteCurrentNote() {
    if (!this.currentEditingNoteId) {
      toast.warning(t('misc.noNoteOpenNothingToDelete'));
      return;
    }
    if (!(await confirmAction({
      title: t('misc.deleteNoteTitle'),
      message: t('misc.deleteNoteConfirmMessage'),
    }))) return;

    const id = this.currentEditingNoteId;
    try {
      let response = await fetch(`${this._apiBase()}/api/messages/${id}`, { method: 'DELETE' });
      if (response.status === 409) {
        const payload = await response.json().catch(() => null);
        const detail = payload?.detail;
        if (detail?.code === 'note_referenced_by_work' && Array.isArray(detail.references)) {
          const workTitles = [...new Set(detail.references
            .map((reference) => String(reference?.work_title || '').trim())
            .filter(Boolean))];
          const namedWorks = workTitles.length
            ? t('misc.affectedWorksList', { list: workTitles.map((title) => `• ${title}`).join('\n') })
            : '';
          const force = await confirmAction({
            title: t('misc.linkedNoteDeleteTitle'),
            message: t('misc.linkedNoteDeleteMessage', { works: namedWorks }),
            confirmLabel: t('misc.deleteAnyway'),
            cancelLabel: t('misc.cancel'),
            danger: true,
          });
          if (!force) return;
          response = await fetch(`${this._apiBase()}/api/messages/${id}?force=true`, { method: 'DELETE' });
        }
      }
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      toast.success(t('misc.noteDeleted'));
      // A delete is a write like any other. Without this the timeline — which
      // only listens for note-saved — would keep listing the deleted note until
      // something else happened to invalidate it, a regression the old
      // refetch-on-every-show behaviour hid.
      this._signal('note-saved');
      this.newNote();
    } catch (error) {
      console.error('❌ Delete failed:', error);
      toast.error(t('misc.deleteFailed', { message: error.message }));
    }
  }

  handleContextItemClick(type, id) {
    console.log(`Clicked ${type}:`, id);

    if (type === 'note') {
      this.loadNote(id);
    } else if (type === 'tag') {
      this.searchByTag(id);
    } else if (type === 'conversation') {
      this._setView('conversations', { messageId: id });
    }
  }

  // Public entry point for jumping to a note (context panel, graph view,
  // command palette). Always records the navigation in the back/forward
  // history stack — see _goBack()/_goForward().
  async loadNote(noteId, { fromWork = false } = {}) {
    return this._runNoteTransition(async () => {
      await this.editor.flushAutosave();
      this._pendingWorkNoteStore = null;
      if (!fromWork) this._clearWorkInstrument();
      this._history.navigate(noteId);
      this._syncNavigationState();
      await this._applyNote(noteId);
    });
  }

  _clearWorkInstrument() {
    this._pendingWorkNoteStore = null;
    this._activeWorkNodeId = null;
    this._activeWorkNode = null;
    this.setRightInstrument('context');
  }

  // Loads `noteId` into the editor without touching history. Used by
  // loadNote() (after recording history) and by _goBack()/_goForward()
  // (which manage history themselves).
  async _applyNote(noteId) {
    if (noteId === null) {
      this._clearWorkInstrument();
      await this.editor.clear();
      this.contextPanel.clear();
      this._noteDates = null;
      this.currentEditingNoteId = null;
      this.currentRevisionId = null;
      this.currentEditSessionId = newEditSessionId();
      this._signal('note-current');
      this.updateEditIndicator();
      this.shell.setContextBadge(0);
      return;
    }

    try {
      const response = await fetch(`${this._apiBase()}/api/messages/${noteId}`);
      if (!response.ok) return;

      const note = await response.json();

      // Load content into editor
      await this.editor.setContent(note.content || '');

      // Show created/modified dates (imported LLM messages carry their
      // original per-message timestamp in created_at)
      this._noteDates = {
        createdAt: note.created_at || null,
        updatedAt: note.updated_at || null,
      };
      this.currentRevisionId = note.revision_id || null;
      this.currentEditSessionId = newEditSessionId();
      this.editor.setNoteDates(this._noteDates);

      // Set edit mode
      this.currentEditingNoteId = noteId;
      // Optional preview must never delay or retarget saving the loaded note.
      this.editor.setBrowserSource?.(note.meta || null).catch(error => {
        console.warn("Browser preview unavailable:", error);
      });
      this._signal('note-current');
      this.updateEditIndicator();

      // Load context. Deliberately not awaited (matches the pre-existing
      // fire-and-forget behavior — note content should render without
      // waiting on the slower related-content fetch); the badge update is
      // chained onto the same promise instead of placed synchronously after
      // this call so it reads this note's contextData once loadContext
      // actually resolves, not the previous note's stale data.
      this.contextPanel.loadContext(noteId).then(() => {
        this.shell.setContextBadge(this.contextPanel.shownCount());
      });

      console.log(`📝 Loaded note ${noteId} for editing`);

    } catch (error) {
      console.error('Failed to load note:', error);
    }
  }

  async _goBack() {
    if (!this._history.canGoBack()) return;
    return this._runNoteTransition(async () => {
      await this.editor.flushAutosave();
      const noteId = this._history.goBack();
      this._clearWorkInstrument();
      this._syncNavigationState();
      await this._applyNote(noteId);
    });
  }

  async _goForward() {
    if (!this._history.canGoForward()) return;
    return this._runNoteTransition(async () => {
      await this.editor.flushAutosave();
      const noteId = this._history.goForward();
      this._clearWorkInstrument();
      this._syncNavigationState();
      await this._applyNote(noteId);
    });
  }

  async searchByTag(tag) {
    this.performSearch(`#${tag}`);
  }

  async performSearch(query) {
    console.log('🔍 Searching:', query);

    try {
      const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:8000'
        : '';

      const response = await fetch(
        `${API_BASE}/api/analytics/search?query=${encodeURIComponent(query)}&limit=20`
      );

      if (!response.ok) return;

      const data = await response.json();

      // Show results in context panel
      this.contextPanel.contextData = {
        searchResults: data,
        relatedNotes: { items: [] },
        kbRelated: { nodes: [], edges: [] }
      };
      this.contextPanel.render();

      console.log(`✅ Found ${data.results?.length || 0} results`);

    } catch (error) {
      console.error('Search failed:', error);
    }
  }

  setupKeyboardShortcuts() {
    document.addEventListener('keydown', (e) => {
      // Ctrl+K / Cmd+K is handled globally by the Command Palette.

      // Ctrl+N / Cmd+N - New note
      if ((e.ctrlKey || e.metaKey) && e.key === 'n') {
        e.preventDefault();
        this.newNote();
      }
    });
  }

  getSessionId() {
    return getOrCreateSessionId();
  }

  sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
  }

  updateEditIndicator() {
    this.shell?.setNoteState({ canDelete: !!this.currentEditingNoteId });
  }

  _syncNavigationState() {
    const available = !this._noteTransitionInFlight;
    this.editor?.setNavigationState({
      canGoBack: available && this._history.canGoBack(),
      canGoForward: available && this._history.canGoForward(),
    });
  }

  async _runNoteTransition(work) {
    if (this._noteTransitionInFlight) return false;
    this._noteTransitionInFlight = true;
    this._syncNavigationState();
    try {
      await work();
      return true;
    } finally {
      this._noteTransitionInFlight = false;
      this._syncNavigationState();
    }
  }

  _groupRevisions(revisions) {
    const groups = [];
    for (const revision of revisions) {
      const previous = groups[groups.length - 1];
      const joinsAutosaveSession = revision.save_kind === 'autosave'
        && revision.edit_session_id
        && previous?.revision.save_kind === 'autosave'
        && previous.revision.edit_session_id === revision.edit_session_id;
      if (joinsAutosaveSession) {
        previous.revisionIds.push(revision.id);
        previous.count += 1;
      } else {
        groups.push({ revision, revisionIds: [revision.id], count: 1 });
      }
    }
    return groups;
  }

  _revisionLabel({ revision, count }) {
    const kind = revision.save_kind === 'initial' ? t('misc.revisionCreated')
      : revision.save_kind === 'checkpoint' ? t('misc.revisionCheckpoint')
        : revision.save_kind === 'restore' ? t('misc.revisionRestored')
          : count > 1 ? t('misc.revisionEditCount', { count }) : t('misc.revisionAutosave');
    const time = revision.created_at
      ? new Date(revision.created_at).toLocaleString('de-DE', {
        day: '2-digit', month: '2-digit', year: 'numeric',
        hour: '2-digit', minute: '2-digit',
      })
      : '';
    const preview = (revision.content || '').split('\n').find(line => line.trim())
      ?.replace(/^#+\s*/, '').slice(0, 60) || t('misc.emptyNote');
    return `${kind} · ${time} — ${preview}`;
  }

  async openRevisionHistory() {
    if (!this.currentEditingNoteId) {
      toast.warning(t('misc.noSavedNoteOpen'));
      return;
    }
    await this.editor.flushAutosave();
    const noteId = this.currentEditingNoteId;
    const response = await fetch(`${this._apiBase()}/api/messages/${noteId}/revisions`);
    if (!response.ok) throw new Error(`History failed: ${response.statusText}`);
    const history = await response.json();
    const groups = this._groupRevisions(history.revisions || []);
    const revisionId = await openSheet({
      title: t('misc.revisionHistoryTitle'),
      items: groups.map(group => ({
        id: group.revision.id,
        icon: group.revision.id === history.current_revision_id ? '●' : '○',
        label: this._revisionLabel(group),
        disabled: group.revision.id === history.current_revision_id,
      })),
    });
    if (!revisionId) return;
    if (!(await confirmAction({
      title: t('misc.restoreVersionTitle'),
      message: t('misc.restoreVersionMessage'),
      confirmLabel: t('misc.restore'),
      danger: false,
    }))) return;

    const restoreResponse = await fetch(
      `${this._apiBase()}/api/messages/${noteId}/revisions/${revisionId}/restore`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          base_revision_id: history.current_revision_id,
          edit_session_id: this.currentEditSessionId,
        }),
      }
    );
    if (!restoreResponse.ok) {
      const error = await restoreResponse.json().catch(() => ({}));
      throw new Error(error.detail?.message || `Restore failed: ${restoreResponse.statusText}`);
    }
    await this._applyNote(noteId);
    this._signal('note-saved');
    toast.success(t('misc.versionRestoredAsNew'));
  }

  // Public API
  async newNote({ attachToOpenWork = false } = {}) {
    const targetWorkStore = attachToOpenWork && this._workStore?.work
      ? this._workStore
      : null;
    return this._runNoteTransition(async () => {
      await this.editor.flushAutosave();
      this._history.navigate(null);
      this._syncNavigationState();
      await this._applyNote(null);
      this._pendingWorkNoteStore = targetWorkStore;
      await this.editor.focus();
    });
  }

  _addToWork(noteId, title) {
    return this._workBinder?.addNote(noteId, title) ?? toast.warning(t('misc.openWorkFirst'));
  }

  async _attachPendingWorkNote(noteId) {
    const store = this._pendingWorkNoteStore;
    if (!store || !noteId) return;
    await store.insertNote(noteId);
    if (this._pendingWorkNoteStore === store) this._pendingWorkNoteStore = null;
  }

  async newSession() {
    return this._runNoteTransition(async () => {
      const started = await this.editor.newSession();
      if (!started) return;
      this._clearWorkInstrument();
      this._history.navigate(null);
      this.contextPanel.clear();
      this._noteDates = null;
      this.currentEditingNoteId = null;
      this.currentRevisionId = null;
      this.currentEditSessionId = newEditSessionId();
      this._signal('note-current');
      this.updateEditIndicator();
      this.shell.setContextBadge(0);
    });
  }

  async saveNote() {
    await this.editor.save();
  }

  focusEditor() {
    this.editor.focus();
  }

  focusSearch() {
    this.commandPalette?.open();
  }

  _runShellCommand(id) {
    switch (id) {
      case 'theme-light': return this._applyTheme('light');
      case 'theme-system': return this._applyTheme('system');
      case 'theme-dark': return this._applyTheme('dark');
      case 'focus-fullscreen': return this._toggleFocusFullscreen();
      case 'export-markdown': return this._exportMarkdown();
      case 'work': return this.openWorkBinder();
      case 'new-session': return this.newSession();
      case 'import': return this.editor.openFileUpload();
      case 'history': return this.openRevisionHistory();
      case 'delete': return this.deleteCurrentNote();
    }
  }

  /**
   * Full Focus is shell state confirmed by the browser's Fullscreen API. The
   * attribute is never set optimistically: if the request is denied, the
   * normal shell stays intact. Escape is handled by the browser and reaches
   * the same sync path through fullscreenchange.
   */
  _setupFocusFullscreen() {
    if (this._focusFullscreenChangeHandler) return;
    this._focusFullscreenChangeHandler = () => this._syncFocusFullscreen();
    document.addEventListener('fullscreenchange', this._focusFullscreenChangeHandler);
    this._syncFocusFullscreen();
  }

  _syncFocusFullscreen() {
    const wasActive = this.root?.hasAttribute('data-focus-fullscreen') || false;
    const active = document.fullscreenElement === document.documentElement;
    if (active) this.root?.setAttribute('data-focus-fullscreen', 'true');
    else this.root?.removeAttribute('data-focus-fullscreen');
    if (wasActive && !active) {
      if (this._focusFullscreenReturnState) this._restoreFocusFullscreenState();
      else this.editor?.focus?.();
    }
  }

  _restoreFocusFullscreenState() {
    const state = this._focusFullscreenReturnState;
    if (!state) return;
    this._focusFullscreenReturnState = null;

    // _setView may remove data-panel-open on phone, so restore the exact panel
    // attribute after its synchronous state changes have run.
    this._setView(state.view);
    if (state.panel == null) this.root?.removeAttribute('data-panel-open');
    else this.root?.setAttribute('data-panel-open', state.panel);
  }

  _toggleFocusFullscreen() {
    if (this._focusFullscreenTransition) return this._focusFullscreenTransition;

    const entering = !document.fullscreenElement;
    const operation = (async () => {
      try {
        if (!entering) {
          await document.exitFullscreen();
          return;
        }
        if (typeof document.documentElement.requestFullscreen !== 'function') {
          throw new Error(t('misc.fullscreenUnsupported'));
        }

        this._focusFullscreenReturnState = {
          view: this._activeView || DEFAULT_WORKSPACE,
          panel: this.root?.getAttribute('data-panel-open') ?? null,
        };

        // _setView performs its visible state changes synchronously before its
        // first await. Do not await it here: requestFullscreen must remain in
        // the originating click's user-activation window.
        this._setView(DEFAULT_WORKSPACE);
        await document.documentElement.requestFullscreen();
      } catch (error) {
        if (entering) this._restoreFocusFullscreenState();
        const action = entering ? 'gestartet' : 'beendet';
        console.error(`Full Focus konnte nicht ${action} werden:`, error);
        toast.error(t('misc.fullFocusFailed', {
          action: entering ? t('misc.started') : t('misc.stopped'),
          message: error.message,
        }));
      }
    })();

    const tracked = operation.finally(() => {
      if (this._focusFullscreenTransition === tracked) this._focusFullscreenTransition = null;
    });
    this._focusFullscreenTransition = tracked;
    return tracked;
  }

  /**
   * Downloads the currently-open note's content as a .md file. The filename
   * is derived from the note's first line (see utils/export-markdown.js);
   * an empty editor has nothing to export, so it only surfaces a toast.
   *
   * export-markdown.js is behind import() rather than a static import: it is
   * only ever needed once the user actually fires this command, so keeping
   * it off the boot path is free bundle-budget headroom (same reasoning as
   * the Work modules).
   */
  async _exportMarkdown() {
    const content = this.editor.getContent();
    if (!content || !content.trim()) {
      toast.warning(t('misc.nothingToExport'));
      return;
    }
    try {
      const { deriveExportFilename, downloadMarkdownFile } = await import('./utils/export-markdown.js');
      const fallbackDate = this._noteDates?.createdAt ? new Date(this._noteDates.createdAt) : new Date();
      const filename = deriveExportFilename(content, fallbackDate);
      downloadMarkdownFile(filename, content);
    } catch (error) {
      console.error('Export fehlgeschlagen:', error);
      toast.error(t('misc.exportFailed', { message: error.message }));
    }
  }

  /**
   * Enters project writing only after an explicit command. All Work modules
   * stay behind import() so opening Nuul for a single Note keeps the existing
   * boot path and does not issue a Works request.
   */
  openWorkBinder() {
    if (this._workOpening) return this._workOpening;
    this._workOpening = this._chooseAndOpenWork().finally(() => { this._workOpening = null; });
    return this._workOpening;
  }

  /**
   * Tears down whatever Work is currently open (Binder, Inspector, and the
   * store backing them) so a different Work can be opened cleanly. WorkStore
   * itself holds no external listeners or timers — only the subscribers Set
   * that Binder/Inspector.destroy() already empty via their unsubscribe — so
   * it needs no destroy() of its own; dropping every reference here (this
   * method, `window.workStore`) is enough for it to be collected.
   */
  _teardownWork() {
    this._workBinder?.destroy();
    this._workInspector?.destroy();
    this._workBinder = null;
    this._workInspector = null;
    this._workStore = null;
    this._activeWorkNodeId = null;
    this._activeWorkNode = null;
    delete window.workStore;
    delete window.workBinder;
    delete window.workInspector;
  }

  async _chooseAndOpenWork() {
    try {
      const [{ WorkBinder }, { WorkInspector }, { WorkStore }, workClient] = await Promise.all([
        import("./components/work-binder.js"),
        import("./components/work-inspector.js"),
        import("./services/work-store.js"),
        import("./services/work-client.js"),
      ]);
      const works = await workClient.listWorks(this._apiBase());
      const createId = "create-work";
      const choice = await openSheet({
        title: t('misc.openWorkTitle'),
        items: [
          { id: createId, iconName: "plus", label: t('misc.newWork'), section: t('misc.workSectionLabel') },
          ...works.map((work) => ({
            id: work.workId,
            iconName: "folder-open",
            label: work.title,
            section: t('misc.existingWorksSection'),
          })),
        ],
      });
      if (!choice) {
        // Cancelling the picker must not close a Work that is already open.
        if (this._workBinder) {
          await this._setView('editor');
          this._workBinder.show();
          return this._workBinder;
        }
        return null;
      }

      if (choice !== createId && this._workStore?.work?.workId === choice) {
        // Re-selecting the Work that is already open: just bring it forward,
        // no teardown/rebuild needed.
        await this._setView('editor');
        this._workBinder.show();
        return this._workBinder;
      }

      // Load the replacement before touching the current Work. A network or
      // validation failure must leave the existing Binder usable.
      const store = new WorkStore({ apiBase: this._apiBase(), client: workClient });
      if (choice === createId) {
        await store.create({
          title: t('misc.newWork'),
          workType: "essay",
          status: "active",
          nodes: [],
        });
      } else {
        await store.open(choice);
      }

      // The replacement is ready; only now release the previous projection.
      this._teardownWork();

      const inspector = new WorkInspector({ store });
      inspector.mount(document.getElementById('context-panel-container'));
      const binder = new WorkBinder({
        store,
        onSelectNode: (nodeId, node) => {
          this._activeWorkNodeId = nodeId;
          this._activeWorkNode = node;
          this.setRightInstrument('work-node');
        },
        onOpenNote: (noteId) => {
          this.loadNote(noteId, { fromWork: true });
          this._setView('editor');
          viewport.isPhone() && binder.hide();
        },
        onShowOnCanvas: async (noteId) => {
          await this._setView('canvas');
          await this._live.get('canvas')?.showNote(noteId);
        },
        onCreateNote: () => this.newNote({ attachToOpenWork: true }),
        onInsertCurrentNote: async () => {
          if (!this.currentEditingNoteId) {
            toast.warning(t('misc.saveCurrentNoteFirst'));
            return false;
          }
          await binder.addNote(this.currentEditingNoteId, this.editor.getContent());
          return true;
        },
        onClose: () => this.editor?.focus?.(),
      });
      binder.mount(document.getElementById('ws-editor'));
      this._workStore = store;
      this._workBinder = binder;
      this._workInspector = inspector;
      await this._setView('editor');
      binder.show();
      this.setRightInstrument('work-overview');
      window.workStore = store;
      window.workBinder = binder;
      window.workInspector = inspector;
      return binder;
    } catch (error) {
      console.error('Werk konnte nicht geöffnet werden:', error);
      toast.error(t('misc.workOpenFailed', { message: error.message }));
      return null;
    }
  }

  // Theme: 'light' | 'dark' | 'system' (system = follow OS via prefers-color-scheme).
  // Persisted in localStorage; the choice is also applied synchronously by an inline
  // <head> script in index.html so the correct theme paints on first load (no flash).
  // Dispatches 'agentic:themechange' on window for surfaces that can't just react to
  // CSS variables (e.g. the 3D graph's WebGL canvas background is a one-time JS call).
  _applyTheme(mode) {
    if (mode === 'light' || mode === 'dark') {
      document.documentElement.setAttribute('data-theme', mode);
      localStorage.setItem('agentic_theme', mode);
    } else {
      document.documentElement.removeAttribute('data-theme');
      localStorage.removeItem('agentic_theme');
    }
    window.dispatchEvent(new CustomEvent('agentic:themechange', { detail: { mode } }));
  }

  _setupThemeSwitch() {
    this._applyTheme(localStorage.getItem('agentic_theme') || 'system');
    // Live-follow the OS while in 'system' mode (data-theme attribute stays unset).
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      if (!document.documentElement.hasAttribute('data-theme')) {
        window.dispatchEvent(new CustomEvent('agentic:themechange', { detail: { mode: 'system' } }));
      }
    });
  }

  /** The one host every workspace mounts into. */
  _workspaceHost() {
    return document.getElementById('workspace-host');
  }

  /**
   * Build a workspace on first use, then hand back the same instance forever.
   * The promise — not the instance — is memoized, so two switches racing each
   * other during the import share one construction.
   *
   * Nothing here knows which workspace it is building. That is the point: a new
   * one is a registry descriptor plus a class, and this method does not change.
   */
  async _mount(id) {
    if (this._mounting.has(id)) return this._mounting.get(id);

    const descriptor = workspaceById(id);
    if (!descriptor) return null;

    const promise = (async () => {
      let instance;
      if (id === 'editor') {
        instance = new EditorWorkspace({ editor: this.editor });
      } else {
        const Workspace = await descriptor.load();
        instance = new Workspace({
          apiBase: this._apiBase(),
          // Both callbacks are the same for every workspace; each one decides
          // for itself what it wants. Timeline opens a note and leaves; Graph
          // opens one and stays, because clicking a node re-centres the ego
          // graph rather than navigating away. Encoding that difference here
          // would mean branching on the id.
          //
          // The 'editor' below is a literal on purpose, and is NOT
          // DEFAULT_WORKSPACE. Both callbacks mean "the note is now open in the
          // editor, take me to it" — a statement about the *writing surface*,
          // not about whichever workspace the registry happens to list first.
          // Reordering WORKSPACES must not send "open this note" to the Graph.
          // It is a value passed to _setView, never compared, so it is
          // navigation rather than a behaviour branch.
          onOpenNote: (noteId, { leave = false } = {}) => {
            this.loadNote(noteId);
            if (leave) this._setView('editor');
          },
          onLeave: () => this._setView('editor'),
          onAddNoteToWork: (noteId, title) => this._addToWork(noteId, title),
        });
      }
      instance.mount(this._workspaceHost());
      this._live.set(id, instance);
      window[`${id}Workspace`] = instance; // debug handle, not a state store
      return instance;
    })();

    this._mounting.set(id, promise);
    return promise;
  }

  /**
   * Switch workspaces. Async only because a workspace may still be importing;
   * every caller fires and forgets.
   *
   * There is no branch on `id` here, and there must never be one. Passing an id
   * as a value is navigation; comparing it against a literal is coupling, and
   * workspace-contract.test.js fails on the second.
   */
  async _setView(id, target) {
    this._activeView = id;
    this.shell.setView(id);
    // Write-only on purpose. Nothing reads this attribute — visibility is the
    // is-active class's job — and view-pane-contract.test.js fails if a
    // stylesheet starts selecting on it. It stays because it is the one place
    // the active workspace is legible from outside the app: DevTools, a manual
    // check, an end-to-end driver. It costs one generic line that never grows
    // when a workspace is added, which is why it is not the coupling it looks
    // like. See index.html for the same note at the seed value.
    this.root.setAttribute('data-view-active', id);
    // Only on phone. There a panel covers the workspace, so carrying
    // data-panel-open across a switch would show Kontext over a workspace the
    // user cannot see. From 640px up the panel sits *beside* the workspace and
    // correctly stays open across a switch — clearing the attribute there left
    // it absent while the rail was still visible, and the next Kontext click
    // then wrote the state the panel was already in, so the button did nothing.
    if (viewport.isPhone()) this.root.removeAttribute('data-panel-open');

    for (const w of WORKSPACES) if (w.id !== id) this._live.get(w.id)?.hide();

    const ws = await this._mount(id);
    // Guards the await: switching away while a chunk is still in flight must
    // not pop that workspace open on top of the one the user chose instead.
    if (this._activeView !== id) return;
    // Every workspace is shown the same way and handed the same argument — the
    // note the user is on. Graph centres its ego graph on it, Gespräche opens
    // its conversation; the editor and the timeline ignore it. Same principle as _mount's two callbacks: hand
    // everyone the same thing rather than branch on which one this is. `target`
    // is whatever the caller addressed to this workspace; most ignore it.
    ws?.show(this.currentEditingNoteId, target);
  }

  /** Panels lie over the current workspace and never replace it. */
  _togglePanel(id) {
    const open = this.root.getAttribute('data-panel-open') === id;
    if (open) { this.root.removeAttribute('data-panel-open'); this.contextPanel?.collapse(); }
    else { this.root.setAttribute('data-panel-open', id); this.contextPanel?.expand(); }
  }

  setRightInstrument(mode) {
    if (!['context', 'work-node', 'work-overview'].includes(mode)) return false;
    if (mode !== 'context' && !this._workInspector) return false;
    if (mode === 'work-node' && !this._activeWorkNodeId) return false;

    this._rightInstrument = mode;
    // The switcher's visibility is "is a Work open at all" — it must stay
    // reachable in work-overview mode (no node selected yet) so the user
    // always has a way back to Kontext. Which *content* the switch shows
    // (work-node vs work-overview) is the only thing that depends on
    // _activeWorkNode.
    this.contextPanel?.setInstrumentNavigation?.({
      visible: Boolean(this._workInspector),
      active: mode,
      workMode: this._activeWorkNodeId ? 'work-node' : 'work-overview',
    });

    if (mode === 'context') {
      this._workInspector?.hide();
      this.contextPanel?.show();
      // No forced expand here: _clearWorkInstrument() routes back through
      // this branch on every note switch, save and new session, and a rail
      // the user deliberately collapsed must not keep popping back open just
      // because the right instrument reset to its default. Only navigating
      // TO a Work instrument (below) is an explicit enough action to justify
      // auto-revealing the rail.
    } else {
      this.contextPanel?.hide();
      if (mode === 'work-node') this._workInspector.showNode(this._activeWorkNodeId);
      else this._workInspector.showWork();
      this.root?.setAttribute('data-panel-open', 'context');
      this.contextPanel?.expand?.();
    }

    return true;
  }

  _setSave(state) {
    if (state === 'saving') {
      this.shell.setSaveState('saving', t('misc.saving'));
    } else if (state === 'dirty') {
      this.shell.setSaveState('dirty', t('misc.unsaved'));
    } else {
      this._savedAt = Date.now();
      this.shell.setSaveState('saved', t('misc.savedJustNow'));
      this._tickSave();
    }
  }

  /**
   * Keeps "Gespeichert · vor 20s" counting up.
   *
   * The interval is cleared while the tab is hidden. It only repaints a label
   * nobody can see, and a 5-second wakeup that never stops is a real cost on a
   * phone — the tab can sit backgrounded for hours. On the way back the label
   * is recomputed immediately rather than after the next tick, so it never
   * shows a stale age; `_savedAt` is a timestamp, so the count survives the
   * gap without the interval having run.
   *
   * The visibility listener is bound once, not once per save: _tickSave() runs
   * on every successful save, and re-binding here would stack a listener each
   * time, so a long session would end up clearing and restarting the interval
   * dozens of times per visibility change.
   */
  _tickSave() {
    clearInterval(this._saveTick);

    const tick = () => {
      const el = document.getElementById('saveStatus');
      if (!el || el.classList.contains('saving') || el.classList.contains('dirty') || !this._savedAt) return;
      const txt = el.querySelector('.save-text');
      if (!txt) return;
      const s = Math.floor((Date.now() - this._savedAt) / 1000);
      txt.textContent =
        s < 5 ? t('misc.savedJustNow') : s < 60 ? t('misc.savedSecondsAgo', { seconds: s }) : t('misc.savedMinutesAgo', { minutes: Math.floor(s / 60) });
    };

    this._saveTick = setInterval(tick, 5000);

    if (!this._visibilityBound) {
      this._visibilityBound = true;
      document.addEventListener('visibilitychange', () => {
        clearInterval(this._saveTick);
        if (!document.hidden && this._savedAt) {
          tick();
          this._saveTick = setInterval(tick, 5000);
        }
      });
    }
  }

  _apiBase() {
    return window.location.hostname === 'localhost' ? 'http://localhost:8000' : '';
  }

  /** Staleness signals. Workspaces subscribe to these themselves; nothing here
   *  knows or cares who is listening, which is what keeps the registry data. */
  _signal(name) {
    window.dispatchEvent(new CustomEvent(`agentic:${name}`));
  }

  // Static commands for the palette. Navigation is generated from the registry,
  // so a new workspace gets its command the same way it gets its tab — by
  // existing. The hand-written version's Graph entry pointed at a global that
  // f634c7a deleted, and nothing noticed for months.
  _buildCommands() {
    return [
      ...WORKSPACES.map((w) => ({
        group: t('misc.navigationGroup'), iconName: w.icon, title: w.label, run: () => this._setView(w.id),
      })),
      ...PANELS.map((p) => ({
        group: t('misc.navigationGroup'), iconName: p.icon, title: t('misc.toggleInstrument', { label: p.label }), run: () => this._togglePanel(p.id),
      })),
      { group: t('misc.navigationGroup'), icon: '⌕', title: t('misc.focusSearch'), run: () => this.focusSearch() },
      { group: t('misc.navigationGroup'), icon: '←', title: t('misc.back'), run: () => this._goBack() },
      { group: t('misc.navigationGroup'), icon: '→', title: t('misc.forward'), run: () => this._goForward() },
      { group: t('misc.actionsGroup'), icon: '＋', title: t('misc.newNote'), hint: '⌘N', run: () => this.newNote() },
      { group: t('misc.actionsGroup'), iconName: 'folder-open', title: t('misc.openWorkTitle'), run: () => this.openWorkBinder() },
      { group: t('misc.actionsGroup'), iconName: 'expand', title: 'Full Focus', run: () => this._toggleFocusFullscreen() },
      { group: t('misc.actionsGroup'), iconName: 'file-arrow-down', title: t('misc.exportAsMarkdown'), run: () => this._exportMarkdown() },
      { group: t('misc.actionsGroup'), iconName: 'floppy-disk', title: t('misc.saveNote'), hint: '⌘S', run: () => this.saveNote() },
      { group: t('misc.actionsGroup'), iconName: 'link', title: t('misc.buildKbEdges'), run: () => this._buildEdgesForCurrent() },
      { group: t('misc.actionsGroup'), iconName: 'sync', title: t('misc.recalculateClustering'), run: () => this._refreshClustering() },
    ];
  }

  // Dynamic palette results: jump to a note by searching content.
  // Two-phase for perceived speed: a fast lexical-only pass (~200ms) is pushed
  // immediately via onPartial, then the full hybrid pass (which may wait on a
  // cold embedding API call) replaces it with semantically-ranked results.
  async _searchNotes(q, onPartial, signal) {
    const base = this._apiBase();
    const enc = encodeURIComponent(q);
    const { noteResultPresentation } = await import('./utils/note-search-result.js');
    // Both views run the same search, so they list every hit this short list cuts off.
    const showAll = ['timeline', 'conversations'].map((id) => {
      const { label, icon: iconName } = workspaceById(id);
      return {
        group: t('misc.allHitsGroup'),
        iconName,
        title: t('misc.allHitsIn', { label }),
        run: () => this._setView(id, { q }),
      };
    });
    const toCommands = (data) => {
      const notes = (data.results || []).filter((r) => r.message_id && r.type !== 'media').map((r) => ({
        group: t('misc.notesGroup'),
        iconName: 'file-lines',
        ...noteResultPresentation(r),
        run: () => this.loadNote(r.message_id),
      }));
      return notes.length ? [...notes, ...showAll] : [];
    };

    try {
      // Phase 1 — fast lexical hits (skips the embedding API call server-side).
      let lexical = [];
      const lexRes = await fetch(`${base}/api/analytics/search?query=${enc}&limit=20&semantic=false`, { signal });
      if (lexRes.ok) {
        lexical = toCommands(await lexRes.json());
        if (onPartial) onPartial(lexical);
      }

      // Short queries skip embedding anyway (backend MIN_CONTENT_LENGTH), so the
      // hybrid pass would be identical — return lexical and avoid a 2nd request.
      if (q.length < 10) return lexical;

      // Phase 2 — full hybrid (lexical + semantic, RRF-ranked).
      const hybRes = await fetch(`${base}/api/analytics/search?query=${enc}&limit=20`, { signal });
      if (hybRes.ok) return toCommands(await hybRes.json());
      return lexical;
    } catch (_) {
      return [];
    }
  }

  // Palette's default view when opened with an empty query: recently
  // edited/created notes across all sessions.
  async _recentNotes() {
    try {
      const res = await fetch(`${this._apiBase()}/api/messages/recent?limit=20`);
      if (!res.ok) return [];
      const data = await res.json();
      const { noteResultPresentation } = await import('./utils/note-search-result.js');
      return (data.results || []).map((r) => {
        const id = r.message_id || r.id;
        return {
          group: t('misc.recentlyEditedGroup'),
          iconName: 'rotate-left',
          ...noteResultPresentation(r),
          run: () => this.loadNote(id),
        };
      });
    } catch (_) {
      return [];
    }
  }

  async _buildEdgesForCurrent() {
    if (!this.currentEditingNoteId) {
      toast.warning(t('misc.noNoteOpenSaveFirst'));
      return;
    }
    const loadingToast = toast.loading(t('misc.buildingKbEdges'));
    try {
      const res = await fetch(`${this._apiBase()}/api/kb/build-edges`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message_ids: [this.currentEditingNoteId], force: false, k: 15 }),
      });
      loadingToast.remove();
      res.ok ? toast.success(t('misc.kbEdgesCreated')) : toast.error(t('misc.edgeBuildFailed'));
    } catch (e) {
      loadingToast.remove();
      toast.error(t('misc.edgeBuildFailedWithMessage', { message: e.message }));
    }
  }

  // Rebuilds the cluster cache the graph's node colouring reads
  // (POST /clusters/refresh -> scripts/cluster_and_cache.py).
  async _refreshClustering() {
    try {
      const res = await fetch(`${this._apiBase()}/api/analytics/clusters/refresh`, { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      toast.info(data.message || t('misc.clusteringStartedInBackground'));
    } catch (err) {
      console.error('❌ Clustering-Refresh fehlgeschlagen:', err);
      toast.error(t('misc.clusteringStartFailed'));
    }
  }
}

// Initialize when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
  window.focusApp = new FocusWriterApp();
});

export default FocusWriterApp;
