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
import { AppShell } from './components/app-shell.js';
import { registerServiceWorker } from './utils/sw-register.js';

class FocusWriterApp {
  constructor() {
    this.editor = null;
    this.contextPanel = null;
    this.currentEditingNoteId = null; // Track which note we're editing
    this._history = new NoteHistory(null); // Back/forward stack for note navigation

    this.init();
  }

  async init() {
    viewport.start();
    console.log('🚀 Initializing Focus Writer App...');

    // Initialize Focus Writer
    this.editor = new FocusWriter({
      containerId: 'focus-writer-container',
      autosaveDelay: 3000, // 3 seconds
      onSave: async (content, plainText) => {
        return await this.handleSave(content, plainText);
      },
      onDelete: async () => {
        await this.deleteCurrentNote();
      },
      onContentChange: () => {
        this._setSave('dirty');
      }
    });

    // Initialize Context Panel
    this.contextPanel = new ContextPanel({
      containerId: 'context-panel-container',
      onItemClick: (type, id) => {
        this.handleContextItemClick(type, id);
      }
    });

    // Setup keyboard shortcuts
    this.setupKeyboardShortcuts();

    // Global command palette (⌘K / Ctrl+K)
    this.commandPalette = new CommandPalette({
      commands: this._buildCommands(),
      searchProvider: (q) => this._searchNotes(q),
      recentProvider: () => this._recentNotes(),
    });
    window.commandPalette = this.commandPalette;

    // The graph and timeline views are built on first use — see
    // _loadGraphView() / _loadTimelineView(). Both drag d3 in, and neither is
    // on the writing path, so they stay out of the entry chunk.

    this.shell = new AppShell({
      onViewChange: (view) => this._setView(view),
      onCommand: (id) => this._runShellCommand(id),
    });
    window.appShell = this.shell;

    document.getElementById('cmdPill')?.addEventListener('click', () => this.commandPalette?.open());
    document.getElementById('toggleRail')?.addEventListener('click', () => this.contextPanel?.toggleCollapse());
    this._setupThemeSwitch();

    // Expose to window for debugging
    window.focusWriter = this.editor;
    window.contextPanel = this.contextPanel;
    window.app = this;

    // Last, and after the UI exists: the update toast needs a toast container
    // to land in, and a failed registration must not delay anything above it.
    registerServiceWorker();

    console.log('✅ Focus Writer App ready!');
    console.log('💡 Keyboard shortcuts:');
    console.log('   Ctrl+S - Save note');
    console.log('   Ctrl+N - New note');
    console.log('   Ctrl+K - Focus search');
  }

  async handleSave(content, plainText) {
    const isEditing = !!this.currentEditingNoteId;
    console.log(isEditing ? `✏️ Updating note ${this.currentEditingNoteId}...` : '💾 Creating new note...');
    this._setSave('saving');

    try {
      const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:8000'
        : '';

      let noteId;

      if (isEditing) {
        // UPDATE existing note
        const response = await fetch(`${API_BASE}/api/messages/${this.currentEditingNoteId}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            content: content,
          }),
        });

        if (!response.ok) {
          throw new Error(`Update failed: ${response.statusText}`);
        }

        const data = await response.json();
        noteId = data.message_id || data.id || this.currentEditingNoteId;

        this._noteDates = {
          createdAt: this._noteDates?.createdAt || null,
          updatedAt: new Date().toISOString(),
        };

        console.log('✅ Note updated:', noteId);

      } else {
        // CREATE new note
        const response = await fetch(`${API_BASE}/api/messages`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session_id: this.getSessionId(),
            content: content,
            role: 'user',
          }),
        });

        if (!response.ok) {
          throw new Error(`Save failed: ${response.statusText}`);
        }

        const data = await response.json();
        noteId = data.message_id || data.id;

        this._noteDates = {
          createdAt: new Date().toISOString(),
          updatedAt: null,
        };

        console.log('✅ Note created:', noteId);
      }

      // Update edit state
      this.currentEditingNoteId = noteId;
      this._history.setCurrent(noteId); // keep history in sync even when creating a brand-new note
      this.updateEditIndicator();
      this.editor.setNoteDates(this._noteDates);
      this._setSave('saved');

      await this._syncManualLinks(noteId, content);

      // Wait for backend to finish embedding + edge building (WS event),
      // with a 10s fallback in case the WebSocket is unavailable.
      await new Promise((resolve) => {
        const timeout = setTimeout(resolve, 10000);
        const unsub = wsService.on('context_ready', (msg) => {
          if (msg.note_id === noteId) {
            clearTimeout(timeout);
            unsub();
            resolve();
          }
        });
      });

      // Load context
      await this.contextPanel.loadContext(noteId);
      this.shell.setContextBadge(this.contextPanel.itemCount());

      return noteId;

    } catch (error) {
      console.error('❌ Save failed:', error);
      throw error;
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
      toast.warning('Keine Notiz geöffnet — nichts zu löschen.');
      return;
    }
    if (!(await confirmAction({
      title: 'Notiz löschen?',
      message: 'Notiz endgültig löschen? Das kann nicht rückgängig gemacht werden.',
    }))) return;

    const id = this.currentEditingNoteId;
    try {
      const response = await fetch(`${this._apiBase()}/api/messages/${id}`, { method: 'DELETE' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      toast.success('Notiz gelöscht');
      this.newNote();
    } catch (error) {
      console.error('❌ Delete failed:', error);
      toast.error(`Löschen fehlgeschlagen: ${error.message}`);
    }
  }

  handleContextItemClick(type, id) {
    console.log(`Clicked ${type}:`, id);

    if (type === 'note') {
      this.loadNote(id);
    } else if (type === 'tag') {
      this.searchByTag(id);
    }
  }

  // Public entry point for jumping to a note (context panel, graph view,
  // command palette). Always records the navigation in the back/forward
  // history stack — see _goBack()/_goForward().
  async loadNote(noteId) {
    this._history.navigate(noteId);
    await this._applyNote(noteId);
  }

  // Loads `noteId` into the editor without touching history. Used by
  // loadNote() (after recording history) and by _goBack()/_goForward()
  // (which manage history themselves).
  async _applyNote(noteId) {
    if (noteId === null) {
      this.editor.clear();
      this.contextPanel.clear();
      this._noteDates = null;
      this.currentEditingNoteId = null;
      this.updateEditIndicator();
      this.shell.setContextBadge(0);
      return;
    }

    try {
      const response = await fetch(`${this._apiBase()}/api/messages/${noteId}`);
      if (!response.ok) return;

      const note = await response.json();

      // Load content into editor
      this.editor.setContent(note.content || '');

      // Show created/modified dates (imported LLM messages carry their
      // original per-message timestamp in created_at)
      this._noteDates = {
        createdAt: note.created_at || null,
        updatedAt: note.updated_at || null,
      };
      this.editor.setNoteDates(this._noteDates);

      // Set edit mode
      this.currentEditingNoteId = noteId;
      this.updateEditIndicator();

      // Load context. Deliberately not awaited (matches the pre-existing
      // fire-and-forget behavior — note content should render without
      // waiting on the slower related-content fetch); the badge update is
      // chained onto the same promise instead of placed synchronously after
      // this call so it reads this note's contextData once loadContext
      // actually resolves, not the previous note's stale data.
      this.contextPanel.loadContext(noteId).then(() => {
        this.shell.setContextBadge(this.contextPanel.itemCount());
      });

      console.log(`📝 Loaded note ${noteId} for editing`);

    } catch (error) {
      console.error('Failed to load note:', error);
    }
  }

  async _goBack() {
    if (!this._history.canGoBack()) return;
    const noteId = this._history.goBack();
    await this._applyNote(noteId);
  }

  async _goForward() {
    if (!this._history.canGoForward()) return;
    const noteId = this._history.goForward();
    await this._applyNote(noteId);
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
    let sessionId = localStorage.getItem('agentic_session_id');
    if (!sessionId) {
      const today = new Date().toISOString().split('T')[0];
      sessionId = `focus_${today}`;
      localStorage.setItem('agentic_session_id', sessionId);
    }
    return sessionId;
  }

  sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
  }

  updateEditIndicator() {
    const deleteBtn = document.querySelector('[data-action="delete"]');
    if (deleteBtn) deleteBtn.disabled = !this.currentEditingNoteId;
    this.shell.setTitle(this.currentEditingNoteId ? '✏️ Notiz' : '');
  }

  // Public API
  newNote() {
    this._history.navigate(null);
    this._applyNote(null);
    this.editor.focus();
    console.log('📄 Neue Notiz erstellen');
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
      case 'back': return this._goBack();
      case 'forward': return this._goForward();
      case 'new-session': return this.editor.newSession();
      case 'import': return this.editor.openFileUpload();
      case 'delete': return this.deleteCurrentNote();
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

  /** The pane both lazy views mount into. #view-container is shown and hidden
   *  by [data-view-active] in shell.css, so neither view has to cover the
   *  shell, and neither needs a close button — the view tabs switch between
   *  them the same way they switch to the editor. */
  _viewHost() {
    return document.getElementById('view-container') || document.body;
  }

  /**
   * Build the graph view on first use. The module (and its d3 dependency) is a
   * separate chunk, so the promise is memoized: the second switch to the graph
   * resolves from cache and fetches nothing.
   */
  async _loadGraphView() {
    if (!this._graphViewPromise) {
      this._graphViewPromise = import('./components/graph-view.js').then(({ GraphView }) => {
        const view = new GraphView({
          apiBase: this._apiBase(),
          onOpenNote: (id) => this.loadNote(id),
          host: this._viewHost(),
        });
        this.graphView = view;
        window.graphView = view;
        return view;
      });
    }
    return this._graphViewPromise;
  }

  /** Same deal for the timeline — see _loadGraphView(). */
  async _loadTimelineView() {
    if (!this._timelineViewPromise) {
      this._timelineViewPromise = import('./components/timeline-view.js').then(({ TimelineView }) => {
        const view = new TimelineView({
          apiBase: this._apiBase(),
          onOpenNote: (id) => {
            this.loadNote(id);
            this._setView('editor');
          },
          host: this._viewHost(),
        });
        // Escape only; there is no close button any more (see TimelineView).
        view.onClose = () => this._setView('editor');
        this.timelineView = view;
        window.timelineView = view;
        return view;
      });
    }
    return this._timelineViewPromise;
  }

  // Async because the graph and timeline are loaded on demand. Every caller
  // fires and forgets; nothing reads the returned promise.
  async _setView(view) {
    this.shell.setView(view);
    document.querySelector('.app-container')?.setAttribute('data-view-active', view);
    // Guards the await below: switching away while a chunk is still in flight
    // must not pop the surface open on top of the view the user chose instead.
    this._activeView = view;

    if (view === 'graph') {
      this.timelineView?.hide();
      const graph = await this._loadGraphView();
      if (this._activeView !== 'graph') return;
      graph.show(this.currentEditingNoteId);
    } else if (view === 'timeline') {
      this.graphView?.hide();
      const timeline = await this._loadTimelineView();
      if (this._activeView !== 'timeline') return;
      timeline.show();
    } else if (view === 'context') {
      this.graphView?.hide();
      this.timelineView?.hide();
      this.contextPanel?.expand();
    } else {
      this.graphView?.hide();
      this.timelineView?.hide();
      this.focusEditor();
    }
  }

  _setSave(state) {
    if (state === 'saving') {
      this.shell.setSaveState('saving', 'Speichert…');
    } else if (state === 'dirty') {
      this.shell.setSaveState('dirty', 'Ungespeichert');
    } else {
      this._savedAt = Date.now();
      this.shell.setSaveState('saved', 'Gespeichert · gerade eben');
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
        s < 5 ? 'Gespeichert · gerade eben' : s < 60 ? `Gespeichert · vor ${s}s` : `Gespeichert · vor ${Math.floor(s / 60)}m`;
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

  // Static commands for the palette, wired to real app actions.
  _buildCommands() {
    return [
      { group: 'Navigation', icon: '✎', title: 'Editor fokussieren', hint: 'schreiben', run: () => this.focusEditor() },
      { group: 'Navigation', icon: '▤', title: 'Timeline — Notizen nach Datum browsen', run: () => this._setView('timeline') },
      { group: 'Navigation', icon: '🔎', title: 'Suche fokussieren', run: () => this.focusSearch() },
      { group: 'Navigation', icon: '⊟', title: 'Kontext-Leiste ein/aus', run: () => this.contextPanel?.toggleCollapse() },
      { group: 'Navigation', icon: '←', title: 'Zurück', run: () => this._goBack() },
      { group: 'Navigation', icon: '→', title: 'Vorwärts', run: () => this._goForward() },
      { group: 'Navigation', icon: '⟢', title: 'Graph-Explorer öffnen', run: () =>
          window.knowledgeGraphExplorer ? window.knowledgeGraphExplorer.show()
            : toast.info('Graph-Explorer ist in dieser Ansicht nicht verfügbar') },
      { group: 'Aktionen', icon: '＋', title: 'Neue Notiz', hint: '⌘N', run: () => this.newNote() },
      { group: 'Aktionen', icon: '💾', title: 'Notiz speichern', hint: '⌘S', run: () => this.saveNote() },
      { group: 'Aktionen', icon: '🧩', title: 'KB-Edges für aktuelle Notiz bauen', run: () => this._buildEdgesForCurrent() },
      { group: 'Aktionen', icon: '🔄', title: 'Clustering neu berechnen', run: () => this._refreshClustering() },
    ];
  }

  // Dynamic palette results: jump to a note by searching content.
  // Two-phase for perceived speed: a fast lexical-only pass (~200ms) is pushed
  // immediately via onPartial, then the full hybrid pass (which may wait on a
  // cold embedding API call) replaces it with semantically-ranked results.
  async _searchNotes(q, onPartial) {
    const base = this._apiBase();
    const enc = encodeURIComponent(q);
    const toCommands = (data) =>
      (data.results || []).map((r) => {
        const id = r.message_id || r.id;
        const preview = (r.content || '').replace(/\s+/g, ' ').trim().slice(0, 60);
        return {
          group: 'Notizen',
          icon: '💬',
          title: preview || `Notiz ${id}`,
          hint: typeof r.score === 'number' ? `${Math.round(r.score * 100)}%` : '',
          run: () => this.loadNote(id),
        };
      });

    try {
      // Phase 1 — fast lexical hits (skips the embedding API call server-side).
      let lexical = [];
      const lexRes = await fetch(`${base}/api/analytics/search?query=${enc}&limit=6&semantic=false`);
      if (lexRes.ok) {
        lexical = toCommands(await lexRes.json());
        if (onPartial) onPartial(lexical);
      }

      // Short queries skip embedding anyway (backend MIN_CONTENT_LENGTH), so the
      // hybrid pass would be identical — return lexical and avoid a 2nd request.
      if (q.length < 10) return lexical;

      // Phase 2 — full hybrid (lexical + semantic, RRF-ranked).
      const hybRes = await fetch(`${base}/api/analytics/search?query=${enc}&limit=6`);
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
      return (data.results || []).map((r) => {
        const id = r.message_id || r.id;
        const preview = (r.content || '').replace(/\s+/g, ' ').trim().slice(0, 60);
        return {
          group: 'Zuletzt bearbeitet',
          icon: '🕐',
          title: preview || `Notiz ${id}`,
          run: () => this.loadNote(id),
        };
      });
    } catch (_) {
      return [];
    }
  }

  async _buildEdgesForCurrent() {
    if (!this.currentEditingNoteId) {
      toast.warning('Keine Notiz geöffnet — speichere zuerst eine Notiz.');
      return;
    }
    const t = toast.loading('KB-Edges werden gebaut…');
    try {
      const res = await fetch(`${this._apiBase()}/api/kb/build-edges`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message_ids: [this.currentEditingNoteId], force: false, k: 15 }),
      });
      t.remove();
      res.ok ? toast.success('KB-Edges erstellt') : toast.error('Edge-Aufbau fehlgeschlagen');
    } catch (e) {
      t.remove();
      toast.error(`Edge-Aufbau fehlgeschlagen: ${e.message}`);
    }
  }

  // Rebuilds the cluster cache the graph's node colouring reads
  // (POST /clusters/refresh -> scripts/cluster_and_cache.py).
  async _refreshClustering() {
    try {
      const res = await fetch(`${this._apiBase()}/api/analytics/clusters/refresh`, { method: 'POST' });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      toast.info(data.message || 'Clustering im Hintergrund gestartet');
    } catch (err) {
      console.error('❌ Clustering-Refresh fehlgeschlagen:', err);
      toast.error('Clustering konnte nicht gestartet werden');
    }
  }
}

// Initialize when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
  window.focusApp = new FocusWriterApp();
});

export default FocusWriterApp;
