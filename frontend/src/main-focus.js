/**
 * Main Focus Writer Application
 *
 * Minimalistischer Entry Point für Knowledge Base mit Focus Writer
 */

import { FocusWriter } from './components/focus-writer.js';
import { ContextPanel } from './components/context-panel.js';
import wsService from './services/ws-service.js';
import { CommandPalette } from './components/command-palette.js';
import { GraphView } from './components/graph-view.js';
import { TimelineView } from './components/timeline-view.js';
import toast from './utils/toast.js';
import { NoteHistory } from './services/note-history.js';
import viewport from './services/viewport.js';
import { confirmAction } from './utils/confirm.js';

class FocusWriterApp {
  constructor() {
    this.editor = null;
    this.contextPanel = null;
    this.searchInput = null;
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

    // Setup global search
    this.setupGlobalSearch();

    // Setup new note button
    this.setupNewNoteButton();

    // Setup keyboard shortcuts
    this.setupKeyboardShortcuts();

    // Global command palette (⌘K / Ctrl+K)
    this.commandPalette = new CommandPalette({
      commands: this._buildCommands(),
      searchProvider: (q) => this._searchNotes(q),
      recentProvider: () => this._recentNotes(),
    });
    window.commandPalette = this.commandPalette;

    // Header toggle for the context side-rail (collapse to free editor focus)
    document.getElementById('toggleRail')?.addEventListener('click', () => {
      this.contextPanel?.toggleCollapse();
    });

    // Big graph view (force-graph) + top-bar view switcher
    this.graphView = new GraphView({
      apiBase: this._apiBase(),
      onOpenNote: (id) => this.loadNote(id),
    });
    this.graphView.onClose = () => this._setView('editor');
    window.graphView = this.graphView;

    // Timeline view (browse notes by date, zoomable ranges + filters)
    this.timelineView = new TimelineView({
      apiBase: this._apiBase(),
      onOpenNote: (id) => {
        this.loadNote(id);
        this._setView('editor');
      },
    });
    this.timelineView.onClose = () => this._setView('editor');
    window.timelineView = this.timelineView;

    this._setupTopbar();

    // Expose to window for debugging
    window.focusWriter = this.editor;
    window.contextPanel = this.contextPanel;
    window.app = this;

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
      this._updateNavButtons();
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

      // Load context
      this.contextPanel.loadContext(noteId);

      this._updateNavButtons();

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

  _updateNavButtons() {
    const back = document.getElementById('navBack');
    const forward = document.getElementById('navForward');
    if (back) back.disabled = !this._history.canGoBack();
    if (forward) forward.disabled = !this._history.canGoForward();
  }

  async searchByTag(tag) {
    this.searchInput.value = `#${tag}`;
    this.performSearch(`#${tag}`);
  }

  setupGlobalSearch() {
    this.searchInput = document.getElementById('globalSearch');
    if (!this.searchInput) return;

    // Search on Enter
    this.searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        const query = this.searchInput.value.trim();
        if (query) {
          this.performSearch(query);
        }
      }
    });

    // Clear on Escape
    this.searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        this.searchInput.value = '';
        this.searchInput.blur();
      }
    });
  }

  setupNewNoteButton() {
    const newNoteBtn = document.getElementById('newNoteBtn');
    if (!newNoteBtn) return;

    newNoteBtn.addEventListener('click', () => {
      this.newNote();
    });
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

    const title = document.querySelector('.app-title');
    if (!title) return;

    if (this.currentEditingNoteId) {
      // Editing mode
      title.innerHTML = `Nuul <span style="font-size: 0.7em; opacity: 0.7;">✏️ Bearbeite Notiz</span>`;
    } else {
      // New note mode
      title.innerHTML = 'Nuul';
    }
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
    this.searchInput?.focus();
  }

  _setupTopbar() {
    document.getElementById('cmdPill')?.addEventListener('click', () => this.commandPalette?.open());
    const seg = document.getElementById('viewSeg');
    seg?.querySelectorAll('button').forEach((b) =>
      b.addEventListener('click', () => this._setView(b.dataset.view))
    );
    document.getElementById('navBack')?.addEventListener('click', () => this._goBack());
    document.getElementById('navForward')?.addEventListener('click', () => this._goForward());
    this._setupThemeSwitch();
  }

  // Theme: 'light' | 'dark' | 'system' (system = follow OS via prefers-color-scheme).
  // Persisted in localStorage; the choice is also applied synchronously by an inline
  // <head> script in index.html so the correct theme paints on first load (no flash).
  // Dispatches 'agentic:themechange' on window for surfaces that can't just react to
  // CSS variables (e.g. the 3D graph's WebGL canvas background is a one-time JS call).
  _setupThemeSwitch() {
    const themeSeg = document.getElementById('themeSeg');
    if (!themeSeg) return;
    const applyTheme = (mode) => {
      if (mode === 'light' || mode === 'dark') {
        document.documentElement.setAttribute('data-theme', mode);
        localStorage.setItem('agentic_theme', mode);
      } else {
        document.documentElement.removeAttribute('data-theme');
        localStorage.removeItem('agentic_theme');
      }
      themeSeg.querySelectorAll('button').forEach((b) =>
        b.classList.toggle('theme-on', b.dataset.themeChoice === mode)
      );
      window.dispatchEvent(new CustomEvent('agentic:themechange', { detail: { mode } }));
    };
    const current = localStorage.getItem('agentic_theme') || 'system';
    applyTheme(current);
    themeSeg.querySelectorAll('button').forEach((b) =>
      b.addEventListener('click', () => applyTheme(b.dataset.themeChoice))
    );
    // Live-follow the OS while in 'system' mode (data-theme attribute stays unset).
    window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
      if (!document.documentElement.hasAttribute('data-theme')) {
        window.dispatchEvent(new CustomEvent('agentic:themechange', { detail: { mode: 'system' } }));
      }
    });
  }

  _setView(view) {
    const seg = document.getElementById('viewSeg');
    if (seg) seg.querySelectorAll('button').forEach((b) => b.classList.toggle('seg-on', b.dataset.view === view));
    if (view === 'graph') {
      this.timelineView?.hide();
      this.graphView?.show(this.currentEditingNoteId);
    } else if (view === 'timeline') {
      this.graphView?.hide();
      this.timelineView?.show();
    } else {
      this.graphView?.hide();
      this.timelineView?.hide();
      this.focusEditor();
    }
  }

  _setSave(state) {
    const el = document.getElementById('saveStatus');
    if (!el) return;
    el.classList.remove('saving', 'dirty');
    const txt = el.querySelector('.save-text');
    if (state === 'saving') {
      el.classList.add('saving');
      if (txt) txt.textContent = 'Speichert…';
    } else if (state === 'dirty') {
      el.classList.add('dirty');
      if (txt) txt.textContent = 'Ungespeichert';
    } else {
      this._savedAt = Date.now();
      if (txt) txt.textContent = 'Gespeichert · gerade eben';
      this._tickSave();
    }
  }

  _tickSave() {
    clearInterval(this._saveTick);
    this._saveTick = setInterval(() => {
      const el = document.getElementById('saveStatus');
      if (!el || el.classList.contains('saving') || el.classList.contains('dirty') || !this._savedAt) return;
      const txt = el.querySelector('.save-text');
      if (!txt) return;
      const s = Math.floor((Date.now() - this._savedAt) / 1000);
      txt.textContent =
        s < 5 ? 'Gespeichert · gerade eben' : s < 60 ? `Gespeichert · vor ${s}s` : `Gespeichert · vor ${Math.floor(s / 60)}m`;
    }, 5000);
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
