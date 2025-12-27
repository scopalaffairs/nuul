/**
 * Tag View - Shows all content filtered by a specific tag
 *
 * Accessed via /tag/:tagname route
 * Displays:
 * - All messages with this tag
 * - Related tags (co-occurrence)
 * - Tag statistics
 */

import { TagRenderer } from '../utils/tag-renderer.js';

export class TagView {
  constructor(apiBaseUrl = 'http://localhost:8000') {
    this.apiBaseUrl = apiBaseUrl;
    this.tagName = null;
    this.messages = [];
    this.relatedTags = [];
    this.tagStats = null;
    this.isLoading = false;

    console.log('🏷️ TagView initialized');
  }

  /**
   * Render the tag view with the given tag name
   * @param {Object} params - Route parameters
   * @param {string} params.tagname - Tag to display
   */
  async render(params) {
    this.tagName = params.tagname;

    if (!this.tagName) {
      console.error('❌ No tag name provided');
      return;
    }

    console.log(`🏷️ Loading tag view for: ${this.tagName}`);

    // Show loading state
    this.showLoading();

    // Load data
    await this.loadData();

    // Render content
    this.renderContent();
  }

  /**
   * Load tag data from API
   */
  async loadData() {
    this.isLoading = true;

    try {
      // Get all messages with this tag using the dedicated tag API endpoint
      const messagesResponse = await fetch(
        `${this.apiBaseUrl}/api/analytics/tags/messages/${encodeURIComponent(this.tagName)}?limit=200`,
        {
          method: 'GET',
          headers: { 'Content-Type': 'application/json' },
          signal: AbortSignal.timeout(10000)
        }
      );

      if (messagesResponse.ok) {
        const data = await messagesResponse.json();
        this.messages = data.messages || [];
        console.log(`✅ Found ${this.messages.length} messages with tag: ${this.tagName}`);
      } else {
        console.warn(`⚠️ Tag messages API returned ${messagesResponse.status}`);
        this.messages = [];
      }

      // Get related tags using co-occurrence API
      const cooccurrenceResponse = await fetch(
        `${this.apiBaseUrl}/api/analytics/tags/cooccurrence/${encodeURIComponent(this.tagName)}?limit=10`,
        {
          method: 'GET',
          headers: { 'Content-Type': 'application/json' },
          signal: AbortSignal.timeout(10000)
        }
      );

      if (cooccurrenceResponse.ok) {
        const data = await cooccurrenceResponse.json();
        this.relatedTags = data || [];
        console.log(`✅ Found ${this.relatedTags.length} related tags`);
      } else {
        console.warn(`⚠️ Co-occurrence API returned ${cooccurrenceResponse.status}`);
        this.relatedTags = [];
      }

      // Get tag statistics
      const statsResponse = await fetch(
        `${this.apiBaseUrl}/api/analytics/tags/stats`,
        {
          method: 'GET',
          headers: { 'Content-Type': 'application/json' },
          signal: AbortSignal.timeout(10000)
        }
      );

      if (statsResponse.ok) {
        this.tagStats = await statsResponse.json();
        console.log('✅ Loaded tag statistics');
      }

    } catch (error) {
      console.error('❌ Failed to load tag data:', error);
      this.messages = [];
      this.relatedTags = [];
      this.tagStats = null;
    } finally {
      this.isLoading = false;
    }
  }

  /**
   * Show loading state
   */
  showLoading() {
    const container = document.getElementById('view-tag');
    if (!container) return;

    container.innerHTML = `
      <div class="tag-view loading">
        <div class="spinner"></div>
        <p>Loading tag: ${this.escapeHTML(this.tagName)}...</p>
      </div>
    `;
  }

  /**
   * Render the tag view content
   */
  renderContent() {
    const container = document.getElementById('view-tag');
    if (!container) return;

    container.innerHTML = `
      <div class="tag-view">
        <!-- Header -->
        <header class="tag-header">
          <div class="tag-title">
            <a href="/" class="back-link">← Back</a>
            <h1>🏷️ ${this.escapeHTML(this.tagName)}</h1>
          </div>
          <div class="tag-stats">
            <div class="stat-primary">
              ${this.messages.length} message${this.messages.length !== 1 ? 's' : ''}
            </div>
            ${this.tagStats ? `
              <div class="stat-secondary">
                ${this.tagStats.unique_tags} total tags ·
                ${this.tagStats.average_tags_per_message.toFixed(1)} avg per message
              </div>
            ` : ''}
          </div>
        </header>

        <!-- Main Content -->
        <div class="tag-content">
          <!-- Messages List -->
          <section class="tag-messages">
            ${this.messages.length > 0
              ? this.renderMessages()
              : `<div class="empty-state">
                   <p>No messages found with tag "${this.escapeHTML(this.tagName)}"</p>
                 </div>`
            }
          </section>

          <!-- Related Tags Sidebar -->
          ${this.relatedTags.length > 0 ? `
            <aside class="related-tags">
              <h3>Related Tags</h3>
              <div class="tag-list">
                ${TagRenderer.renderWithCooccurrence(this.relatedTags)}
              </div>
            </aside>
          ` : ''}
        </div>
      </div>
    `;
  }

  /**
   * Render messages list
   */
  renderMessages() {
    return this.messages.map((msg, index) => `
      <div class="message-card" data-id="${msg.message_id || index}">
        <div class="message-meta">
          <span class="message-date">
            ${msg.created_at ? new Date(msg.created_at).toLocaleDateString('de-DE') : 'Unknown date'}
          </span>
          ${msg.role ? `<span class="message-role">${msg.role}</span>` : ''}
        </div>

        <div class="message-content">
          ${this.highlightTag(this.escapeHTML(msg.content || ''), this.tagName)}
        </div>

        ${msg.tags && msg.tags.length > 0 ? `
          <div class="message-tags">
            ${TagRenderer.render(msg.tags, {
              clickable: true,
              size: 'small',
              variant: 'default'
            })}
          </div>
        ` : ''}

        <div class="message-actions">
          <a href="/message/${msg.message_id || index}" class="action-link">View Details →</a>
        </div>
      </div>
    `).join('');
  }

  /**
   * Highlight tag occurrences in text
   */
  highlightTag(text, tag) {
    if (!text || !tag) return text;

    const regex = new RegExp(`\\b(${this.escapeRegex(tag)})\\b`, 'gi');
    return text.replace(regex, '<mark class="tag-highlight">$1</mark>');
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

  /**
   * Escape regex special characters
   */
  escapeRegex(text) {
    return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }
}

export default TagView;
