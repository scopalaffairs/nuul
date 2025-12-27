/**
 * Related Content Widget - Layer 1 + Layer 2 Connections
 *
 * Displays related content with dual-layer connection system:
 * - Layer 1: Cosine similarity (semantic, fast)
 * - Layer 2: Deep LLM analysis (metaphorical, developmental)
 */

class RelatedContentWidget {
  constructor(apiBaseUrl = 'http://localhost:8000') {
    this.apiBaseUrl = apiBaseUrl;
    this.currentMessageId = null;
    this.relatedItems = [];

    this.init();
  }

  init() {
    this.createWidgetHTML();
    this.setupEventListeners();
  }

  createWidgetHTML() {
    const widgetHTML = `
      <div id="relatedContentWidget" class="related-content-widget hidden">
        <div class="widget-header">
          <h3>🔗 Related Content</h3>
          <button id="closeRelatedWidget" class="close-btn">×</button>
        </div>

        <div class="widget-content">
          <!-- Loading State -->
          <div id="relatedLoading" class="loading-state">
            <div class="spinner"></div>
            <p>Discovering connections...</p>
          </div>

          <!-- Empty State -->
          <div id="relatedEmpty" class="empty-state hidden">
            <p>No related content found</p>
          </div>

          <!-- Layer 1: Cosine Similarity Connections -->
          <div id="layer1Section" class="connection-layer hidden">
            <div class="layer-header">
              <span class="layer-badge layer-1">Layer 1: Semantic</span>
              <span class="layer-description">Fast vector similarity</span>
            </div>
            <div id="layer1Items" class="connection-items"></div>
          </div>

          <!-- Layer 2: Deep LLM Analysis Connections -->
          <div id="layer2Section" class="connection-layer hidden">
            <div class="layer-header">
              <span class="layer-badge layer-2">Layer 2: Deep Analysis</span>
              <span class="layer-description">LLM-discovered patterns</span>
            </div>
            <div id="layer2Items" class="connection-items"></div>
          </div>
        </div>

        <!-- Widget Footer -->
        <div class="widget-footer">
          <button id="viewKnowledgeGraph" class="btn-secondary">
            🕸️ View Knowledge Graph
          </button>
        </div>
      </div>
    `;

    // Inject CSS
    const styleElement = document.createElement('style');
    styleElement.textContent = `
      .related-content-widget {
        position: fixed;
        right: 20px;
        top: 80px;
        width: 400px;
        max-height: calc(100vh - 100px);
        background: var(--primary-medium, #1a1d21);
        border-radius: 12px;
        box-shadow: 0 10px 40px rgba(0, 0, 0, 0.5);
        border: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.1));
        display: flex;
        flex-direction: column;
        z-index: 1000;
        overflow: hidden;
      }

      .related-content-widget.hidden {
        display: none;
      }

      .widget-header {
        padding: 1rem;
        border-bottom: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.1));
        display: flex;
        align-items: center;
        justify-content: space-between;
      }

      .widget-header h3 {
        margin: 0;
        font-size: 1rem;
        color: var(--text-primary, #f8fafc);
      }

      .widget-content {
        flex: 1;
        overflow-y: auto;
        padding: 1rem;
      }

      .widget-footer {
        padding: 1rem;
        border-top: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.1));
      }

      .loading-state,
      .empty-state {
        text-align: center;
        padding: 2rem 1rem;
        color: var(--text-secondary, #cbd5e1);
      }

      .spinner {
        width: 40px;
        height: 40px;
        margin: 0 auto 1rem;
        border: 3px solid rgba(255, 255, 255, 0.1);
        border-top-color: var(--accent-blue, #3b82f6);
        border-radius: 50%;
        animation: spin 0.8s linear infinite;
      }

      @keyframes spin {
        to { transform: rotate(360deg); }
      }

      .connection-layer {
        margin-bottom: 1.5rem;
      }

      .layer-header {
        display: flex;
        align-items: center;
        gap: 0.5rem;
        margin-bottom: 0.75rem;
      }

      .layer-badge {
        padding: 0.25rem 0.75rem;
        border-radius: 6px;
        font-size: 0.75rem;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.5px;
      }

      .layer-badge.layer-1 {
        background: linear-gradient(135deg, #3b82f6, #2563eb);
        color: white;
      }

      .layer-badge.layer-2 {
        background: linear-gradient(135deg, #8b5cf6, #7c3aed);
        color: white;
      }

      .layer-description {
        font-size: 0.75rem;
        color: var(--text-muted, #64748b);
      }

      .connection-items {
        display: flex;
        flex-direction: column;
        gap: 0.75rem;
      }

      .connection-item {
        background: var(--surface-glass, rgba(255, 255, 255, 0.05));
        border: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.1));
        border-radius: 8px;
        padding: 0.75rem;
        cursor: pointer;
        transition: all 0.2s ease;
      }

      .connection-item:hover {
        background: rgba(255, 255, 255, 0.08);
        border-color: var(--accent-blue, #3b82f6);
        transform: translateY(-2px);
      }

      .connection-item.deep-connection {
        border-left: 3px solid var(--accent-purple, #8b5cf6);
      }

      .connection-content {
        font-size: 0.85rem;
        color: var(--text-primary, #f8fafc);
        margin-bottom: 0.5rem;
        display: -webkit-box;
        -webkit-line-clamp: 2;
        -webkit-box-orient: vertical;
        overflow: hidden;
      }

      .connection-meta {
        display: flex;
        align-items: center;
        gap: 0.75rem;
        flex-wrap: wrap;
      }

      .connection-weight {
        display: flex;
        align-items: center;
        gap: 0.25rem;
        font-size: 0.7rem;
        color: var(--text-muted, #64748b);
      }

      .weight-bar {
        width: 40px;
        height: 4px;
        background: rgba(255, 255, 255, 0.1);
        border-radius: 2px;
        overflow: hidden;
      }

      .weight-fill {
        height: 100%;
        background: linear-gradient(90deg, var(--accent-blue, #3b82f6), var(--accent-cyan, #06b6d4));
        transition: width 0.3s ease;
      }

      .connection-type {
        padding: 0.125rem 0.5rem;
        background: rgba(139, 92, 246, 0.2);
        border: 1px solid rgba(139, 92, 246, 0.4);
        border-radius: 4px;
        font-size: 0.65rem;
        color: var(--accent-purple, #8b5cf6);
        text-transform: capitalize;
      }

      .relationship-axis {
        display: flex;
        align-items: center;
        gap: 0.25rem;
        font-size: 0.7rem;
        color: var(--text-secondary, #cbd5e1);
      }

      .relationship-axis .arrow {
        color: var(--accent-purple, #8b5cf6);
        font-weight: bold;
      }

      .deep-explanation {
        margin-top: 0.5rem;
        padding: 0.5rem;
        background: rgba(139, 92, 246, 0.1);
        border-left: 2px solid var(--accent-purple, #8b5cf6);
        font-size: 0.75rem;
        color: var(--text-secondary, #cbd5e1);
        font-style: italic;
      }

      .connection-reasons {
        margin-top: 0.5rem;
        font-size: 0.7rem;
        color: var(--text-muted, #64748b);
      }

      .btn-secondary {
        width: 100%;
        padding: 0.75rem;
        background: var(--surface-glass, rgba(255, 255, 255, 0.05));
        border: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.1));
        border-radius: 8px;
        color: var(--text-primary, #f8fafc);
        font-size: 0.9rem;
        cursor: pointer;
        transition: all 0.2s ease;
      }

      .btn-secondary:hover {
        background: rgba(255, 255, 255, 0.08);
        border-color: var(--accent-blue, #3b82f6);
      }

      @media (max-width: 768px) {
        .related-content-widget {
          right: 10px;
          left: 10px;
          width: auto;
          max-height: 50vh;
        }
      }
    `;
    document.head.appendChild(styleElement);

    // Inject HTML
    document.body.insertAdjacentHTML('beforeend', widgetHTML);
  }

  setupEventListeners() {
    document.getElementById('closeRelatedWidget').addEventListener('click', () => {
      this.hide();
    });

    document.getElementById('viewKnowledgeGraph').addEventListener('click', () => {
      if (window.knowledgeGraphExplorer && this.currentMessageId) {
        window.knowledgeGraphExplorer.show();
        // Focus on the message node
        window.knowledgeGraphExplorer.selectNodeById(`msg_${this.currentMessageId}`);
      }
    });
  }

  async show(messageId) {
    this.currentMessageId = messageId;
    const widget = document.getElementById('relatedContentWidget');
    widget.classList.remove('hidden');

    // Show loading state
    this.showLoading();

    try {
      // Fetch related items from backend
      await this.loadRelatedContent(messageId);
    } catch (error) {
      console.error('Failed to load related content:', error);
      this.showEmpty();
    }
  }

  hide() {
    document.getElementById('relatedContentWidget').classList.add('hidden');
    this.currentMessageId = null;
  }

  showLoading() {
    document.getElementById('relatedLoading').classList.remove('hidden');
    document.getElementById('relatedEmpty').classList.add('hidden');
    document.getElementById('layer1Section').classList.add('hidden');
    document.getElementById('layer2Section').classList.add('hidden');
  }

  showEmpty() {
    document.getElementById('relatedLoading').classList.add('hidden');
    document.getElementById('relatedEmpty').classList.remove('hidden');
    document.getElementById('layer1Section').classList.add('hidden');
    document.getElementById('layer2Section').classList.add('hidden');
  }

  async loadRelatedContent(messageId) {
    try {
      const response = await fetch(
        `${this.apiBaseUrl}/api/kb/${messageId}/related?k=20&min_weight=0.1`,
        {
          method: 'GET',
          headers: { 'Content-Type': 'application/json' }
        }
      );

      if (!response.ok) {
        throw new Error(`API returned ${response.status}`);
      }

      const data = await response.json();
      this.relatedItems = data.related_items || [];

      this.renderRelatedItems();
    } catch (error) {
      console.error('Failed to fetch related content:', error);
      throw error;
    }
  }

  renderRelatedItems() {
    if (this.relatedItems.length === 0) {
      this.showEmpty();
      return;
    }

    // Hide loading
    document.getElementById('relatedLoading').classList.add('hidden');

    // Separate Layer 1 (semantic) and Layer 2 (deep analysis) connections
    const layer1Items = this.relatedItems.filter(item =>
      !item.connection_type || item.connection_type === 'semantic'
    );
    const layer2Items = this.relatedItems.filter(item =>
      item.connection_type && item.connection_type !== 'semantic'
    );

    // Render Layer 1
    if (layer1Items.length > 0) {
      document.getElementById('layer1Section').classList.remove('hidden');
      document.getElementById('layer1Items').innerHTML = layer1Items
        .slice(0, 5)
        .map(item => this.renderConnectionItem(item, false))
        .join('');
    }

    // Render Layer 2
    if (layer2Items.length > 0) {
      document.getElementById('layer2Section').classList.remove('hidden');
      document.getElementById('layer2Items').innerHTML = layer2Items
        .slice(0, 5)
        .map(item => this.renderConnectionItem(item, true))
        .join('');
    }

    // Add click handlers
    this.attachClickHandlers();
  }

  renderConnectionItem(item, isDeepConnection) {
    const weightPercent = Math.round(item.weight * 100);
    const contentPreview = this.truncateContent(item.content, 100);

    let metaHTML = `
      <div class="connection-weight">
        <div class="weight-bar">
          <div class="weight-fill" style="width: ${weightPercent}%"></div>
        </div>
        <span>${weightPercent}%</span>
      </div>
    `;

    // Add connection type badge for deep connections
    if (isDeepConnection && item.connection_type) {
      const connectionTypeLabel = item.connection_type.replace(/_/g, ' ');
      metaHTML += `
        <span class="connection-type">${connectionTypeLabel}</span>
      `;
    }

    // Add relationship axis for deep connections
    if (isDeepConnection && item.relationship_axis && item.relationship_axis.length === 2) {
      metaHTML += `
        <div class="relationship-axis">
          <span>${item.relationship_axis[0]}</span>
          <span class="arrow">→</span>
          <span>${item.relationship_axis[1]}</span>
        </div>
      `;
    }

    let additionalHTML = '';

    // Add deep explanation for Layer 2
    if (isDeepConnection && item.deep_explanation) {
      additionalHTML += `
        <div class="deep-explanation">
          ${this.escapeHTML(item.deep_explanation)}
        </div>
      `;
    }

    // Add reasons if available
    if (item.reasons && item.reasons.length > 0) {
      additionalHTML += `
        <div class="connection-reasons">
          💡 ${item.reasons.join(', ')}
        </div>
      `;
    }

    return `
      <div class="connection-item ${isDeepConnection ? 'deep-connection' : ''}"
           data-message-id="${item.id}">
        <div class="connection-content">${this.escapeHTML(contentPreview)}</div>
        <div class="connection-meta">${metaHTML}</div>
        ${additionalHTML}
      </div>
    `;
  }

  attachClickHandlers() {
    const items = document.querySelectorAll('.connection-item');
    items.forEach(item => {
      item.addEventListener('click', () => {
        const messageId = item.dataset.messageId;
        // Navigate to the related message (could open in conversation or focus in graph)
        this.onConnectionClick(messageId);
      });
    });
  }

  onConnectionClick(messageId) {
    console.log('Connection clicked:', messageId);

    // If knowledge graph is available, switch to it and focus on the node
    if (window.knowledgeGraphExplorer) {
      this.hide();
      window.knowledgeGraphExplorer.show();
      window.knowledgeGraphExplorer.selectNodeById(`msg_${messageId}`);
    }
  }

  truncateContent(text, maxLength) {
    if (!text || text.length <= maxLength) return text;
    return text.substring(0, maxLength) + '...';
  }

  escapeHTML(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
}

// Global instance
window.RelatedContentWidget = RelatedContentWidget;
window.relatedContentWidget = null;

// Auto-initialize
document.addEventListener('DOMContentLoaded', () => {
  if (typeof window !== 'undefined') {
    window.relatedContentWidget = new RelatedContentWidget();
    console.log('✅ Related Content Widget loaded!');
  }
});

export { RelatedContentWidget };
