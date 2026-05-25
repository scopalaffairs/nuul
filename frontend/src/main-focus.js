/**
 * Main Focus Writer Application
 *
 * Minimalistischer Entry Point für Knowledge Base mit Focus Writer
 */

import { FocusWriter } from './components/focus-writer.js';
import { ContextPanel } from './components/context-panel.js';
import { ClusterVisualization } from './cluster-visualization.js';
import wsService from './services/ws-service.js';

class FocusWriterApp {
  constructor() {
    this.editor = null;
    this.contextPanel = null;
    this.clusterViz = null;
    this.searchInput = null;
    this.currentEditingNoteId = null; // Track which note we're editing

    this.init();
  }

  async init() {
    console.log('🚀 Initializing Focus Writer App...');

    // Initialize Focus Writer
    this.editor = new FocusWriter({
      containerId: 'focus-writer-container',
      autosaveDelay: 3000, // 3 seconds
      onSave: async (content, plainText) => {
        return await this.handleSave(content, plainText);
      },
      onContentChange: (html, text) => {
        // Optional: could trigger live search preview here
        // But we keep it simple for now
      }
    });

    // Initialize Context Panel
    this.contextPanel = new ContextPanel({
      containerId: 'context-panel-container',
      onItemClick: (type, id) => {
        this.handleContextItemClick(type, id);
      }
    });

    // Initialize Cluster Visualization
    const API_BASE = window.location.hostname === 'localhost'
      ? 'http://localhost:8000'
      : '';
    this.clusterViz = new ClusterVisualization(API_BASE);

    // Setup cluster visualization button
    this.setupClusterVizButton();

    // Setup global search
    this.setupGlobalSearch();

    // Setup new note button
    this.setupNewNoteButton();

    // Setup keyboard shortcuts
    this.setupKeyboardShortcuts();

    // Expose to window for debugging
    window.focusWriter = this.editor;
    window.contextPanel = this.contextPanel;
    window.clusterVisualization = this.clusterViz;
    window.app = this;

    console.log('✅ Focus Writer App ready!');
    console.log('💡 Keyboard shortcuts:');
    console.log('   Ctrl+S - Save note');
    console.log('   Ctrl+N - New note');
    console.log('   Ctrl+K - Focus search');
    console.log('💡 Features:');
    console.log('   🎨 Cluster Visualization - Click button in header');
  }

  async handleSave(content, plainText) {
    const isEditing = !!this.currentEditingNoteId;
    console.log(isEditing ? `✏️ Updating note ${this.currentEditingNoteId}...` : '💾 Creating new note...');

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

        console.log('✅ Note created:', noteId);
      }

      // Update edit state
      this.currentEditingNoteId = noteId;
      this.updateEditIndicator();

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

  handleContextItemClick(type, id) {
    console.log(`Clicked ${type}:`, id);

    if (type === 'note') {
      this.loadNote(id);
    } else if (type === 'tag') {
      this.searchByTag(id);
    }
  }

  async loadNote(noteId) {
    try {
      const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:8000'
        : '';

      const response = await fetch(`${API_BASE}/api/messages/${noteId}`);
      if (!response.ok) return;

      const note = await response.json();

      // Load content into editor
      this.editor.setContent(note.content || '');

      // Set edit mode
      this.currentEditingNoteId = noteId;
      this.updateEditIndicator();

      // Load context
      this.contextPanel.loadContext(noteId);

      console.log(`📝 Loaded note ${noteId} for editing`);

    } catch (error) {
      console.error('Failed to load note:', error);
    }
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

  setupClusterVizButton() {
    const clusterVizBtn = document.getElementById('openClusterViz');
    if (!clusterVizBtn) {
      console.warn('Cluster Viz button not found');
      return;
    }

    clusterVizBtn.addEventListener('click', () => {
      console.log('🎨 Opening Cluster Visualization...');
      this.clusterViz.show();
    });

    console.log('✅ Cluster Visualization button initialized');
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
      // Ctrl+K / Cmd+K - Focus search
      if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault();
        this.searchInput?.focus();
      }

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
    const title = document.querySelector('.app-title');
    if (!title) return;

    if (this.currentEditingNoteId) {
      // Editing mode
      title.innerHTML = `Kn🦉EdgeGraph <span style="font-size: 0.7em; opacity: 0.7;">✏️ Bearbeite Notiz</span>`;
    } else {
      // New note mode
      title.innerHTML = 'Kn🦉EdgeGraph';
    }
  }

  // Public API
  newNote() {
    this.editor.clear();
    this.contextPanel.clear();
    this.currentEditingNoteId = null;
    this.updateEditIndicator();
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
}

// Initialize when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
  window.focusApp = new FocusWriterApp();
});

export default FocusWriterApp;
