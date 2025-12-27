/**
 * Message View - Shows a single message with full details
 *
 * Accessed via /message/:id route
 * Displays:
 * - Full message content (markdown rendered)
 * - Related messages (KB edges)
 * - Tags
 * - Classification info
 */

import markdownRenderer from '../utils/markdownRenderer.js';

export class MessageView {
  constructor(apiBaseUrl = 'http://localhost:8000') {
    this.apiBaseUrl = apiBaseUrl;
    this.messageId = null;
    this.message = null;
    this.relatedMessages = [];
    this.isLoading = false;

    console.log('📄 MessageView initialized');
  }

  /**
   * Render the message view
   * @param {Object} params - Route parameters
   * @param {string} params.id - Message ID to display
   */
  async render(params) {
    this.messageId = params.id;

    if (!this.messageId) {
      console.error('❌ No message ID provided');
      return;
    }

    console.log(`📄 Loading message view for ID: ${this.messageId}`);

    // Show loading state
    this.showLoading();

    // Load data
    await this.loadData();

    // Render content
    this.renderContent();
  }

  /**
   * Load message data from API
   */
  async loadData() {
    this.isLoading = true;

    try {
      // Get message details (using search for now, could be dedicated endpoint)
      const searchResponse = await fetch(
        `${this.apiBaseUrl}/api/analytics/search?query=&limit=200`,
        {
          method: 'GET',
          headers: { 'Content-Type': 'application/json' },
          signal: AbortSignal.timeout(10000)
        }
      );

      if (searchResponse.ok) {
        const data = await searchResponse.json();
        const messages = data.results || [];
        this.message = messages.find(m =>
          m.message_id === this.messageId ||
          m.id === this.messageId
        );

        if (this.message) {
          console.log('✅ Message loaded:', this.message.message_id);

          // Load related messages via KB edges
          await this.loadRelatedMessages();
        } else {
          console.warn(`⚠️ Message not found: ${this.messageId}`);
        }
      }
    } catch (error) {
      console.error('❌ Failed to load message:', error);
      this.message = null;
    } finally {
      this.isLoading = false;
    }
  }

  /**
   * Load related messages via KB edges
   */
  async loadRelatedMessages() {
    if (!this.message) return;

    try {
      const response = await fetch(
        `${this.apiBaseUrl}/api/kb/${this.message.message_id || this.message.id}/related?k=10&min_weight=0.15`,
        {
          method: 'GET',
          headers: { 'Content-Type': 'application/json' },
          signal: AbortSignal.timeout(5000)
        }
      );

      if (response.ok) {
        const data = await response.json();
        this.relatedMessages = data.related_items || [];
        console.log(`✅ Found ${this.relatedMessages.length} related messages`);
      }
    } catch (error) {
      console.warn('⚠️ Failed to load related messages:', error.message);
      this.relatedMessages = [];
    }
  }

  /**
   * Show loading state
   */
  showLoading() {
    const container = document.getElementById('view-message');
    if (!container) return;

    container.innerHTML = `
      <div class="message-view loading">
        <div class="spinner"></div>
        <p>Loading message...</p>
      </div>
    `;
  }

  /**
   * Render the message view content
   */
  renderContent() {
    const container = document.getElementById('view-message');
    if (!container) return;

    if (!this.message) {
      container.innerHTML = `
        <div class="message-view error">
          <h2>Message Not Found</h2>
          <p>The message with ID "${this.escapeHTML(this.messageId)}" could not be found.</p>
          <a href="/" class="btn-primary">← Back to Chat</a>
        </div>
      `;
      return;
    }

    container.innerHTML = `
      <div class="message-view">
        <!-- Header -->
        <header class="message-header">
          <a href="/" class="back-link">← Back</a>
          <div class="message-meta-header">
            <span class="message-date">
              ${this.message.created_at
                ? new Date(this.message.created_at).toLocaleDateString('de-DE', {
                    year: 'numeric',
                    month: 'long',
                    day: 'numeric',
                    hour: '2-digit',
                    minute: '2-digit'
                  })
                : 'Unknown date'
              }
            </span>
            ${this.message.role ? `<span class="message-role badge">${this.message.role}</span>` : ''}
          </div>
        </header>

        <!-- Main Content -->
        <div class="message-content-container">
          <!-- Message Content -->
          <article class="message-content-main">
            ${markdownRenderer.render(this.message.content || '')}
          </article>

          <!-- Sidebar -->
          <aside class="message-sidebar">
            <!-- Tags -->
            ${this.message.tags && this.message.tags.length > 0 ? `
              <section class="message-section">
                <h3>🏷️ Tags</h3>
                <div class="tag-list">
                  ${this.message.tags.map(tag => `
                    <a href="/tag/${encodeURIComponent(tag)}" class="tag tag-clickable">
                      ${this.escapeHTML(tag)}
                    </a>
                  `).join('')}
                </div>
              </section>
            ` : ''}

            <!-- Classification -->
            ${this.message.classification_intent || this.message.intent ? `
              <section class="message-section">
                <h3>📊 Classification</h3>
                <div class="classification-info">
                  ${this.message.classification_intent || this.message.intent
                    ? `<div class="intent badge-info">${this.message.classification_intent || this.message.intent}</div>`
                    : ''
                  }
                  ${this.message.confidence
                    ? `<div class="confidence">Confidence: ${Math.round(this.message.confidence * 100)}%</div>`
                    : ''
                  }
                </div>
              </section>
            ` : ''}

            <!-- Related Messages -->
            ${this.relatedMessages.length > 0 ? `
              <section class="message-section">
                <h3>🔗 Related Messages</h3>
                <div class="related-messages-list">
                  ${this.relatedMessages.slice(0, 5).map(rel => `
                    <a href="/message/${rel.id}" class="related-message-card">
                      <div class="related-title">${this.extractTitle(rel.content)}</div>
                      <div class="related-meta">
                        <span class="related-weight">${Math.round(rel.weight * 100)}%</span>
                        ${rel.connection_type ? `<span class="badge-sm">${rel.connection_type}</span>` : ''}
                      </div>
                      ${rel.deep_explanation ? `
                        <div class="related-explanation">${this.escapeHTML(rel.deep_explanation)}</div>
                      ` : ''}
                    </a>
                  `).join('')}
                </div>
              </section>
            ` : ''}
          </aside>
        </div>
      </div>
    `;
  }

  /**
   * Extract title from content (first line or first 50 chars)
   */
  extractTitle(content) {
    if (!content) return 'Untitled';
    const firstLine = content.split('\n')[0];
    return firstLine.length > 50
      ? this.escapeHTML(firstLine.substring(0, 50)) + '...'
      : this.escapeHTML(firstLine);
  }

  /**
   * Escape HTML
   */
  escapeHTML(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
}

export default MessageView;
