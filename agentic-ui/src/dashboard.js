// agentic-ui/src/dashboard.js

export class DashboardModule {
  constructor(apiBaseUrl = "http://localhost:8000") {
    this.apiBaseUrl = apiBaseUrl;
    this.isVisible = false;
    this.refreshInterval = null;
    this.charts = {};

    this.init();
  }

  init() {
    this.createDashboardHTML();
    this.loadChartJS();
    this.setupEventListeners();
  }

  createDashboardHTML() {
    // Create dashboard overlay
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

    // Add to document
    document.body.insertAdjacentHTML("beforeend", dashboardHTML);

    // Add CSS
    this.addDashboardCSS();
  }

  addDashboardCSS() {
    const css = `
      .dashboard-overlay {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: rgba(0, 0, 0, 0.8);
        backdrop-filter: blur(5px);
        z-index: 9999;
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 20px;
        opacity: 0;
        transition: opacity 0.3s ease;
      }

      .dashboard-overlay:not(.hidden) {
        opacity: 1;
      }

      .dashboard-overlay.hidden {
        display: none;
      }

      .dashboard-container {
        background: white;
        border-radius: 20px;
        max-width: 1200px;
        width: 100%;
        max-height: 90vh;
        overflow: hidden;
        box-shadow: 0 25px 50px rgba(0, 0, 0, 0.3);
        animation: slideIn 0.3s ease;
      }

      @keyframes slideIn {
        from {
          transform: scale(0.9) translateY(20px);
          opacity: 0;
        }
        to {
          transform: scale(1) translateY(0);
          opacity: 1;
        }
      }

      .dashboard-header {
        background: linear-gradient(135deg, #4f46e5, #7c3aed);
        color: white;
        padding: 20px 30px;
        display: flex;
        justify-content: space-between;
        align-items: center;
      }

      .dashboard-header h1 {
        font-size: 24px;
        font-weight: 600;
        margin: 0;
      }

      .dashboard-controls {
        display: flex;
        align-items: center;
        gap: 15px;
      }

      .last-updated {
        font-size: 12px;
        opacity: 0.9;
      }

      .dashboard-btn {
        background: rgba(255, 255, 255, 0.2);
        border: none;
        color: white;
        padding: 8px 12px;
        border-radius: 8px;
        cursor: pointer;
        font-size: 14px;
        transition: background 0.2s;
      }

      .dashboard-btn:hover {
        background: rgba(255, 255, 255, 0.3);
      }

      .dashboard-content {
        padding: 30px;
        max-height: calc(90vh - 80px);
        overflow-y: auto;
      }

      .stats-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
        gap: 20px;
        margin-bottom: 30px;
      }

      .stat-card {
        background: linear-gradient(135deg, #f8fafc, #e2e8f0);
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 20px;
        text-align: center;
        transition: transform 0.2s;
      }

      .stat-card:hover {
        transform: translateY(-2px);
      }

      .stat-value {
        font-size: 32px;
        font-weight: 700;
        color: #4f46e5;
        margin-bottom: 5px;
      }

      .stat-label {
        font-size: 14px;
        color: #374151;
        font-weight: 500;
        margin-bottom: 3px;
      }

      .stat-sublabel {
        font-size: 11px;
        color: #6b7280;
      }

      .dashboard-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
        gap: 20px;
      }

      .dashboard-card {
        background: white;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 20px;
      }

      .dashboard-card h2 {
        font-size: 16px;
        font-weight: 600;
        color: #374151;
        margin-bottom: 15px;
        display: flex;
        align-items: center;
        gap: 8px;
      }

      .status-indicator {
        width: 8px;
        height: 8px;
        border-radius: 50%;
        display: inline-block;
      }

      .status-indicator.online {
        background: #10b981;
      }

      .status-indicator.offline {
        background: #ef4444;
      }

      .clusters-container {
        display: grid;
        gap: 10px;
        max-height: 300px;
        overflow-y: auto;
      }

      .cluster-item {
        background: linear-gradient(135deg, #f8fafc, #e2e8f0);
        border: 1px solid #cbd5e1;
        border-radius: 8px;
        padding: 12px;
      }

      .cluster-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 8px;
      }

      .cluster-id {
        background: #4f46e5;
        color: white;
        padding: 2px 8px;
        border-radius: 12px;
        font-size: 10px;
        font-weight: 600;
      }

      .cluster-usage {
        font-size: 10px;
        color: #6b7280;
      }

      .cluster-tags {
        display: flex;
        flex-wrap: wrap;
        gap: 4px;
      }

      .tag {
        background: rgba(79, 70, 229, 0.1);
        color: #4f46e5;
        padding: 2px 6px;
        border-radius: 4px;
        font-size: 9px;
        font-weight: 500;
      }

      .tag.high-usage {
        background: rgba(245, 158, 11, 0.15);
        color: #d97706;
      }

      .chart-tabs {
        display: flex;
        gap: 5px;
        margin-bottom: 15px;
      }

      .chart-tab {
        background: #f3f4f6;
        border: none;
        padding: 6px 12px;
        border-radius: 6px;
        font-size: 12px;
        cursor: pointer;
        transition: background 0.2s;
      }

      .chart-tab.active {
        background: #4f46e5;
        color: white;
      }

      .chart-container {
        position: relative;
        height: 250px;
      }

      .activity-feed {
        max-height: 300px;
        overflow-y: auto;
      }

      .activity-item {
        display: flex;
        gap: 10px;
        padding: 8px 0;
        border-bottom: 1px solid #f3f4f6;
      }

      .activity-item:last-child {
        border-bottom: none;
      }

      .activity-icon {
        width: 24px;
        height: 24px;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 12px;
        flex-shrink: 0;
      }

      .activity-icon.chat {
        background: linear-gradient(135deg, #4f46e5, #7c3aed);
        color: white;
      }

      .activity-icon.bulk {
        background: linear-gradient(135deg, #10b981, #059669);
        color: white;
      }

      .activity-content {
        flex: 1;
        min-width: 0;
      }

      .activity-text {
        font-size: 12px;
        color: #374151;
        margin-bottom: 2px;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }

      .activity-meta {
        font-size: 10px;
        color: #6b7280;
      }

      .tags-container {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        max-height: 200px;
        overflow-y: auto;
      }

      .loading-placeholder {
        text-align: center;
        color: #6b7280;
        font-style: italic;
        padding: 20px;
        font-size: 12px;
      }

      @media (max-width: 768px) {
        .dashboard-container {
          margin: 10px;
          max-height: 95vh;
        }
        
        .dashboard-grid {
          grid-template-columns: 1fr;
        }
        
        .stats-grid {
          grid-template-columns: repeat(2, 1fr);
        }
      }
    `;

    const style = document.createElement("style");
    style.textContent = css;
    document.head.appendChild(style);
  }

  async loadChartJS() {
    // Load Chart.js if not already loaded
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
    // Close dashboard
    document.getElementById("closeDashboard").addEventListener("click", () => {
      this.hide();
    });

    // Refresh dashboard
    document
      .getElementById("refreshDashboard")
      .addEventListener("click", () => {
        this.refresh();
      });

    // Chart tabs
    document.querySelectorAll(".chart-tab").forEach((tab) => {
      tab.addEventListener("click", (e) => {
        const chartType = e.target.dataset.chart;
        this.switchChart(chartType);
      });
    });

    // Close on overlay click
    document
      .getElementById("dashboardOverlay")
      .addEventListener("click", (e) => {
        if (e.target.id === "dashboardOverlay") {
          this.hide();
        }
      });

    // Escape key to close
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.isVisible) {
        this.hide();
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
    document.body.style.overflow = ""; // Restore scrolling

    this.stopAutoRefresh();
  }

  async loadData() {
    try {
      // Show loading state
      this.setLoadingState(true);
      console.log("🔄 Loading dashboard data...");

      // First try to get basic stats from existing endpoint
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

      // Update stats with whatever we got
      this.updateStats(statsData);

      // Load other data with fallbacks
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

      // Show minimal fallback data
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

    // Safely update stats with fallbacks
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

        containerEl.innerHTML = data.clusters
          .slice(0, 6)
          .map(
            (cluster) => `
          <div class="cluster-item">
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

      // Fallback UI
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

      // For now, create mock data since we need to implement the endpoint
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

      // Use a simple fallback since we don't have a specific activity endpoint
      const activityEl = document.getElementById("activityFeed");

      // Try to get some basic data from stats
      try {
        const response = await fetch(`${this.apiBaseUrl}/api/analytics/stats`, {
          signal: AbortSignal.timeout(3000),
        });

        let recentCount = 0;
        if (response.ok) {
          const stats = await response.json();
          recentCount = stats.recent_messages_7d || 0;
        }

        // Show basic activity info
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

      // Try to get real tag data from search endpoint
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

      // For now, show placeholder tags based on common patterns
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

    // Destroy existing chart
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
    // Update active tab
    document.querySelectorAll(".chart-tab").forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.chart === chartType);
    });

    // Mock data for different chart types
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
    // Longer interval to avoid overloading during development
    this.refreshInterval = setInterval(() => {
      if (this.isVisible && !document.hidden) {
        console.log("⏰ Auto-refreshing dashboard...");
        this.refresh();
      }
    }, 60000); // 60 seconds instead of 30
  }

  stopAutoRefresh() {
    if (this.refreshInterval) {
      clearInterval(this.refreshInterval);
      this.refreshInterval = null;
    }
  }

  showError(message) {
    console.error("Dashboard error:", message);
    // Could show a toast notification here
  }
}

// Add spin animation for loading
const spinStyle = document.createElement("style");
spinStyle.textContent = `
  @keyframes spin {
    0% { transform: rotate(0deg); }
    100% { transform: rotate(360deg); }
  }
`;
document.head.appendChild(spinStyle);
