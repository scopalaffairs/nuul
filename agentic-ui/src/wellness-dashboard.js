/**
 * Wellness Dashboard - InsightTimer Integration
 * Minimal, data-driven wellness analytics visualization
 */

export class WellnessDashboard {
  constructor(apiBaseUrl = "http://localhost:8000") {
    this.apiBaseUrl = apiBaseUrl;
    this.isVisible = false;
    this.charts = {};
    this.data = null;

    this.init();
  }

  init() {
    this.createDashboardHTML();
    this.loadChartJS();
    this.setupEventListeners();
  }

  createDashboardHTML() {
    const dashboardHTML = `
      <div id="wellnessOverlay" class="wellness-overlay hidden">
        <div class="wellness-container glass-panel">
          <div class="wellness-header">
            <h1>🧘 Wellness Analytics</h1>
            <div class="wellness-controls">
              <span id="wellnessLastUpdated" class="last-updated">Never</span>
              <button id="uploadWellnessData" class="wellness-btn upload-btn hover-lift">📁 Upload CSV</button>
              <button id="refreshWellness" class="wellness-btn refresh-btn hover-lift">🔄</button>
              <button id="closeWellness" class="wellness-btn close-btn hover-lift">✕</button>
            </div>
          </div>

          <div class="wellness-content">
            <!-- Stats Grid -->
            <div class="wellness-stats-grid">
              <div class="wellness-stat-card hover-lift">
                <div class="stat-value" id="totalSessions">-</div>
                <div class="stat-label">Total Sessions</div>
                <div class="stat-sublabel" id="totalMinutes">- minutes</div>
              </div>
              <div class="wellness-stat-card hover-lift">
                <div class="stat-value" id="weeklyConsistency">-</div>
                <div class="stat-label">This Week</div>
                <div class="stat-sublabel">sessions</div>
              </div>
              <div class="wellness-stat-card hover-lift">
                <div class="stat-value" id="averageLength">-</div>
                <div class="stat-label">Avg Length</div>
                <div class="stat-sublabel">minutes</div>
              </div>
              <div class="wellness-stat-card hover-lift">
                <div class="stat-value" id="longestStreak">-</div>
                <div class="stat-label">Longest Streak</div>
                <div class="stat-sublabel">days</div>
              </div>
            </div>

            <!-- Main Content Grid -->
            <div class="wellness-grid">
              <!-- Activity Distribution -->
              <div class="wellness-card">
                <h2>🎯 Activity Breakdown</h2>
                <div class="chart-container">
                  <canvas id="activityChart"></canvas>
                </div>
              </div>

              <!-- Duration Trends -->
              <div class="wellness-card">
                <h2>📈 Daily Practice</h2>
                <div class="chart-tabs">
                  <button class="chart-tab active" data-period="7">7 Days</button>
                  <button class="chart-tab" data-period="30">30 Days</button>
                </div>
                <div class="chart-container">
                  <canvas id="trendsChart"></canvas>
                </div>
              </div>

              <!-- Consistency Heatmap -->
              <div class="wellness-card">
                <h2>🔥 Consistency Score</h2>
                <div id="consistencyScore" class="consistency-score">
                  <div class="score-circle">
                    <span id="consistencyPercent">0%</span>
                  </div>
                  <div class="consistency-details">
                    <div class="consistency-detail">
                      <span class="label">Best Activity:</span>
                      <span id="bestActivity">-</span>
                    </div>
                    <div class="consistency-detail">
                      <span class="label">Total Time:</span>
                      <span id="totalTimeFormatted">0h 0m</span>
                    </div>
                  </div>
                </div>
              </div>

              <!-- Session Timeline -->
              <div class="wellness-card timeline-card">
                <h2>📅 All Sessions Timeline</h2>
                <div class="timeline-controls">
                  <button class="timeline-tab active" data-view="scatter">Scatter</button>
                  <button class="timeline-tab" data-view="bar">Weekly</button>
                  <select id="timelineRange" class="timeline-range">
                    <option value="30">Last 30 Days</option>
                    <option value="90">Last 3 Months</option>
                    <option value="180">Last 6 Months</option>
                    <option value="365">Last Year</option>
                    <option value="all">All Time</option>
                  </select>
                </div>
                <div class="chart-container timeline-container">
                  <div class="timeline-zoom-controls">
                    <button class="zoom-btn" id="resetZoomBtn" title="Reset Zoom">⌂</button>
                  </div>
                  <canvas id="timelineChart"></canvas>
                </div>
              </div>

              <!-- Recent Sessions -->
              <div class="wellness-card">
                <h2>⚡ Recent Sessions</h2>
                <div id="recentSessions" class="recent-sessions">
                  <div class="loading-placeholder">No data available</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Hidden file input -->
      <input type="file" id="csvFileInput" accept=".csv" style="display: none;">
    `;

    document.body.insertAdjacentHTML("beforeend", dashboardHTML);
  }

  async loadChartJS() {
    if (typeof Chart === "undefined") {
      return new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src =
          "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/3.9.1/chart.min.js";
        script.onload = resolve;
        script.onerror = reject;
        document.head.appendChild(script);
      });
    }
  }

  setupEventListeners() {
    // Close dashboard
    document.getElementById("closeWellness").addEventListener("click", () => {
      this.hide();
    });

    // Refresh data
    document.getElementById("refreshWellness").addEventListener("click", () => {
      this.loadData();
    });

    // Upload CSV
    document
      .getElementById("uploadWellnessData")
      .addEventListener("click", () => {
        document.getElementById("csvFileInput").click();
      });

    // File input handler
    document.getElementById("csvFileInput").addEventListener("change", (e) => {
      if (e.target.files.length > 0) {
        this.uploadCSV(e.target.files[0]);
      }
    });

    // Period tabs
    document.querySelectorAll(".chart-tab").forEach((tab) => {
      tab.addEventListener("click", (e) => {
        const period = parseInt(e.target.dataset.period);
        this.updateTrendsChart(period);

        // Update active tab
        document
          .querySelectorAll(".chart-tab")
          .forEach((t) => t.classList.remove("active"));
        e.target.classList.add("active");
      });
    });

    // Timeline tabs
    document.querySelectorAll(".timeline-tab").forEach((tab) => {
      tab.addEventListener("click", (e) => {
        const view = e.target.dataset.view;
        this.updateTimelineChart(view);

        // Update active tab
        document
          .querySelectorAll(".timeline-tab")
          .forEach((t) => t.classList.remove("active"));
        e.target.classList.add("active");
      });
    });

    // Timeline range selector
    document.getElementById("timelineRange").addEventListener("change", (e) => {
      const range = e.target.value;
      const activeView = document.querySelector(".timeline-tab.active").dataset
        .view;
      this.updateTimelineChart(activeView, range);
    });

    // Reset zoom control
    document.getElementById("resetZoomBtn").addEventListener("click", () => {
      this.resetTimelineZoom();
    });

    // Close on overlay click
    document
      .getElementById("wellnessOverlay")
      .addEventListener("click", (e) => {
        if (e.target.id === "wellnessOverlay") {
          this.hide();
        }
      });

    // Keyboard shortcuts
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.isVisible) {
        this.hide();
      }
    });
  }

  async show() {
    this.isVisible = true;
    document.getElementById("wellnessOverlay").classList.remove("hidden");
    document.body.style.overflow = "hidden";

    await this.loadData();
  }

  hide() {
    this.isVisible = false;
    document.getElementById("wellnessOverlay").classList.add("hidden");
    document.body.style.overflow = "";
  }

  async uploadCSV(file) {
    try {
      console.log("📁 Uploading wellness CSV:", file.name);

      const formData = new FormData();
      formData.append("file", file);

      const response = await fetch(`${this.apiBaseUrl}/api/wellness/upload`, {
        method: "POST",
        body: formData,
      });

      if (response.ok) {
        const result = await response.json();
        console.log("✅ Upload successful:", result);

        // Refresh data after successful upload
        await this.loadData();

        // Show detailed success message
        let message = `✅ Imported ${result.sessions_imported} sessions`;
        if (result.sessions_skipped > 0) {
          message += `, skipped ${result.sessions_skipped} duplicates`;
        }
        this.showNotification(message, "success");
      } else {
        const error = await response.json();
        throw new Error(error.detail || "Upload failed");
      }
    } catch (error) {
      console.error("❌ Upload failed:", error);
      this.showNotification(`❌ Upload failed: ${error.message}`, "error");
    }
  }

  async loadData() {
    try {
      console.log("🔄 Loading wellness data...");

      // Load stats, trends and all sessions in parallel
      const [
        statsResponse,
        trendsResponse,
        sessionsResponse,
        allSessionsResponse,
      ] = await Promise.all([
        fetch(`${this.apiBaseUrl}/api/wellness/stats`),
        fetch(`${this.apiBaseUrl}/api/wellness/trends?days=7`), // Match default tab (7 Days)
        fetch(`${this.apiBaseUrl}/api/wellness/sessions?days=7`),
        fetch(`${this.apiBaseUrl}/api/wellness/sessions?days=30`), // Match default timeline range (30 days)
      ]);

      let statsData = null;
      let trendsData = null;
      let sessionsData = null;
      let allSessionsData = null;

      if (statsResponse.ok) {
        statsData = await statsResponse.json();
      }

      if (trendsResponse.ok) {
        trendsData = await trendsResponse.json();
      }

      if (sessionsResponse.ok) {
        sessionsData = await sessionsResponse.json();
      }

      if (allSessionsResponse.ok) {
        allSessionsData = await allSessionsResponse.json();
      }

      // Store all sessions data for timeline
      this.allSessionsData = allSessionsData;
      this.currentDataRange = 30; // Track initial data range (30 days)

      // Update UI with loaded data
      this.updateStats(statsData);
      this.updateCharts(statsData, trendsData);
      this.updateRecentSessions(sessionsData);
      this.updateTimelineChart("scatter", "30"); // Initialize timeline with default range
      this.updateTimestamp();

      console.log("✅ Wellness data loaded");
    } catch (error) {
      console.error("❌ Failed to load wellness data:", error);
      this.showNotification("❌ Failed to load data", "error");
    }
  }

  updateStats(stats) {
    if (!stats) {
      // Show empty state
      document.getElementById("totalSessions").textContent = "0";
      document.getElementById("totalMinutes").textContent = "0 minutes";
      document.getElementById("weeklyConsistency").textContent = "0";
      document.getElementById("averageLength").textContent = "0";
      document.getElementById("longestStreak").textContent = "0";
      return;
    }

    document.getElementById("totalSessions").textContent = stats.total_sessions;
    document.getElementById(
      "totalMinutes"
    ).textContent = `${stats.total_minutes} minutes`;
    document.getElementById("weeklyConsistency").textContent =
      stats.weekly_consistency;
    document.getElementById(
      "averageLength"
    ).textContent = `${stats.average_session_length}`;
    document.getElementById("longestStreak").textContent = stats.longest_streak;

    // Update consistency section
    const hours = Math.floor(stats.total_minutes / 60);
    const minutes = stats.total_minutes % 60;
    document.getElementById(
      "totalTimeFormatted"
    ).textContent = `${hours}h ${minutes}m`;

    // Find best activity
    if (stats.activity_breakdown) {
      const bestActivity = Object.entries(stats.activity_breakdown).sort(
        (a, b) => b[1] - a[1]
      )[0];
      document.getElementById("bestActivity").textContent = bestActivity
        ? bestActivity[0]
        : "-";
    }
  }

  updateCharts(stats, trends) {
    // Activity breakdown chart
    if (stats && stats.activity_breakdown) {
      this.createActivityChart(stats.activity_breakdown);
    }

    // Trends chart
    if (trends && trends.daily_minutes) {
      this.createTrendsChart(trends.daily_minutes);

      // Update consistency score
      const consistencyPercent = trends.consistency_score || 0;
      document.getElementById(
        "consistencyPercent"
      ).textContent = `${consistencyPercent}%`;

      // Update consistency circle
      this.updateConsistencyCircle(consistencyPercent);
    }
  }

  createActivityChart(activityBreakdown) {
    const ctx = document.getElementById("activityChart").getContext("2d");

    if (this.charts.activity) {
      this.charts.activity.destroy();
    }

    const activities = Object.keys(activityBreakdown);
    const counts = Object.values(activityBreakdown);

    const colors = [
      "#4f46e5", // Indigo
      "#10b981", // Emerald
      "#f59e0b", // Amber
      "#ef4444", // Red
      "#8b5cf6", // Purple
      "#06b6d4", // Cyan
    ];

    this.charts.activity = new Chart(ctx, {
      type: "doughnut",
      data: {
        labels: activities,
        datasets: [
          {
            data: counts,
            backgroundColor: colors.slice(0, activities.length),
            borderWidth: 2,
            borderColor: "#ffffff",
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "60%",
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              font: { size: 11 },
              padding: 8,
              color: "#f8fafc",
            },
          },
        },
      },
    });
  }

  createTrendsChart(dailyMinutes) {
    const ctx = document.getElementById("trendsChart").getContext("2d");

    if (this.charts.trends) {
      this.charts.trends.destroy();
    }

    const labels = dailyMinutes.map((d) => {
      const date = new Date(d.date);
      return date.toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
      });
    });
    const data = dailyMinutes.map((d) => d.minutes);

    this.charts.trends = new Chart(ctx, {
      type: "line",
      data: {
        labels,
        datasets: [
          {
            label: "Minutes",
            data,
            borderColor: "#10b981",
            backgroundColor: "rgba(16, 185, 129, 0.1)",
            borderWidth: 2,
            fill: true,
            tension: 0.3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
        },
        scales: {
          y: {
            beginAtZero: true,
            grid: { color: "rgba(255, 255, 255, 0.1)" },
            ticks: { color: "#cbd5e1", font: { size: 11 } },
          },
          x: {
            grid: { color: "rgba(255, 255, 255, 0.1)" },
            ticks: { color: "#cbd5e1", font: { size: 11 } },
          },
        },
      },
    });
  }

  async updateTrendsChart(days) {
    try {
      const response = await fetch(
        `${this.apiBaseUrl}/api/wellness/trends?days=${days}`
      );
      if (response.ok) {
        const data = await response.json();
        this.createTrendsChart(data.daily_minutes);
      }
    } catch (error) {
      console.error("Failed to update trends chart:", error);
    }
  }

  async updateTimelineChart(viewType = "scatter", range = "all") {
    console.log("🔍 UpdateTimelineChart called:", {
      viewType,
      range,
      hasData: !!this.allSessionsData,
    });

    // Check if we need to fetch more data for the requested range
    const requestedDays = range === "all" ? 1825 : parseInt(range);
    const currentDataDays = this.currentDataRange || 30; // Track how much data we have

    if (
      !this.allSessionsData ||
      !this.allSessionsData.sessions ||
      requestedDays > currentDataDays
    ) {
      // Try to fetch data if not available or need more data
      try {
        console.log("📡 Fetching timeline data for", requestedDays, "days");
        const response = await fetch(
          `${this.apiBaseUrl}/api/wellness/sessions?days=${requestedDays}`
        );
        if (response.ok) {
          this.allSessionsData = await response.json();
          this.currentDataRange = requestedDays; // Track current data range
          console.log(
            "✅ Fetched sessions:",
            this.allSessionsData.sessions?.length || 0
          );
        }
      } catch (error) {
        console.error("Failed to fetch timeline data:", error);
        return;
      }
    }

    if (
      !this.allSessionsData?.sessions ||
      this.allSessionsData.sessions.length === 0
    ) {
      console.warn("⚠️ No sessions data available for timeline");
      return;
    }

    console.log(
      "📊 Creating timeline chart:",
      viewType,
      "with",
      this.allSessionsData.sessions.length,
      "sessions"
    );

    if (viewType === "scatter") {
      this.createTimelineScatterChart(this.allSessionsData.sessions, range);
    } else {
      this.createTimelineBarChart(this.allSessionsData.sessions, range);
    }
  }

  createTimelineScatterChart(sessions, range) {
    console.log(
      "📈 Creating scatter chart with",
      sessions.length,
      "sessions, range:",
      range
    );

    const ctx = document.getElementById("timelineChart").getContext("2d");

    if (this.charts.timeline) {
      this.charts.timeline.destroy();
    }

    // Filter sessions by range
    const filteredSessions = this.filterSessionsByRange(sessions, range);
    console.log(
      "📊 Filtered to",
      filteredSessions.length,
      "sessions for range:",
      range
    );

    if (filteredSessions.length === 0) {
      console.warn("⚠️ No sessions after filtering for range:", range);
      return;
    }

    // Group sessions by activity for different colors
    const activityColors = {
      Yoga: "#10b981",
      Meditation: "#8b5cf6",
      Healing: "#f59e0b",
      Sleep: "#3b82f6",
      Breathwork: "#ef4444",
      "Tai Chi": "#06b6d4",
      Massage: "#ec4899",
    };

    // Prepare datasets by activity
    const datasets = {};

    filteredSessions.forEach((session) => {
      const activity = session.activity;
      if (!datasets[activity]) {
        datasets[activity] = {
          label: activity,
          data: [],
          backgroundColor: activityColors[activity] || "#64748b",
          borderColor: activityColors[activity] || "#64748b",
          pointRadius: (ctx) => Math.max(3, Math.min(ctx.parsed.y / 10, 12)), // Size by duration
          pointHoverRadius: (ctx) =>
            Math.max(5, Math.min(ctx.parsed.y / 8, 15)),
        };
      }

      // Convert date string to timestamp for chart
      const sessionDate = new Date(session.date + "T" + session.time);

      datasets[activity].data.push({
        x: sessionDate.getTime(), // Use timestamp instead of date string
        y: session.duration,
        session: session,
      });
    });

    const chartDatasets = Object.values(datasets);
    console.log(
      "📋 Chart datasets prepared:",
      chartDatasets.length,
      "activities"
    );
    chartDatasets.forEach((dataset) => {
      console.log(`  ${dataset.label}: ${dataset.data.length} sessions`);
    });

    this.charts.timeline = new Chart(ctx, {
      type: "scatter",
      data: {
        datasets: chartDatasets,
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: "bottom",
            labels: {
              font: { size: 10 },
              color: "#f8fafc",
              usePointStyle: true,
            },
          },
          tooltip: {
            backgroundColor: "rgba(26, 29, 33, 0.95)",
            borderColor: "rgba(255, 255, 255, 0.2)",
            borderWidth: 1,
            titleColor: "#f8fafc",
            bodyColor: "#cbd5e1",
            cornerRadius: 8,
            displayColors: true,
            titleFont: { size: 14, weight: "bold" },
            bodyFont: { size: 12 },
            padding: 12,
            callbacks: {
              title: (context) => {
                const session = context[0].raw.session;
                return `🧘 ${session.activity} Session`;
              },
              label: (context) => {
                const session = context.raw.session;
                const sessionDate = new Date(session.date + "T" + session.time);
                const weekday = sessionDate.toLocaleDateString("de-DE", {
                  weekday: "long",
                });
                const formattedDate = sessionDate.toLocaleDateString("de-DE");
                const formattedTime = sessionDate.toLocaleTimeString("de-DE", {
                  hour: "2-digit",
                  minute: "2-digit",
                });

                // Calculate duration in hours and minutes
                const hours = Math.floor(session.duration / 60);
                const minutes = session.duration % 60;

                return [
                  `📅 ${weekday}, ${formattedDate}`,
                  `⏰ ${formattedTime}`,
                  `⏱️ ${session.duration} Minuten`,
                  session.preset ? `🎯 Preset: ${session.preset}` : "",
                  session.teacher ? `👨‍🏫 Teacher: ${session.teacher}` : "",
                  session.location ? `📍 ${session.location}` : "",
                ].filter(Boolean);
              },
              afterBody: (context) => {
                const session = context[0].raw.session;
                if (session.notes) {
                  return [`📝 ${session.notes}`];
                }
                return [];
              },
            },
          },
        },
        scales: {
          x: {
            type: "linear",
            position: "bottom",
            grid: {
              color: "rgba(255, 255, 255, 0.1)",
              drawBorder: false,
            },
            ticks: {
              color: "#cbd5e1",
              font: { size: 11 },
              maxTicksLimit: 8,
              callback: function (value) {
                // Convert timestamp back to readable date
                const date = new Date(value);
                return date.toLocaleDateString("de-DE", {
                  month: "short",
                  day: "numeric",
                  year:
                    range === "all" || parseInt(range) > 180
                      ? "2-digit"
                      : undefined,
                });
              },
            },
            title: {
              display: true,
              text: "Datum",
              color: "#f8fafc",
              font: { size: 12, weight: "bold" },
            },
          },
          y: {
            beginAtZero: true,
            max: Math.max(
              350,
              Math.max(...filteredSessions.map((s) => s.duration)) * 1.1
            ), // Dynamic max with minimum
            grid: {
              color: "rgba(255, 255, 255, 0.1)",
              drawBorder: false,
            },
            ticks: {
              color: "#cbd5e1",
              font: { size: 11 },
              stepSize: 30,
              callback: function (value) {
                // Show hours and minutes for better readability
                if (value >= 60) {
                  const hours = Math.floor(value / 60);
                  const minutes = value % 60;
                  return minutes > 0 ? `${hours}h ${minutes}m` : `${hours}h`;
                }
                return `${value}m`;
              },
            },
            title: {
              display: true,
              text: "Dauer",
              color: "#f8fafc",
              font: { size: 12, weight: "bold" },
            },
          },
        },
        interaction: {
          intersect: false,
          mode: "point",
        },
        animation: {
          duration: 750,
          easing: "easeInOutQuart",
        },
      },
    });

    console.log("✅ Timeline scatter chart created successfully");
  }

  createTimelineBarChart(sessions, range) {
    const ctx = document.getElementById("timelineChart").getContext("2d");

    if (this.charts.timeline) {
      this.charts.timeline.destroy();
    }

    const filteredSessions = this.filterSessionsByRange(sessions, range);

    // Group sessions by week
    const weeklyData = {};

    filteredSessions.forEach((session) => {
      const date = new Date(session.date);
      const weekStart = new Date(date);
      weekStart.setDate(date.getDate() - date.getDay()); // Start of week (Sunday)
      const weekKey = weekStart.toISOString().split("T")[0];

      if (!weeklyData[weekKey]) {
        weeklyData[weekKey] = {
          totalMinutes: 0,
          sessionCount: 0,
          activities: {},
        };
      }

      weeklyData[weekKey].totalMinutes += session.duration;
      weeklyData[weekKey].sessionCount += 1;
      weeklyData[weekKey].activities[session.activity] =
        (weeklyData[weekKey].activities[session.activity] || 0) + 1;
    });

    // Sort weeks
    const sortedWeeks = Object.keys(weeklyData).sort();
    const labels = sortedWeeks.map((week) => {
      const date = new Date(week);
      return `Week of ${date.toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
      })}`;
    });

    const data = sortedWeeks.map((week) => weeklyData[week].totalMinutes);

    this.charts.timeline = new Chart(ctx, {
      type: "bar",
      data: {
        labels,
        datasets: [
          {
            label: "Weekly Minutes",
            data,
            backgroundColor: "#10b981",
            borderColor: "#065f46",
            borderWidth: 1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              title: (context) => {
                const weekIndex = context[0].dataIndex;
                const week = sortedWeeks[weekIndex];
                return `Week of ${new Date(week).toLocaleDateString()}`;
              },
              label: (context) => {
                const weekIndex = context.dataIndex;
                const week = sortedWeeks[weekIndex];
                const weekData = weeklyData[week];

                const lines = [
                  `Total: ${weekData.totalMinutes} minutes`,
                  `Sessions: ${weekData.sessionCount}`,
                  "Activities:",
                ];

                Object.entries(weekData.activities).forEach(
                  ([activity, count]) => {
                    lines.push(`  ${activity}: ${count}`);
                  }
                );

                return lines;
              },
            },
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            grid: { color: "rgba(255, 255, 255, 0.1)" },
            ticks: { color: "#cbd5e1", font: { size: 10 } },
            title: {
              display: true,
              text: "Minutes per Week",
              color: "#f8fafc",
            },
          },
          x: {
            grid: { color: "rgba(255, 255, 255, 0.1)" },
            ticks: {
              color: "#cbd5e1",
              font: { size: 9 },
              maxRotation: 45,
            },
          },
        },
      },
    });
  }

  filterSessionsByRange(sessions, range) {
    if (range === "all") return sessions;

    const days = parseInt(range);
    const cutoffDate = new Date();
    cutoffDate.setDate(cutoffDate.getDate() - days);

    return sessions.filter((session) => {
      const sessionDate = new Date(session.date);
      return sessionDate >= cutoffDate;
    });
  }

  updateConsistencyCircle(percent) {
    const circle = document.querySelector("#consistencyScore .score-circle");
    if (circle) {
      // Add a visual progress ring effect
      const hue = Math.min(percent * 1.2, 120); // Green at 100%, red at 0%
      circle.style.background = `conic-gradient(hsl(${hue}, 70%, 50%) ${
        percent * 3.6
      }deg, rgba(255, 255, 255, 0.1) 0deg)`;
    }
  }

  updateRecentSessions(sessionsData) {
    const container = document.getElementById("recentSessions");

    if (
      !sessionsData ||
      !sessionsData.sessions ||
      sessionsData.sessions.length === 0
    ) {
      container.innerHTML =
        '<div class="loading-placeholder">No recent sessions</div>';
      return;
    }

    const sessionsHTML = sessionsData.sessions
      .slice(0, 5) // Show only last 5
      .map(
        (session) => `
        <div class="session-item">
          <div class="session-icon">${this.getActivityIcon(
            session.activity
          )}</div>
          <div class="session-content">
            <div class="session-activity">${session.activity}</div>
            <div class="session-meta">${session.date} • ${
          session.duration
        } min</div>
          </div>
          <div class="session-duration">${session.time}</div>
        </div>
      `
      )
      .join("");

    container.innerHTML = sessionsHTML;
  }

  getActivityIcon(activity) {
    const icons = {
      Yoga: "🧘",
      Meditation: "🧠",
      Healing: "💚",
      Sleep: "😴",
      Breathwork: "🫁",
    };
    return icons[activity] || "✨";
  }

  updateTimestamp() {
    const now = new Date();
    document.getElementById(
      "wellnessLastUpdated"
    ).textContent = `Updated: ${now.toLocaleTimeString()}`;
  }

  showNotification(message, type = "info") {
    // Simple notification system
    const notification = document.createElement("div");
    notification.className = `wellness-notification ${type}`;
    notification.textContent = message;
    notification.style.cssText = `
      position: fixed;
      top: 20px;
      right: 20px;
      background: ${type === "success" ? "#10b981" : "#ef4444"};
      color: white;
      padding: 12px 20px;
      border-radius: 8px;
      font-size: 14px;
      font-weight: 500;
      box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
      z-index: 10000;
      transition: all 0.3s ease;
    `;

    document.body.appendChild(notification);

    // Auto remove after 3 seconds
    setTimeout(() => {
      notification.style.opacity = "0";
      notification.style.transform = "translateX(100%)";
      setTimeout(() => notification.remove(), 300);
    }, 3000);
  }

  resetTimelineZoom() {
    if (this.charts.timeline && this.charts.timeline.options.scales) {
      // Reset to original scale ranges
      delete this.charts.timeline.options.scales.x.min;
      delete this.charts.timeline.options.scales.x.max;
      delete this.charts.timeline.options.scales.y.min;
      delete this.charts.timeline.options.scales.y.max;

      this.charts.timeline.update("none");
    }
  }
}

// Add CSS styles
const wellnessStyles = document.createElement("style");
wellnessStyles.textContent = `
  .wellness-overlay {
    position: fixed;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    background: rgba(0, 0, 0, 0.8);
    backdrop-filter: blur(10px);
    z-index: 9999;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 20px;
  }

  .wellness-overlay.hidden {
    display: none;
  }

  .wellness-container {
    width: 100%;
    max-width: 1200px;
    max-height: 90vh;
    background: rgba(26, 29, 33, 0.95);
    backdrop-filter: blur(20px);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 12px;
    overflow-y: auto;
    box-shadow: 0 20px 40px rgba(0, 0, 0, 0.3);
  }

  .wellness-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 24px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.1);
  }

  .wellness-header h1 {
    font-size: 1.5rem;
    font-weight: 600;
    color: #f8fafc;
    margin: 0;
  }

  .wellness-controls {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .wellness-btn {
    padding: 8px 16px;
    border: none;
    border-radius: 6px;
    font-size: 0.875rem;
    font-weight: 500;
    cursor: pointer;
    transition: all 0.2s ease;
    background: rgba(255, 255, 255, 0.1);
    color: #f8fafc;
  }

  .wellness-btn:hover {
    background: rgba(255, 255, 255, 0.15);
    transform: translateY(-1px);
  }

  .wellness-content {
    padding: 24px;
  }

  .wellness-stats-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
  }

  .wellness-stat-card {
    padding: 20px;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 8px;
    text-align: center;
    transition: all 0.2s ease;
  }

  .wellness-stat-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 8px 16px rgba(0, 0, 0, 0.2);
  }

  .wellness-stat-card .stat-value {
    font-size: 1.75rem;
    font-weight: 700;
    color: #10b981;
    margin-bottom: 4px;
  }

  .wellness-stat-card .stat-label {
    font-size: 0.875rem;
    font-weight: 500;
    color: #f8fafc;
    margin-bottom: 2px;
  }

  .wellness-stat-card .stat-sublabel {
    font-size: 0.75rem;
    color: #cbd5e1;
  }

  .wellness-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(350px, 1fr));
    gap: 24px;
  }

  .timeline-card {
    grid-column: 1 / -2; /* Span full width for timeline */
  }

  .timeline-controls {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 16px;
    flex-wrap: wrap;
  }

  .timeline-tab {
    padding: 6px 12px;
    border: none;
    border-radius: 4px;
    font-size: 0.75rem;
    cursor: pointer;
    background: rgba(255, 255, 255, 0.1);
    color: #cbd5e1;
    transition: all 0.2s ease;
  }

  .timeline-tab.active {
    background: #3b82f6;
    color: white;
  }

  .timeline-range {
    padding: 6px 12px;
    border: 1px solid rgba(255, 255, 255, 0.2);
    border-radius: 4px;
    font-size: 0.75rem;
    background: rgba(255, 255, 255, 0.1);
    color: #f8fafc;
    cursor: pointer;
  }

  .timeline-range option {
    background: #1a1d21;
    color: #f8fafc;
  }

  .timeline-container {
    height: 500px; /* Much taller for better accessibility */
    position: relative;
  }

  .timeline-container canvas {
    cursor: grab;
  }

  .timeline-container canvas:active {
    cursor: grabbing;
  }

  .timeline-zoom-controls {
    position: absolute;
    top: 10px;
    right: 10px;
    display: flex;
    flex-direction: column;
    gap: 5px;
    z-index: 10;
  }

  .zoom-btn {
    width: 30px;
    height: 30px;
    border: none;
    border-radius: 4px;
    background: rgba(255, 255, 255, 0.1);
    color: #f8fafc;
    font-size: 14px;
    cursor: pointer;
    transition: all 0.2s ease;
  }

  .zoom-btn:hover {
    background: rgba(255, 255, 255, 0.2);
  }

  .wellness-card {
    padding: 20px;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 12px;
  }

  .wellness-card h2 {
    font-size: 1rem;
    font-weight: 600;
    color: #f8fafc;
    margin: 0 0 16px 0;
  }

  .chart-container {
    position: relative;
    height: 200px;
  }

  .chart-tabs {
    display: flex;
    gap: 8px;
    margin-bottom: 16px;
  }

  .chart-tab {
    padding: 6px 12px;
    border: none;
    border-radius: 4px;
    font-size: 0.75rem;
    cursor: pointer;
    background: rgba(255, 255, 255, 0.1);
    color: #cbd5e1;
    transition: all 0.2s ease;
  }

  .chart-tab.active {
    background: #10b981;
    color: white;
  }

  .consistency-score {
    display: flex;
    align-items: center;
    gap: 20px;
  }

  .score-circle {
    width: 80px;
    height: 80px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    background: conic-gradient(#10b981 0deg, rgba(255, 255, 255, 0.1) 0deg);
    font-size: 1rem;
    font-weight: 700;
    color: #f8fafc;
  }

  .consistency-details {
    flex: 1;
  }

  .consistency-detail {
    display: flex;
    justify-content: space-between;
    margin-bottom: 8px;
    font-size: 0.875rem;
  }

  .consistency-detail .label {
    color: #cbd5e1;
  }

  .recent-sessions {
    max-height: 200px;
    overflow-y: auto;
  }

  .session-item {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 8px 0;
    border-bottom: 1px solid rgba(255, 255, 255, 0.05);
  }

  .session-item:last-child {
    border-bottom: none;
  }

  .session-icon {
    font-size: 1.25rem;
  }

  .session-content {
    flex: 1;
  }

  .session-activity {
    font-size: 0.875rem;
    font-weight: 500;
    color: #f8fafc;
  }

  .session-meta {
    font-size: 0.75rem;
    color: #64748b;
  }

  .session-duration {
    font-size: 0.75rem;
    color: #10b981;
    font-weight: 500;
  }

  .loading-placeholder {
    text-align: center;
    color: #64748b;
    font-style: italic;
    padding: 20px;
  }

  .last-updated {
    font-size: 0.75rem;
    color: #64748b;
  }

  @media (max-width: 768px) {
    .wellness-container {
      max-height: 95vh;
      margin: 10px;
    }
    
    .wellness-stats-grid {
      grid-template-columns: repeat(2, 1fr);
    }
    
    .wellness-grid {
      grid-template-columns: 1fr;
    }
    
    .consistency-score {
      flex-direction: column;
      text-align: center;
    }
    
    .timeline-container {
      height: 400px; /* Smaller on mobile */
    }
    
    .timeline-controls {
      flex-wrap: wrap;
      gap: 8px;
    }
    
    .timeline-range {
      width: 100%;
      margin-top: 8px;
    }
    
    .timeline-zoom-controls {
      top: 5px;
      right: 5px;
      gap: 3px;
    }
    
    .zoom-btn {
      width: 25px;
      height: 25px;
      font-size: 12px;
    }
  }
`;

document.head.appendChild(wellnessStyles);

// Global instance
window.wellnessDashboard = null;
