/**
 * ContextPanel - Zeigt intelligente Assoziationen nach dem Speichern
 * 
 * Zeigt: Related Notes, Images, Tags, Cross-domain Connections
 */

export class ContextPanel {
  constructor(options = {}) {
    this.containerId = options.containerId || 'context-panel-container';
    this.onItemClick = options.onItemClick || null;
    
    this.currentNoteId = null;
    this.contextData = null;
    this.isLoading = false;
    
    this.init();
  }

  init() {
    const container = document.getElementById(this.containerId);
    if (!container) {
      console.error(`Container #${this.containerId} not found`);
      return;
    }

    container.innerHTML = `
      <div class="context-panel">
        <div class="context-header">
          <h3>📚 Context & Assoziationen</h3>
          <button class="refresh-btn" id="refreshContext" title="Context aktualisieren">
            🔄
          </button>
        </div>
        <div class="context-content" id="contextContent">
          <div class="context-empty">
            <p>💡 Speichere eine Notiz, um verwandte Inhalte zu sehen</p>
          </div>
        </div>
      </div>
    `;

    // Setup refresh button
    document.getElementById('refreshContext')?.addEventListener('click', () => {
      if (this.currentNoteId) {
        this.loadContext(this.currentNoteId);
      }
    });

    console.log('✅ ContextPanel initialized');
  }

  async loadContext(noteId) {
    if (!noteId) return;
    
    this.currentNoteId = noteId;
    this.isLoading = true;
    this.showLoading();

    try {
      // Parallel requests for better performance
      const [relatedNotes, searchResults, kbRelated] = await Promise.all([
        this.fetchRelatedNotes(noteId),
        this.fetchSemanticSearch(noteId),
        this.fetchKBRelated(noteId),
      ]);

      this.contextData = {
        relatedNotes,
        searchResults,
        kbRelated,
      };

      this.render();
      
    } catch (error) {
      console.error('Failed to load context:', error);
      this.showError(error.message);
    } finally {
      this.isLoading = false;
    }
  }

  async fetchRelatedNotes(noteId) {
    try {
      const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:8000'
        : '';

      const response = await fetch(`${API_BASE}/api/kb/${noteId}/related`);
      if (!response.ok) return [];
      return await response.json();
    } catch (error) {
      console.warn('Related notes fetch failed:', error);
      return [];
    }
  }

  async fetchSemanticSearch(noteId) {
    try {
      const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:8000'
        : '';

      // Get the note content first to search by it
      const noteResponse = await fetch(`${API_BASE}/api/messages/${noteId}`);
      if (!noteResponse.ok) return { results: [] };

      const note = await noteResponse.json();
      const query = note.content || '';

      if (!query.trim()) return { results: [] };

      const response = await fetch(
        `${API_BASE}/api/analytics/search?query=${encodeURIComponent(query)}&limit=10`
      );
      if (!response.ok) return { results: [] };

      return await response.json();
    } catch (error) {
      console.warn('Semantic search failed:', error);
      return { results: [] };
    }
  }

  async fetchKBRelated(noteId) {
    try {
      const API_BASE = window.location.hostname === 'localhost'
        ? 'http://localhost:8000'
        : '';

      const response = await fetch(`${API_BASE}/api/kb/${noteId}/ego-graph`);
      if (!response.ok) return { nodes: [], edges: [] };
      return await response.json();
    } catch (error) {
      console.warn('KB graph fetch failed:', error);
      return { nodes: [], edges: [] };
    }
  }

  showLoading() {
    const content = document.getElementById('contextContent');
    if (!content) return;
    
    content.innerHTML = `
      <div class="context-loading">
        <div class="loading-spinner"></div>
        <p>Lade Assoziationen...</p>
      </div>
    `;
  }

  showError(message) {
    const content = document.getElementById('contextContent');
    if (!content) return;
    
    content.innerHTML = `
      <div class="context-error">
        <p>⚠️ Fehler beim Laden: ${message}</p>
        <button onclick="window.contextPanel?.loadContext('${this.currentNoteId}')">
          Erneut versuchen
        </button>
      </div>
    `;
  }

  render() {
    const content = document.getElementById('contextContent');
    if (!content || !this.contextData) return;

    const { relatedNotes, searchResults, kbRelated } = this.contextData;
    
    // Filter and deduplicate
    const allItems = this.deduplicateItems([
      ...(relatedNotes?.items || []),
      ...(searchResults?.results || []),
    ]);

    if (allItems.length === 0 && (!kbRelated?.nodes || kbRelated.nodes.length === 0)) {
      content.innerHTML = `
        <div class="context-empty">
          <p>🔍 Keine Assoziationen gefunden</p>
          <p class="context-hint">Schreib mehr Notizen für bessere Verbindungen!</p>
        </div>
      `;
      return;
    }

    // Group items by type
    const images = allItems.filter(item => this.isImage(item));
    const notes = allItems.filter(item => !this.isImage(item));
    const connections = kbRelated?.edges || [];

    content.innerHTML = `
      ${this.renderSection('📝 Verwandte Notizen', notes, 'notes')}
      ${this.renderSection('📸 Bilder & Medien', images, 'images')}
      ${this.renderSection('🔗 Verbindungen', connections, 'connections')}
      ${this.renderTags()}
    `;

    this.attachEventListeners();
  }

  renderSection(title, items, type) {
    if (!items || items.length === 0) return '';

    return `
      <div class="context-section">
        <h4 class="section-title">${title}</h4>
        <div class="context-items ${type}">
          ${items.map(item => this.renderItem(item, type)).join('')}
        </div>
      </div>
    `;
  }

  renderItem(item, type) {
    switch(type) {
      case 'notes':
        return this.renderNoteItem(item);
      case 'images':
        return this.renderImageItem(item);
      case 'connections':
        return this.renderConnectionItem(item);
      default:
        return '';
    }
  }

  renderNoteItem(item) {
    const preview = this.truncateText(item.content || '', 150);
    const score = item.score ? `${Math.round(item.score * 100)}%` : '';
    
    return `
      <div class="context-item note-item" data-id="${item.message_id || item.id}">
        <div class="item-content">
          <p class="item-preview">${this.escapeHtml(preview)}</p>
          ${item.tags && item.tags.length > 0 ? `
            <div class="item-tags">
              ${item.tags.slice(0, 3).map(tag => 
                `<span class="tag">${this.escapeHtml(tag)}</span>`
              ).join('')}
            </div>
          ` : ''}
        </div>
        ${score ? `<div class="item-score">${score}</div>` : ''}
      </div>
    `;
  }

  renderImageItem(item) {
    const imageUrl = item.media_url || `/api/media/render/${item.media_id}`;
    
    return `
      <div class="context-item image-item" data-id="${item.message_id || item.id}">
        <img src="${imageUrl}" alt="Related image" loading="lazy">
      </div>
    `;
  }

  renderConnectionItem(edge) {
    return `
      <div class="context-item connection-item">
        <div class="connection-label">${this.escapeHtml(edge.relationship || 'related')}</div>
        <div class="connection-strength">${Math.round((edge.weight || 0.5) * 100)}%</div>
      </div>
    `;
  }

  renderTags() {
    // Extract tags from all items
    const allTags = new Set();
    
    if (this.contextData?.relatedNotes?.items) {
      this.contextData.relatedNotes.items.forEach(item => {
        if (item.tags) {
          item.tags.forEach(tag => allTags.add(tag));
        }
      });
    }
    
    if (this.contextData?.searchResults?.results) {
      this.contextData.searchResults.results.forEach(item => {
        if (item.tags) {
          item.tags.forEach(tag => allTags.add(tag));
        }
      });
    }

    if (allTags.size === 0) return '';

    return `
      <div class="context-section">
        <h4 class="section-title">🏷️ Tags</h4>
        <div class="context-tags">
          ${Array.from(allTags).map(tag => 
            `<span class="context-tag" data-tag="${this.escapeHtml(tag)}">${this.escapeHtml(tag)}</span>`
          ).join('')}
        </div>
      </div>
    `;
  }

  attachEventListeners() {
    // Click on note items
    document.querySelectorAll('.note-item').forEach(item => {
      item.addEventListener('click', () => {
        const id = item.dataset.id;
        if (this.onItemClick) {
          this.onItemClick('note', id);
        }
      });
    });

    // Click on tags
    document.querySelectorAll('.context-tag').forEach(tag => {
      tag.addEventListener('click', () => {
        const tagName = tag.dataset.tag;
        if (this.onItemClick) {
          this.onItemClick('tag', tagName);
        }
      });
    });
  }

  // Helper methods
  isImage(item) {
    return item.media_id || item.media_url || (item.content && item.content.includes('<img'));
  }

  deduplicateItems(items) {
    const seen = new Set();
    return items.filter(item => {
      const id = item.message_id || item.id;
      if (seen.has(id)) return false;
      seen.add(id);
      return true;
    });
  }

  truncateText(text, maxLength) {
    if (text.length <= maxLength) return text;
    return text.substring(0, maxLength) + '...';
  }

  escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  // Public API
  clear() {
    this.currentNoteId = null;
    this.contextData = null;
    
    const content = document.getElementById('contextContent');
    if (content) {
      content.innerHTML = `
        <div class="context-empty">
          <p>💡 Speichere eine Notiz, um verwandte Inhalte zu sehen</p>
        </div>
      `;
    }
  }

  hide() {
    const panel = document.querySelector('.context-panel');
    if (panel) {
      panel.style.display = 'none';
    }
  }

  show() {
    const panel = document.querySelector('.context-panel');
    if (panel) {
      panel.style.display = 'block';
    }
  }
}

export default ContextPanel;
