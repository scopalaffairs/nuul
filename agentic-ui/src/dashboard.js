import { ClusterExplorer } from "./cluster-explorer.js";
import "./styles/dashboard.css";
import { KnowledgeGraphExplorer } from "./knowledge-graph-explorer.js";

export class DashboardModule {
  constructor(apiBaseUrl = "http://localhost:8000") {
    this.apiBaseUrl = apiBaseUrl;
    this.isVisible = false;
    this.refreshInterval = null;
    this.charts = {};

    this.clusterExplorer = new ClusterExplorer(apiBaseUrl);

    this.init();
  }

  init() {
    this.createDashboardHTML();
    this.loadChartJS();
    this.setupEventListeners();
  }

  createDashboardHTML() {
    const dashboardHTML = `
      <div id="dashboardOverlay" class="dashboard-overlay hidden">
        <div class="dashboard-container">
          <div class="dashboard-header">
            <h1>🧠 Agentic Knowledge Dashboard</h1>
            <div class="dashboard-controls">
              <span id="lastUpdated" class="last-updated">Loading...</span>
              <button id="refreshDashboard" class="dashboard-btn refresh-btn">🔄</button>
              <button id="closeDashboard" class="dashboard-btn close-btn">✕</button>
            </div>
          </div>

          <div class="dashboard-content">
            <!-- Stats Grid -->
            <div class="stats-grid">
              <div class="stat-card">
                <div class="stat-value" id="totalMessages">-</div>
                <div class="stat-label">Messages</div>
                <div class="stat-sublabel" id="recentMessages">- this week</div>
              </div>
              <div class="stat-card">
                <div class="stat-value" id="totalConversations">-</div>
                <div class="stat-label">Conversations</div>
                <div class="stat-sublabel" id="bulkImported">- bulk imported</div>
              </div>
              <div class="stat-card">
                <div class="stat-value" id="uniqueTags">-</div>
                <div class="stat-label">Unique Tags</div>
                <div class="stat-sublabel" id="totalTags">- total</div>
              </div>
              <div class="stat-card">
                <div class="stat-value" id="classificationCoverage">-%</div>
                <div class="stat-label">Classified</div>
                <div class="stat-sublabel" id="totalClassifications">- classified</div>
              </div>
            </div>

            <div class="dashboard-card">
    <h2>🕸️ Knowledge Graph</h2>
    <div class="graph-preview">
      <div class="graph-stats-mini">
        <div class="stat-mini">
          <span class="stat-value" id="graphNodeCount">0</span>
          <span class="stat-label">Nodes</span>
        </div>
        <div class="stat-mini">
          <span class="stat-value" id="graphConnectionCount">0</span>
          <span class="stat-label">Connections</span>
        </div>
      </div>
      <button id="openFullKnowledgeGraph" class="explore-btn">
        🕸️ Explore Graph
      </button>
    </div>
  </div>

            <!-- Main Content Grid -->
            <div class="dashboard-grid">
              <!-- Clusters -->
              <div class="dashboard-card">
                <h2>
                  🧠 Dynamic Clusters
                  <span id="clusterStatus" class="status-indicator offline"></span>
                  <span id="clusterCount">0 clusters</span>
                </h2>
                <div id="clustersContainer" class="clusters-container">
                  <div class="loading-placeholder">Loading clusters...</div>
                </div>
              </div>

              <!-- Classification Charts -->
              <div class="dashboard-card">
                <h2>📊 Classifications</h2>
                <div class="chart-tabs">
                  <button class="chart-tab active" data-chart="intent">Intents</button>
                  <button class="chart-tab" data-chart="confidence">Confidence</button>
                </div>
                <div class="chart-container">
                  <canvas id="classificationChart"></canvas>
                </div>
              </div>

              <!-- Recent Activity -->
              <div class="dashboard-card">
                <h2>⚡ Recent Activity</h2>
                <div id="activityFeed" class="activity-feed">
                  <div class="loading-placeholder">Loading activity...</div>
                </div>
              </div>

              <!-- Popular Tags -->
              <div class="dashboard-card">
                <h2>🔥 Popular Tags</h2>
                <div id="popularTags" class="tags-container">
                  <div class="loading-placeholder">Loading tags...</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    `;

    document.body.insertAdjacentHTML("beforeend", dashboardHTML);
  }

  async loadChartJS() {
    if (typeof Chart === "undefined") {
      return new Promise((resolve) => {
        const script = document.createElement("script");
        script.src =
          "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/3.9.1/chart.min.js";
        script.onload = resolve;
        document.head.appendChild(script);
      });
    }
  }

  setupEventListeners() {
    document.getElementById("closeDashboard").addEventListener("click", () => {
      this.hide();
    });

    document
      .getElementById("refreshDashboard")
      .addEventListener("click", () => {
        this.refresh();
      });

    document.querySelectorAll(".chart-tab").forEach((tab) => {
      tab.addEventListener("click", (e) => {
        const chartType = e.target.dataset.chart;
        this.switchChart(chartType);
      });
    });

    document
      .getElementById("dashboardOverlay")
      .addEventListener("click", (e) => {
        if (e.target.id === "dashboardOverlay") {
          this.hide();
        }
      });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.isVisible) {
        this.hide();
      }
    });

    document
      .getElementById("openFullKnowledgeGraph")
      .addEventListener("click", () => {
        if (window.knowledgeGraphExplorer) {
          window.knowledgeGraphExplorer.show();
        }
      });
  }

  async show() {
    this.isVisible = true;
    document.getElementById("dashboardOverlay").classList.remove("hidden");
    document.body.style.overflow = "hidden"; // Prevent background scrolling

    await this.loadData();
    this.startAutoRefresh();
  }

  hide() {
    this.isVisible = false;
    document.getElementById("dashboardOverlay").classList.add("hidden");
    document.body.style.overflow = "";

    this.stopAutoRefresh();
  }

  async loadData() {
    try {
      this.setLoadingState(true);
      console.log("🔄 Loading dashboard data...");

      let statsData = {};
      try {
        const statsResponse = await fetch(
          `${this.apiBaseUrl}/api/analytics/stats`,
          {
            method: "GET",
            headers: { "Content-Type": "application/json" },
            timeout: 5000,
          }
        );

        if (statsResponse.ok) {
          statsData = await statsResponse.json();
          console.log("✅ Stats loaded:", statsData);
        } else {
          console.warn("⚠️ Stats endpoint failed:", statsResponse.status);
        }
      } catch (error) {
        console.warn("⚠️ Stats endpoint error:", error.message);
      }

      this.updateStats(statsData);

      await Promise.all([
        this.loadClusters().catch((e) =>
          console.warn("Clusters failed:", e.message)
        ),
        this.loadClassifications().catch((e) =>
          console.warn("Classifications failed:", e.message)
        ),
        this.loadRecentActivity().catch((e) =>
          console.warn("Activity failed:", e.message)
        ),
        this.loadPopularTags().catch((e) =>
          console.warn("Tags failed:", e.message)
        ),
      ]);

      this.setLoadingState(false);
      this.updateTimestamp();
      console.log("✅ Dashboard data loaded successfully");
    } catch (error) {
      console.error("❌ Dashboard data loading failed:", error);
      this.setLoadingState(false);
      this.showError("Failed to load dashboard data: " + error.message);

      this.updateStats({
        messages: 0,
        conversations: 0,
        unique_tags: 0,
        classifications: 0,
      });
    }
  }

  updateStats(stats) {
    console.log("📊 Updating stats with:", stats);

    document.getElementById("totalMessages").textContent =
      stats.messages || stats.total_messages || 0;
    document.getElementById("totalConversations").textContent =
      stats.conversations || stats.total_conversations || 0;
    document.getElementById("uniqueTags").textContent = stats.unique_tags || 0;
    document.getElementById("recentMessages").textContent = `${
      stats.recent_messages_7d || stats.recent_messages || 0
    } this week`;
    document.getElementById("bulkImported").textContent = `${
      stats.bulk_import_messages || 0
    } bulk imported`;
    document.getElementById("totalTags").textContent = `${
      stats.tags || stats.total_tags || 0
    } total`;

    const totalMsgs = stats.messages || stats.total_messages || 0;
    const totalClass =
      stats.classifications || stats.total_classifications || 0;
    const coverage =
      totalMsgs > 0 ? ((totalClass / totalMsgs) * 100).toFixed(1) : 0;

    document.getElementById(
      "classificationCoverage"
    ).textContent = `${coverage}%`;
    document.getElementById(
      "totalClassifications"
    ).textContent = `${totalClass} classified`;

    console.log("✅ Stats updated successfully");
  }

  async loadClusters() {
    try {
      console.log("🧠 Loading clusters...");
      const response = await fetch(
        `${this.apiBaseUrl}/api/analytics/clusters`,
        {
          method: "GET",
          headers: { "Content-Type": "application/json" },
          signal: AbortSignal.timeout(5000),
        }
      );

      const statusEl = document.getElementById("clusterStatus");
      const countEl = document.getElementById("clusterCount");
      const containerEl = document.getElementById("clustersContainer");

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const data = await response.json();
      console.log("✅ Clusters loaded:", data);

      if (
        data.status === "available" &&
        data.clusters &&
        data.clusters.length > 0
      ) {
        statusEl.className = "status-indicator online";
        countEl.textContent = `${
          data.cluster_count || data.clusters.length
        } clusters`;

        let data_clusters_sorted = data.clusters.sort(
          (a, b) => a.cluster_id - b.cluster_id
        );

        containerEl.innerHTML = data_clusters_sorted
          .map(
            (cluster) => `
          <div class="cluster-item clickable" data-cluster-id="${
            cluster.cluster_id
          }" onclick="dashboard.openCluster(${cluster.cluster_id})">
            <div class="cluster-header">
              <span class="cluster-id">Cluster ${cluster.cluster_id}</span>
              <span class="cluster-usage">${
                cluster.tag_count || cluster.tags?.length || 0
              } tags</span>
            </div>
            <div class="cluster-tags">
              ${(cluster.tags || [])
                .slice(0, 8)
                .map(
                  (tag) => `
                <span class="tag">${
                  typeof tag === "string" ? tag : tag.tag || tag
                }</span>
              `
                )
                .join("")}
            </div>
            <div class="cluster-actions">
              <button class="explore-btn" onclick="event.stopPropagation(); dashboard.openCluster(${
                cluster.cluster_id
              })">
                🔍 Explore
              </button>
            </div>
          </div>
        `
          )
          .join("");
      } else {
        statusEl.className = "status-indicator offline";
        countEl.textContent = "No clusters";
        containerEl.innerHTML =
          '<div class="loading-placeholder">No clustering data available. Run clustering to see insights.</div>';
      }
    } catch (error) {
      console.error("❌ Failed to load clusters:", error);

      const statusEl = document.getElementById("clusterStatus");
      const countEl = document.getElementById("clusterCount");
      const containerEl = document.getElementById("clustersContainer");

      statusEl.className = "status-indicator offline";
      countEl.textContent = "Unavailable";
      containerEl.innerHTML =
        '<div class="loading-placeholder">Clustering service unavailable</div>';
    }
  }

  async loadClassifications() {
    try {
      console.log("📊 Loading classifications...");

      const mockIntentData = [
        { label: "project_idea", count: 15 },
        { label: "question", count: 12 },
        { label: "creative_thought", count: 8 },
        { label: "technical_query", count: 6 },
        { label: "personal_reflection", count: 4 },
      ];

      this.createClassificationChart("intent", mockIntentData);
      console.log("✅ Classifications chart created (mock data)");
    } catch (error) {
      console.error("❌ Failed to load classifications:", error);

      // Show error in chart area
      const chartContainer = document.querySelector(".chart-container");
      if (chartContainer) {
        chartContainer.innerHTML =
          '<div class="loading-placeholder">Classification charts temporarily unavailable</div>';
      }
    }
  }

  async loadRecentActivity() {
    try {
      console.log("⚡ Loading recent activity...");

      const activityEl = document.getElementById("activityFeed");

      try {
        const response = await fetch(`${this.apiBaseUrl}/api/analytics/stats`, {
          signal: AbortSignal.timeout(3000),
        });

        let recentCount = 0;
        if (response.ok) {
          const stats = await response.json();
          recentCount = stats.recent_messages_7d || 0;
        }

        activityEl.innerHTML = `
          <div class="activity-item">
            <div class="activity-icon chat">💬</div>
            <div class="activity-content">
              <div class="activity-text">${recentCount} messages processed this week</div>
              <div class="activity-meta">System Activity • Recent</div>
            </div>
          </div>
          <div class="activity-item">
            <div class="activity-icon bulk">📁</div>
            <div class="activity-content">
              <div class="activity-text">Knowledge classification active</div>
              <div class="activity-meta">AI Processing • Ongoing</div>
            </div>
          </div>
          <div class="activity-item">
            <div class="activity-icon chat">🧠</div>
            <div class="activity-content">
              <div class="activity-text">Dynamic clustering available</div>
              <div class="activity-meta">Analytics • Ready</div>
            </div>
          </div>
        `;

        console.log("✅ Activity loaded");
      } catch (error) {
        activityEl.innerHTML = `
          <div class="loading-placeholder">
            Activity feed temporarily unavailable
          </div>
        `;
      }
    } catch (error) {
      console.error("❌ Failed to load activity:", error);
    }
  }

  async loadPopularTags() {
    try {
      console.log("🔥 Loading popular tags...");

      const tagsEl = document.getElementById("popularTags");

      try {
        const response = await fetch(
          `${this.apiBaseUrl}/api/analytics/search?query=*&limit=1`,
          {
            signal: AbortSignal.timeout(3000),
          }
        );

        if (response.ok) {
          console.log("✅ Search endpoint available for tag extraction");
        }
      } catch (e) {
        console.log("⚠️ Search endpoint not available");
      }

      const mockTags = [
        { tag: "project_idea", count: 15 },
        { tag: "startup", count: 12 },
        { tag: "ai", count: 10 },
        { tag: "creative", count: 8 },
        { tag: "technical", count: 6 },
        { tag: "business", count: 5 },
        { tag: "development", count: 4 },
        { tag: "innovation", count: 3 },
        { tag: "planning", count: 2 },
        { tag: "research", count: 1 },
      ];

      tagsEl.innerHTML = mockTags
        .map(
          (item) => `
        <span class="tag ${item.count > 10 ? "high-usage" : ""}">${item.tag} (${
            item.count
          })</span>
      `
        )
        .join("");

      console.log("✅ Tags loaded (placeholder data)");
    } catch (error) {
      console.error("❌ Failed to load tags:", error);
      const tagsEl = document.getElementById("popularTags");
      tagsEl.innerHTML =
        '<div class="loading-placeholder">Tags temporarily unavailable</div>';
    }
  }

  createClassificationChart(type, data) {
    const ctx = document.getElementById("classificationChart").getContext("2d");

    if (this.charts.classification) {
      this.charts.classification.destroy();
    }

    const chartConfig = {
      type: type === "intent" ? "doughnut" : "bar",
      data: {
        labels: data.map((item) => item.label || item.range),
        datasets: [
          {
            data: data.map((item) => item.count),
            backgroundColor: [
              "#4f46e5",
              "#7c3aed",
              "#10b981",
              "#f59e0b",
              "#ef4444",
              "#6366f1",
              "#8b5cf6",
              "#06b6d4",
              "#84cc16",
              "#f97316",
            ],
            borderWidth: 2,
            borderColor: "#ffffff",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              font: { size: 10 },
              padding: 10,
            },
          },
        },
      },
    };

    if (type === "intent") {
      chartConfig.options.cutout = "60%";
    } else {
      chartConfig.options.scales = {
        y: { beginAtZero: true },
        x: { display: false },
      };
    }

    this.charts.classification = new Chart(ctx, chartConfig);
  }

  switchChart(chartType) {
    document.querySelectorAll(".chart-tab").forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.chart === chartType);
    });

    const data =
      chartType === "intent"
        ? [
            { label: "project_idea", count: 15 },
            { label: "question", count: 12 },
            { label: "creative", count: 8 },
            { label: "technical", count: 6 },
            { label: "personal", count: 4 },
          ]
        : [
            { range: "High (90-100%)", count: 8 },
            { range: "Medium (70-89%)", count: 15 },
            { range: "Low (50-69%)", count: 12 },
            { range: "Very Low (<50%)", count: 5 },
          ];

    this.createClassificationChart(chartType, data);
  }

  setLoadingState(loading) {
    const refreshBtn = document.getElementById("refreshDashboard");
    if (loading) {
      refreshBtn.textContent = "🔄";
      refreshBtn.style.animation = "spin 1s linear infinite";
    } else {
      refreshBtn.textContent = "🔄";
      refreshBtn.style.animation = "";
    }
  }

  updateTimestamp() {
    const now = new Date();
    document.getElementById(
      "lastUpdated"
    ).textContent = `Updated: ${now.toLocaleTimeString()}`;
  }

  async refresh() {
    console.log("🔄 Refreshing dashboard...");
    await this.loadData();
  }

  startAutoRefresh() {
    this.stopAutoRefresh();
    this.refreshInterval = setInterval(() => {
      if (this.isVisible && !document.hidden) {
        console.log("⏰ Auto-refreshing dashboard...");
        this.refresh();
      }
    }, 60000);
  }

  stopAutoRefresh() {
    if (this.refreshInterval) {
      clearInterval(this.refreshInterval);
      this.refreshInterval = null;
    }
  }

  showError(message) {
    console.error("Dashboard error:", message);
  }

  openCluster(clusterId) {
    console.log(`🔍 Opening cluster ${clusterId} for exploration`);
    this.clusterExplorer.show(clusterId);
  }
}

window.dashboard = null;

const spinStyle = document.createElement("style");
spinStyle.textContent = `
  @keyframes spin {
    0% { transform: rotate(0deg); }
    100% { transform: rotate(360deg); }
  }
`;
document.head.appendChild(spinStyle);
