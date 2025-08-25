// knowledge-graph-explorer.js - Complete MVP Implementation
import * as d3 from "d3";
import markdownRenderer from "./utils/markdownRenderer.js";

class KnowledgeGraphExplorer {
  constructor(apiBaseUrl = "http://localhost:8000") {
    this.apiBaseUrl = apiBaseUrl;
    this.isVisible = false;
    this.nodes = [];
    this.links = [];
    this.simulation = null;
    this.svg = null;
    this.selectedNode = null;
    this.draggedConnection = null;
    this.connectionMode = false;
    this.searchTimeout = null;

    // Graph dimensions
    this.width = 1000;
    this.height = 600;
    this.nodeRadius = 20;

    // Content renderer for fixing [object Object] issues
    this.contentRenderer = new ContentRenderer();

    this.init();
  }

  init() {
    this.createGraphHTML();
    this.setupEventListeners();
    this.initializeGraph();
  }

  createGraphHTML() {
    const graphHTML = `
      <div id="knowledgeGraphExplorer" class="knowledge-graph-explorer hidden">
        <div class="graph-container">
          <!-- Header with Controls -->
          <div class="graph-header">
            <div class="header-left">
              <button id="backFromGraph" class="back-btn">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                  <path d="m12 19-7-7 7-7"/>
                  <path d="M19 12H5"/>
                </svg>
                Back
              </button>
              <h2>🕸️ Knowledge Graph</h2>
              <div class="graph-stats">
                <span id="nodeCount">0 nodes</span>
                <span id="linkCount">0 connections</span>
              </div>
            </div>
            
            <div class="header-controls">
              <!-- Search with Wiki-style linking -->
              <div class="graph-search-container">
                <input type="text" id="graphSearch" placeholder="Search or [[create links]]..." />
                <div id="searchSuggestions" class="search-suggestions hidden"></div>
              </div>
              
              <!-- View Controls -->
              <div class="view-controls">
                <button id="graphViewBtn" class="view-btn active" data-view="graph">
                  🕸️ Graph
                </button>
                <button id="listViewBtn" class="view-btn" data-view="list">
                  📋 List
                </button>
              </div>
              
              <!-- Connection Mode Toggle -->
              <button id="connectionModeBtn" class="connection-mode-btn" title="Connection Mode">
                🔗 Connect
              </button>
              
              <button id="closeGraphExplorer" class="close-btn">✕</button>
            </div>
          </div>

          <!-- Main Content Area -->
          <div class="graph-main">
            <!-- Graph View -->
            <div id="graphView" class="graph-view active">
              <div class="graph-canvas-container">
                <svg id="knowledgeGraphSVG" class="knowledge-graph-svg"></svg>
                
                <!-- Graph Controls -->
                <div class="graph-controls">
                  <button id="zoomInBtn" class="control-btn" title="Zoom In">🔍+</button>
                  <button id="zoomOutBtn" class="control-btn" title="Zoom Out">🔍-</button>
                  <button id="centerGraphBtn" class="control-btn" title="Center Graph">🎯</button>
                  <button id="togglePhysicsBtn" class="control-btn" title="Toggle Physics">⚡</button>
                </div>
                
                <!-- Connection Creation Overlay -->
                <div id="connectionOverlay" class="connection-overlay hidden">
                  <div class="connection-form">
                    <h3>Create Connection</h3>
                    <div class="connection-preview">
                      <span id="sourceNodeName"></span> ↔ <span id="targetNodeName"></span>
                    </div>
                    <select id="connectionType" class="connection-type-select">
                      <option value="conceptual">Conceptual Link</option>
                      <option value="temporal">Time-based</option>
                      <option value="semantic">Semantic</option>
                      <option value="causal">Cause-Effect</option>
                      <option value="reference">Reference</option>
                    </select>
                    <textarea id="connectionNote" placeholder="Optional: Describe this connection..." rows="3"></textarea>
                    <div class="connection-actions">
                      <button id="cancelConnection" class="btn-secondary">Cancel</button>
                      <button id="confirmConnection" class="btn-primary">Create Connection</button>
                    </div>
                  </div>
                </div>
              </div>
            </div>

            <!-- List View -->
            <div id="listView" class="list-view">
              <div class="list-container">
                <div class="list-filters">
                  <select id="contentTypeFilter">
                    <option value="all">All Content</option>
                    <option value="message">Messages</option>
                    <option value="conversation">Conversations</option>
                    <option value="insight">Insights</option>
                  </select>
                  <select id="sortOrder">
                    <option value="recent">Most Recent</option>
                    <option value="connected">Most Connected</option>
                    <option value="relevant">Most Relevant</option>
                  </select>
                </div>
                <div id="nodesList" class="nodes-list"></div>
              </div>
            </div>
          </div>

          <!-- Side Inspector Panel -->
          <div class="graph-inspector" id="graphInspector">
            <div class="inspector-header">
              <h3>🔍 Node Details</h3>
              <button id="closeInspector" class="close-btn">×</button>
            </div>
            
            <div class="inspector-content">
              <!-- Selected Node Info -->
              <div class="inspector-section" id="nodeInfo">
                <h4>Select a node to see details</h4>
              </div>
              
              <!-- AI Connection Suggestions -->
              <div class="inspector-section" id="aiSuggestions">
                <h4>🤖 Connection Suggestions</h4>
                <div id="suggestionsList" class="suggestions-list">
                  <div class="loading-placeholder">Select a node to see AI suggestions</div>
                </div>
              </div>
              
              <!-- Connected Nodes -->
              <div class="inspector-section" id="connectedNodes">
                <h4>🔗 Connected Knowledge</h4>
                <div id="connectionsList" class="connections-list">
                  <div class="loading-placeholder">No connections to display</div>
                </div>
              </div>
              
              <!-- Actions -->
              <div class="inspector-section" id="nodeActions">
                <h4>Actions</h4>
                <div class="action-buttons">
                  <button id="editNodeBtn" class="action-btn">✏️ Edit</button>
                  <button id="duplicateNodeBtn" class="action-btn">📋 Duplicate</button>
                  <button id="deleteNodeBtn" class="action-btn danger">🗑️ Delete</button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    `;

    document.body.insertAdjacentHTML("beforeend", graphHTML);
    this.addGraphCSS();
  }

  addGraphCSS() {
    const css = `
      /* Knowledge Graph Explorer Styles */
      .knowledge-graph-explorer {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: linear-gradient(135deg, #0a0b0f 0%, #0f1019 100%);
        z-index: 10000;
        font-family: -apple-system, BlinkMacSystemFont, 'Inter', sans-serif;
        color: #e4e4e7;
        opacity: 0;
        transition: opacity 0.4s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .knowledge-graph-explorer:not(.hidden) {
        opacity: 1;
      }

      .knowledge-graph-explorer.hidden {
        display: none;
      }

      .graph-container {
        width: 100%;
        height: 100%;
        display: flex;
        flex-direction: column;
      }

      /* Header */
      .graph-header {
        background: rgba(26, 27, 35, 0.9);
        backdrop-filter: blur(20px);
        border-bottom: 1px solid #2a2d3d;
        padding: 16px 24px;
        display: flex;
        justify-content: space-between;
        align-items: center;
      }

      .header-left {
        display: flex;
        align-items: center;
        gap: 20px;
      }

      .back-btn {
        background: #1a1b23;
        border: 1px solid #2a2d3d;
        color: #e4e4e7;
        padding: 8px 12px;
        border-radius: 8px;
        cursor: pointer;
        transition: all 0.2s ease;
        display: flex;
        align-items: center;
        gap: 6px;
        font-size: 14px;
      }

      .back-btn:hover {
        background: #252731;
        border-color: #4c5270;
        transform: translateX(-2px);
      }

      .graph-stats {
        display: flex;
        gap: 16px;
        font-size: 14px;
        color: #a1a1aa;
      }

      .header-controls {
        display: flex;
        align-items: center;
        gap: 12px;
      }

      /* Search with Wiki-style linking */
      .graph-search-container {
        position: relative;
      }

      .graph-search-container input {
        background: #1a1b23;
        border: 1px solid #2a2d3d;
        color: #e4e4e7;
        padding: 8px 12px;
        border-radius: 8px;
        width: 280px;
        font-size: 14px;
        transition: all 0.2s ease;
      }

      .graph-search-container input:focus {
        outline: none;
        border-color: #8b5cf6;
        box-shadow: 0 0 0 3px rgba(139, 92, 246, 0.1);
      }

      .search-suggestions {
        position: absolute;
        top: 100%;
        left: 0;
        right: 0;
        background: #1a1b23;
        border: 1px solid #2a2d3d;
        border-radius: 8px;
        margin-top: 4px;
        max-height: 200px;
        overflow-y: auto;
        z-index: 1000;
      }

      .suggestion-item {
        padding: 8px 12px;
        cursor: pointer;
        transition: background 0.2s ease;
        border-bottom: 1px solid rgba(255, 255, 255, 0.05);
      }

      .suggestion-item:hover {
        background: rgba(139, 92, 246, 0.1);
      }

      .suggestion-item:last-child {
        border-bottom: none;
      }

      .view-controls {
        display: flex;
        background: #1a1b23;
        border: 1px solid #2a2d3d;
        border-radius: 10px;
        padding: 2px;
      }

      .view-btn {
        background: transparent;
        border: none;
        color: #a1a1aa;
        padding: 8px 12px;
        border-radius: 8px;
        cursor: pointer;
        transition: all 0.2s ease;
        font-size: 12px;
        font-weight: 500;
      }

      .view-btn.active {
        background: #8b5cf6;
        color: white;
        box-shadow: 0 0 10px rgba(139, 92, 246, 0.3);
      }

      .connection-mode-btn {
        background: #1a1b23;
        border: 1px solid #2a2d3d;
        color: #a1a1aa;
        padding: 8px 12px;
        border-radius: 8px;
        cursor: pointer;
        transition: all 0.2s ease;
        font-size: 12px;
      }

      .connection-mode-btn.active {
        background: #10b981;
        color: white;
        border-color: #10b981;
        box-shadow: 0 0 10px rgba(16, 185, 129, 0.3);
      }

      /* Main Content Area */
      .graph-main {
        flex: 1;
        display: flex;
        overflow: hidden;
      }

      .graph-view,
      .list-view {
        flex: 1;
        display: none;
        overflow: hidden;
      }

      .graph-view.active,
      .list-view.active {
        display: flex;
        flex-direction: column;
      }

      /* Graph Canvas */
      .graph-canvas-container {
        flex: 1;
        position: relative;
        overflow: hidden;
      }

      .knowledge-graph-svg {
        width: 100%;
        height: 100%;
        background: radial-gradient(circle at 20% 50%, rgba(139, 92, 246, 0.05) 0%, transparent 50%),
                    radial-gradient(circle at 80% 20%, rgba(16, 185, 129, 0.05) 0%, transparent 50%);
      }

      /* Graph Controls */
      .graph-controls {
        position: absolute;
        top: 20px;
        right: 20px;
        display: flex;
        flex-direction: column;
        gap: 8px;
      }

      .control-btn {
        background: rgba(26, 27, 35, 0.9);
        border: 1px solid #2a2d3d;
        color: #e4e4e7;
        padding: 8px;
        border-radius: 6px;
        cursor: pointer;
        transition: all 0.2s ease;
        font-size: 12px;
        backdrop-filter: blur(10px);
      }

      .control-btn:hover {
        background: rgba(139, 92, 246, 0.2);
        border-color: #8b5cf6;
      }

      /* D3 Graph Styles */
      .graph-node {
        cursor: pointer;
        stroke-width: 2px;
        transition: all 0.3s ease;
      }

      .graph-node.message {
        fill: #10b981;
        stroke: rgba(16, 185, 129, 0.5);
      }

      .graph-node.conversation {
        fill: #8b5cf6;
        stroke: rgba(139, 92, 246, 0.5);
      }

      .graph-node.insight {
        fill: #f59e0b;
        stroke: rgba(245, 158, 11, 0.5);
      }

      .graph-node.selected {
        stroke: #ffffff;
        stroke-width: 4px;
        filter: drop-shadow(0 0 15px currentColor);
      }

      .graph-node.highlighted {
        stroke: #06b6d4;
        stroke-width: 3px;
        filter: drop-shadow(0 0 10px #06b6d4);
      }

      .graph-link {
        stroke: rgba(255, 255, 255, 0.2);
        stroke-width: 1px;
        fill: none;
        transition: all 0.3s ease;
      }

      .graph-link.strong {
        stroke: rgba(139, 92, 246, 0.4);
        stroke-width: 2px;
      }

      .graph-link.highlighted {
        stroke: #8b5cf6;
        stroke-width: 3px;
        stroke-dasharray: 5,5;
        animation: dash 1s linear infinite;
      }

      .graph-link.temporary {
        stroke: #10b981;
        stroke-width: 2px;
        stroke-dasharray: 3,3;
      }

      @keyframes dash {
        to {
          stroke-dashoffset: -10;
        }
      }

      .node-label {
        fill: #e4e4e7;
        font-size: 11px;
        font-family: inherit;
        text-anchor: middle;
        dominant-baseline: central;
        pointer-events: none;
        text-shadow: 0 0 3px rgba(0, 0, 0, 0.7);
      }

      /* Connection Overlay */
      .connection-overlay {
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        bottom: 0;
        background: rgba(0, 0, 0, 0.7);
        display: flex;
        align-items: center;
        justify-content: center;
        backdrop-filter: blur(5px);
        z-index: 100;
      }

      .connection-form {
        background: #1a1b23;
        border: 1px solid #2a2d3d;
        border-radius: 16px;
        padding: 24px;
        max-width: 500px;
        width: 90%;
      }

      .connection-form h3 {
        margin: 0 0 16px 0;
        color: #e4e4e7;
      }

      .connection-preview {
        background: rgba(139, 92, 246, 0.1);
        border: 1px solid rgba(139, 92, 246, 0.3);
        border-radius: 8px;
        padding: 12px;
        margin: 16px 0;
        text-align: center;
        font-weight: 500;
      }

      .connection-type-select,
      .connection-form textarea {
        width: 100%;
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid #2a2d3d;
        border-radius: 8px;
        padding: 8px 12px;
        color: #e4e4e7;
        margin: 8px 0;
        font-family: inherit;
      }

      .connection-form textarea {
        resize: vertical;
        min-height: 60px;
      }

      .connection-actions {
        display: flex;
        gap: 12px;
        margin-top: 16px;
      }

      .btn-secondary,
      .btn-primary {
        flex: 1;
        padding: 10px 20px;
        border-radius: 8px;
        border: none;
        cursor: pointer;
        font-weight: 500;
        transition: all 0.2s ease;
      }

      .btn-secondary {
        background: #252731;
        color: #a1a1aa;
        border: 1px solid #2a2d3d;
      }

      .btn-secondary:hover {
        background: #2a2d3d;
      }

      .btn-primary {
        background: linear-gradient(135deg, #8b5cf6, #7c3aed);
        color: white;
      }

      .btn-primary:hover {
        transform: translateY(-1px);
        box-shadow: 0 4px 12px rgba(139, 92, 246, 0.3);
      }

      /* List View */
      .list-container {
        flex: 1;
        padding: 24px;
        overflow-y: auto;
      }

      .list-filters {
        display: flex;
        gap: 12px;
        margin-bottom: 24px;
      }

      .list-filters select {
        background: #1a1b23;
        border: 1px solid #2a2d3d;
        color: #e4e4e7;
        padding: 8px 12px;
        border-radius: 8px;
        cursor: pointer;
      }

      .nodes-list {
        display: flex;
        flex-direction: column;
        gap: 16px;
      }

      .node-card {
        background: #1a1b23;
        border: 1px solid #2a2d3d;
        border-radius: 12px;
        padding: 20px;
        cursor: pointer;
        transition: all 0.3s ease;
      }

      .node-card:hover {
        border-color: #8b5cf6;
        transform: translateY(-2px);
        box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
      }

      .node-card.selected {
        border-color: #8b5cf6;
        background: rgba(139, 92, 246, 0.1);
      }

      .node-card-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 12px;
      }

      .node-type-badge {
        background: #10b981;
        color: white;
        padding: 4px 8px;
        border-radius: 6px;
        font-size: 10px;
        font-weight: 600;
        text-transform: uppercase;
      }

      .node-type-badge.conversation { background: #8b5cf6; }
      .node-type-badge.insight { background: #f59e0b; }

      .node-connections-count {
        color: #a1a1aa;
        font-size: 12px;
      }

      .node-content-preview {
        color: #cbd5e1;
        line-height: 1.5;
        margin-bottom: 12px;
      }

      .node-meta {
        display: flex;
        justify-content: space-between;
        align-items: center;
        font-size: 12px;
        color: #71717a;
      }

      /* Inspector Panel */
      .graph-inspector {
        width: 100vw;
        background: #1a1b23;
        border-left: 1px solid #2a2d3d;
        display: flex;
        flex-direction: column;
        overflow: hidden;
      }

      .inspector-header {
        padding: 20px 24px;
        border-bottom: 1px solid #2a2d3d;
        display: flex;
        justify-content: space-between;
        align-items: center;
      }

      .inspector-header h3 {
        margin: 0;
        font-size: 16px;
      }

      .inspector-content {
        flex: 1;
        overflow-y: auto;
        padding: 0 24px 24px;
      }

      .inspector-section {
        margin: 24px 0;
      }

      .inspector-section h4 {
        font-size: 13px;
        color: #a1a1aa;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        margin-bottom: 12px;
        font-weight: 500;
      }

      .suggestions-list,
      .connections-list {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }

      .suggestion-item,
      .connection-item {
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 8px;
        padding: 12px;
        cursor: pointer;
        transition: all 0.2s ease;
      }

      .suggestion-item:hover,
      .connection-item:hover {
        background: rgba(139, 92, 246, 0.1);
        border-color: #8b5cf6;
      }

      .suggestion-title,
      .connection-title {
        font-size: 13px;
        font-weight: 500;
        margin-bottom: 4px;
      }

      .suggestion-reason,
      .connection-type {
        font-size: 11px;
        color: #71717a;
      }

      .action-buttons {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }

      .action-btn {
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.1);
        color: #e4e4e7;
        padding: 8px 12px;
        border-radius: 6px;
        cursor: pointer;
        transition: all 0.2s ease;
        font-size: 12px;
        text-align: left;
      }

      .action-btn:hover {
        background: rgba(255, 255, 255, 0.1);
      }

      .action-btn.danger:hover {
        background: rgba(239, 68, 68, 0.2);
        border-color: #ef4444;
        color: #fca5a5;
      }

      /* Loading and Error States */
      .loading-placeholder {
        text-align: center;
        color: #71717a;
        font-style: italic;
        padding: 20px;
      }

      /* Responsive Design */
      @media (max-width: 1200px) {
        .graph-inspector {
          width: 300px;
        }
      }

      @media (max-width: 968px) {
        .graph-main {
          flex-direction: column;
        }
        
        .graph-inspector {
          width: 100%;
          height: 250px;
          border-left: none;
          border-top: 1px solid #2a2d3d;
        }
      }

      /* Utility Classes */
      .hidden {
        display: none !important;
      }
    `;

    const style = document.createElement("style");
    style.textContent = css;
    document.head.appendChild(style);
  }

  setupEventListeners() {
    // Navigation
    document.getElementById("backFromGraph").addEventListener("click", () => {
      this.hide();
    });

    document
      .getElementById("closeGraphExplorer")
      .addEventListener("click", () => {
        this.hide();
      });

    // View switching
    document.getElementById("graphViewBtn").addEventListener("click", () => {
      this.switchView("graph");
    });

    document.getElementById("listViewBtn").addEventListener("click", () => {
      this.switchView("list");
    });

    // Connection mode
    document
      .getElementById("connectionModeBtn")
      .addEventListener("click", () => {
        this.toggleConnectionMode();
      });

    // Graph controls
    document.getElementById("zoomInBtn").addEventListener("click", () => {
      this.zoomGraph(1.3);
    });

    document.getElementById("zoomOutBtn").addEventListener("click", () => {
      this.zoomGraph(0.7);
    });

    document.getElementById("centerGraphBtn").addEventListener("click", () => {
      this.centerGraph();
    });

    document
      .getElementById("togglePhysicsBtn")
      .addEventListener("click", () => {
        this.togglePhysics();
      });

    // Search with Wiki-style linking
    const searchInput = document.getElementById("graphSearch");
    searchInput.addEventListener("input", (e) => {
      this.handleSearchInput(e.target.value);
    });

    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        this.handleSearchSubmit(e.target.value);
      }
    });

    // Connection creation
    document
      .getElementById("cancelConnection")
      .addEventListener("click", () => {
        this.cancelConnectionCreation();
      });

    document
      .getElementById("confirmConnection")
      .addEventListener("click", () => {
        this.confirmConnectionCreation();
      });

    // Inspector
    document.getElementById("closeInspector").addEventListener("click", () => {
      this.closeInspector();
    });

    document.getElementById("editNodeBtn").addEventListener("click", () => {
      this.editSelectedNode();
    });

    document.getElementById("deleteNodeBtn").addEventListener("click", () => {
      this.deleteSelectedNode();
    });

    // Escape key
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.isVisible) {
        if (this.connectionMode) {
          this.toggleConnectionMode();
        } else {
          this.hide();
        }
      }
    });
  }

  initializeGraph() {
    this.svg = d3.select("#knowledgeGraphSVG");

    // Create zoom behavior
    this.zoom = d3
      .zoom()
      .scaleExtent([0.1, 4])
      .on("zoom", (event) => {
        this.graphGroup.attr("transform", event.transform);
      });

    this.svg.call(this.zoom);

    // Create main graph group
    this.graphGroup = this.svg.append("g").attr("class", "graph-group");

    // Create layers for links and nodes
    this.linkLayer = this.graphGroup.append("g").attr("class", "link-layer");
    this.nodeLayer = this.graphGroup.append("g").attr("class", "node-layer");
    this.labelLayer = this.graphGroup.append("g").attr("class", "label-layer");

    // Initialize simulation
    this.simulation = d3
      .forceSimulation()
      .force(
        "link",
        d3
          .forceLink()
          .id((d) => d.id)
          .distance(100)
      )
      .force("charge", d3.forceManyBody().strength(-300))
      .force("center", d3.forceCenter(this.width / 2, this.height / 2))
      .force(
        "collision",
        d3.forceCollide().radius((d) => this.getNodeRadius(d) + 5)
      );

    this.updateGraphDimensions();
  }

  updateGraphDimensions() {
    const container = document.querySelector(".graph-canvas-container");
    if (container) {
      this.width = container.clientWidth;
      this.height = container.clientHeight;

      this.svg.attr("width", this.width).attr("height", this.height);
      this.simulation.force(
        "center",
        d3.forceCenter(this.width / 2, this.height / 2)
      );
    }
  }

  async show(initialData = null) {
    this.isVisible = true;
    document
      .getElementById("knowledgeGraphExplorer")
      .classList.remove("hidden");
    document.body.style.overflow = "hidden";

    this.updateGraphDimensions();
    await this.loadKnowledgeGraph(initialData);
    this.renderGraph();
  }

  hide() {
    this.isVisible = false;
    document.getElementById("knowledgeGraphExplorer").classList.add("hidden");
    document.body.style.overflow = "";
    this.selectedNode = null;
    this.connectionMode = false;
    this.updateConnectionModeUI();
  }

  async loadKnowledgeGraph(initialData = null) {
    try {
      console.log("🧠 Loading knowledge graph...");

      if (initialData) {
        this.processKnowledgeData(initialData);
        return;
      }

      // Load from multiple endpoints
      const [messagesData, conversationsData, clustersData] = await Promise.all(
        [
          this.loadMessages().catch((e) => ({ results: [] })),
          this.loadConversations().catch((e) => ({ conversations: [] })),
          this.loadClusters().catch((e) => ({ clusters: [] })),
        ]
      );

      // Convert to knowledge graph format
      this.processKnowledgeData({
        messages: messagesData.results || [],
        conversations: conversationsData.conversations || [],
        clusters: clustersData.clusters || [],
      });

      console.log(
        `✅ Loaded ${this.nodes.length} nodes and ${this.links.length} connections`
      );

      // If we didn't get enough data, try to load minimal fallback
      if (this.nodes.length === 0) {
        console.log(
          "⚠️ No real data available, attempting fallback data load..."
        );
        await this.generateFallbackData();
      }
    } catch (error) {
      console.error("❌ Failed to load knowledge graph:", error);
      await this.generateFallbackData();
    }
  }

  async loadMessages() {
    try {
      const response = await fetch(
        `${this.apiBaseUrl}/api/analytics/search?query=*&limit=100`,
        {
          method: "GET",
          headers: { "Content-Type": "application/json" },
          signal: AbortSignal.timeout(10000),
        }
      );

      if (response.ok) {
        const data = await response.json();
        console.log(`📊 Loaded ${data.results?.length || 0} messages from API`);
        return data;
      } else {
        console.warn(`⚠️ Messages API returned ${response.status}`);
        return { results: [] };
      }
    } catch (error) {
      console.error("❌ Failed to load messages:", error);
      return { results: [] };
    }
  }

  async loadConversations() {
    try {
      // Try new approach - get conversation data from search with session grouping
      const response = await fetch(
        `${this.apiBaseUrl}/api/analytics/search?query=*&limit=200&search_type=quick`,
        {
          method: "GET",
          headers: { "Content-Type": "application/json" },
          signal: AbortSignal.timeout(15000),
        }
      );

      if (response.ok) {
        const data = await response.json();
        console.log(
          `💬 Converting ${
            data.results?.length || 0
          } messages into conversation groups`
        );

        // Group messages by common patterns to create synthetic conversations
        const conversations = this.groupMessagesIntoConversations(
          data.results || []
        );
        console.log(
          `💬 Created ${conversations.length} synthetic conversations from messages`
        );

        return { conversations };
      } else {
        console.warn(`⚠️ Search API returned ${response.status}`);
        return { conversations: [] };
      }
    } catch (error) {
      console.error("❌ Failed to load conversations:", error);
      return { conversations: [] };
    }
  }

  groupMessagesIntoConversations(messages) {
    // Group messages by session_id, content similarity, or create thematic groups
    const conversationMap = new Map();
    const conversations = [];

    messages.forEach((msg, index) => {
      // Try to group by session if available
      let groupKey = msg.session_id || `theme_${Math.floor(index / 5)}`; // Group every 5 messages

      if (!conversationMap.has(groupKey)) {
        conversationMap.set(groupKey, {
          id: groupKey,
          session_id: groupKey,
          title: this.generateConversationTitle(msg),
          messages: [],
          created_at: msg.created_at || new Date().toISOString(),
        });
      }

      conversationMap.get(groupKey).messages.push(msg);
    });

    // Convert map to array and add metadata
    conversationMap.forEach((conv, key) => {
      conv.message_count = conv.messages.length;
      conv.title =
        conv.title ||
        this.generateConversationTitle(conv.messages[0]) ||
        `Conversation ${key}`;
      conversations.push(conv);
    });

    return conversations.slice(0, 50); // Limit to 50 conversations for performance
  }

  generateConversationTitle(message) {
    if (!message || !message.content) return "Untitled Conversation";

    const content = message.content;
    const tags = message.tags || [];

    // Use first significant tag as title
    if (tags.length > 0) {
      const meaningfulTags = tags.filter(
        (tag) => tag.length > 3 && !["error", "system"].includes(tag)
      );
      if (meaningfulTags.length > 0) {
        return `${meaningfulTags[0]} Discussion`;
      }
    }

    // Extract first sentence as title
    const firstSentence = content.split(/[.!?]+/)[0].trim();
    if (firstSentence.length > 10 && firstSentence.length < 60) {
      return firstSentence;
    }

    // Fallback to content preview
    return content.length > 50 ? content.substring(0, 47) + "..." : content;
  }

  async loadClusters() {
    try {
      const response = await fetch(
        `${this.apiBaseUrl}/api/analytics/clusters`,
        {
          method: "GET",
          headers: { "Content-Type": "application/json" },
          signal: AbortSignal.timeout(10000),
        }
      );

      if (response.ok) {
        const data = await response.json();
        console.log(
          `🧠 Loaded ${data.clusters?.length || 0} clusters from API`
        );
        return data;
      } else {
        console.warn(`⚠️ Clusters API returned ${response.status}`);
        return { clusters: [] };
      }
    } catch (error) {
      console.error("❌ Failed to load clusters:", error);
      return { clusters: [] };
    }
  }

  processKnowledgeData(data) {
    this.nodes = [];
    this.links = [];
    const nodeMap = new Map();

    console.log(
      `🔄 Processing knowledge data: ${data.messages?.length || 0} messages, ${
        data.conversations?.length || 0
      } conversations, ${data.clusters?.length || 0} clusters`
    );

    // Debug first message
    if (data.messages && data.messages.length > 0) {
      console.log(`🔍 Debug first message:`, data.messages[0]);
    }

    // Process messages as atomic nodes
    if (data.messages && data.messages.length > 0) {
      data.messages.forEach((msg, index) => {
        // Debug processing
        if (index < 3) {
          console.log(`🔍 Processing message ${index}:`, {
            content_length: msg.content?.length || 0,
            content_preview: msg.content?.substring(0, 100),
            tags: msg.tags,
          });
        }

        const nodeId = `msg_${msg.id || msg.rank || index}`;
        const node = {
          id: nodeId,
          type: "message",
          title: this.contentRenderer.extractTitle(
            msg.content || msg.text || ""
          ),
          content: msg.content || msg.text || "",
          tags: this.extractTags(msg),
          created_at:
            msg.created_at || msg.timestamp || new Date().toISOString(),
          session_id: msg.session_id,
          role: msg.role,
          connections: 0,
          x: Math.random() * this.width,
          y: Math.random() * this.height,
          rank: msg.rank || index,
          score: msg.score || 0.5,
        };

        // More lenient filtering - include most content
        if (node.content && node.content.trim().length > 10) {
          this.nodes.push(node);
          nodeMap.set(node.id, node);

          // Debug first few nodes
          if (index < 3) {
            console.log(`✅ Added node:`, {
              id: node.id,
              title: node.title,
              content_length: node.content.length,
              tags_count: node.tags.length,
            });
          }
        } else {
          // Debug skipped nodes
          if (index < 5) {
            console.log(
              `❌ Skipped node ${index}: content too short (${
                node.content?.length || 0
              } chars)`
            );
          }
        }
      });
      console.log(
        `📝 Added ${this.nodes.length} message nodes from ${data.messages.length} total messages`
      );
    } else {
      console.log(`⚠️ No messages data found`);
    }

    // Process conversations as composite nodes
    if (data.conversations && data.conversations.length > 0) {
      data.conversations.forEach((conv) => {
        const nodeId = `conv_${conv.id || conv.session_id || Math.random()}`;
        const node = {
          id: nodeId,
          type: "conversation",
          title:
            conv.title ||
            conv.session_id ||
            `Conversation ${conv.id}` ||
            "Untitled Conversation",
          content: this.contentRenderer.renderConversationPreview(
            conv.messages || []
          ),
          messageCount: conv.message_count || conv.messages?.length || 0,
          tags: this.extractConversationTags(conv),
          created_at:
            conv.created_at || conv.timestamp || new Date().toISOString(),
          session_id: conv.session_id || conv.id,
          connections: 0,
          x: Math.random() * this.width,
          y: Math.random() * this.height,
        };

        // Only add conversations with content
        if (node.messageCount > 0) {
          this.nodes.push(node);
          nodeMap.set(node.id, node);
        }
      });
      console.log(`💬 Added ${data.conversations.length} conversation nodes`);
    }

    // Process clusters as insight nodes - these should always load!
    if (data.clusters && data.clusters.length > 0) {
      console.log(`🧠 Processing ${data.clusters.length} clusters...`);

      data.clusters.forEach((cluster, index) => {
        const nodeId = `cluster_${cluster.cluster_id}`;
        const node = {
          id: nodeId,
          type: "insight",
          title: `${this.generateClusterTitle(cluster.tags)}`,
          content: `Topic cluster with ${
            cluster.tag_count || cluster.tags?.length || 0
          } related concepts: ${(cluster.tags || []).slice(0, 8).join(", ")}${
            (cluster.tags || []).length > 8 ? "..." : ""
          }`,
          tags: cluster.tags || [],
          created_at: new Date().toISOString(),
          cluster_id: cluster.cluster_id,
          tag_count: cluster.tag_count || cluster.tags?.length || 0,
          connections: 0,
          x: Math.random() * this.width,
          y: Math.random() * this.height,
        };

        this.nodes.push(node);
        nodeMap.set(node.id, node);

        // Debug first few clusters
        if (index < 3) {
          console.log(`✅ Added cluster node:`, {
            id: node.id,
            title: node.title,
            tag_count: node.tag_count,
          });
        }
      });
      console.log(`🧠 Added ${data.clusters.length} cluster nodes`);
    } else {
      console.log(`⚠️ No clusters data found`);
    }

    // FORCE LOAD CLUSTERS if available but not passed in data
    if (
      (!data.clusters || data.clusters.length === 0) &&
      this.nodes.length < 10
    ) {
      console.log(`🔄 Attempting to force-load clusters...`);
      this.loadClusters()
        .then((clustersData) => {
          if (clustersData.clusters && clustersData.clusters.length > 0) {
            console.log(
              `🔄 Force-loading ${clustersData.clusters.length} clusters...`
            );

            clustersData.clusters.forEach((cluster, index) => {
              const nodeId = `cluster_${cluster.cluster_id}`;
              const node = {
                id: nodeId,
                type: "insight",
                title: `${this.generateClusterTitle(cluster.tags)}`,
                content: `Topic cluster: ${(cluster.tags || [])
                  .slice(0, 5)
                  .join(", ")}`,
                tags: cluster.tags || [],
                created_at: new Date().toISOString(),
                cluster_id: cluster.cluster_id,
                tag_count: cluster.tag_count || cluster.tags?.length || 0,
                connections: 0,
                x: Math.random() * this.width,
                y: Math.random() * this.height,
              };

              this.nodes.push(node);
              nodeMap.set(node.id, node);
            });

            // Re-render with new cluster nodes
            this.renderGraph();
            this.updateStats();
            console.log(
              `🔄 Force-loaded ${clustersData.clusters.length} cluster nodes, total: ${this.nodes.length}`
            );
          }
        })
        .catch((e) => console.log(`⚠️ Could not force-load clusters:`, e));
    }

    // Create connections with multiple strategies
    this.createSemanticConnections(nodeMap);
    this.createTemporalConnections(nodeMap);
    this.createClusterConnections(nodeMap, data.clusters);

    // Update node connection counts
    this.updateNodeConnectionCounts();

    this.updateStats();
    console.log(
      `✅ Final graph: ${this.nodes.length} nodes, ${this.links.length} connections`
    );
  }

  generateClusterTitle(tags) {
    if (!tags || tags.length === 0) return "Empty Cluster";

    // Find the most descriptive tags (avoid technical/system tags)
    const descriptiveTags = tags.filter(
      (tag) =>
        tag.length > 3 &&
        !["error", "system", "unknown"].includes(tag.toLowerCase()) &&
        !tag.match(/^\d+$/) // Not just numbers
    );

    if (descriptiveTags.length > 0) {
      // Take first 2-3 most descriptive tags
      return descriptiveTags.slice(0, 3).join(" & ");
    }

    // Fallback to first tags
    return tags.slice(0, 2).join(" & ");
  }

  createClusterConnections(nodeMap, clusters) {
    if (!clusters || clusters.length === 0) return;

    console.log(`🔗 Creating cluster-based connections...`);
    const nodes = Array.from(nodeMap.values());
    let connectionCount = 0;

    // Connect messages to relevant clusters based on tag overlap
    clusters.forEach((cluster) => {
      const clusterNode = nodeMap.get(`cluster_${cluster.cluster_id}`);
      if (!clusterNode) return;

      const clusterTags = new Set(cluster.tags || []);

      nodes.forEach((node) => {
        if (node.type === "message" || node.type === "conversation") {
          const nodeTags = new Set(node.tags || []);
          const overlap = [...clusterTags].filter((tag) => nodeTags.has(tag));

          // Create connection if there's significant tag overlap
          if (overlap.length >= 1) {
            const strength = Math.min(overlap.length * 0.4, 1.0);

            this.links.push({
              source: node.id,
              target: clusterNode.id,
              type: "cluster_membership",
              strength,
              reason: `Shared topics: ${overlap.join(", ")}`,
            });
            connectionCount++;
          }
        }
      });
    });

    // Connect related clusters to each other
    for (let i = 0; i < clusters.length; i++) {
      for (let j = i + 1; j < clusters.length; j++) {
        const clusterA = clusters[i];
        const clusterB = clusters[j];

        const tagsA = new Set(clusterA.tags || []);
        const tagsB = new Set(clusterB.tags || []);
        const overlap = [...tagsA].filter((tag) => tagsB.has(tag));

        // Connect clusters with significant overlap
        if (overlap.length >= 2) {
          const strength = Math.min(overlap.length * 0.2, 0.8);

          this.links.push({
            source: `cluster_${clusterA.cluster_id}`,
            target: `cluster_${clusterB.cluster_id}`,
            type: "cluster_similarity",
            strength,
            reason: `Related topics: ${overlap.slice(0, 3).join(", ")}`,
          });
          connectionCount++;
        }
      }
    }

    console.log(`🔗 Created ${connectionCount} cluster-based connections`);
  }

  createSemanticConnections(nodeMap) {
    const nodes = Array.from(nodeMap.values());

    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const nodeA = nodes[i];
        const nodeB = nodes[j];

        // Tag-based connections
        const commonTags = this.getCommonTags(nodeA.tags, nodeB.tags);
        if (commonTags.length > 0) {
          this.links.push({
            source: nodeA.id,
            target: nodeB.id,
            type: "semantic",
            strength: Math.min(commonTags.length * 0.3, 1.0),
            reason: `Common tags: ${commonTags.join(", ")}`,
          });
        }

        // Content similarity (simplified)
        const contentSimilarity = this.calculateContentSimilarity(
          nodeA.content,
          nodeB.content
        );
        if (contentSimilarity > 0.3) {
          this.links.push({
            source: nodeA.id,
            target: nodeB.id,
            type: "conceptual",
            strength: contentSimilarity,
            reason: "Content similarity",
          });
        }
      }
    }
  }

  createTemporalConnections(nodeMap) {
    const nodes = Array.from(nodeMap.values()).sort(
      (a, b) => new Date(a.created_at) - new Date(b.created_at)
    );

    // Connect temporally adjacent nodes
    for (let i = 0; i < nodes.length - 1; i++) {
      const nodeA = nodes[i];
      const nodeB = nodes[i + 1];

      const timeDiff = new Date(nodeB.created_at) - new Date(nodeA.created_at);
      const hoursApart = timeDiff / (1000 * 60 * 60);

      // Connect if within 24 hours
      if (hoursApart <= 24) {
        this.links.push({
          source: nodeA.id,
          target: nodeB.id,
          type: "temporal",
          strength: Math.max(0.1, 1 - hoursApart / 24),
          reason: `Created ${Math.round(hoursApart)}h apart`,
        });
      }
    }
  }

  getCommonTags(tags1 = [], tags2 = []) {
    return tags1.filter((tag) => tags2.includes(tag));
  }

  calculateContentSimilarity(content1, content2) {
    try {
      // Ensure we have valid content
      if (
        !content1 ||
        !content2 ||
        typeof content1 !== "string" ||
        typeof content2 !== "string"
      ) {
        return 0;
      }

      // Extract keywords as arrays (not objects)
      const words1 = this.extractKeywordsAsArray(content1);
      const words2 = this.extractKeywordsAsArray(content2);

      if (words1.length === 0 || words2.length === 0) {
        return 0;
      }

      const intersection = words1.filter((word) => words2.includes(word));
      const union = [...new Set([...words1, ...words2])];

      return union.length > 0 ? intersection.length / union.length : 0;
    } catch (error) {
      console.warn("Content similarity calculation error:", error);
      return 0;
    }
  }

  extractKeywordsAsArray(content, count = 15) {
    if (!content || typeof content !== "string") return [];

    // Ensure stopWords exists
    if (!this.stopWords) {
      this.stopWords = new Set([
        "the",
        "and",
        "or",
        "but",
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "with",
        "by",
        "from",
        "this",
        "that",
        "these",
        "those",
        "a",
        "an",
      ]);
    }

    // Simple keyword extraction that returns an array
    return content
      .toLowerCase()
      .replace(/[^\w\s]/g, " ")
      .split(/\s+/)
      .filter((word) => word.length > 3 && !this.stopWords.has(word))
      .filter((word, index, arr) => arr.indexOf(word) === index) // Remove duplicates
      .slice(0, count); // Limit to count
  }

  extractTags(item) {
    // Extract tags from different possible formats
    if (item.tags && Array.isArray(item.tags)) {
      return item.tags.filter((tag) => tag && typeof tag === "string");
    }

    // If tags is a string, split it
    if (item.tags && typeof item.tags === "string") {
      return item.tags
        .split(",")
        .map((tag) => tag.trim())
        .filter((tag) => tag.length > 0);
    }

    // Extract from classifications
    const tags = [];
    if (item.classification) {
      if (item.classification.tags) tags.push(...item.classification.tags);
      if (item.classification.intent) tags.push(item.classification.intent);
    }

    // Extract from content analysis
    if (item.content && typeof item.content === "string") {
      const keywords = this.extractKeywordsFromContent(item.content);
      tags.push(...keywords.slice(0, 3)); // Add top 3 keywords as tags
    }

    return [...new Set(tags)]; // Remove duplicates
  }

  extractKeywordsFromContent(content) {
    if (!content || typeof content !== "string") return [];

    // Simple keyword extraction - extract meaningful words
    const words = content
      .toLowerCase()
      .replace(/[^\w\s]/g, " ")
      .split(/\s+/)
      .filter((word) => word.length > 3)
      .filter((word) => !this.isStopWord(word));

    // Count word frequency and return top keywords
    const wordCount = {};
    words.forEach((word) => {
      wordCount[word] = (wordCount[word] || 0) + 1;
    });

    return Object.entries(wordCount)
      .sort(([, a], [, b]) => b - a)
      .slice(0, 5)
      .map(([word]) => word);
  }

  isStopWord(word) {
    const stopWords = new Set([
      "the",
      "a",
      "an",
      "and",
      "or",
      "but",
      "in",
      "on",
      "at",
      "to",
      "for",
      "of",
      "with",
      "by",
      "is",
      "are",
      "was",
      "were",
      "be",
      "been",
      "have",
      "has",
      "had",
      "do",
      "does",
      "did",
      "will",
      "would",
      "could",
      "should",
      "this",
      "that",
      "these",
      "those",
      "i",
      "you",
      "he",
      "she",
      "it",
      "we",
      "they",
    ]);
    return stopWords.has(word.toLowerCase());
  }

  extractConversationTags(conversation) {
    const tags = new Set();

    // Extract from conversation title
    if (conversation.title) {
      const titleTags = this.extractKeywordsFromContent(conversation.title);
      titleTags.forEach((tag) => tags.add(tag));
    }

    // Extract from messages
    if (conversation.messages) {
      conversation.messages.forEach((msg) => {
        const msgTags = this.extractTags(msg);
        msgTags.forEach((tag) => tags.add(tag));
      });
    }

    // Add conversation-specific tags
    tags.add("conversation");
    if (conversation.message_count > 10) tags.add("long_conversation");
    if (conversation.message_count <= 3) tags.add("short_conversation");

    return Array.from(tags);
  }

  updateNodeConnectionCounts() {
    const connectionCounts = new Map();

    this.links.forEach((link) => {
      connectionCounts.set(
        link.source,
        (connectionCounts.get(link.source) || 0) + 1
      );
      connectionCounts.set(
        link.target,
        (connectionCounts.get(link.target) || 0) + 1
      );
    });

    this.nodes.forEach((node) => {
      node.connections = connectionCounts.get(node.id) || 0;
    });
  }

  renderGraph() {
    // Clear existing elements
    this.linkLayer.selectAll("*").remove();
    this.nodeLayer.selectAll("*").remove();
    this.labelLayer.selectAll("*").remove();

    // Create links
    const linkSelection = this.linkLayer
      .selectAll(".graph-link")
      .data(this.links)
      .enter()
      .append("line")
      .attr("class", (d) => `graph-link ${d.strength > 0.5 ? "strong" : ""}`)
      .attr("stroke-width", (d) => 1 + d.strength * 2);

    // Create nodes
    const nodeSelection = this.nodeLayer
      .selectAll(".graph-node")
      .data(this.nodes)
      .enter()
      .append("circle")
      .attr("class", (d) => `graph-node ${d.type}`)
      .attr("r", (d) => this.getNodeRadius(d))
      .call(this.createDragBehavior());

    // Create labels
    const labelSelection = this.labelLayer
      .selectAll(".node-label")
      .data(this.nodes)
      .enter()
      .append("text")
      .attr("class", "node-label")
      .text((d) => this.truncateText(d.title, 15));

    // Set up event listeners
    nodeSelection
      .on("click", (event, d) => this.handleNodeClick(event, d))
      .on("mouseover", (event, d) => this.handleNodeHover(event, d))
      .on("mouseout", (event, d) => this.handleNodeHoverOut(event, d));

    // Update simulation
    this.simulation.nodes(this.nodes);
    this.simulation.force("link").links(this.links);

    // Tick function for animation
    this.simulation.on("tick", () => {
      linkSelection
        .attr("x1", (d) => d.source.x)
        .attr("y1", (d) => d.source.y)
        .attr("x2", (d) => d.target.x)
        .attr("y2", (d) => d.target.y);

      nodeSelection.attr("cx", (d) => d.x).attr("cy", (d) => d.y);

      labelSelection.attr("x", (d) => d.x).attr("y", (d) => d.y + 4);
    });

    this.simulation.alpha(1).restart();
  }

  getNodeRadius(node) {
    const baseRadius = 12;
    const connectionBonus = Math.min(node.connections * 2, 15);
    const typeBonus = node.type === "conversation" ? 5 : 0;
    return baseRadius + connectionBonus + typeBonus;
  }

  createDragBehavior() {
    return d3
      .drag()
      .on("start", (event, d) => {
        if (this.connectionMode) {
          this.startConnectionDrag(event, d);
          return;
        }
        if (!event.active) this.simulation.alphaTarget(0.3).restart();
        d.fx = d.x;
        d.fy = d.y;
      })
      .on("drag", (event, d) => {
        if (this.connectionMode && this.draggedConnection) {
          this.updateConnectionDrag(event);
          return;
        }
        d.fx = event.x;
        d.fy = event.y;
      })
      .on("end", (event, d) => {
        if (this.connectionMode) {
          this.endConnectionDrag(event, d);
          return;
        }
        if (!event.active) this.simulation.alphaTarget(0);
        d.fx = null;
        d.fy = null;
      });
  }

  handleNodeClick(event, node) {
    event.stopPropagation();

    if (
      this.connectionMode &&
      this.selectedNode &&
      this.selectedNode !== node
    ) {
      this.createConnectionBetween(this.selectedNode, node);
      return;
    }

    this.selectNode(node);
  }

  handleNodeHover(event, node) {
    // Show node information on hover
    const nodeElement = d3.select(event.currentTarget);

    // Increase node size slightly
    nodeElement
      .transition()
      .duration(200)
      .attr("r", this.getNodeRadius(node) + 3)
      .style("filter", "drop-shadow(0 0 8px currentColor)");

    // Show tooltip or quick info (optional enhancement)
    this.showNodeTooltip(event, node);
  }

  handleNodeHoverOut(event, node) {
    // Reset node appearance
    const nodeElement = d3.select(event.currentTarget);

    // Reset node size
    nodeElement
      .transition()
      .duration(200)
      .attr("r", this.getNodeRadius(node))
      .style(
        "filter",
        node.id === this.selectedNode?.id
          ? "drop-shadow(0 0 15px currentColor)"
          : null
      );

    // Hide tooltip
    this.hideNodeTooltip();
  }

  showNodeTooltip(event, node) {
    // Simple tooltip implementation (can be enhanced)
    const tooltip = d3.select("body").selectAll(".node-tooltip").data([node]);

    const tooltipEnter = tooltip
      .enter()
      .append("div")
      .attr("class", "node-tooltip")
      .style("position", "absolute")
      .style("background", "rgba(26, 27, 35, 0.95)")
      .style("color", "#e4e4e7")
      .style("padding", "8px 12px")
      .style("border-radius", "6px")
      .style("font-size", "12px")
      .style("border", "1px solid #2a2d3d")
      .style("pointer-events", "none")
      .style("z-index", "10000")
      .style("opacity", 0);

    tooltip
      .merge(tooltipEnter)
      .html(
        `
        <strong>${node.title}</strong><br/>
        <span style="color: #a1a1aa;">${node.type} • ${
          node.connections
        } connections</span>
        ${
          node.tags.length > 0
            ? `<br/><span style="color: #8b5cf6;">${node.tags
                .slice(0, 3)
                .join(", ")}</span>`
            : ""
        }
      `
      )
      .style("left", event.pageX + 10 + "px")
      .style("top", event.pageY - 10 + "px")
      .transition()
      .duration(200)
      .style("opacity", 1);
  }

  hideNodeTooltip() {
    d3.select("body")
      .selectAll(".node-tooltip")
      .transition()
      .duration(200)
      .style("opacity", 0)
      .remove();
  }

  selectNode(node) {
    // Clear previous selection
    this.nodeLayer.selectAll(".graph-node").classed("selected", false);

    // Select new node
    this.nodeLayer
      .selectAll(".graph-node")
      .filter((d) => d.id === node.id)
      .classed("selected", true);

    this.selectedNode = node;
    this.updateInspector(node);
    this.highlightConnectedNodes(node);
    this.loadAISuggestions(node);
  }

  highlightConnectedNodes(node) {
    // Clear previous highlights
    this.nodeLayer.selectAll(".graph-node").classed("highlighted", false);
    this.linkLayer.selectAll(".graph-link").classed("highlighted", false);

    // Highlight connected nodes and links
    const connectedNodeIds = new Set();

    this.links.forEach((link) => {
      if (link.source.id === node.id) {
        connectedNodeIds.add(link.target.id);
        this.linkLayer
          .selectAll(".graph-link")
          .filter((d) => d === link)
          .classed("highlighted", true);
      } else if (link.target.id === node.id) {
        connectedNodeIds.add(link.source.id);
        this.linkLayer
          .selectAll(".graph-link")
          .filter((d) => d === link)
          .classed("highlighted", true);
      }
    });

    this.nodeLayer
      .selectAll(".graph-node")
      .filter((d) => connectedNodeIds.has(d.id))
      .classed("highlighted", true);
  }

  updateInspector(node) {
    const nodeInfo = document.getElementById("nodeInfo");
    const connectionsInfo = this.getNodeConnections(node);

    nodeInfo.innerHTML = `
      <div class="node-detail-header">
        <span class="node-type-badge ${node.type}">${node.type}</span>
        <span class="node-connections-count">${
          node.connections
        } connections</span>
      </div>
      <h4>${node.title}</h4>
      <div class="node-content-preview">
        ${this.contentRenderer.renderPreview(node.content, 200)}
      </div>
      <div class="node-metadata">
        <div><strong>Created:</strong> ${new Date(
          node.created_at
        ).toLocaleString()}</div>
        ${
          node.messageCount
            ? `<div><strong>Messages:</strong> ${node.messageCount}</div>`
            : ""
        }
        ${
          node.tags.length > 0
            ? `<div><strong>Tags:</strong> ${node.tags.join(", ")}</div>`
            : ""
        }
      </div>
    `;

    // Update connections list
    const connectionsList = document.getElementById("connectionsList");
    if (connectionsInfo.length > 0) {
      connectionsList.innerHTML = connectionsInfo
        .map(
          (conn) => `
        <div class="connection-item" onclick="knowledgeGraphExplorer.selectNodeById('${
          conn.nodeId
        }')">
          <div class="connection-title">${conn.title}</div>
          <div class="connection-type">${conn.type} • Strength: ${(
            conn.strength * 100
          ).toFixed(0)}%</div>
        </div>
      `
        )
        .join("");
    } else {
      connectionsList.innerHTML =
        '<div class="loading-placeholder">No connections</div>';
    }
  }

  getNodeConnections(node) {
    const connections = [];

    this.links.forEach((link) => {
      let connectedNode = null;
      if (link.source.id === node.id) {
        connectedNode = this.nodes.find((n) => n.id === link.target.id);
      } else if (link.target.id === node.id) {
        connectedNode = this.nodes.find((n) => n.id === link.source.id);
      }

      if (connectedNode) {
        connections.push({
          nodeId: connectedNode.id,
          title: connectedNode.title,
          type: link.type,
          strength: link.strength,
          reason: link.reason,
        });
      }
    });

    return connections.sort((a, b) => b.strength - a.strength);
  }

  async loadAISuggestions(node) {
    const suggestionsList = document.getElementById("suggestionsList");
    suggestionsList.innerHTML =
      '<div class="loading-placeholder">Loading AI suggestions...</div>';

    try {
      // Simulate AI suggestions based on content similarity and missing connections
      const suggestions = await this.generateConnectionSuggestions(node);

      if (suggestions.length > 0) {
        suggestionsList.innerHTML = suggestions
          .map(
            (suggestion) => `
          <div class="suggestion-item" onclick="knowledgeGraphExplorer.applySuggestion('${
            node.id
          }', '${suggestion.targetId}', '${suggestion.type}')">
            <div class="suggestion-title">Connect to: ${suggestion.title}</div>
            <div class="suggestion-reason">${
              suggestion.reason
            } • Confidence: ${(suggestion.confidence * 100).toFixed(0)}%</div>
          </div>
        `
          )
          .join("");
      } else {
        suggestionsList.innerHTML =
          '<div class="loading-placeholder">No suggestions available</div>';
      }
    } catch (error) {
      console.error("Failed to load AI suggestions:", error);
      suggestionsList.innerHTML =
        '<div class="loading-placeholder">Suggestions unavailable</div>';
    }
  }

  async generateConnectionSuggestions(node) {
    const suggestions = [];
    const existingConnections = new Set();

    // Track existing connections
    this.links.forEach((link) => {
      if (link.source.id === node.id) existingConnections.add(link.target.id);
      if (link.target.id === node.id) existingConnections.add(link.source.id);
    });

    // Find potential connections
    this.nodes.forEach((otherNode) => {
      if (otherNode.id === node.id || existingConnections.has(otherNode.id))
        return;

      // Content-based suggestions
      const contentSimilarity = this.calculateContentSimilarity(
        node.content,
        otherNode.content
      );
      if (contentSimilarity > 0.2) {
        suggestions.push({
          targetId: otherNode.id,
          title: otherNode.title,
          type: "conceptual",
          confidence: contentSimilarity,
          reason: "Similar content themes",
        });
      }

      // Tag-based suggestions
      const commonTags = this.getCommonTags(node.tags, otherNode.tags);
      if (commonTags.length > 0) {
        suggestions.push({
          targetId: otherNode.id,
          title: otherNode.title,
          type: "semantic",
          confidence: Math.min(commonTags.length * 0.3, 0.9),
          reason: `Shared tags: ${commonTags.join(", ")}`,
        });
      }
    });

    return suggestions.sort((a, b) => b.confidence - a.confidence).slice(0, 5);
  }

  applySuggestion(sourceId, targetId, type) {
    const sourceNode = this.nodes.find((n) => n.id === sourceId);
    const targetNode = this.nodes.find((n) => n.id === targetId);

    if (sourceNode && targetNode) {
      this.createConnectionBetween(sourceNode, targetNode, type);
    }
  }

  selectNodeById(nodeId) {
    const node = this.nodes.find((n) => n.id === nodeId);
    if (node) {
      this.selectNode(node);
      this.centerOnNode(node);
    }
  }

  centerOnNode(node) {
    const transform = d3.zoomIdentity
      .translate(this.width / 2 - node.x, this.height / 2 - node.y)
      .scale(1.5);

    this.svg.transition().duration(750).call(this.zoom.transform, transform);
  }

  // Connection creation methods
  toggleConnectionMode() {
    this.connectionMode = !this.connectionMode;
    this.updateConnectionModeUI();

    if (!this.connectionMode) {
      this.cancelConnectionCreation();
    }

    console.log(`🔗 Connection mode: ${this.connectionMode ? "ON" : "OFF"}`);
  }

  updateConnectionModeUI() {
    const btn = document.getElementById("connectionModeBtn");
    btn.classList.toggle("active", this.connectionMode);

    // Update cursor style
    this.svg.style("cursor", this.connectionMode ? "crosshair" : "default");
  }

  createConnectionBetween(sourceNode, targetNode, type = "conceptual") {
    // Check if connection already exists
    const existingLink = this.links.find(
      (link) =>
        (link.source.id === sourceNode.id &&
          link.target.id === targetNode.id) ||
        (link.source.id === targetNode.id && link.target.id === sourceNode.id)
    );

    if (existingLink) {
      console.log("Connection already exists");
      return;
    }

    // Show connection creation form
    this.showConnectionCreationForm(sourceNode, targetNode, type);
  }

  showConnectionCreationForm(sourceNode, targetNode, type) {
    const overlay = document.getElementById("connectionOverlay");
    document.getElementById("sourceNodeName").textContent = sourceNode.title;
    document.getElementById("targetNodeName").textContent = targetNode.title;
    document.getElementById("connectionType").value = type;

    overlay.classList.remove("hidden");

    this.pendingConnection = {
      source: sourceNode,
      target: targetNode,
      type: type,
    };
  }

  confirmConnectionCreation() {
    if (!this.pendingConnection) return;

    const connectionType = document.getElementById("connectionType").value;
    const note = document.getElementById("connectionNote").value;

    // Create the connection
    const newLink = {
      source: this.pendingConnection.source.id,
      target: this.pendingConnection.target.id,
      type: connectionType,
      strength: 0.7, // User-created connections have high strength
      reason: note || `User-created ${connectionType} connection`,
      userCreated: true,
    };

    this.links.push(newLink);
    this.updateNodeConnectionCounts();
    this.renderGraph();

    console.log(
      `✅ Created ${connectionType} connection between ${this.pendingConnection.source.title} and ${this.pendingConnection.target.title}`
    );

    this.cancelConnectionCreation();

    // Optionally save to backend
    this.saveConnectionToBackend(newLink);
  }

  async saveConnectionToBackend(connection) {
    try {
      const response = await fetch(`${this.apiBaseUrl}/api/knowledge/connect`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source_id: connection.source,
          target_id: connection.target,
          connection_type: connection.type,
          strength: connection.strength,
          note: connection.reason,
        }),
      });

      if (response.ok) {
        console.log("✅ Connection saved to backend");
      } else {
        console.warn("⚠️ Failed to save connection to backend");
      }
    } catch (error) {
      console.warn("⚠️ Backend connection save failed:", error);
    }
  }

  cancelConnectionCreation() {
    document.getElementById("connectionOverlay").classList.add("hidden");
    document.getElementById("connectionNote").value = "";
    this.pendingConnection = null;
    this.draggedConnection = null;
  }

  // Search and Wiki-style linking
  handleSearchInput(query) {
    clearTimeout(this.searchTimeout);

    if (query.length < 2) {
      this.hideSuggestions();
      return;
    }

    this.searchTimeout = setTimeout(() => {
      this.showSearchSuggestions(query);
    }, 300);
  }

  showSearchSuggestions(query) {
    const suggestions = this.searchNodes(query);
    const container = document.getElementById("searchSuggestions");

    if (suggestions.length > 0) {
      container.innerHTML = suggestions
        .map(
          (node) => `
        <div class="suggestion-item" onclick="knowledgeGraphExplorer.selectNodeFromSearch('${node.id}')">
          <strong>${node.title}</strong>
          <div style="font-size: 11px; color: #71717a;">${node.type} • ${node.connections} connections</div>
        </div>
      `
        )
        .join("");
      container.classList.remove("hidden");
    } else {
      this.hideSuggestions();
    }
  }

  hideSuggestions() {
    document.getElementById("searchSuggestions").classList.add("hidden");
  }

  searchNodes(query) {
    const lowercaseQuery = query.toLowerCase();
    return this.nodes
      .filter(
        (node) =>
          node.title.toLowerCase().includes(lowercaseQuery) ||
          node.content.toLowerCase().includes(lowercaseQuery) ||
          node.tags.some((tag) => tag.toLowerCase().includes(lowercaseQuery))
      )
      .slice(0, 8);
  }

  selectNodeFromSearch(nodeId) {
    this.hideSuggestions();
    document.getElementById("graphSearch").value = "";

    const node = this.nodes.find((n) => n.id === nodeId);
    if (node) {
      this.selectNode(node);
      this.centerOnNode(node);
      this.switchView("graph");
    }
  }

  handleSearchSubmit(query) {
    // Handle [[wiki-style]] links
    const wikiLinkMatch = query.match(/\[\[(.*?)\]\]/);
    if (wikiLinkMatch) {
      this.handleWikiLink(wikiLinkMatch[1]);
      return;
    }

    // Regular search
    const suggestions = this.searchNodes(query);
    if (suggestions.length > 0) {
      this.selectNodeFromSearch(suggestions[0].id);
    }
  }

  handleWikiLink(linkText) {
    // Find or create node with this title
    let targetNode = this.nodes.find(
      (n) => n.title.toLowerCase() === linkText.toLowerCase()
    );

    if (!targetNode) {
      // Create new node
      targetNode = {
        id: `wiki_${Date.now()}`,
        type: "message",
        title: linkText,
        content: `New node created via [[${linkText}]]`,
        tags: ["wiki-created"],
        created_at: new Date().toISOString(),
        connections: 0,
        x: Math.random() * this.width,
        y: Math.random() * this.height,
      };

      this.nodes.push(targetNode);
      console.log(`✅ Created new wiki node: ${linkText}`);
    }

    // If we have a selected node, create connection
    if (this.selectedNode && this.selectedNode !== targetNode) {
      this.createConnectionBetween(this.selectedNode, targetNode, "reference");
    }

    // Select the target node
    this.selectNode(targetNode);
    this.renderGraph();

    // Clear search
    document.getElementById("graphSearch").value = "";
    this.hideSuggestions();
  }

  // View switching
  switchView(viewType) {
    const graphView = document.getElementById("graphView");
    const listView = document.getElementById("listView");
    const graphBtn = document.getElementById("graphViewBtn");
    const listBtn = document.getElementById("listViewBtn");

    if (viewType === "graph") {
      graphView.classList.add("active");
      listView.classList.remove("active");
      graphBtn.classList.add("active");
      listBtn.classList.remove("active");
    } else {
      graphView.classList.remove("active");
      listView.classList.add("active");
      graphBtn.classList.remove("active");
      listBtn.classList.add("active");
      this.renderListView();
    }
  }

  renderListView() {
    const container = document.getElementById("nodesList");
    const sortedNodes = [...this.nodes].sort(
      (a, b) => b.connections - a.connections
    );

    container.innerHTML = sortedNodes
      .map(
        (node) => `
      <div class="node-card ${
        this.selectedNode?.id === node.id ? "selected" : ""
      }" 
           onclick="knowledgeGraphExplorer.selectNodeFromList('${node.id}')">
        <div class="node-card-header">
          <span class="node-type-badge ${node.type}">${node.type}</span>
          <span class="node-connections-count">${
            node.connections
          } connections</span>
        </div>
        <h4>${node.title}</h4>
        <div class="node-content-preview">
          ${this.contentRenderer.renderPreview(node.content, 150)}
        </div>
        <div class="node-meta">
          <div>
            ${node.tags
              .slice(0, 3)
              .map((tag) => `<span class="tag">${tag}</span>`)
              .join("")}
          </div>
          <span>${new Date(node.created_at).toLocaleDateString()}</span>
        </div>
      </div>
    `
      )
      .join("");
  }

  selectNodeFromList(nodeId) {
    const node = this.nodes.find((n) => n.id === nodeId);
    if (node) {
      this.selectNode(node);
      this.renderListView(); // Re-render to show selection
    }
  }

  // Graph controls
  zoomGraph(scaleFactor) {
    this.svg.transition().duration(300).call(this.zoom.scaleBy, scaleFactor);
  }

  centerGraph() {
    const bounds = this.getGraphBounds();
    const fullWidth = bounds.maxX - bounds.minX;
    const fullHeight = bounds.maxY - bounds.minY;
    const width = this.width;
    const height = this.height;

    const midX = (bounds.minX + bounds.maxX) / 2;
    const midY = (bounds.minY + bounds.maxY) / 2;

    const scale = Math.min(width / fullWidth, height / fullHeight) * 0.8;
    const translate = [width / 2 - scale * midX, height / 2 - scale * midY];

    this.svg
      .transition()
      .duration(750)
      .call(
        this.zoom.transform,
        d3.zoomIdentity.translate(translate[0], translate[1]).scale(scale)
      );
  }

  getGraphBounds() {
    if (this.nodes.length === 0) {
      return { minX: 0, maxX: this.width, minY: 0, maxY: this.height };
    }

    return {
      minX: Math.min(...this.nodes.map((d) => d.x)),
      maxX: Math.max(...this.nodes.map((d) => d.x)),
      minY: Math.min(...this.nodes.map((d) => d.y)),
      maxY: Math.max(...this.nodes.map((d) => d.y)),
    };
  }

  togglePhysics() {
    if (this.simulation.alpha() > 0) {
      this.simulation.stop();
      console.log("⚡ Physics simulation stopped");
    } else {
      this.simulation.alpha(0.3).restart();
      console.log("⚡ Physics simulation started");
    }
  }

  // Node actions
  editSelectedNode() {
    if (!this.selectedNode) return;

    // This would typically open an editor modal
    console.log("✏️ Edit node:", this.selectedNode.title);

    // For now, just prompt for new title
    const newTitle = prompt("Edit node title:", this.selectedNode.title);
    if (newTitle && newTitle !== this.selectedNode.title) {
      this.selectedNode.title = newTitle;
      this.updateInspector(this.selectedNode);
      this.renderGraph();
    }
  }

  deleteSelectedNode() {
    if (!this.selectedNode) return;

    if (
      confirm(
        `Delete node "${this.selectedNode.title}"? This will also remove all its connections.`
      )
    ) {
      // Remove node
      this.nodes = this.nodes.filter((n) => n.id !== this.selectedNode.id);

      // Remove associated links
      this.links = this.links.filter(
        (l) =>
          l.source.id !== this.selectedNode.id &&
          l.target.id !== this.selectedNode.id
      );

      console.log(`🗑️ Deleted node: ${this.selectedNode.title}`);

      this.selectedNode = null;
      this.updateNodeConnectionCounts();
      this.renderGraph();
      this.closeInspector();
    }
  }

  closeInspector() {
    // Clear selection
    this.nodeLayer.selectAll(".graph-node").classed("selected", false);
    this.nodeLayer.selectAll(".graph-node").classed("highlighted", false);
    this.linkLayer.selectAll(".graph-link").classed("highlighted", false);

    this.selectedNode = null;

    // Reset inspector
    document.getElementById("nodeInfo").innerHTML =
      "<h4>Select a node to see details</h4>";
    document.getElementById("suggestionsList").innerHTML =
      '<div class="loading-placeholder">Select a node to see AI suggestions</div>';
    document.getElementById("connectionsList").innerHTML =
      '<div class="loading-placeholder">No connections to display</div>';
  }

  // Utility methods
  updateStats() {
    document.getElementById(
      "nodeCount"
    ).textContent = `${this.nodes.length} nodes`;
    document.getElementById(
      "linkCount"
    ).textContent = `${this.links.length} connections`;
  }

  truncateText(text, maxLength) {
    return text.length > maxLength
      ? text.substring(0, maxLength) + "..."
      : text;
  }

  // Fallback data generation - try to create from any available API data
  async generateFallbackData() {
    console.log("📝 Generating fallback knowledge graph data...");

    try {
      // Try to get any available data from APIs with minimal requirements
      const [healthResponse, basicStatsResponse] = await Promise.all([
        fetch(`${this.apiBaseUrl}/health`).catch(() => null),
        fetch(`${this.apiBaseUrl}/api/analytics/stats`).catch(() => null),
      ]);

      this.nodes = [];
      this.links = [];

      // Create system status node
      if (healthResponse?.ok) {
        this.nodes.push({
          id: "system_1",
          type: "message",
          title: "System Online",
          content:
            "Agentic Knowledge System is running and available for knowledge exploration.",
          tags: ["system", "status", "online"],
          created_at: new Date().toISOString(),
          connections: 0,
          x: this.width / 2,
          y: this.height / 2,
        });
      }

      // Create stats node if available
      if (basicStatsResponse?.ok) {
        const stats = await basicStatsResponse.json();
        this.nodes.push({
          id: "stats_1",
          type: "insight",
          title: "System Statistics",
          content: `System has processed ${
            stats.messages || 0
          } messages across ${stats.conversations || 0} conversations.`,
          tags: ["statistics", "analytics", "overview"],
          created_at: new Date().toISOString(),
          connections: 0,
          x: this.width / 2 + 100,
          y: this.height / 2 - 100,
        });

        // Connect system and stats nodes
        this.links.push({
          source: "system_1",
          target: "stats_1",
          type: "reference",
          strength: 0.8,
          reason: "System provides these statistics",
        });
      }

      // Create welcome nodes if no API data is available
      if (this.nodes.length === 0) {
        this.nodes = [
          {
            id: "welcome_1",
            type: "message",
            title: "Welcome to Knowledge Graph",
            content:
              "This is your knowledge exploration interface. Start by having conversations or importing data to see connections appear here.",
            tags: ["welcome", "introduction", "guide"],
            created_at: new Date().toISOString(),
            connections: 0,
            x: this.width / 2,
            y: this.height / 2 - 50,
          },
          {
            id: "guide_1",
            type: "insight",
            title: "Getting Started",
            content:
              "Knowledge graphs visualize relationships between ideas, conversations, and insights. As you interact with the system, this graph will grow and reveal interesting connections.",
            tags: ["guide", "knowledge_graph", "exploration"],
            created_at: new Date().toISOString(),
            connections: 0,
            x: this.width / 2,
            y: this.height / 2 + 50,
          },
        ];

        this.links.push({
          source: "welcome_1",
          target: "guide_1",
          type: "reference",
          strength: 0.9,
          reason: "Introduction and guide are related",
        });
      }

      this.updateNodeConnectionCounts();
      this.updateStats();

      console.log(
        `📈 Generated ${this.nodes.length} fallback nodes and ${this.links.length} connections`
      );
    } catch (error) {
      console.error("❌ Failed to generate fallback data:", error);

      // Ultimate fallback - create minimal welcome nodes
      this.nodes = [
        {
          id: "placeholder_1",
          type: "message",
          title: "Knowledge Graph Ready",
          content:
            "Your knowledge graph is ready to explore. Import conversations or messages to begin visualizing connections.",
          tags: ["placeholder", "ready"],
          created_at: new Date().toISOString(),
          connections: 0,
          x: this.width / 2,
          y: this.height / 2,
        },
      ];

      this.links = [];
      this.updateStats();
    }
  }

  // Integration with existing ClusterExplorer
  static integrateWithClusterExplorer() {
    if (window.clusterExplorer) {
      // Add knowledge graph button to cluster explorer
      const existingControls = document.querySelector(
        ".explorer-header .header-controls"
      );
      if (existingControls && !document.getElementById("openKnowledgeGraph")) {
        const graphButton = document.createElement("button");
        graphButton.id = "openKnowledgeGraph";
        graphButton.className = "graph-btn";
        graphButton.innerHTML = "🕸️ Knowledge Graph";
        graphButton.addEventListener("click", () => {
          if (window.knowledgeGraphExplorer) {
            window.knowledgeGraphExplorer.show();
          }
        });
        existingControls.insertBefore(graphButton, existingControls.firstChild);
      }
    }
  }
}

// Content Renderer Class - Fixes [object Object] issues
class ContentRenderer {
  constructor() {
    this.stopWords = new Set([
      "the",
      "a",
      "an",
      "and",
      "or",
      "but",
      "in",
      "on",
      "at",
      "to",
      "for",
      "of",
      "with",
      "by",
    ]);
  }

  extractTitle(content) {
    if (!content || typeof content !== "string") {
      return "Untitled";
    }

    // Try to extract first meaningful line
    const lines = content.split("\n").filter((line) => line.trim().length > 0);
    if (lines.length > 0) {
      const firstLine = lines[0].trim();
      // Remove markdown formatting
      const cleaned = firstLine
        .replace(/^#+\s*/, "")
        .replace(/\*\*(.*?)\*\*/g, "$1")
        .replace(/\*(.*?)\*/g, "$1");
      return cleaned.length > 50 ? cleaned.substring(0, 47) + "..." : cleaned;
    }

    return "Untitled";
  }

  renderPreview(content, maxLength = 200) {
    if (!content) return "No content available";

    // Handle different content types
    if (typeof content === "object") {
      if (Array.isArray(content)) {
        return `Array with ${content.length} items`;
      }
      return JSON.stringify(content, null, 2).substring(0, maxLength) + "...";
    }

    if (typeof content !== "string") {
      return String(content).substring(0, maxLength);
    }

    // Clean up markdown and format nicely
    let cleaned = content
      .replace(/^#+\s*/gm, "") // Remove headers
      .replace(/\*\*(.*?)\*\*/g, "$1") // Remove bold
      .replace(/\*(.*?)\*/g, "$1") // Remove italic
      .replace(/`(.*?)`/g, "$1") // Remove code
      .replace(/\n+/g, " ") // Replace newlines with spaces
      .trim();

    return cleaned.length > maxLength
      ? cleaned.substring(0, maxLength) + "..."
      : cleaned;
  }

  renderConversationPreview(messages) {
    if (!Array.isArray(messages) || messages.length === 0) {
      return "Empty conversation";
    }

    const preview = messages
      .slice(0, 3)
      .map((msg) => {
        if (typeof msg === "object" && msg.content) {
          const role = msg.role === "user" ? "👤" : "🤖";
          const content = this.renderPreview(msg.content, 100);
          return `${role} ${content}`;
        }
        return this.renderPreview(msg, 100);
      })
      .join("\n\n");

    if (messages.length > 3) {
      return preview + `\n\n... and ${messages.length - 3} more messages`;
    }

    return preview;
  }

  extractKeywords(content, count = 10) {
    if (!content || typeof content !== "string") return [];

    return content
      .toLowerCase()
      .replace(/[^\w\s]/g, " ")
      .split(/\s+/)
      .filter((word) => word.length > 3 && !this.stopWords.has(word))
      .reduce((acc, word) => {
        acc[word] = (acc[word] || 0) + 1;
        return acc;
      }, {});
  }

  // Handle code extraction and rendering
  extractCodeBlocks(content) {
    if (!content || typeof content !== "string") return [];

    const codeBlocks = [];
    const regex = /```(\w+)?\n([\s\S]*?)```/g;
    let match;

    while ((match = regex.exec(content)) !== null) {
      codeBlocks.push({
        language: match[1] || "text",
        code: match[2].trim(),
      });
    }

    return codeBlocks;
  }

  // Render content safely
  renderSafeContent(content) {
    if (!content) return "No content";

    try {
      // If it's already a string, return as-is
      if (typeof content === "string") return content;

      // If it's an object, try to extract meaningful content
      if (typeof content === "object") {
        // Handle message objects
        if (content.content) return content.content;
        if (content.text) return content.text;
        if (content.body) return content.body;

        // Handle arrays
        if (Array.isArray(content)) {
          return content.map((item) => this.renderSafeContent(item)).join("\n");
        }

        // Last resort: stringify but make it readable
        return this.formatObjectContent(content);
      }

      // Fallback to string conversion
      return String(content);
    } catch (error) {
      console.warn("Content rendering error:", error);
      return "Content could not be rendered";
    }
  }

  formatObjectContent(obj) {
    try {
      // Extract key-value pairs in a readable format
      const entries = Object.entries(obj);
      if (entries.length === 0) return "Empty object";

      return entries
        .filter(([key, value]) => value != null)
        .map(([key, value]) => {
          const formattedValue =
            typeof value === "object"
              ? JSON.stringify(value).substring(0, 100)
              : String(value).substring(0, 100);
          return `${key}: ${formattedValue}`;
        })
        .join("\n");
    } catch (error) {
      return "Object content unavailable";
    }
  }
}

// Global instance and integration
window.KnowledgeGraphExplorer = KnowledgeGraphExplorer;
window.knowledgeGraphExplorer = null;

// Auto-integrate when loaded
document.addEventListener("DOMContentLoaded", () => {
  if (typeof window !== "undefined") {
    window.knowledgeGraphExplorer = new KnowledgeGraphExplorer();
    KnowledgeGraphExplorer.integrateWithClusterExplorer();
    console.log("🕸️ Knowledge Graph Explorer loaded!");
  }
});

export { KnowledgeGraphExplorer, ContentRenderer };
