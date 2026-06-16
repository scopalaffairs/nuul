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
            <h2>Knowledge Clusters</h2>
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
    document
      .getElementById("closeVisualization")
      .addEventListener("click", () => {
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
      Clustering...
    `;

    try {
      // Trigger background clustering
      const response = await fetch(
        `${this.apiBaseUrl}/api/analytics/clusters/refresh`,
        {
          method: "POST",
        },
      );

      if (response.ok) {
        const result = await response.json();
        console.log("Clustering started:", result);

        // Show message
        this.renderClusteringInProgress(result.estimated_time);

        // Poll for completion every 10 seconds
        this.pollForClusteringCompletion();
      } else {
        throw new Error(`Failed to start clustering: ${response.statusText}`);
      }
    } catch (error) {
      console.error("Error triggering clustering:", error);
      alert("Fehler beim Starten des Clusterings: " + error.message);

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
  }

  pollForClusteringCompletion() {
    let attempts = 0;
    const maxAttempts = 60; // 10 minutes (60 * 10 seconds)

    const pollInterval = setInterval(async () => {
      attempts++;

      try {
        const response = await fetch(
          `${this.apiBaseUrl}/api/analytics/clusters`,
        );
        const data = await response.json();

        // Check if we have new data
        if (data.status === "available" && data.last_update) {
          const lastUpdate = new Date(data.last_update || data.timestamp);
          const now = new Date();
          const ageMinutes = (now - lastUpdate) / 1000 / 60;

          // If data is less than 1 minute old, clustering just completed!
          if (ageMinutes < 1) {
            clearInterval(pollInterval);
            console.log("Clustering completed!");
            await this.loadClusterHealth();

            const refreshBtn = document.getElementById("refreshClusters");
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
        }

        // Stop after max attempts
        if (attempts >= maxAttempts) {
          clearInterval(pollInterval);
          console.warn("Polling timeout - clustering may still be running");

          const refreshBtn = document.getElementById("refreshClusters");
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
      } catch (error) {
        console.error("Polling error:", error);
      }
    }, 10000); // Poll every 10 seconds
  }

  renderClusteringInProgress(estimatedTime) {
    const statusBar = document.getElementById("healthStatusBar");
    statusBar.innerHTML = `
      <div class="status-indicator" style="background: rgba(139, 92, 246, 0.2); border-left: 4px solid #8b5cf6;">
        <span class="status-icon">🔄</span>
        <div class="status-content">
          <span class="status-label"><strong>Clustering läuft...</strong></span>
          <div class="status-details">
            Geschätzte Zeit: ${estimatedTime} | Daten werden automatisch aktualisiert
          </div>
        </div>
        <div class="health-bar">
          <div class="health-progress indeterminate" style="width: 100%; background: #8b5cf6;"></div>
        </div>
      </div>
    `;
  }

  renderNoData() {
    const statusBar = document.getElementById("healthStatusBar");
    statusBar.innerHTML = `
      <div class="status-indicator" style="background: rgba(239, 68, 68, 0.2); border-left: 4px solid #ef4444;">
        <span class="status-icon">⚠️</span>
        <div class="status-content">
          <span class="status-label"><strong>Keine Cluster-Daten</strong></span>
          <div class="status-details">
            Noch kein Clustering durchgeführt. Klicke "Refresh" um zu starten.
          </div>
        </div>
      </div>
    `;

    document.getElementById("clustersGrid").innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">📊</div>
        <div class="empty-text">Keine Cluster verfügbar</div>
        <div class="empty-subtext">Klicke auf "Refresh" um Clustering zu starten</div>
      </div>
    `;
  }

  async loadClusterHealth() {
    try {
      // Load from persistent cache (fast!)
      const response = await fetch(`${this.apiBaseUrl}/api/analytics/clusters`);

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }

      const data = await response.json();

      // Check if we have actual cached data
      if (data.status === "available" && data.clusters) {
        // Transform cached pgvector cluster data
        const clusterArray = Object.entries(data.clusters).map(
          ([id, clusterData]) => ({
            cluster_id: parseInt(id),
            message_count: clusterData.message_count || 0,
            quality_score: clusterData.quality_score || 0.7,
            conversation_count: clusterData.conversation_count || 0,
          }),
        );

        // Single source of truth: derive status + grade from the quality score
        // so the header can never show "GOOD" next to "Poor" again.
        const overall = data.quality_metrics?.overall_quality_score || 0.75;
        const rating = this._qualityRating(overall);
        const lastUpdate = data.last_update || data.timestamp;
        const transformedData = {
          status: rating.status,
          health_score: overall,
          overall_quality: overall,
          quality_grade: rating.grade,
          quality_label: rating.label,
          cluster_count: data.cluster_count || clusterArray.length,
          message_count: data.message_count || 0,
          cluster_details: clusterArray,
          last_update: lastUpdate,
          recommendations: this._buildRecommendations(lastUpdate),
          metrics: data.quality_metrics || {},
        };

        this.healthData = transformedData;
        this.clusters = transformedData.cluster_details;

        this.renderHealthStatus(transformedData);
        this.renderMetrics(transformedData);
        this.renderClusters(transformedData.cluster_details);
        this.renderRecommendations(transformedData.recommendations);
      } else {
        // No cached data available
        this.renderNoData();
      }
    } catch (error) {
      console.error("Error loading cluster data:", error);
      this.renderError(error.message);
    }
  }

  showDemoData() {
    // Show demo data when API is slow/unavailable
    const demoData = {
      status: "demo",
      health_score: 0.75,
      overall_quality: 0.75,
      quality_grade: "Demo",
      cluster_count: 10,
      message_count: 17966,
      cluster_details: [
        {
          cluster_id: 0,
          message_count: 673,
          quality_score: 0.65,
          conversation_count: 543,
        },
        {
          cluster_id: 1,
          message_count: 2184,
          quality_score: 0.7,
          conversation_count: 985,
        },
        {
          cluster_id: 2,
          message_count: 2925,
          quality_score: 0.8,
          conversation_count: 1465,
        },
        {
          cluster_id: 3,
          message_count: 1242,
          quality_score: 0.68,
          conversation_count: 440,
        },
        {
          cluster_id: 4,
          message_count: 1144,
          quality_score: 0.72,
          conversation_count: 392,
        },
        {
          cluster_id: 5,
          message_count: 1619,
          quality_score: 0.75,
          conversation_count: 651,
        },
        {
          cluster_id: 6,
          message_count: 2345,
          quality_score: 0.78,
          conversation_count: 892,
        },
        {
          cluster_id: 7,
          message_count: 3534,
          quality_score: 0.82,
          conversation_count: 1245,
        },
        {
          cluster_id: 8,
          message_count: 1169,
          quality_score: 0.71,
          conversation_count: 487,
        },
        {
          cluster_id: 9,
          message_count: 1131,
          quality_score: 0.69,
          conversation_count: 423,
        },
      ],
      recommendations: [
        "⚠️ Zeige Demo-Daten - API ist zu langsam",
        "Das vollständige Clustering dauert mehrere Minuten",
        "Für echte Daten: Cluster-Cache implementieren oder Datenmenge reduzieren",
      ],
      metrics: {},
    };

    this.healthData = demoData;
    this.clusters = demoData.cluster_details;

    this.renderHealthStatus(demoData);
    this.renderMetrics(demoData);
    this.renderClusters(demoData.cluster_details);
    this.renderRecommendations(demoData.recommendations);
  }

  // Coherent quality rating: one score -> one status, label, grade, color.
  _qualityRating(score) {
    const s = Math.max(0, Math.min(1, score || 0));
    if (s >= 0.85) return { status: "excellent", label: "Sehr gut", grade: "A", color: "#10b981", icon: "✅" };
    if (s >= 0.70) return { status: "good", label: "Gut", grade: "B", color: "#3b82f6", icon: "👍" };
    if (s >= 0.55) return { status: "fair", label: "Befriedigend", grade: "C", color: "#f59e0b", icon: "⚠️" };
    return { status: "poor", label: "Schwach", grade: "D", color: "#ef4444", icon: "❌" };
  }

  _relativeAge(ts) {
    if (!ts) return "unbekannt";
    const d = new Date(ts);
    if (isNaN(d.getTime())) return String(ts);
    const sec = Math.floor((Date.now() - d.getTime()) / 1000);
    if (sec < 60) return "gerade eben";
    const min = Math.floor(sec / 60);
    if (min < 60) return `vor ${min} Min`;
    const hr = Math.floor(min / 60);
    if (hr < 24) return `vor ${hr} Std`;
    const day = Math.floor(hr / 24);
    if (day < 30) return `vor ${day} Tg`;
    return `vor ${Math.floor(day / 30)} Mon`;
  }

  _isStale(ts, maxDays = 7) {
    if (!ts) return false;
    const d = new Date(ts);
    if (isNaN(d.getTime())) return false;
    return Date.now() - d.getTime() > maxDays * 86400000;
  }

  _buildRecommendations(ts) {
    const d = ts ? new Date(ts) : null;
    const abs = d && !isNaN(d.getTime()) ? ` (${d.toLocaleString("de-DE")})` : "";
    const recs = [`Daten aktualisiert: ${this._relativeAge(ts)}${abs}`];
    if (this._isStale(ts)) {
      recs.push('⚠️ Daten älter als 7 Tage — „Refresh" für aktuelle Cluster.');
    }
    return recs;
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
      demo: { color: "#8b5cf6", icon: "🎨", label: "Demo Modus" },
      error: { color: "#ef4444", icon: "⚠️", label: "Error" },
      unknown: { color: "#64748b", icon: "❓", label: "Unknown" },
    };

    const config = statusConfig[status] || statusConfig.unknown;
    const label = data.quality_label || config.label;
    const ageStr = this._relativeAge(data.last_update);
    const stale = this._isStale(data.last_update);

    statusBar.innerHTML = `
      <div class="status-indicator" style="background: ${config.color}20; border-left: 4px solid ${config.color};">
        <span class="status-icon">${config.icon}</span>
        <div class="status-content">
          <span class="status-label">Cluster-Qualität: <strong>${label}</strong></span>
          <div class="status-details">
            <span>Score: ${data.overall_quality ? (data.overall_quality * 100).toFixed(0) + "%" : "N/A"} (Note ${qualityGrade})</span>
            <span>•</span>
            <span${stale ? ' style="color:#f59e0b"' : ""}>Stand: ${ageStr}</span>
          </div>
        </div>
        <div class="health-bar">
          <div class="health-progress" style="width: ${healthScore}%; background: ${config.color};"></div>
        </div>
      </div>
    `;
  }

  renderMetrics(data) {
    document.getElementById("metricClusters").textContent = (
      data.cluster_count || 0
    ).toLocaleString();
    document.getElementById("metricMessages").textContent = (
      data.message_count || 0
    ).toLocaleString();
    document.getElementById("metricQuality").textContent = data.overall_quality
      ? (data.overall_quality * 100).toFixed(1) + "%"
      : "N/A";
    document.getElementById("metricGrade").textContent =
      data.quality_grade || "Unknown";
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

    grid.innerHTML = clusters
      .map((cluster) => this.renderClusterCard(cluster))
      .join("");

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
    const maxMessages = Math.max(
      ...this.clusters.map((c) => c.message_count || 0),
    );
    const minSize = 80;
    const maxSize = 160;
    const size = minSize + (messageCount / (maxMessages || 1)) * (maxSize - minSize);

    // Real, varying signal even when the backend omits per-cluster metrics.
    const totalMessages = this.clusters.reduce((s, c) => s + (c.message_count || 0), 0) || 1;
    const sharePct = Math.round((messageCount / totalMessages) * 100);
    const rawTerms = cluster.top_terms || cluster.keywords || cluster.label || cluster.title;
    const termsStr = Array.isArray(rawTerms) ? rawTerms.slice(0, 4).join(" · ") : (rawTerms || "");

    return `
      <div class="cluster-card" data-cluster-id="${clusterId}">
        <div class="cluster-bubble" style="width: ${size}px; height: ${size}px; border-color: ${qualityColor};">
          <div class="cluster-id">${clusterId}</div>
          <div class="cluster-count">${messageCount}</div>
          <div class="cluster-count-label">messages</div>
        </div>
        <div class="cluster-info">
          <div class="cluster-title">${termsStr ? this.escapeHtml(termsStr) : `Cluster ${clusterId}`}</div>
          <div class="cluster-stats">
            <span class="stat">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
              </svg>
              ${conversationCount > 0 ? `${conversationCount} convos` : `${sharePct}% Anteil`}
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
    `,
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
