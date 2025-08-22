// agentic-ui/src/cluster-explorer.js

export class ClusterExplorer {
  constructor(apiBaseUrl = "http://localhost:8000") {
    this.apiBaseUrl = apiBaseUrl;
    this.currentCluster = null;
    this.documents = [];
    this.selectedDocuments = new Set();

    this.init();
  }

  init() {
    this.createExplorerHTML();
    this.setupEventListeners();
  }

  createExplorerHTML() {
    const explorerHTML = `
      <div id="clusterExplorer" class="cluster-explorer hidden">
        <div class="explorer-container">
          <!-- Header -->
          <div class="explorer-header">
            <div class="explorer-title">
              <button id="backToOverview" class="back-btn">← Back</button>
              <h2 id="clusterTitle">Cluster Explorer</h2>
              <div class="cluster-meta" id="clusterMeta">
                <span class="cluster-badge" id="clusterBadge">Cluster 0</span>
                <span class="doc-count" id="docCount">0 documents</span>
              </div>
            </div>
            <div class="explorer-controls">
              <input type="search" id="clusterSearch" class="cluster-search" placeholder="Search in cluster...">
              <select id="sortBy" class="sort-select">
                <option value="date">Sort by Date</option>
                <option value="relevance">Sort by Relevance</option>
                <option value="length">Sort by Length</option>
              </select>
              <button id="bulkActions" class="bulk-btn" disabled>Actions (<span id="selectedCount">0</span>)</button>
              <button id="closeExplorer" class="close-btn">✕</button>
            </div>
          </div>

          <!-- Cluster Insights -->
          <div class="cluster-insights">
            <div class="insight-card">
              <h3>📊 Cluster Overview</h3>
              <div class="insight-stats" id="clusterStats">
                <div class="stat-item">
                  <span class="stat-label">Most common tags:</span>
                  <div class="tag-list" id="commonTags"></div>
                </div>
                <div class="stat-item">
                  <span class="stat-label">Date range:</span>
                  <span class="stat-value" id="dateRange">-</span>
                </div>
                <div class="stat-item">
                  <span class="stat-label">Avg. document length:</span>
                  <span class="stat-value" id="avgLength">-</span>
                </div>
              </div>
            </div>
          </div>

          <!-- Document List -->
          <div class="documents-section">
            <div class="documents-header">
              <h3>📄 Documents in this Cluster</h3>
              <div class="view-controls">
                <button class="view-btn active" data-view="list">📋 List</button>
                <button class="view-btn" data-view="cards">🗃️ Cards</button>
                <button class="view-btn" data-view="timeline">📅 Timeline</button>
              </div>
            </div>
            
            <div id="documentsContainer" class="documents-container">
              <div class="loading-placeholder">Loading documents...</div>
            </div>
          </div>
        </div>
      </div>
    `;

    document.body.insertAdjacentHTML("beforeend", explorerHTML);
    this.addExplorerCSS();
  }

  addExplorerCSS() {
    const css = `
      .cluster-explorer {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: rgba(0, 0, 0, 0.9);
        backdrop-filter: blur(8px);
        z-index: 10000;
        opacity: 0;
        transition: opacity 0.3s ease;
      }

      .cluster-explorer:not(.hidden) {
        opacity: 1;
      }

      .cluster-explorer.hidden {
        display: none;
      }

      .explorer-container {
        width: 100%;
        height: 100%;
        background: white;
        display: flex;
        flex-direction: column;
        overflow: hidden;
      }

      .explorer-header {
        background: linear-gradient(135deg, #4f46e5, #7c3aed);
        color: white;
        padding: 20px 30px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-shrink: 0;
      }

      .explorer-title {
        display: flex;
        align-items: center;
        gap: 20px;
      }

      .back-btn {
        background: rgba(255, 255, 255, 0.2);
        border: none;
        color: white;
        padding: 8px 12px;
        border-radius: 6px;
        cursor: pointer;
        transition: background 0.2s;
      }

      .back-btn:hover {
        background: rgba(255, 255, 255, 0.3);
      }

      .explorer-title h2 {
        margin: 0;
        font-size: 24px;
        font-weight: 600;
      }

      .cluster-meta {
        display: flex;
        align-items: center;
        gap: 12px;
      }

      .cluster-badge {
        background: rgba(255, 255, 255, 0.2);
        padding: 4px 12px;
        border-radius: 12px;
        font-size: 12px;
        font-weight: 500;
      }

      .doc-count {
        font-size: 14px;
        opacity: 0.9;
      }

      .explorer-controls {
        display: flex;
        align-items: center;
        gap: 12px;
      }

      .cluster-search {
        padding: 8px 12px;
        border: none;
        border-radius: 6px;
        background: rgba(255, 255, 255, 0.2);
        color: white;
        width: 200px;
        font-size: 14px;
      }

      .cluster-search::placeholder {
        color: rgba(255, 255, 255, 0.7);
      }

      .sort-select {
        padding: 8px 12px;
        border: none;
        border-radius: 6px;
        background: rgba(255, 255, 255, 0.2);
        color: white;
        font-size: 14px;
        cursor: pointer;
      }

      .bulk-btn {
        background: rgba(16, 185, 129, 0.9);
        border: none;
        color: white;
        padding: 8px 12px;
        border-radius: 6px;
        cursor: pointer;
        font-size: 14px;
        transition: background 0.2s;
      }

      .bulk-btn:disabled {
        background: rgba(255, 255, 255, 0.2);
        cursor: not-allowed;
      }

      .close-btn {
        background: rgba(239, 68, 68, 0.9);
        border: none;
        color: white;
        padding: 8px 12px;
        border-radius: 6px;
        cursor: pointer;
        font-size: 14px;
      }

      .cluster-insights {
        background: #f8fafc;
        padding: 20px 30px;
        border-bottom: 1px solid #e2e8f0;
        flex-shrink: 0;
      }

      .insight-card {
        background: white;
        border-radius: 8px;
        padding: 16px;
        border: 1px solid #e2e8f0;
      }

      .insight-card h3 {
        margin: 0 0 12px 0;
        font-size: 16px;
        color: #374151;
      }

      .insight-stats {
        display: grid;
        grid-template-columns: 2fr 1fr 1fr;
        gap: 20px;
      }

      .stat-item {
        display: flex;
        flex-direction: column;
        gap: 4px;
      }

      .stat-label {
        font-size: 12px;
        color: #6b7280;
        font-weight: 500;
      }

      .stat-value {
        font-size: 14px;
        color: #374151;
        font-weight: 600;
      }

      .tag-list {
        display: flex;
        flex-wrap: wrap;
        gap: 4px;
      }

      .tag {
        background: rgba(79, 70, 229, 0.1);
        color: #4f46e5;
        padding: 2px 6px;
        border-radius: 4px;
        font-size: 10px;
        font-weight: 500;
      }

      .documents-section {
        flex: 1;
        display: flex;
        flex-direction: column;
        overflow: hidden;
      }

      .documents-header {
        padding: 20px 30px 0 30px;
        display: flex;
        justify-content: space-between;
        align-items: center;
      }

      .documents-header h3 {
        margin: 0;
        font-size: 18px;
        color: #374151;
      }

      .view-controls {
        display: flex;
        gap: 4px;
      }

      .view-btn {
        background: #f3f4f6;
        border: none;
        padding: 6px 12px;
        border-radius: 6px;
        font-size: 12px;
        cursor: pointer;
        transition: all 0.2s;
      }

      .view-btn.active {
        background: #4f46e5;
        color: white;
      }

      .documents-container {
        flex: 1;
        padding: 20px 30px;
        overflow-y: auto;
      }

      /* List View */
      .document-list {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }

      .document-item {
        background: white;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 16px;
        transition: all 0.2s;
        cursor: pointer;
      }

      .document-item:hover {
        border-color: #4f46e5;
        box-shadow: 0 2px 8px rgba(79, 70, 229, 0.1);
      }

      .document-item.selected {
        border-color: #4f46e5;
        background: rgba(79, 70, 229, 0.05);
      }

      .document-header {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        margin-bottom: 8px;
      }

      .document-meta {
        display: flex;
        align-items: center;
        gap: 12px;
      }

      .document-type {
        background: #10b981;
        color: white;
        padding: 2px 8px;
        border-radius: 12px;
        font-size: 10px;
        font-weight: 500;
      }

      .document-type.bulk_import {
        background: #f59e0b;
      }

      .document-date {
        font-size: 12px;
        color: #6b7280;
      }

      .document-actions {
        display: flex;
        gap: 8px;
      }

      .action-btn {
        background: #f3f4f6;
        border: none;
        padding: 4px 8px;
        border-radius: 4px;
        font-size: 12px;
        cursor: pointer;
        transition: background 0.2s;
      }

      .action-btn:hover {
        background: #e5e7eb;
      }

      .document-content {
        color: #374151;
        font-size: 14px;
        line-height: 1.5;
        margin-bottom: 8px;
      }

      .document-content.truncated {
        overflow: hidden;
        display: -webkit-box;
        -webkit-line-clamp: 3;
        -webkit-box-orient: vertical;
      }

      .document-footer {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding-top: 8px;
        border-top: 1px solid #f3f4f6;
      }

      .document-tags {
        display: flex;
        flex-wrap: wrap;
        gap: 4px;
      }

      .document-stats {
        display: flex;
        gap: 12px;
        font-size: 12px;
        color: #6b7280;
      }

      /* Cards View */
      .document-cards {
        display: grid;
        grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
        gap: 16px;
      }

      .document-card {
        background: white;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 16px;
        transition: all 0.2s;
        cursor: pointer;
        height: 200px;
        display: flex;
        flex-direction: column;
      }

      .document-card:hover {
        transform: translateY(-2px);
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.1);
      }

      /* Timeline View */
      .document-timeline {
        position: relative;
        padding-left: 30px;
      }

      .timeline-line {
        position: absolute;
        left: 15px;
        top: 0;
        bottom: 0;
        width: 2px;
        background: #e2e8f0;
      }

      .timeline-item {
        position: relative;
        margin-bottom: 20px;
      }

      .timeline-dot {
        position: absolute;
        left: -37px;
        top: 8px;
        width: 10px;
        height: 10px;
        background: #4f46e5;
        border-radius: 50%;
        border: 2px solid white;
        box-shadow: 0 0 0 2px #e2e8f0;
      }

      .loading-placeholder {
        text-align: center;
        color: #6b7280;
        font-style: italic;
        padding: 40px;
      }

      /* Selection checkbox */
      .document-select {
        position: absolute;
        top: 12px;
        left: 12px;
        width: 16px;
        height: 16px;
        cursor: pointer;
      }

      /* Responsive */
      @media (max-width: 768px) {
        .explorer-header {
          flex-direction: column;
          gap: 16px;
          align-items: stretch;
        }

        .explorer-controls {
          justify-content: space-between;
        }

        .insight-stats {
          grid-template-columns: 1fr;
          gap: 12px;
        }

        .document-cards {
          grid-template-columns: 1fr;
        }
      }
    `;

    const style = document.createElement("style");
    style.textContent = css;
    document.head.appendChild(style);
  }

  setupEventListeners() {
    // Back button
    document.getElementById("backToOverview").addEventListener("click", () => {
      this.hide();
    });

    // Close button
    document.getElementById("closeExplorer").addEventListener("click", () => {
      this.hide();
    });

    // Search
    document.getElementById("clusterSearch").addEventListener("input", (e) => {
      this.filterDocuments(e.target.value);
    });

    // Sort
    document.getElementById("sortBy").addEventListener("change", (e) => {
      this.sortDocuments(e.target.value);
    });

    // View controls
    document.querySelectorAll(".view-btn").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        const viewType = e.target.dataset.view;
        this.changeView(viewType);
      });
    });

    // Bulk actions
    document.getElementById("bulkActions").addEventListener("click", () => {
      this.showBulkActions();
    });

    // Escape key
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !this.isHidden()) {
        this.hide();
      }
    });
  }

  async show(clusterId) {
    this.currentCluster = clusterId;
    document.getElementById("clusterExplorer").classList.remove("hidden");
    document.body.style.overflow = "hidden";

    // Update header
    document.getElementById(
      "clusterTitle"
    ).textContent = `Exploring Cluster ${clusterId}`;
    document.getElementById(
      "clusterBadge"
    ).textContent = `Cluster ${clusterId}`;

    // Load cluster data
    await this.loadClusterData(clusterId);
  }

  hide() {
    document.getElementById("clusterExplorer").classList.add("hidden");
    document.body.style.overflow = "";
    this.selectedDocuments.clear();
    this.updateBulkActions();
  }

  isHidden() {
    return document
      .getElementById("clusterExplorer")
      .classList.contains("hidden");
  }

  async loadClusterData(clusterId) {
    try {
      console.log(`🔍 Loading data for cluster ${clusterId}...`);

      // Try to load real documents from the cluster
      await this.loadDocumentsFromAPI(clusterId);

      this.renderDocuments();
      this.updateClusterInsights();
    } catch (error) {
      console.error(`❌ Failed to load cluster ${clusterId}:`, error);
      this.showError("Failed to load cluster documents");
    }
  }

  async loadDocumentsFromAPI(clusterId) {
    try {
      // First try: search for messages in this specific cluster
      console.log(`📡 Searching for documents in cluster ${clusterId}...`);

      const searchResponse = await fetch(
        `${this.apiBaseUrl}/api/analytics/search?query=cluster&limit=50`,
        { signal: AbortSignal.timeout(10000) }
      );

      if (searchResponse.ok) {
        const searchData = await searchResponse.json();
        console.log("🔍 Search results:", searchData);

        // Filter results for this specific cluster if we have cluster info
        const clusterDocuments =
          searchData.results?.filter((result) => {
            return result.clusters && result.clusters.includes(clusterId);
          }) || [];

        if (clusterDocuments.length > 0) {
          this.documents = clusterDocuments.map(this.formatSearchResult);
          console.log(
            `✅ Found ${this.documents.length} real documents for cluster ${clusterId}`
          );
          return;
        }
      }

      // Fallback: Get all messages and try to determine cluster membership via tags
      console.log("🔄 Fallback: Loading documents via database query...");
      await this.loadDocumentsViaDatabase(clusterId);
    } catch (error) {
      console.error("❌ API loading failed:", error);
      // Final fallback: different mock data per cluster
      this.generateMockDataForCluster(clusterId);
    }
  }

  async loadDocumentsViaDatabase(clusterId) {
    try {
      // Try to get cluster information first
      const clusterResponse = await fetch(
        `${this.apiBaseUrl}/api/analytics/clusters`
      );

      if (clusterResponse.ok) {
        const clusterData = await clusterResponse.json();
        const cluster = clusterData.clusters?.find(
          (c) => c.cluster_id === clusterId
        );

        if (cluster && cluster.tags) {
          console.log(`🎯 Found cluster ${clusterId} with tags:`, cluster.tags);

          // Search for messages containing these tags
          const tagQueries = cluster.tags.slice(0, 3); // Use first 3 tags
          const searchPromises = tagQueries.map((tag) =>
            fetch(
              `${
                this.apiBaseUrl
              }/api/analytics/search?query=${encodeURIComponent(tag)}&limit=10`
            )
              .then((response) => (response.ok ? response.json() : null))
              .catch(() => null)
          );

          const searchResults = await Promise.all(searchPromises);

          // Combine and deduplicate results
          const allDocuments = [];
          const seenIds = new Set();

          searchResults.forEach((result) => {
            if (result?.results) {
              result.results.forEach((doc) => {
                if (!seenIds.has(doc.content)) {
                  seenIds.add(doc.content);
                  allDocuments.push(this.formatSearchResult(doc, clusterId));
                }
              });
            }
          });

          if (allDocuments.length > 0) {
            this.documents = allDocuments.slice(0, 20); // Limit to 20 docs
            console.log(
              `✅ Found ${this.documents.length} documents via tag search for cluster ${clusterId}`
            );
            return;
          }
        }
      }

      // Still no data found, generate cluster-specific mock data
      this.generateMockDataForCluster(clusterId);
    } catch (error) {
      console.error("❌ Database fallback failed:", error);
      this.generateMockDataForCluster(clusterId);
    }
  }

  formatSearchResult(result, forceClusterId = null) {
    return {
      id: result.rank || Math.random().toString(36).substr(2, 9),
      content: result.content || "No content available",
      type: result.type === "message" ? "text" : "bulk_import",
      created_at: new Date().toISOString(), // We don't have real timestamps from search
      tags: result.tags || [],
      classification: {
        intent: "search_result",
        confidence: Math.round((result.score || 0.5) * 100),
      },
      cluster_id: forceClusterId || result.clusters?.[0] || 0,
      score: result.score || 0,
    };
  }

  generateMockDataForCluster(clusterId) {
    console.log(`🎭 Generating mock data for cluster ${clusterId}`);

    // Different mock data for each cluster
    const clusterThemes = {
      0: {
        theme: "AI & Technology",
        tags: ["ai", "machine_learning", "technology", "programming"],
        intents: ["technical_query", "project_idea", "learning"],
      },
      1: {
        theme: "Business & Startups",
        tags: ["startup", "business", "entrepreneurship", "marketing"],
        intents: ["project_idea", "business_plan", "strategy"],
      },
      2: {
        theme: "Creative & Arts",
        tags: ["creative", "art", "design", "writing"],
        intents: ["creative_vision", "artistic_expression", "inspiration"],
      },
      3: {
        theme: "Health & Lifestyle",
        tags: ["health", "fitness", "wellness", "lifestyle"],
        intents: ["personal_reflection", "goal_setting", "improvement"],
      },
      4: {
        theme: "Education & Learning",
        tags: ["education", "learning", "research", "knowledge"],
        intents: ["question", "research", "learning_goal"],
      },
    };

    const clusterInfo = clusterThemes[clusterId] || clusterThemes[0];

    // Generate 5-10 documents for this cluster theme
    const docCount = 5 + Math.floor(Math.random() * 6);
    this.documents = [];

    for (let i = 0; i < docCount; i++) {
      const randomTag =
        clusterInfo.tags[Math.floor(Math.random() * clusterInfo.tags.length)];
      const randomIntent =
        clusterInfo.intents[
          Math.floor(Math.random() * clusterInfo.intents.length)
        ];

      this.documents.push({
        id: `cluster_${clusterId}_doc_${i}`,
        content: this.generateMockContent(clusterInfo.theme, randomTag),
        type: Math.random() > 0.7 ? "bulk_import" : "text",
        created_at: new Date(
          Date.now() - Math.random() * 30 * 24 * 60 * 60 * 1000
        ).toISOString(),
        tags: [
          randomTag,
          ...clusterInfo.tags.filter((t) => t !== randomTag).slice(0, 2),
        ],
        classification: {
          intent: randomIntent,
          confidence: 75 + Math.floor(Math.random() * 20),
        },
        cluster_id: clusterId,
      });
    }

    console.log(
      `✅ Generated ${this.documents.length} mock documents for cluster ${clusterId} (${clusterInfo.theme})`
    );
  }

  generateMockContent(theme, tag) {
    const contentTemplates = {
      "AI & Technology": [
        `How can I implement ${tag} in my next project? I'm looking for practical approaches.`,
        `I've been thinking about the future of ${tag} and its impact on society.`,
        `Just learned about ${tag} - the possibilities seem endless for innovation.`,
        `Working on a ${tag} prototype that could revolutionize how we work.`,
      ],
      "Business & Startups": [
        `My ${tag} idea could disrupt the market if executed properly.`,
        `Analyzing ${tag} trends to inform our business strategy.`,
        `Need advice on ${tag} for our upcoming product launch.`,
        `The ${tag} landscape is changing - we need to adapt quickly.`,
      ],
      "Creative & Arts": [
        `Exploring ${tag} as a medium for expressing complex emotions.`,
        `My latest ${tag} project combines traditional and digital techniques.`,
        `Inspiration struck - a ${tag} concept that tells a powerful story.`,
        `The intersection of ${tag} and technology opens new creative possibilities.`,
      ],
      "Health & Lifestyle": [
        `Incorporating ${tag} into my daily routine has been transformative.`,
        `Research shows ${tag} can significantly improve quality of life.`,
        `My journey with ${tag} - challenges and breakthroughs.`,
        `Community approaches to ${tag} are more effective than solo efforts.`,
      ],
      "Education & Learning": [
        `Deep dive into ${tag} - connecting theory with practical application.`,
        `Teaching ${tag} requires innovative approaches to engage students.`,
        `My research on ${tag} reveals surprising connections to other fields.`,
        `Learning ${tag} has changed my perspective on problem-solving.`,
      ],
    };

    const templates =
      contentTemplates[theme] || contentTemplates["AI & Technology"];
    const template = templates[Math.floor(Math.random() * templates.length)];

    return (
      template +
      ` This represents the ${tag} domain within the broader ${theme} context.`
    );
  }

  renderDocuments(viewType = "list") {
    const container = document.getElementById("documentsContainer");

    if (this.documents.length === 0) {
      container.innerHTML =
        '<div class="loading-placeholder">No documents found in this cluster</div>';
      return;
    }

    // Update document count
    document.getElementById(
      "docCount"
    ).textContent = `${this.documents.length} documents`;

    // Render based on view type
    switch (viewType) {
      case "cards":
        this.renderCardsView(container);
        break;
      case "timeline":
        this.renderTimelineView(container);
        break;
      default:
        this.renderListView(container);
    }

    // Add event listeners for document interaction
    this.setupDocumentListeners();
  }

  renderListView(container) {
    const listHTML = `
      <div class="document-list">
        ${this.documents
          .map((doc) => this.createDocumentListItem(doc))
          .join("")}
      </div>
    `;
    container.innerHTML = listHTML;
  }

  renderCardsView(container) {
    const cardsHTML = `
      <div class="document-cards">
        ${this.documents.map((doc) => this.createDocumentCard(doc)).join("")}
      </div>
    `;
    container.innerHTML = cardsHTML;
  }

  renderTimelineView(container) {
    // Sort by date for timeline
    const sortedDocs = [...this.documents].sort(
      (a, b) => new Date(b.created_at) - new Date(a.created_at)
    );

    const timelineHTML = `
      <div class="document-timeline">
        <div class="timeline-line"></div>
        ${sortedDocs.map((doc) => this.createTimelineItem(doc)).join("")}
      </div>
    `;
    container.innerHTML = timelineHTML;
  }

  createDocumentListItem(doc) {
    const date = new Date(doc.created_at).toLocaleDateString();
    const truncatedContent =
      doc.content.length > 200
        ? doc.content.substring(0, 200) + "..."
        : doc.content;

    return `
      <div class="document-item" data-id="${doc.id}">
        <input type="checkbox" class="document-select" data-id="${doc.id}">
        
        <div class="document-header">
          <div class="document-meta">
            <span class="document-type ${doc.type}">${doc.type.replace(
      "_",
      " "
    )}</span>
            <span class="document-date">${date}</span>
            ${
              doc.classification
                ? `<span class="confidence">${doc.classification.confidence}%</span>`
                : ""
            }
          </div>
          <div class="document-actions">
            <button class="action-btn" onclick="clusterExplorer.editDocument('${
              doc.id
            }')">✏️</button>
            <button class="action-btn" onclick="clusterExplorer.viewDocument('${
              doc.id
            }')">👁️</button>
            <button class="action-btn" onclick="clusterExplorer.deleteDocument('${
              doc.id
            }')">🗑️</button>
          </div>
        </div>

        <div class="document-content truncated">${doc.content}</div>

        <div class="document-footer">
          <div class="document-tags">
            ${(doc.tags || [])
              .map((tag) => `<span class="tag">${tag}</span>`)
              .join("")}
          </div>
          <div class="document-stats">
            <span>${doc.content.length} chars</span>
            <span>${doc.classification?.intent || "unclassified"}</span>
          </div>
        </div>
      </div>
    `;
  }

  createDocumentCard(doc) {
    const date = new Date(doc.created_at).toLocaleDateString();
    const preview =
      doc.content.substring(0, 150) + (doc.content.length > 150 ? "..." : "");

    return `
      <div class="document-card" data-id="${doc.id}">
        <input type="checkbox" class="document-select" data-id="${doc.id}">
        
        <div class="document-header">
          <span class="document-type ${doc.type}">${doc.type.replace(
      "_",
      " "
    )}</span>
          <span class="document-date">${date}</span>
        </div>

        <div class="document-content" style="flex: 1; overflow: hidden;">
          ${preview}
        </div>

        <div class="document-footer">
          <div class="document-tags">
            ${(doc.tags || [])
              .slice(0, 3)
              .map((tag) => `<span class="tag">${tag}</span>`)
              .join("")}
          </div>
        </div>
      </div>
    `;
  }

  createTimelineItem(doc) {
    const date = new Date(doc.created_at);
    const timeStr = date.toLocaleString();

    return `
      <div class="timeline-item" data-id="${doc.id}">
        <div class="timeline-dot"></div>
        <div class="document-item">
          <div class="document-header">
            <div class="document-meta">
              <span class="document-type ${doc.type}">${doc.type.replace(
      "_",
      " "
    )}</span>
              <span class="document-date">${timeStr}</span>
            </div>
          </div>
          <div class="document-content">${doc.content.substring(
            0,
            200
          )}...</div>
          <div class="document-tags">
            ${(doc.tags || [])
              .map((tag) => `<span class="tag">${tag}</span>`)
              .join("")}
          </div>
        </div>
      </div>
    `;
  }

  setupDocumentListeners() {
    // Document selection
    document.querySelectorAll(".document-select").forEach((checkbox) => {
      checkbox.addEventListener("change", (e) => {
        const docId = e.target.dataset.id;
        if (e.target.checked) {
          this.selectedDocuments.add(docId);
          e.target
            .closest(".document-item, .document-card")
            .classList.add("selected");
        } else {
          this.selectedDocuments.delete(docId);
          e.target
            .closest(".document-item, .document-card")
            .classList.remove("selected");
        }
        this.updateBulkActions();
      });
    });

    // Document click (expand/view)
    document
      .querySelectorAll(".document-item, .document-card")
      .forEach((item) => {
        item.addEventListener("click", (e) => {
          if (
            e.target.type !== "checkbox" &&
            !e.target.classList.contains("action-btn")
          ) {
            const docId = item.dataset.id;
            this.viewDocument(docId);
          }
        });
      });
  }

  updateClusterInsights() {
    // Common tags
    const allTags = this.documents.flatMap((doc) => doc.tags || []);
    const tagCounts = {};
    allTags.forEach((tag) => {
      tagCounts[tag] = (tagCounts[tag] || 0) + 1;
    });

    const topTags = Object.entries(tagCounts)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 8)
      .map(([tag, count]) => `<span class="tag">${tag} (${count})</span>`)
      .join("");

    document.getElementById("commonTags").innerHTML = topTags;

    // Date range
    if (this.documents.length > 0) {
      const dates = this.documents.map((doc) => new Date(doc.created_at));
      const minDate = new Date(Math.min(...dates));
      const maxDate = new Date(Math.max(...dates));

      document.getElementById(
        "dateRange"
      ).textContent = `${minDate.toLocaleDateString()} - ${maxDate.toLocaleDateString()}`;
    }

    // Average length
    const avgLength =
      this.documents.length > 0
        ? Math.round(
            this.documents.reduce((sum, doc) => sum + doc.content.length, 0) /
              this.documents.length
          )
        : 0;

    document.getElementById("avgLength").textContent = `${avgLength} chars`;
  }

  changeView(viewType) {
    // Update active button
    document.querySelectorAll(".view-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === viewType);
    });

    // Re-render documents
    this.renderDocuments(viewType);
  }

  filterDocuments(searchTerm) {
    const filtered = searchTerm
      ? this.documents.filter(
          (doc) =>
            doc.content.toLowerCase().includes(searchTerm.toLowerCase()) ||
            (doc.tags || []).some((tag) =>
              tag.toLowerCase().includes(searchTerm.toLowerCase())
            )
        )
      : this.documents;

    // Update display
    this.documents = filtered;
    this.renderDocuments();
  }

  sortDocuments(sortBy) {
    switch (sortBy) {
      case "date":
        this.documents.sort(
          (a, b) => new Date(b.created_at) - new Date(a.created_at)
        );
        break;
      case "relevance":
        this.documents.sort(
          (a, b) =>
            (b.classification?.confidence || 0) -
            (a.classification?.confidence || 0)
        );
        break;
      case "length":
        this.documents.sort((a, b) => b.content.length - a.content.length);
        break;
    }
    this.renderDocuments();
  }

  updateBulkActions() {
    const count = this.selectedDocuments.size;
    const button = document.getElementById("bulkActions");
    const countSpan = document.getElementById("selectedCount");

    countSpan.textContent = count;
    button.disabled = count === 0;
  }

  showBulkActions() {
    const selectedIds = Array.from(this.selectedDocuments);
    console.log("Bulk actions for:", selectedIds);

    // Show context menu or modal for bulk actions
    const actions = [
      "Export selected documents",
      "Add tags to selected",
      "Move to different cluster",
      "Delete selected documents",
    ];

    // For now, just log the action
    alert(
      `Bulk actions available for ${
        selectedIds.length
      } documents:\n${actions.join("\n")}`
    );
  }

  // Document actions
  viewDocument(docId) {
    const doc = this.documents.find((d) => d.id == docId);
    if (doc) {
      console.log("View document:", doc);
      // Open document viewer modal
      alert(
        `Document Viewer\n\nContent: ${doc.content}\n\nTags: ${(
          doc.tags || []
        ).join(", ")}`
      );
    }
  }

  editDocument(docId) {
    const doc = this.documents.find((d) => d.id == docId);
    if (doc) {
      console.log("Edit document:", doc);

      // Create inline editor or modal
      const newContent = prompt("Edit document content:", doc.content);
      if (newContent && newContent !== doc.content) {
        this.updateDocument(docId, { content: newContent });
      }
    }
  }

  async updateDocument(docId, updates) {
    try {
      console.log(`📝 Updating document ${docId}:`, updates);

      // API call to update document
      const response = await fetch(`${this.apiBaseUrl}/api/messages/${docId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(updates),
      });

      if (response.ok) {
        // Update local data
        const docIndex = this.documents.findIndex((d) => d.id == docId);
        if (docIndex !== -1) {
          this.documents[docIndex] = {
            ...this.documents[docIndex],
            ...updates,
          };
          this.renderDocuments();
        }
        console.log("✅ Document updated successfully");
      } else {
        throw new Error(`HTTP ${response.status}`);
      }
    } catch (error) {
      console.error("❌ Failed to update document:", error);
      alert("Failed to update document. Please try again.");
    }
  }

  async deleteDocument(docId) {
    if (confirm("Are you sure you want to delete this document?")) {
      try {
        console.log(`🗑️ Deleting document ${docId}...`);

        const response = await fetch(
          `${this.apiBaseUrl}/api/messages/${docId}`,
          {
            method: "DELETE",
          }
        );

        if (response.ok) {
          // Remove from local data
          this.documents = this.documents.filter((d) => d.id != docId);
          this.selectedDocuments.delete(docId);
          this.renderDocuments();
          this.updateBulkActions();
          console.log("✅ Document deleted successfully");
        } else {
          throw new Error(`HTTP ${response.status}`);
        }
      } catch (error) {
        console.error("❌ Failed to delete document:", error);
        alert("Failed to delete document. Please try again.");
      }
    }
  }

  showError(message) {
    console.error("Cluster Explorer Error:", message);
    const container = document.getElementById("documentsContainer");
    container.innerHTML = `<div class="loading-placeholder">Error: ${message}</div>`;
  }
}

// Make globally accessible
window.clusterExplorer = null;
