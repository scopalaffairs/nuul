import { DomUtils } from '../utils/dom-utils.js';
import Logger from '../utils/logger.js';
import sessionContext from '../services/session-context.js';
import Services from '../services/api-service.js';

/**
 * AnalyticsLens - Statistical and semantic analytics view
 *
 * Reconnected analytics channel with:
 * - Session metrics (Timeline, Top Terms, Participation Map)
 * - Clustering overlay/heatmap
 * - Quantitative (Analytics) + Qualitative (Cluster/Graph) insights merged
 */
export class AnalyticsLens {
  constructor(container) {
    this.container = container;
    this.sessionId = null;
    this.data = {
      metrics: null,
      timeline: null,
      topics: null,
      clusters: null
    };

    this.init();
  }

  init() {
    this.render();
    this.setupEventListeners();
    this.loadInitialData();

    Logger.info('[AnalyticsLens] Initialized');
  }

  render() {
    this.container.innerHTML = `
      <div class="analytics-lens">
        <!-- Header -->
        <header class="analytics-header">
          <h2 class="analytics-title">Analytics Dashboard</h2>
          <div class="analytics-actions">
            <button class="btn-refresh" id="analyticsRefresh" title="Refresh data">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
                <path d="M17.65 6.35C16.2 4.9 14.21 4 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08c-.82 2.33-3.04 4-5.65 4-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z"/>
              </svg>
            </button>
            <button class="btn-export" id="analyticsExport" title="Export analytics">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
                <path d="M19 9h-4V3H9v6H5l7 7 7-7zM5 18v2h14v-2H5z"/>
              </svg>
            </button>
          </div>
        </header>

        <!-- Main Grid: 3 Cards -->
        <div class="analytics-grid">
          <!-- Card 1: Timeline -->
          <section class="analytics-card" id="timelineCard">
            <div class="card-header">
              <h3 class="card-title">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                  <path d="M11.99 2C6.47 2 2 6.48 2 12s4.47 10 9.99 10C17.52 22 22 17.52 22 12S17.52 2 11.99 2zM12 20c-4.42 0-8-3.58-8-8s3.58-8 8-8 8 3.58 8 8-3.58 8-8 8zm.5-13H11v6l5.25 3.15.75-1.23-4.5-2.67z"/>
                </svg>
                Timeline
              </h3>
            </div>
            <div class="card-content" id="timelineContent">
              <div class="loading-state">Loading timeline...</div>
            </div>
          </section>

          <!-- Card 2: Top Terms -->
          <section class="analytics-card" id="topTermsCard">
            <div class="card-header">
              <h3 class="card-title">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                  <path d="M21 11.01L3 11v2h18zM3 16h12v2H3zM21 6H3v2.01L21 8z"/>
                </svg>
                Top Terms
              </h3>
            </div>
            <div class="card-content" id="topTermsContent">
              <div class="loading-state">Loading top terms...</div>
            </div>
          </section>

          <!-- Card 3: Participation Map -->
          <section class="analytics-card" id="participationCard">
            <div class="card-header">
              <h3 class="card-title">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                  <path d="M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5c-1.66 0-3 1.34-3 3s1.34 3 3 3zm-8 0c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5C6.34 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05 1.16.84 1.97 1.97 1.97 3.45V19h6v-2.5c0-2.33-4.67-3.5-7-3.5z"/>
                </svg>
                Participation
              </h3>
            </div>
            <div class="card-content" id="participationContent">
              <div class="loading-state">Loading participation data...</div>
            </div>
          </section>
        </div>

        <!-- Clustering Panel (Overlay with Analytics) -->
        <section class="clustering-panel" id="clusteringPanel">
          <div class="panel-header">
            <h3 class="panel-title">
              <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
                <circle cx="12" cy="12" r="3"/>
                <circle cx="6" cy="6" r="2"/>
                <circle cx="18" cy="6" r="2"/>
                <circle cx="6" cy="18" r="2"/>
                <circle cx="18" cy="18" r="2"/>
              </svg>
              Semantic Clusters
            </h3>
            <div class="panel-actions">
              <button class="btn-cluster-update" id="clusterUpdate" title="Update clusters">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                  <path d="M17.65 6.35C16.2 4.9 14.21 4 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08c-.82 2.33-3.04 4-5.65 4-3.31 0-6-2.69-6-6s2.69-6 6-6 1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z"/>
                </svg>
                Update
              </button>
            </div>
          </div>
          <div class="panel-content" id="clusteringContent">
            <div class="loading-state">Loading clusters...</div>
          </div>
        </section>
      </div>
    `;

    this.elements = {
      refresh: DomUtils.getElementById('analyticsRefresh'),
      export: DomUtils.getElementById('analyticsExport'),
      timelineContent: DomUtils.getElementById('timelineContent'),
      topTermsContent: DomUtils.getElementById('topTermsContent'),
      participationContent: DomUtils.getElementById('participationContent'),
      clusteringContent: DomUtils.getElementById('clusteringContent'),
      clusterUpdate: DomUtils.getElementById('clusterUpdate')
    };
  }

  setupEventListeners() {
    // Refresh button
    this.elements.refresh.addEventListener('click', () => {
      this.refresh();
    });

    // Export button
    this.elements.export.addEventListener('click', () => {
      this.exportAnalytics();
    });

    // Cluster update button
    this.elements.clusterUpdate.addEventListener('click', () => {
      this.updateClusters();
    });

    // Subscribe to session context changes
    sessionContext.subscribeDataChange('messages', () => {
      this.refresh();
    });
  }

  async loadInitialData() {
    const session = sessionContext.getSession();
    if (session) {
      this.sessionId = session.id || sessionContext.currentSessionId;
      await this.loadData();
    } else {
      Logger.warn('[AnalyticsLens] No active session');
    }
  }

  async loadData() {
    try {
      Logger.info('[AnalyticsLens] Loading analytics data...');

      // Get analytics from session context (with lazy loading)
      const analytics = await sessionContext.getAnalytics();

      if (analytics) {
        this.data.metrics = analytics.metrics;
        this.data.timeline = analytics.timeline;
        this.data.topics = analytics.topics;
      }

      // Get clusters
      this.data.clusters = sessionContext.getClusters();

      // Render all cards
      this.renderTimeline();
      this.renderTopTerms();
      this.renderParticipation();
      this.renderClusters();

      Logger.success('[AnalyticsLens] Analytics data loaded');
    } catch (error) {
      Logger.error('[AnalyticsLens] Failed to load analytics data:', error);
      this.showErrorState();
    }
  }

  renderTimeline() {
    const messages = sessionContext.getMessages();
    if (messages.length === 0) {
      this.elements.timelineContent.innerHTML = '<div class="empty-state">No messages yet</div>';
      return;
    }

    // Group messages by day
    const messagesByDay = this.groupMessagesByDay(messages);

    let html = '<div class="timeline-chart">';
    messagesByDay.forEach((msgs, day) => {
      const barHeight = Math.min((msgs.length / messages.length) * 100, 100);
      const userCount = msgs.filter(m => m.role === 'user').length;
      const aiCount = msgs.filter(m => m.role === 'assistant').length;

      html += `
        <div class="timeline-bar-group" title="${day}: ${msgs.length} messages">
          <div class="timeline-bars">
            <div class="timeline-bar timeline-bar-user" style="height: ${(userCount / msgs.length) * barHeight}%"></div>
            <div class="timeline-bar timeline-bar-ai" style="height: ${(aiCount / msgs.length) * barHeight}%"></div>
          </div>
          <div class="timeline-label">${this.formatDayLabel(day)}</div>
        </div>
      `;
    });
    html += '</div>';

    // Summary stats
    html += `
      <div class="timeline-stats">
        <div class="stat-item">
          <span class="stat-label">Total Messages:</span>
          <span class="stat-value">${messages.length}</span>
        </div>
        <div class="stat-item">
          <span class="stat-label">Date Range:</span>
          <span class="stat-value">${this.getDateRange(messages)}</span>
        </div>
      </div>
    `;

    this.elements.timelineContent.innerHTML = html;
  }

  renderTopTerms() {
    const messages = sessionContext.getMessages();
    if (messages.length === 0) {
      this.elements.topTermsContent.innerHTML = '<div class="empty-state">No data yet</div>';
      return;
    }

    // Extract top terms from messages
    const terms = this.extractTopTerms(messages, 15);

    let html = '<div class="top-terms-list">';
    terms.forEach((term, index) => {
      const barWidth = (term.count / terms[0].count) * 100;
      html += `
        <div class="term-item">
          <div class="term-label">${term.term}</div>
          <div class="term-bar-container">
            <div class="term-bar" style="width: ${barWidth}%"></div>
            <span class="term-count">${term.count}</span>
          </div>
        </div>
      `;
    });
    html += '</div>';

    this.elements.topTermsContent.innerHTML = html;
  }

  renderParticipation() {
    const messages = sessionContext.getMessages();
    if (messages.length === 0) {
      this.elements.participationContent.innerHTML = '<div class="empty-state">No data yet</div>';
      return;
    }

    const userMessages = messages.filter(m => m.role === 'user').length;
    const aiMessages = messages.filter(m => m.role === 'assistant').length;
    const systemMessages = messages.filter(m => m.role === 'system').length;

    const userPercent = ((userMessages / messages.length) * 100).toFixed(1);
    const aiPercent = ((aiMessages / messages.length) * 100).toFixed(1);
    const systemPercent = ((systemMessages / messages.length) * 100).toFixed(1);

    const html = `
      <div class="participation-chart">
        <div class="participation-pie">
          <svg viewBox="0 0 100 100" width="200" height="200">
            <circle cx="50" cy="50" r="40" fill="none" stroke="#3b82f6" stroke-width="20"
              stroke-dasharray="${userPercent} ${100 - userPercent}"
              transform="rotate(-90 50 50)"/>
            <circle cx="50" cy="50" r="40" fill="none" stroke="#8b5cf6" stroke-width="20"
              stroke-dasharray="${aiPercent} ${100 - aiPercent}"
              stroke-dashoffset="${-userPercent}"
              transform="rotate(-90 50 50)"/>
          </svg>
        </div>
        <div class="participation-legend">
          <div class="legend-item">
            <span class="legend-color" style="background: #3b82f6"></span>
            <span class="legend-label">User</span>
            <span class="legend-value">${userMessages} (${userPercent}%)</span>
          </div>
          <div class="legend-item">
            <span class="legend-color" style="background: #8b5cf6"></span>
            <span class="legend-label">AI</span>
            <span class="legend-value">${aiMessages} (${aiPercent}%)</span>
          </div>
          ${systemMessages > 0 ? `
          <div class="legend-item">
            <span class="legend-color" style="background: #64748b"></span>
            <span class="legend-label">System</span>
            <span class="legend-value">${systemMessages} (${systemPercent}%)</span>
          </div>` : ''}
        </div>
      </div>
    `;

    this.elements.participationContent.innerHTML = html;
  }

  renderClusters() {
    const clusters = this.data.clusters;
    if (!clusters || clusters.length === 0) {
      this.elements.clusteringContent.innerHTML = '<div class="empty-state">No clusters yet</div>';
      return;
    }

    let html = '<div class="cluster-grid">';
    clusters.forEach(cluster => {
      const quality = this.getClusterQuality(cluster);
      html += `
        <div class="cluster-card" data-cluster-id="${cluster.id}">
          <div class="cluster-header">
            <h4 class="cluster-label">${cluster.label || `Cluster ${cluster.id}`}</h4>
            <span class="cluster-quality ${quality.class}">${quality.icon}</span>
          </div>
          <div class="cluster-stats">
            <span class="cluster-size">${cluster.message_count || 0} messages</span>
          </div>
          <div class="cluster-keywords">
            ${(cluster.keywords || []).slice(0, 5).map(kw =>
              `<span class="keyword-tag">${kw}</span>`
            ).join('')}
          </div>
          <button class="cluster-explore-btn" data-cluster-id="${cluster.id}">
            Explore →
          </button>
        </div>
      `;
    });
    html += '</div>';

    this.elements.clusteringContent.innerHTML = html;

    // Add click handlers
    this.elements.clusteringContent.querySelectorAll('.cluster-explore-btn').forEach(btn => {
      btn.addEventListener('click', (e) => {
        const clusterId = e.target.dataset.clusterId;
        this.exploreCluster(clusterId);
      });
    });
  }

  // ===== UTILITY METHODS =====

  groupMessagesByDay(messages) {
    const groups = new Map();

    messages.forEach(msg => {
      const date = new Date(msg.created_at || Date.now());
      const day = date.toISOString().split('T')[0];

      if (!groups.has(day)) {
        groups.set(day, []);
      }
      groups.get(day).push(msg);
    });

    return groups;
  }

  formatDayLabel(day) {
    const date = new Date(day);
    const today = new Date();
    const diffDays = Math.floor((today - date) / (1000 * 60 * 60 * 24));

    if (diffDays === 0) return 'Today';
    if (diffDays === 1) return 'Yesterday';
    if (diffDays < 7) return date.toLocaleDateString('de-DE', { weekday: 'short' });
    return date.toLocaleDateString('de-DE', { month: 'short', day: 'numeric' });
  }

  getDateRange(messages) {
    if (messages.length === 0) return '-';

    const dates = messages.map(m => new Date(m.created_at || Date.now())).sort((a, b) => a - b);
    const first = dates[0];
    const last = dates[dates.length - 1];

    if (first.toDateString() === last.toDateString()) {
      return first.toLocaleDateString('de-DE');
    }

    return `${first.toLocaleDateString('de-DE')} - ${last.toLocaleDateString('de-DE')}`;
  }

  extractTopTerms(messages, limit = 15) {
    const termCounts = new Map();
    const stopWords = new Set(['the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with', 'is', 'are', 'was', 'were', 'der', 'die', 'das', 'und', 'oder', 'aber', 'in', 'auf', 'an', 'zu', 'für', 'von', 'mit', 'ist', 'sind', 'war', 'waren']);

    messages.forEach(msg => {
      const words = msg.content.toLowerCase()
        .split(/\W+/)
        .filter(w => w.length > 3 && !stopWords.has(w));

      words.forEach(word => {
        termCounts.set(word, (termCounts.get(word) || 0) + 1);
      });
    });

    return Array.from(termCounts.entries())
      .map(([term, count]) => ({ term, count }))
      .sort((a, b) => b.count - a.count)
      .slice(0, limit);
  }

  getClusterQuality(cluster) {
    const quality = cluster.quality_score || 0.5;

    if (quality >= 0.8) {
      return { class: 'quality-excellent', icon: '🟢' };
    } else if (quality >= 0.6) {
      return { class: 'quality-good', icon: '🟡' };
    } else {
      return { class: 'quality-poor', icon: '🔴' };
    }
  }

  // ===== ACTIONS =====

  async refresh() {
    Logger.info('[AnalyticsLens] Refreshing analytics...');
    sessionContext.clearCache(`analytics:${this.sessionId}`);
    await this.loadData();
  }

  async updateClusters() {
    try {
      Logger.info('[AnalyticsLens] Updating clusters...');
      this.elements.clusterUpdate.disabled = true;

      await Services.analytics.updateClusters();
      sessionContext.clearCache('clusters');

      // Reload data
      await this.loadData();

      Logger.success('[AnalyticsLens] Clusters updated');
    } catch (error) {
      Logger.error('[AnalyticsLens] Failed to update clusters:', error);
    } finally {
      this.elements.clusterUpdate.disabled = false;
    }
  }

  exploreCluster(clusterId) {
    Logger.info(`[AnalyticsLens] Exploring cluster: ${clusterId}`);

    // Filter messages by cluster
    sessionContext.setFilter('clusters', [clusterId]);

    // Could also open cluster explorer or switch to graph lens
    // For now, just apply filter which updates all lenses
  }

  async exportAnalytics() {
    try {
      const data = {
        session: this.sessionId,
        metrics: this.data.metrics,
        timeline: Array.from(this.groupMessagesByDay(sessionContext.getMessages()).entries()),
        topTerms: this.extractTopTerms(sessionContext.getMessages(), 30),
        clusters: this.data.clusters
      };

      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `analytics_${this.sessionId}_${Date.now()}.json`;
      a.click();
      URL.revokeObjectURL(url);

      Logger.success('[AnalyticsLens] Analytics exported');
    } catch (error) {
      Logger.error('[AnalyticsLens] Export failed:', error);
    }
  }

  handleSearch(query) {
    Logger.debug(`[AnalyticsLens] Handling search: "${query}"`);
    // Search is applied via session context filters
    // Just re-render with filtered data
    this.renderTimeline();
    this.renderTopTerms();
    this.renderParticipation();
  }

  showErrorState() {
    const errorHtml = '<div class="error-state">Failed to load analytics data</div>';
    this.elements.timelineContent.innerHTML = errorHtml;
    this.elements.topTermsContent.innerHTML = errorHtml;
    this.elements.participationContent.innerHTML = errorHtml;
    this.elements.clusteringContent.innerHTML = errorHtml;
  }

  destroy() {
    Logger.info('[AnalyticsLens] Destroyed');
  }
}

export default AnalyticsLens;
