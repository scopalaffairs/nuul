// agentic-ui/src/cluster-explorer.js
import markdownRenderer from "./utils/markdownRenderer.js";
import { KnowledgeGraphExplorer } from "./knowledge-graph-explorer.js";

// Debug log am Anfang der Datei
console.log("Imported markdownRenderer:", markdownRenderer);
console.log("Type:", typeof markdownRenderer);
console.log(
  "Methods:",
  Object.getOwnPropertyNames(Object.getPrototypeOf(markdownRenderer))
);

export class ClusterExplorer {
  constructor(apiBaseUrl = "http://localhost:8000") {
    this.apiBaseUrl = apiBaseUrl;
    this.currentCluster = null;
    this.documents = [];
    this.selectedDocuments = new Set();
    this.currentDocument = null;
    this.documentHistory = [];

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
          <!-- Minimal Header -->
          <div class="explorer-header">
            <div class="header-left">
              <button id="backToOverview" class="back-btn">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                  <path d="m12 19-7-7 7-7"/>
                  <path d="M19 12H5"/>
                </svg>
                Back
              </button>
              <h2 id="clusterTitle">Cluster Explorer</h2>
              <div class="cluster-meta">
                <span class="cluster-id" id="clusterBadge">Cluster 0</span>
                <span class="doc-count" id="docCount">0 docs</span>
              </div>
            </div>
            <div class="header-controls">
              <div class="search-container">
                <svg class="search-icon" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                  <circle cx="11" cy="11" r="8"/>
                  <path d="m21 21-4.35-4.35"/>
                </svg>
                <input type="search" id="clusterSearch" placeholder="Search documents..." />
              </div>
              <select id="sortBy" class="sort-select">
                <option value="date">By Date</option>
                <option value="relevance">By Relevance</option>
                <option value="length">By Length</option>
              </select>
              <button id="bulkActions" class="bulk-btn" disabled>
                Actions (<span id="selectedCount">0</span>)
              </button>
              <button id="closeExplorer" class="close-btn">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                  <path d="M18 6L6 18M6 6l12 12"/>
                </svg>
              </button>
            </div>
          </div>

            <button id="openKnowledgeGraphBtn" class="graph-btn" title="Open Knowledge Graph">
    🕸️ Graph
  </button>

          <!-- Compact Metrics Bar -->
          <div class="metrics-bar">
            <div class="metric-group">
              <span class="metric-label">Tags</span>
              <div class="tag-list" id="commonTags"></div>
            </div>
            <div class="metric-item">
              <span class="metric-label">Range</span>
              <span class="metric-value" id="dateRange">-</span>
            </div>
            <div class="metric-item">
              <span class="metric-label">Avg Length</span>
              <span class="metric-value" id="avgLength">-</span>
            </div>
          </div>

          <!-- Main Content Area -->
          <div class="explorer-main">
            <!-- Document List Section -->
            <div class="documents-section" id="documentsSection">
              <div class="documents-header">
                <div class="view-controls">
                  <button class="view-btn active" data-view="list">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <line x1="8" y1="6" x2="21" y2="6"/>
                      <line x1="8" y1="12" x2="21" y2="12"/>
                      <line x1="8" y1="18" x2="21" y2="18"/>
                      <line x1="3" y1="6" x2="3.01" y2="6"/>
                      <line x1="3" y1="12" x2="3.01" y2="12"/>
                      <line x1="3" y1="18" x2="3.01" y2="18"/>
                    </svg>
                    List
                  </button>
                  <button class="view-btn" data-view="cards">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <rect x="3" y="3" width="7" height="7"/>
                      <rect x="14" y="3" width="7" height="7"/>
                      <rect x="14" y="14" width="7" height="7"/>
                      <rect x="3" y="14" width="7" height="7"/>
                    </svg>
                    Cards
                  </button>
                  <button class="view-btn" data-view="timeline">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <line x1="12" y1="2" x2="12" y2="22"/>
                      <path d="M17 5H9.5a3.5 3.5 0 0 0 0 7H17"/>
                      <path d="M17 12H9.5a3.5 3.5 0 0 1 0 7H17"/>
                    </svg>
                    Timeline
                  </button>
                </div>
              </div>
              
              <div id="documentsContainer" class="documents-container">
                <div class="loading-placeholder">Loading documents...</div>
              </div>
            </div>

            <!-- Document Viewer -->
            <div class="document-viewer" id="documentViewer" style="display: none;">
              <div class="viewer-header">
                <div class="viewer-nav">
                  <button id="backToDocuments" class="nav-btn">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <path d="m12 19-7-7 7-7"/>
                      <path d="M19 12H5"/>
                    </svg>
                    Back to List
                  </button>
                  <div class="breadcrumb">
                    <span>Cluster <span id="viewerClusterId">0</span></span>
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <path d="m9 18 6-6-6-6"/>
                    </svg>
                    <span id="viewerDocumentTitle">Document</span>
                  </div>
                </div>
                <div class="viewer-actions">
                  <button id="editDocument" class="action-btn edit">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/>
                    </svg>
                    Edit
                  </button>
                  <button id="copyDocument" class="action-btn copy">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>
                      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
                    </svg>
                    Copy
                  </button>
                  <button id="exportDocument" class="action-btn export">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
                      <polyline points="7,10 12,15 17,10"/>
                      <line x1="12" y1="15" x2="12" y2="3"/>
                    </svg>
                    Export
                  </button>
                  <button id="deleteDocument" class="action-btn delete">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                      <path d="M3 6h18M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>
                    </svg>
                    Delete
                  </button>
                </div>
              </div>
              
              <div class="viewer-content">
                <!-- Document Metadata -->
                <div class="document-meta-card">
                  <div class="meta-row">
                    <div class="meta-group">
                      <span class="meta-label">Type</span>
                      <span class="meta-value" id="docType">-</span>
                    </div>
                    <div class="meta-group">
                      <span class="meta-label">Created</span>
                      <span class="meta-value" id="docDate">-</span>
                    </div>
                    <div class="meta-group">
                      <span class="meta-label">Length</span>
                      <span class="meta-value" id="docLength">-</span>
                    </div>
                    <div class="meta-group">
                      <span class="meta-label">Confidence</span>
                      <span class="meta-value confidence" id="docConfidence">-</span>
                    </div>
                  </div>
                  <div class="document-tags" id="docTags"></div>
                </div>

                <!-- Document Content - Main Focus -->
                <div class="content-viewer">
                  <div class="content-header">
                    <h3>Document Content</h3>
                    <div class="content-actions">
                      <button id="toggleWordWrap" class="toggle-btn">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                          <path d="M3 7h3m0 0l-3-3m3 3l-3 3m18 4h-3m0 0l3-3m-3 3l3 3"/>
                        </svg>
                        Wrap
                      </button>
                      <button id="toggleFullscreen" class="toggle-btn">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                          <path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/>
                        </svg>
                        Fullscreen
                      </button>
                    </div>
                  </div>
                  <div class="content-display" id="documentContent">
                    <div class="loading-placeholder">Loading content...</div>
                  </div>
                </div>

                <!-- Compact Sidebars -->
                <div class="sidebar-content">
                  <div class="sidebar-section">
                    <h4>Classification</h4>
                    <div class="classification-info">
                      <div class="classification-item">
                        <span class="class-label">Intent</span>
                        <span class="class-value" id="classIntent">-</span>
                      </div>
                      <div class="classification-item">
                        <span class="class-label">Summary</span>
                        <span class="class-value summary" id="classSummary">-</span>
                      </div>
                    </div>
                  </div>

                  <div class="sidebar-section">
                    <h4>Related Documents</h4>
                    <div class="related-list" id="relatedList">
                      <div class="loading-placeholder">Finding related...</div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Document Editor Modal -->
      <div id="documentEditor" class="editor-modal hidden">
        <div class="editor-backdrop"></div>
        <div class="editor-container">
          <div class="editor-header">
            <h3>Edit Document</h3>
            <button id="closeEditor" class="close-btn">
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M18 6L6 18M6 6l12 12"/>
              </svg>
            </button>
          </div>
          
          <div class="editor-content">
            <div class="editor-fields">
              <div class="field-group">
                <label for="editDocType">Type</label>
                <select id="editDocType" class="field-input">
                  <option value="text">Text</option>
                  <option value="bulk_import">Bulk Import</option>
                  <option value="note">Note</option>
                </select>
              </div>
              <div class="field-group">
                <label for="editDocTags">Tags</label>
                <input type="text" id="editDocTags" class="field-input" placeholder="tag1, tag2, tag3" />
              </div>
            </div>
            
            <div class="content-field">
              <label for="editDocContent">Content</label>
              <textarea id="editDocContent" class="content-textarea" placeholder="Edit document content..."></textarea>
            </div>
          </div>
          
          <div class="editor-footer">
            <button id="cancelEdit" class="btn-secondary">Cancel</button>
            <button id="saveEdit" class="btn-primary">Save Changes</button>
          </div>
        </div>
      </div>
    `;

    document.body.insertAdjacentHTML("beforeend", explorerHTML);
    this.addExplorerCSS();
  }

  addExplorerCSS() {
    const css = `
      /* Base Variables - Midnight Web3 Theme */
      :root {
        --midnight-bg: #0a0b0f;
        --midnight-surface: #1a1b23;
        --midnight-surface-hover: #252731;
        --midnight-border: #2a2d3d;
        --midnight-border-active: #4c5270;
        --midnight-text: #e4e4e7;
        --midnight-text-dim: #a1a1aa;
        --midnight-text-muted: #71717a;
        --midnight-accent: #8b5cf6;
        --midnight-accent-dim: #7c3aed;
        --midnight-success: #10b981;
        --midnight-warning: #f59e0b;
        --midnight-danger: #ef4444;
        --glass-bg: rgba(26, 27, 35, 0.8);
        --glass-border: rgba(255, 255, 255, 0.1);
        --glow-accent: 0 0 20px rgba(139, 92, 246, 0.3);
        --glow-subtle: 0 0 10px rgba(139, 92, 246, 0.1);
      }

      /* Main Explorer Container */
      .cluster-explorer {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: var(--midnight-bg);
        backdrop-filter: blur(20px);
        z-index: 10000;
        opacity: 0;
        transition: opacity 0.4s cubic-bezier(0.4, 0, 0.2, 1);
        font-family: -apple-system, BlinkMacSystemFont, 'Inter', sans-serif;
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
        display: flex;
        flex-direction: column;
        overflow: hidden;
        background: linear-gradient(135deg, var(--midnight-bg) 0%, #0f1019 100%);
      }

      /* Minimal Header */
      .explorer-header {
        background: var(--glass-bg);
        border-bottom: 1px solid var(--midnight-border);
        padding: 16px 24px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        backdrop-filter: blur(20px);
        position: relative;
      }

      .explorer-header::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 1px;
        background: linear-gradient(90deg, transparent, var(--midnight-accent), transparent);
        opacity: 0.5;
      }

      .header-left {
        display: flex;
        align-items: center;
        gap: 20px;
      }

      .back-btn {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        color: var(--midnight-text);
        padding: 8px 12px;
        border-radius: 8px;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
        display: flex;
        align-items: center;
        gap: 6px;
        font-size: 14px;
        font-weight: 500;
      }

      .back-btn:hover {
        background: var(--midnight-surface-hover);
        border-color: var(--midnight-border-active);
        transform: translateX(-2px);
      }

      .cluster-meta {
        display: flex;
        align-items: center;
        gap: 16px;
      }

      .cluster-id {
        background: linear-gradient(135deg, var(--midnight-accent), var(--midnight-accent-dim));
        color: white;
        padding: 4px 12px;
        border-radius: 16px;
        font-size: 12px;
        font-weight: 600;
        letter-spacing: 0.5px;
        text-transform: uppercase;
        box-shadow: var(--glow-subtle);
      }

      .doc-count {
        color: var(--midnight-text-dim);
        font-size: 14px;
        font-weight: 500;
      }

      .header-controls {
        display: flex;
        align-items: center;
        gap: 12px;
      }

      .search-container {
        position: relative;
        display: flex;
        align-items: center;
      }

      .search-icon {
        position: absolute;
        left: 12px;
        color: var(--midnight-text-muted);
        z-index: 1;
      }

      .search-container input {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        color: var(--midnight-text);
        padding: 8px 12px 8px 40px;
        border-radius: 8px;
        width: 240px;
        font-size: 14px;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .search-container input:focus {
        outline: none;
        border-color: var(--midnight-accent);
        box-shadow: var(--glow-subtle);
        background: var(--midnight-surface-hover);
      }

      .search-container input::placeholder {
        color: var(--midnight-text-muted);
      }

      .sort-select {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        color: var(--midnight-text);
        padding: 8px 12px;
        border-radius: 8px;
        font-size: 14px;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .sort-select:hover {
        background: var(--midnight-surface-hover);
        border-color: var(--midnight-border-active);
      }

      .bulk-btn {
        background: var(--midnight-success);
        border: none;
        color: white;
        padding: 8px 12px;
        border-radius: 8px;
        font-size: 14px;
        font-weight: 500;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .bulk-btn:disabled {
        background: var(--midnight-surface);
        color: var(--midnight-text-muted);
        cursor: not-allowed;
      }

      .close-btn {
        background: var(--midnight-danger);
        border: none;
        color: white;
        padding: 8px;
        border-radius: 8px;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
        display: flex;
        align-items: center;
        justify-content: center;
      }

      .close-btn:hover {
        background: #dc2626;
        transform: scale(1.05);
      }

      /* Compact Metrics Bar */
      .metrics-bar {
        background: var(--midnight-surface);
        border-bottom: 1px solid var(--midnight-border);
        padding: 12px 24px;
        display: flex;
        align-items: center;
        gap: 32px;
      }

      .metric-group {
        display: flex;
        align-items: center;
        gap: 12px;
        flex: 1;
      }

      .metric-item {
        display: flex;
        align-items: center;
        gap: 8px;
      }

      .metric-label {
        font-size: 12px;
        color: var(--midnight-text-muted);
        font-weight: 500;
        text-transform: uppercase;
        letter-spacing: 0.5px;
      }

      .metric-value {
        font-size: 14px;
        color: var(--midnight-text);
        font-weight: 600;
      }

      .tag-list {
        display: flex;
        gap: 6px;
        flex-wrap: wrap;
      }

      .tag {
        background: rgba(139, 92, 246, 0.2);
        color: var(--midnight-accent);
        border: 1px solid rgba(139, 92, 246, 0.3);
        padding: 2px 8px;
        border-radius: 12px;
        font-size: 10px;
        font-weight: 500;
        letter-spacing: 0.3px;
      }

      /* Main Content Area */
      .explorer-main {
        flex: 1;
        display: flex;
        flex-direction: column;
        overflow: hidden;
      }

      .documents-section {
        flex: 1;
        display: flex;
        flex-direction: column;
        overflow: hidden;
      }

      .documents-header {
        padding: 20px 24px 0;
        display: flex;
        justify-content: flex-end;
        align-items: center;
      }

      .view-controls {
        display: flex;
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        border-radius: 10px;
        padding: 2px;
      }

      .view-btn {
        background: transparent;
        border: none;
        color: var(--midnight-text-dim);
        padding: 8px 12px;
        border-radius: 8px;
        font-size: 12px;
        font-weight: 500;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
        display: flex;
        align-items: center;
        gap: 6px;
      }

      .view-btn.active {
        background: var(--midnight-accent);
        color: white;
        box-shadow: var(--glow-subtle);
      }

      .view-btn:not(.active):hover {
        background: var(--midnight-surface-hover);
        color: var(--midnight-text);
      }

      .documents-container {
        flex: 1;
        padding: 20px 24px;
        overflow-y: auto;
        scrollbar-width: thin;
        scrollbar-color: var(--midnight-border) transparent;
      }

      .documents-container::-webkit-scrollbar {
        width: 6px;
      }

      .documents-container::-webkit-scrollbar-track {
        background: transparent;
      }

      .documents-container::-webkit-scrollbar-thumb {
        background: var(--midnight-border);
        border-radius: 3px;
      }

      /* Document List Styles */
      .document-list {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }

      .document-item {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        border-radius: 12px;
        padding: 16px;
        transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
        cursor: pointer;
        position: relative;
        overflow: hidden;
      }

      .document-item::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 2px;
        background: linear-gradient(90deg, var(--midnight-accent), var(--midnight-accent-dim));
        transform: scaleX(0);
        transition: transform 0.3s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .document-item:hover {
        background: var(--midnight-surface-hover);
        border-color: var(--midnight-border-active);
        transform: translateY(-2px);
        box-shadow: 0 8px 32px rgba(0, 0, 0, 0.3);
      }

      .document-item:hover::before {
        transform: scaleX(1);
      }

      .document-item.selected {
        border-color: var(--midnight-accent);
        background: rgba(139, 92, 246, 0.1);
        box-shadow: var(--glow-accent);
      }

      .document-header {
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
        margin-bottom: 12px;
      }

      .document-meta {
        display: flex;
        align-items: center;
        gap: 12px;
      }

      .document-type {
        background: var(--midnight-success);
        color: white;
        padding: 2px 8px;
        border-radius: 10px;
        font-size: 10px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.3px;
      }

      .document-type.bulk_import {
        background: var(--midnight-warning);
      }

      .document-type.note {
        background: var(--midnight-accent);
      }

      .document-date {
        font-size: 12px;
        color: var(--midnight-text-muted);
        font-weight: 500;
      }

      .document-actions {
        display: flex;
        gap: 6px;
      }

      .action-btn {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        color: var(--midnight-text-dim);
        padding: 6px;
        border-radius: 6px;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
        display: flex;
        align-items: center;
        gap: 4px;
        font-size: 11px;
        font-weight: 500;
      }

      .action-btn:hover {
        background: var(--midnight-surface-hover);
        color: var(--midnight-text);
        transform: scale(1.05);
      }

      .action-btn.edit {
        border-color: rgba(59, 130, 246, 0.3);
        color: #60a5fa;
      }

      .action-btn.copy {
        border-color: rgba(16, 185, 129, 0.3);
        color: var(--midnight-success);
      }

      .action-btn.export {
        border-color: rgba(245, 158, 11, 0.3);
        color: var(--midnight-warning);
      }

      .action-btn.delete {
        border-color: rgba(239, 68, 68, 0.3);
        color: var(--midnight-danger);
      }

      .document-content {
        color: var(--midnight-text);
        font-size: 14px;
        line-height: 1.6;
        margin-bottom: 12px;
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
        padding-top: 12px;
        border-top: 1px solid var(--midnight-border);
      }

      .document-stats {
        display: flex;
        gap: 16px;
        font-size: 12px;
        color: var(--midnight-text-muted);
      }

      /* Document Viewer Styles */
      .document-viewer {
        flex: 1;
        display: flex;
        flex-direction: column;
        background: var(--midnight-bg);
        overflow: hidden;
      }

      .viewer-header {
        background: var(--glass-bg);
        border-bottom: 1px solid var(--midnight-border);
        padding: 16px 24px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        backdrop-filter: blur(20px);
      }

      .viewer-nav {
        display: flex;
        align-items: center;
        gap: 16px;
      }

      .nav-btn {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        color: var(--midnight-text);
        padding: 8px 12px;
        border-radius: 8px;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
        display: flex;
        align-items: center;
        gap: 6px;
        font-size: 14px;
        font-weight: 500;
      }

      .nav-btn:hover {
        background: var(--midnight-surface-hover);
        border-color: var(--midnight-border-active);
        transform: translateX(-2px);
      }

      .breadcrumb {
        display: flex;
        align-items: center;
        gap: 8px;
        color: var(--midnight-text-dim);
        font-size: 14px;
      }

      .breadcrumb span {
        color: var(--midnight-text);
        font-weight: 500;
      }

      .viewer-actions {
        display: flex;
        gap: 8px;
      }

      .viewer-content {
        flex: 1;
        padding: 24px;
        overflow-y: auto;
        display: grid;
        grid-template-columns: 1fr 300px;
        gap: 24px;
        scrollbar-width: thin;
        scrollbar-color: var(--midnight-border) transparent;
      }

      .viewer-content::-webkit-scrollbar {
        width: 6px;
      }

      .viewer-content::-webkit-scrollbar-track {
        background: transparent;
      }

      .viewer-content::-webkit-scrollbar-thumb {
        background: var(--midnight-border);
        border-radius: 3px;
      }

      /* Document Metadata Card */
      .document-meta-card {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        border-radius: 12px;
        padding: 16px;
        margin-bottom: 16px;
        grid-column: 1 / -1;
      }

      .meta-row {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 16px;
        margin-bottom: 16px;
      }

      .meta-group {
        display: flex;
        flex-direction: column;
        gap: 4px;
      }

      .meta-label {
        font-size: 11px;
        color: var(--midnight-text-muted);
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.5px;
      }

      .meta-value {
        font-size: 14px;
        color: var(--midnight-text);
        font-weight: 500;
      }

      .meta-value.confidence {
        color: var(--midnight-success);
        font-weight: 600;
      }

      .document-tags {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        padding-top: 16px;
        border-top: 1px solid var(--midnight-border);
      }

      /* Content Viewer - Main Focus */
      .content-viewer {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        border-radius: 12px;
        overflow: hidden;
        display: flex;
        flex-direction: column;
        min-height: 600px;
      }

      .content-header {
        background: var(--glass-bg);
        border-bottom: 1px solid var(--midnight-border);
        padding: 16px 20px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        backdrop-filter: blur(10px);
      }

      .content-header h3 {
        margin: 0;
        font-size: 16px;
        color: var(--midnight-text);
        font-weight: 600;
      }

      .content-actions {
        display: flex;
        gap: 8px;
      }

      .toggle-btn {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        color: var(--midnight-text-dim);
        padding: 6px 8px;
        border-radius: 6px;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
        display: flex;
        align-items: center;
        gap: 4px;
        font-size: 11px;
        font-weight: 500;
      }

      .toggle-btn:hover {
        background: var(--midnight-surface-hover);
        color: var(--midnight-text);
      }

      .toggle-btn.active {
        background: var(--midnight-accent);
        color: white;
        border-color: var(--midnight-accent);
      }

      .content-display {
        flex: 1;
        padding: 24px;
        font-family: 'SF Mono', Monaco, 'Cascadia Code', 'Roboto Mono', Consolas, 'Courier New', monospace;
        font-size: 14px;
        line-height: 1.7;
        color: var(--midnight-text);
        white-space: pre-wrap;
        overflow-y: auto;
        background: var(--midnight-bg);
        scrollbar-width: thin;
        scrollbar-color: var(--midnight-border) transparent;
      }

      .content-display::-webkit-scrollbar {
        width: 8px;
      }

      .content-display::-webkit-scrollbar-track {
        background: transparent;
      }

      .content-display::-webkit-scrollbar-thumb {
        background: var(--midnight-border);
        border-radius: 4px;
      }

      .content-display.word-wrap {
        white-space: pre-wrap;
        word-wrap: break-word;
      }

      .content-display.fullscreen {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        z-index: 20000;
        border-radius: 0;
        border: none;
        padding: 40px;
        background: var(--midnight-bg);
      }

      /* Sidebar Content */
      .sidebar-content {
        display: flex;
        flex-direction: column;
        gap: 20px;
      }

      .sidebar-section {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        border-radius: 12px;
        padding: 16px;
      }

      .sidebar-section h4 {
        margin: 0 0 12px 0;
        font-size: 14px;
        color: var(--midnight-text);
        font-weight: 600;
      }

      .classification-info {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }

      .classification-item {
        display: flex;
        flex-direction: column;
        gap: 4px;
      }

      .class-label {
        font-size: 11px;
        color: var(--midnight-text-muted);
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.5px;
      }

      .class-value {
        font-size: 13px;
        color: var(--midnight-text);
        font-weight: 500;
      }

      .class-value.summary {
        line-height: 1.4;
        color: var(--midnight-text-dim);
      }

      .related-list {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }

      .related-item {
        background: var(--midnight-bg);
        border: 1px solid var(--midnight-border);
        border-radius: 8px;
        padding: 12px;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .related-item:hover {
        border-color: var(--midnight-accent);
        background: rgba(139, 92, 246, 0.1);
        transform: translateY(-1px);
      }

      .related-item-title {
        font-size: 12px;
        font-weight: 600;
        color: var(--midnight-text);
        margin-bottom: 4px;
      }

      .related-item-preview {
        font-size: 11px;
        color: var(--midnight-text-muted);
        line-height: 1.3;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }

      /* Document Editor Modal */
      .editor-modal {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        z-index: 15000;
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 20px;
        opacity: 0;
        transition: opacity 0.3s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .editor-modal:not(.hidden) {
        opacity: 1;
      }

      .editor-modal.hidden {
        display: none;
      }

      .editor-backdrop {
        position: absolute;
        top: 0;
        left: 0;
        width: 100%;
        height: 100%;
        background: rgba(10, 11, 15, 0.8);
        backdrop-filter: blur(20px);
      }

      .editor-container {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        border-radius: 16px;
        max-width: 800px;
        width: 100%;
        max-height: 90vh;
        overflow: hidden;
        box-shadow: 0 25px 50px rgba(0, 0, 0, 0.5), var(--glow-accent);
        position: relative;
        z-index: 1;
      }

      .editor-header {
        background: linear-gradient(135deg, var(--midnight-accent), var(--midnight-accent-dim));
        color: white;
        padding: 20px 24px;
        display: flex;
        justify-content: space-between;
        align-items: center;
      }

      .editor-header h3 {
        margin: 0;
        font-size: 18px;
        font-weight: 600;
      }

      .editor-content {
        padding: 24px;
        max-height: calc(90vh - 140px);
        overflow-y: auto;
        display: flex;
        flex-direction: column;
        gap: 20px;
        scrollbar-width: thin;
        scrollbar-color: var(--midnight-border) transparent;
      }

      .editor-content::-webkit-scrollbar {
        width: 6px;
      }

      .editor-content::-webkit-scrollbar-track {
        background: transparent;
      }

      .editor-content::-webkit-scrollbar-thumb {
        background: var(--midnight-border);
        border-radius: 3px;
      }

      .editor-fields {
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 16px;
      }

      .field-group {
        display: flex;
        flex-direction: column;
        gap: 6px;
      }

      .field-group label {
        font-size: 13px;
        font-weight: 600;
        color: var(--midnight-text);
        text-transform: uppercase;
        letter-spacing: 0.3px;
      }

      .field-input {
        background: var(--midnight-bg);
        border: 1px solid var(--midnight-border);
        color: var(--midnight-text);
        padding: 10px 12px;
        border-radius: 8px;
        font-size: 14px;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .field-input:focus {
        outline: none;
        border-color: var(--midnight-accent);
        box-shadow: var(--glow-subtle);
        background: var(--midnight-surface);
      }

      .field-input::placeholder {
        color: var(--midnight-text-muted);
      }

      .content-field {
        display: flex;
        flex-direction: column;
        gap: 6px;
        flex: 1;
      }

      .content-field label {
        font-size: 13px;
        font-weight: 600;
        color: var(--midnight-text);
        text-transform: uppercase;
        letter-spacing: 0.3px;
      }

      .content-textarea {
        background: var(--midnight-bg);
        border: 1px solid var(--midnight-border);
        color: var(--midnight-text);
        padding: 16px;
        border-radius: 8px;
        font-size: 14px;
        font-family: 'SF Mono', Monaco, 'Cascadia Code', 'Roboto Mono', Consolas, 'Courier New', monospace;
        line-height: 1.6;
        min-height: 300px;
        resize: vertical;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .content-textarea:focus {
        outline: none;
        border-color: var(--midnight-accent);
        box-shadow: var(--glow-subtle);
        background: var(--midnight-surface);
      }

      .content-textarea::placeholder {
        color: var(--midnight-text-muted);
      }

      .editor-footer {
        padding: 20px 24px;
        border-top: 1px solid var(--midnight-border);
        display: flex;
        justify-content: flex-end;
        gap: 12px;
        background: var(--glass-bg);
        backdrop-filter: blur(10px);
      }

      .btn-secondary {
        background: var(--midnight-surface);
        border: 1px solid var(--midnight-border);
        color: var(--midnight-text);
        padding: 10px 20px;
        border-radius: 8px;
        font-size: 14px;
        font-weight: 500;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .btn-secondary:hover {
        background: var(--midnight-surface-hover);
        border-color: var(--midnight-border-active);
      }

      .btn-primary {
        background: linear-gradient(135deg, var(--midnight-accent), var(--midnight-accent-dim));
        border: none;
        color: white;
        padding: 10px 20px;
        border-radius: 8px;
        font-size: 14px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1);
        box-shadow: var(--glow-subtle);
      }

      .btn-primary:hover {
        transform: translateY(-1px);
        box-shadow: var(--glow-accent);
      }

      /* Loading States */
      .loading-placeholder {
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        gap: 12px;
        padding: 40px;
        color: var(--midnight-text-muted);
        font-style: italic;
      }

      .loading-state {
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        gap: 12px;
        padding: 40px;
        color: var(--midnight-text-muted);
      }

      .loading-spinner {
        width: 24px;
        height: 24px;
        border: 2px solid var(--midnight-border);
        border-top: 2px solid var(--midnight-accent);
        border-radius: 50%;
        animation: spin 1s linear infinite;
      }

      @keyframes spin {
        0% { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
      }

      /* Selection Styles */
      .document-select {
        position: absolute;
        top: 12px;
        left: 12px;
        width: 16px;
        height: 16px;
        accent-color: var(--midnight-accent);
        cursor: pointer;
      }

      /* Responsive Design */
      @media (max-width: 1200px) {
        .viewer-content {
          grid-template-columns: 1fr;
          grid-template-rows: auto auto 1fr auto;
        }

        .sidebar-content {
          display: grid;
          grid-template-columns: 1fr 1fr;
          gap: 16px;
        }
      }

      @media (max-width: 768px) {
        .explorer-header {
          flex-direction: column;
          gap: 16px;
          align-items: stretch;
          padding: 16px;
        }

        .header-controls {
          justify-content: space-between;
          flex-wrap: wrap;
          gap: 8px;
        }

        .search-container input {
          width: 180px;
        }

        .metrics-bar {
          flex-direction: column;
          gap: 16px;
          align-items: stretch;
        }

        .metric-group {
          flex-direction: column;
          gap: 8px;
        }

        .documents-header {
          flex-direction: column;
          gap: 12px;
          align-items: stretch;
        }

        .viewer-content {
          padding: 16px;
          gap: 16px;
        }

        .sidebar-content {
          grid-template-columns: 1fr;
        }

        .editor-fields {
          grid-template-columns: 1fr;
        }

        .editor-footer {
          flex-direction: column;
          gap: 8px;
        }

        .btn-secondary,
        .btn-primary {
          width: 100%;
          justify-content: center;
        }
      }

      /* Custom Scrollbars for Firefox */
      * {
        scrollbar-width: thin;
        scrollbar-color: var(--midnight-border) transparent;
      }

      /* Focus and Selection States */
      *:focus-visible {
        outline: 2px solid var(--midnight-accent);
        outline-offset: 2px;
      }

      ::selection {
        background: rgba(139, 92, 246, 0.3);
        color: var(--midnight-text);
      }

      /* Animations */
      @keyframes slideInUp {
        from {
          opacity: 0;
          transform: translateY(20px);
        }
        to {
          opacity: 1;
          transform: translateY(0);
        }
      }

      .document-item {
        animation: slideInUp 0.3s cubic-bezier(0.4, 0, 0.2, 1);
      }

      .document-item:nth-child(1) { animation-delay: 0ms; }
      .document-item:nth-child(2) { animation-delay: 50ms; }
      .document-item:nth-child(3) { animation-delay: 100ms; }
      .document-item:nth-child(4) { animation-delay: 150ms; }
      .document-item:nth-child(5) { animation-delay: 200ms; }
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

    // Event Listener hinzufügen (in setupEventListeners):
    document
      .getElementById("openKnowledgeGraphBtn")
      .addEventListener("click", () => {
        this.showKnowledgeGraph();
      });

    // Close button
    document.getElementById("closeExplorer").addEventListener("click", () => {
      this.hide();
    });

    // Back to documents from viewer
    document.getElementById("backToDocuments").addEventListener("click", () => {
      this.hideDocumentViewer();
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

    // Document viewer controls
    document.getElementById("editDocument").addEventListener("click", () => {
      this.showDocumentEditor();
    });

    document.getElementById("copyDocument").addEventListener("click", () => {
      this.copyDocumentToClipboard();
    });

    document.getElementById("exportDocument").addEventListener("click", () => {
      this.exportCurrentDocument();
    });

    document.getElementById("deleteDocument").addEventListener("click", () => {
      this.deleteCurrentDocument();
    });

    // Content controls
    document.getElementById("toggleWordWrap").addEventListener("click", () => {
      this.toggleWordWrap();
    });

    document
      .getElementById("toggleFullscreen")
      .addEventListener("click", () => {
        this.toggleFullscreen();
      });

    // Document editor controls
    document.getElementById("closeEditor").addEventListener("click", () => {
      this.hideDocumentEditor();
    });

    document.getElementById("cancelEdit").addEventListener("click", () => {
      this.hideDocumentEditor();
    });

    document.getElementById("saveEdit").addEventListener("click", () => {
      this.saveDocumentEdit();
    });

    // Escape key handlers
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (
          !document
            .getElementById("documentEditor")
            .classList.contains("hidden")
        ) {
          this.hideDocumentEditor();
        } else if (!this.isHidden()) {
          this.hide();
        }
      }
    });
  }

  renderDocumentContent(content, elementId) {
    const element = document.getElementById(elementId);
    if (!element) {
      console.error("Element not found:", elementId);
      return false;
    }

    // Content validieren
    if (!content || typeof content !== "string") {
      console.warn("Invalid content for rendering:", typeof content);
      element.innerHTML = '<p class="error">No content available</p>';
      return false;
    }

    // CSS-Klasse hinzufügen
    element.classList.add("markdown-content");

    try {
      // Debug info
      console.log("Rendering content length:", content.length);
      console.log("Content preview:", content.substring(0, 100));

      // Markdown rendern
      const success = markdownRenderer.renderToElement(content, element);

      if (!success) {
        throw new Error("renderToElement returned false");
      }

      console.log("✅ Markdown rendering successful");
      return true;
    } catch (error) {
      console.error("❌ Markdown rendering failed:", error);

      // Fallback: Plain text mit einfacher Formatierung
      const fallbackHtml = content
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/\n\n/g, "</p><p>")
        .replace(/\n/g, "<br>");

      element.innerHTML = `
      <div class="fallback-content">
        <p><em>Markdown rendering failed, showing plain text:</em></p>
        <p>${fallbackHtml}</p>
      </div>
    `;

      return false;
    }
  }

  // Document Viewer Methods
  showDocumentViewer(docId) {
    const doc = this.documents.find((d) => d.id == docId);
    if (!doc) {
      console.error("Document not found:", docId);
      return;
    }

    this.currentDocument = doc;

    // Update header
    document.getElementById("viewerClusterId").textContent =
      this.currentCluster;
    document.getElementById("viewerDocumentTitle").textContent = `${
      doc.type
    } - ${new Date(doc.created_at).toLocaleDateString()}`;

    // Update metadata
    document.getElementById("docType").textContent = doc.type.replace("_", " ");
    document.getElementById("docDate").textContent = new Date(
      doc.created_at
    ).toLocaleString();
    document.getElementById(
      "docLength"
    ).textContent = `${doc.content.length} characters`;
    document.getElementById("docConfidence").textContent = doc.classification
      ?.confidence
      ? `${doc.classification.confidence}%`
      : "N/A";

    // Update tags
    const tagsContainer = document.getElementById("docTags");
    if (doc.tags && doc.tags.length > 0) {
      tagsContainer.innerHTML = doc.tags
        .map((tag) => `<span class="tag">${tag}</span>`)
        .join("");
    } else {
      tagsContainer.innerHTML = '<span class="tag">No tags</span>';
    }

    // Update content - HIER IST DIE ÄNDERUNG
    const contentDisplay = document.getElementById("documentContent");
    contentDisplay.classList.add("markdown-content");

    // Das sollte funktionieren:
    console.log("About to render with:", markdownRenderer);
    const success = markdownRenderer.renderToElement(
      doc.content,
      contentDisplay
    );

    if (!success) {
      console.error("Markdown rendering failed");
      contentDisplay.innerHTML = '<p class="error">Rendering failed</p>';
    }

    // Update classification details
    if (doc.classification) {
      document.getElementById("classIntent").textContent =
        doc.classification.intent || "Unknown";

      // Summary könnte auch Markdown enthalten
      const summaryElement = document.getElementById("classSummary");
      if (doc.classification.summary) {
        markdownRenderer(doc.classification.summary, summaryElement);
      } else {
        summaryElement.textContent = "No summary available";
      }
    } else {
      document.getElementById("classIntent").textContent = "Unclassified";
      document.getElementById("classSummary").textContent =
        "No classification data";
    }

    // Load related documents
    this.loadRelatedDocuments(doc);

    // Show viewer, hide document list
    document.getElementById("documentsSection").style.display = "none";
    document.getElementById("documentViewer").style.display = "flex";
    console.log(`📄 Showing document viewer for: ${doc.id}`);
  }

  hideDocumentViewer() {
    document.getElementById("documentViewer").style.display = "none";
    document.getElementById("documentsSection").style.display = "flex";
    this.currentDocument = null;

    // Clear fullscreen if active
    const contentDisplay = document.getElementById("documentContent");
    contentDisplay.classList.remove("fullscreen");

    console.log("📄 Document viewer hidden");
  }

  loadRelatedDocuments(currentDoc) {
    const relatedList = document.getElementById("relatedList");

    // Find documents with similar tags or content
    const related = this.documents
      .filter((doc) => doc.id !== currentDoc.id)
      .map((doc) => {
        let score = 0;

        // Score based on common tags
        if (currentDoc.tags && doc.tags) {
          const commonTags = currentDoc.tags.filter((tag) =>
            doc.tags.includes(tag)
          );
          score += commonTags.length * 2;
        }

        // Score based on classification intent
        if (currentDoc.classification?.intent === doc.classification?.intent) {
          score += 3;
        }

        // Score based on document type
        if (currentDoc.type === doc.type) {
          score += 1;
        }

        return { doc, score };
      })
      .filter((item) => item.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 5);

    if (related.length > 0) {
      relatedList.innerHTML = related
        .map(
          ({ doc }) => `
          <div class="related-item" onclick="clusterExplorer.showDocumentViewer('${
            doc.id
          }')">
            <div class="related-item-title">${doc.type.replace(
              "_",
              " "
            )} - ${new Date(doc.created_at).toLocaleDateString()}</div>
            <div class="related-item-preview">${doc.content.substring(
              0,
              100
            )}...</div>
          </div>
        `
        )
        .join("");
    } else {
      relatedList.innerHTML =
        '<div class="loading-placeholder">No related documents found</div>';
    }
  }

  // // Document Editor Methods
  showDocumentEditor() {
    if (!this.currentDocument) return;

    const doc = this.currentDocument;

    // Populate editor fields
    document.getElementById("editDocType").value = doc.type;
    document.getElementById("editDocTags").value = (doc.tags || []).join(", ");
    document.getElementById("editDocContent").value = doc.content;

    // Show editor modal
    document.getElementById("documentEditor").classList.remove("hidden");
    document.body.style.overflow = "hidden";

    console.log(`✏️ Editing document: ${doc.id}`);
  }

  hideDocumentEditor() {
    document.getElementById("documentEditor").classList.add("hidden");
    document.body.style.overflow = "";
  }

  async saveDocumentEdit() {
    if (!this.currentDocument) return;

    const newType = document.getElementById("editDocType").value;
    const newTags = document
      .getElementById("editDocTags")
      .value.split(",")
      .map((tag) => tag.trim())
      .filter((tag) => tag.length > 0);
    const newContent = document.getElementById("editDocContent").value;

    const updates = {
      type: newType,
      content: newContent,
      tags: newTags,
    };

    try {
      await this.updateDocument(this.currentDocument.id, updates);

      // Update local document
      Object.assign(this.currentDocument, updates);

      // Refresh viewer
      this.showDocumentViewer(this.currentDocument.id);

      // Hide editor
      this.hideDocumentEditor();

      console.log("✅ Document updated successfully");
    } catch (error) {
      console.error("❌ Failed to save document:", error);
      alert("Failed to save document changes. Please try again.");
    }
  }

  // Document Actions
  async copyDocumentToClipboard() {
    if (!this.currentDocument) return;

    try {
      const textToCopy = `${this.currentDocument.content}\n\n---\nTags: ${(
        this.currentDocument.tags || []
      ).join(", ")}\nType: ${this.currentDocument.type}\nDate: ${new Date(
        this.currentDocument.created_at
      ).toLocaleString()}`;

      await navigator.clipboard.writeText(textToCopy);

      // Show temporary feedback
      const copyBtn = document.getElementById("copyDocument");
      const originalText = copyBtn.innerHTML;
      copyBtn.innerHTML = "✅ Copied!";
      setTimeout(() => {
        copyBtn.innerHTML = originalText;
      }, 2000);

      console.log("📋 Document copied to clipboard");
    } catch (error) {
      console.error("❌ Failed to copy document:", error);
      alert("Failed to copy document to clipboard");
    }
  }

  exportCurrentDocument() {
    if (!this.currentDocument) return;

    const doc = this.currentDocument;
    const exportData = {
      id: doc.id,
      type: doc.type,
      content: doc.content,
      tags: doc.tags || [],
      created_at: doc.created_at,
      classification: doc.classification || {},
      cluster_id: this.currentCluster,
    };

    const blob = new Blob([JSON.stringify(exportData, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);

    const a = document.createElement("a");
    a.href = url;
    a.download = `document_${doc.id}_${
      new Date().toISOString().split("T")[0]
    }.json`;
    a.click();

    URL.revokeObjectURL(url);
    console.log(`📥 Document exported: ${doc.id}`);
  }

  async deleteCurrentDocument() {
    if (!this.currentDocument) return;

    if (
      confirm(
        "Are you sure you want to delete this document? This action cannot be undone."
      )
    ) {
      try {
        await this.deleteDocument(this.currentDocument.id);

        // Hide viewer and return to list
        this.hideDocumentViewer();

        console.log("🗑️ Document deleted successfully");
      } catch (error) {
        console.error("❌ Failed to delete document:", error);
        alert("Failed to delete document. Please try again.");
      }
    }
  }

  toggleWordWrap() {
    const contentDisplay = document.getElementById("documentContent");
    const toggleBtn = document.getElementById("toggleWordWrap");

    contentDisplay.classList.toggle("word-wrap");

    if (contentDisplay.classList.contains("word-wrap")) {
      toggleBtn.innerHTML = "📝 No Wrap";
      toggleBtn.classList.add("active");
    } else {
      toggleBtn.innerHTML = "📝 Word Wrap";
      toggleBtn.classList.remove("active");
    }
  }

  toggleFullscreen() {
    const contentDisplay = document.getElementById("documentContent");
    const toggleBtn = document.getElementById("toggleFullscreen");

    contentDisplay.classList.toggle("fullscreen");

    if (contentDisplay.classList.contains("fullscreen")) {
      toggleBtn.innerHTML = "⛶ Exit Fullscreen";
      toggleBtn.classList.add("active");
    } else {
      toggleBtn.innerHTML = "⛶ Fullscreen";
      toggleBtn.classList.remove("active");
    }
  }

  // Updated existing methods to use new viewer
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

    // Document click (show viewer instead of alert)
    document
      .querySelectorAll(".document-item, .document-card")
      .forEach((item) => {
        item.addEventListener("click", (e) => {
          if (
            e.target.type !== "checkbox" &&
            !e.target.classList.contains("action-btn")
          ) {
            const docId = item.dataset.id;
            this.showDocumentViewer(docId);
          }
        });
      });
  }

  // Replace the old viewDocument method
  viewDocument(docId) {
    this.showDocumentViewer(docId);
  }

  editDocument(docId) {
    this.showDocumentViewer(docId);
    setTimeout(() => {
      this.showDocumentEditor();
    }, 100);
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

        <div class="document-content">${truncatedContent}</div>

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
          <div class="document-content">${doc.content}...</div>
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

  showKnowledgeGraph() {
    console.log("🕸️ Opening Knowledge Graph from Cluster Explorer");

    // Daten aus aktuellem Cluster für Graph vorbereiten
    const knowledgeData = {
      messages: this.documents,
      conversations: [], // Falls vorhanden
      clusterId: this.currentCluster,
    };

    // Knowledge Graph mit aktuellen Daten öffnen
    if (window.knowledgeGraphExplorer) {
      window.knowledgeGraphExplorer.show(knowledgeData);
    } else {
      console.error("Knowledge Graph Explorer not loaded");
    }
  }
}

// Make globally accessible
window.clusterExplorer = null;
