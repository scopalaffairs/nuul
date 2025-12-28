// agentic-ui/src/cluster-visualization.js
// Cluster Visualization Dashboard - Overview of all clusters with health metrics

import "./styles/cluster-visualization.css";

export class ClusterVisualization {
  constructor(apiBaseUrl = "http://localhost:8000") {
    this.apiBaseUrl = apiBaseUrl;
    this.clusters = [];
    this.healthData = null;
    this.init();
  }

  init() {
    this.createVisualizationHTML();
    this.setupEventListeners();
  }

  createVisualizationHTML() {
    const viz = document.createElement("div");
    viz.id = "clusterVisualization";
    viz.className = "cluster-visualization hidden";
    viz.innerHTML = `
      <div class="visualization-container">
        <!-- Header -->
        <div class="viz-header">
          <div class="header-left">
            <h2>🎨 Knowledge Clusters</h2>
            <p class="subtitle">pgvector K-means clustering overview</p>
          </div>
          <div class="header-right">
            <button id="refreshClusters" class="refresh-btn">
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <polyline points="1 4 1 10 7 10"/>
                <polyline points="23 20 23 14 17 14"/>
                <path d="M20.49 9A9 9 0 0 0 5.64 5.64L1 10m22 4l-4.64 4.36A9 9 0 0 1 3.51 15"/>
              </svg>
              Refresh
            </button>
            <button id="closeVisualization" class="close-btn">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M18 6L6 18M6 6l12 12"/>
              </svg>
            </button>
          </div>
        </div>

        <!-- Health Status Bar -->
        <div class="health-status-bar" id="healthStatusBar">
          <div class="status-loading">Loading cluster health...</div>
        </div>

        <!-- Metrics Grid -->
        <div class="metrics-grid">
          <div class="metric-card">
            <div class="metric-icon">📊</div>
            <div class="metric-content">
              <span class="metric-value" id="metricClusters">-</span>
              <span class="metric-label">Clusters</span>
            </div>
          </div>
          <div class="metric-card">
            <div class="metric-icon">💬</div>
            <div class="metric-content">
              <span class="metric-value" id="metricMessages">-</span>
              <span class="metric-label">Messages</span>
            </div>
          </div>
          <div class="metric-card">
            <div class="metric-icon">⭐</div>
            <div class="metric-content">
              <span class="metric-value" id="metricQuality">-</span>
              <span class="metric-label">Quality Score</span>
            </div>
          </div>
          <div class="metric-card">
            <div class="metric-icon">🎯</div>
            <div class="metric-content">
              <span class="metric-value" id="metricGrade">-</span>
              <span class="metric-label">Quality Grade</span>
            </div>
          </div>
        </div>

        <!-- Cluster Grid -->
        <div class="clusters-section">
          <h3 class="section-title">Cluster Overview</h3>
          <div id="clustersGrid" class="clusters-grid">
            <div class="loading-placeholder">Loading clusters...</div>
          </div>
        </div>

        <!-- Recommendations -->
        <div class="recommendations-section" id="recommendationsSection" style="display: none;">
          <h3 class="section-title">💡 Optimization Recommendations</h3>
          <div id="recommendationsList" class="recommendations-list"></div>
        </div>
      </div>
    `;
    document.body.appendChild(viz);
  }

  setupEventListeners() {
    document.getElementById("closeVisualization").addEventListener("click", () => {
      this.hide();
    });

    document.getElementById("refreshClusters").addEventListener("click", () => {
      this.refresh();
    });
  }

  async show() {
    const viz = document.getElementById("clusterVisualization");
    viz.classList.remove("hidden");
    await this.loadClusterHealth();
  }

  hide() {
    const viz = document.getElementById("clusterVisualization");
    viz.classList.add("hidden");
  }

  async refresh() {
    const refreshBtn = document.getElementById("refreshClusters");
    refreshBtn.disabled = true;
    refreshBtn.innerHTML = `
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="spinner">
        <polyline points="1 4 1 10 7 10"/>
        <polyline points="23 20 23 14 17 14"/>
        <path d="M20.49 9A9 9 0 0 0 5.64 5.64L1 10m22 4l-4.64 4.36A9 9 0 0 1 3.51 15"/>
      </svg>
      Loading...
    `;

    await this.loadClusterHealth();

    refreshBtn.disabled = false;
    refreshBtn.innerHTML = `
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <polyline points="1 4 1 10 7 10"/>
        <polyline points="23 20 23 14 17 14"/>
        <path d="M20.49 9A9 9 0 0 0 5.64 5.64L1 10m22 4l-4.64 4.36A9 9 0 0 1 3.51 15"/>
      </svg>
      Refresh
    `;
  }

  async loadClusterHealth() {
    try {
      const response = await fetch(`${this.apiBaseUrl}/api/analytics/cluster-health`);

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }

      const data = await response.json();
      this.healthData = data;
      this.clusters = data.cluster_details || [];

      this.renderHealthStatus(data);
      this.renderMetrics(data);
      this.renderClusters(data.cluster_details || []);
      this.renderRecommendations(data.recommendations || []);
    } catch (error) {
      console.error("Error loading cluster health:", error);
      this.renderError(error.message);
    }
  }

  renderHealthStatus(data) {
    const statusBar = document.getElementById("healthStatusBar");
    const status = data.status || "unknown";
    const healthScore = (data.health_score || 0) * 100;
    const qualityGrade = data.quality_grade || "Unknown";

    const statusConfig = {
      excellent: { color: "#10b981", icon: "✅", label: "Excellent" },
      good: { color: "#3b82f6", icon: "👍", label: "Good" },
      fair: { color: "#f59e0b", icon: "⚠️", label: "Fair" },
      poor: { color: "#ef4444", icon: "❌", label: "Poor" },
      error: { color: "#ef4444", icon: "⚠️", label: "Error" },
      unknown: { color: "#64748b", icon: "❓", label: "Unknown" }
    };

    const config = statusConfig[status] || statusConfig.unknown;

    statusBar.innerHTML = `
      <div class="status-indicator" style="background: ${config.color}20; border-left: 4px solid ${config.color};">
        <span class="status-icon">${config.icon}</span>
        <div class="status-content">
          <span class="status-label">Cluster Health: <strong>${config.label}</strong></span>
          <div class="status-details">
            <span>Quality Score: ${data.overall_quality ? (data.overall_quality * 100).toFixed(1) + '%' : 'N/A'}</span>
            <span>•</span>
            <span>Grade: ${qualityGrade}</span>
            <span>•</span>
            <span>Health: ${healthScore.toFixed(0)}%</span>
          </div>
        </div>
        <div class="health-bar">
          <div class="health-progress" style="width: ${healthScore}%; background: ${config.color};"></div>
        </div>
      </div>
    `;
  }

  renderMetrics(data) {
    document.getElementById("metricClusters").textContent = (data.cluster_count || 0).toLocaleString();
    document.getElementById("metricMessages").textContent = (data.message_count || 0).toLocaleString();
    document.getElementById("metricQuality").textContent = data.overall_quality
      ? (data.overall_quality * 100).toFixed(1) + '%'
      : 'N/A';
    document.getElementById("metricGrade").textContent = data.quality_grade || 'Unknown';
  }

  renderClusters(clusters) {
    const grid = document.getElementById("clustersGrid");

    if (!clusters || clusters.length === 0) {
      grid.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">📊</div>
          <div class="empty-text">No clusters found</div>
          <div class="empty-subtext">Run clustering to generate clusters</div>
        </div>
      `;
      return;
    }

    grid.innerHTML = clusters.map((cluster) => this.renderClusterCard(cluster)).join("");

    // Add click handlers
    grid.querySelectorAll(".cluster-card").forEach((card) => {
      card.addEventListener("click", (e) => {
        const clusterId = parseInt(card.dataset.clusterId);
        this.onClusterClick(clusterId);
      });
    });
  }

  renderClusterCard(cluster) {
    const clusterId = cluster.cluster_id;
    const messageCount = cluster.message_count || 0;
    const conversationCount = cluster.conversation_count || 0;
    const qualityScore = cluster.quality_score || 0;

    // Determine quality color
    let qualityColor = "#64748b";
    if (qualityScore > 0.8) qualityColor = "#10b981";
    else if (qualityScore > 0.6) qualityColor = "#3b82f6";
    else if (qualityScore > 0.4) qualityColor = "#f59e0b";
    else qualityColor = "#ef4444";

    // Calculate bubble size based on message count (min 60px, max 160px)
    const maxMessages = Math.max(...this.clusters.map(c => c.message_count || 0));
    const minSize = 80;
    const maxSize = 160;
    const size = minSize + ((messageCount / maxMessages) * (maxSize - minSize));

    return `
      <div class="cluster-card" data-cluster-id="${clusterId}">
        <div class="cluster-bubble" style="width: ${size}px; height: ${size}px; border-color: ${qualityColor};">
          <div class="cluster-id">${clusterId}</div>
          <div class="cluster-count">${messageCount}</div>
          <div class="cluster-count-label">messages</div>
        </div>
        <div class="cluster-info">
          <div class="cluster-title">Cluster ${clusterId}</div>
          <div class="cluster-stats">
            <span class="stat">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
              </svg>
              ${conversationCount} convos
            </span>
            <span class="stat quality" style="color: ${qualityColor};">
              ⭐ ${(qualityScore * 100).toFixed(0)}%
            </span>
          </div>
        </div>
      </div>
    `;
  }

  renderRecommendations(recommendations) {
    const section = document.getElementById("recommendationsSection");
    const list = document.getElementById("recommendationsList");

    if (!recommendations || recommendations.length === 0) {
      section.style.display = "none";
      return;
    }

    section.style.display = "block";
    list.innerHTML = recommendations
      .map(
        (rec) => `
      <div class="recommendation-item">
        <div class="rec-icon">💡</div>
        <div class="rec-content">${this.escapeHtml(rec)}</div>
      </div>
    `
      )
      .join("");
  }

  renderError(errorMessage) {
    const statusBar = document.getElementById("healthStatusBar");
    statusBar.innerHTML = `
      <div class="status-indicator" style="background: #ef444420; border-left: 4px solid #ef4444;">
        <span class="status-icon">⚠️</span>
        <div class="status-content">
          <span class="status-label"><strong>Error Loading Clusters</strong></span>
          <div class="status-details">${this.escapeHtml(errorMessage)}</div>
        </div>
      </div>
    `;

    document.getElementById("clustersGrid").innerHTML = `
      <div class="empty-state error">
        <div class="empty-icon">⚠️</div>
        <div class="empty-text">Failed to load cluster data</div>
        <div class="empty-subtext">${this.escapeHtml(errorMessage)}</div>
        <button onclick="clusterVisualization.refresh()" class="retry-btn">Retry</button>
      </div>
    `;
  }

  onClusterClick(clusterId) {
    console.log(`Cluster ${clusterId} clicked`);
    // TODO: Open cluster explorer for this cluster
    // if (window.clusterExplorer) {
    //   window.clusterExplorer.show(clusterId);
    // }
  }

  escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }
}

// Global instance
window.clusterVisualization = new ClusterVisualization();
