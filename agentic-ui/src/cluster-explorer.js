// agentic-ui/src/cluster-explorer.js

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

          <!-- Main Content Area -->
          <div class="explorer-main">
            <!-- Document List -->
            <div class="documents-section" id="documentsSection">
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

            <!-- Document Viewer -->
            <div class="document-viewer" id="documentViewer" style="display: none;">
              <div class="document-viewer-header">
                <div class="viewer-navigation">
                  <button id="backToDocuments" class="nav-btn">← Back to List</button>
                  <div class="viewer-breadcrumb">
                    <span class="breadcrumb-item">Cluster <span id="viewerClusterId">0</span></span>
                    <span class="breadcrumb-separator">›</span>
                    <span class="breadcrumb-item" id="viewerDocumentTitle">Document</span>
                  </div>
                </div>
                <div class="viewer-controls">
                  <button id="editDocument" class="viewer-btn edit">✏️ Edit</button>
                  <button id="copyDocument" class="viewer-btn copy">📋 Copy</button>
                  <button id="exportDocument" class="viewer-btn export">📥 Export</button>
                  <button id="deleteDocument" class="viewer-btn delete">🗑️ Delete</button>
                </div>
              </div>
              <div class="document-viewer-content">
                <div class="document-metadata"> 
                  <div class="metadata-grid"> 
                    <div class="metadata-item">
                      <div class="metadata-content" id="documentContent"></div>
                    </div>
                  </div>
                </div>
              </div>
              <div class="document-viewer-content">
                <div class="document-metadata">
                  <div class="metadata-grid">
                    <div class="metadata-item">
                      <span class="metadata-label">Type:</span>
                      <span class="metadata-value" id="docType">-</span>
                    </div>
                    <div class="metadata-item">
                      <span class="metadata-label">Created:</span>
                      <span class="metadata-value" id="docDate">-</span>
                    </div>
                    <div class="metadata-item">
                      <span class="metadata-label">Length:</span>
                      <span class="metadata-value" id="docLength">-</span>
                    </div>
                    <div class="metadata-item">
                      <span class="metadata-label">Confidence:</span>
                      <span class="metadata-value" id="docConfidence">-</span>
                    </div>
                  </div>
                  <div class="document-tags" id="docTags"></div>
                </div>

                <div class="document-content-wrapper">
                  <div class="content-header">
                    <h4>📄 Document Content</h4>
                    <div class="content-controls">
                      <button id="toggleWordWrap" class="toggle-btn">📝 Word Wrap</button>
                      <button id="toggleFullscreen" class="toggle-btn">⛶ Fullscreen</button>
                    </div>
                  </div>
                  <div class="document-content-display" id="documentContent">
                    <div class="loading-placeholder">Loading document content...</div>
                  </div>
                </div>

                <!-- Classification Details -->
                <div class="classification-details" id="classificationDetails">
                  <h4>🧠 Classification Analysis</h4>
                  <div class="classification-grid">
                    <div class="classification-item">
                      <span class="classification-label">Intent:</span>
                      <span class="classification-value" id="classIntent">-</span>
                    </div>
                    <div class="classification-item">
                      <span class="classification-label">Summary:</span>
                      <span class="classification-value" id="classSummary">-</span>
                    </div>
                  </div>
                </div>

                <!-- Related Documents -->
                <div class="related-documents" id="relatedDocuments">
                  <h4>🔗 Related Documents</h4>
                  <div class="related-list" id="relatedList">
                    <div class="loading-placeholder">Finding related documents...</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Document Editor Modal -->
      <div id="documentEditor" class="document-editor-modal hidden">
        <div class="editor-overlay">
          <div class="editor-container">
            <div class="editor-header">
              <h3>✏️ Edit Document</h3>
              <button id="closeEditor" class="close-btn">✕</button>
            </div>
            <div class="editor-content">
              <div class="editor-metadata">
                <div class="metadata-row">
                  <label for="editDocType">Type:</label>
                  <select id="editDocType" class="metadata-input">
                    <option value="text">Text</option>
                    <option value="bulk_import">Bulk Import</option>
                    <option value="note">Note</option>
                  </select>
                </div>
                <div class="metadata-row">
                  <label for="editDocTags">Tags (comma-separated):</label>
                  <input type="text" id="editDocTags" class="metadata-input" placeholder="tag1, tag2, tag3">
                </div>
              </div>
              <div class="editor-textarea-container">
                <label for="editDocContent">Content:</label>
                <textarea id="editDocContent" class="editor-textarea" placeholder="Edit document content..."></textarea>
              </div>
            </div>
            <div class="editor-footer">
              <button id="cancelEdit" class="editor-btn secondary">Cancel</button>
              <button id="saveEdit" class="editor-btn primary">Save Changes</button>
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

      .back-btn, .nav-btn {
        background: rgba(255, 255, 255, 0.2);
        border: none;
        color: white;
        padding: 8px 12px;
        border-radius: 6px;
        cursor: pointer;
        transition: background 0.2s;
        font-size: 14px;
      }

      .back-btn:hover, .nav-btn:hover {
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

      /* Document Viewer Styles */
      .document-viewer {
        flex: 1;
        display: flex;
        flex-direction: column;
        background: #f8fafc;
        overflow: hidden;
      }

      .document-viewer-header {
        background: white;
        border-bottom: 1px solid #e2e8f0;
        padding: 20px 30px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-shrink: 0;
      }

      .viewer-navigation {
        display: flex;
        align-items: center;
        gap: 15px;
      }

      .viewer-breadcrumb {
        display: flex;
        align-items: center;
        gap: 8px;
        color: #6b7280;
        font-size: 14px;
      }

      .breadcrumb-item {
        color: #374151;
        font-weight: 500;
      }

      .breadcrumb-separator {
        color: #9ca3af;
      }

      .viewer-controls {
        display: flex;
        gap: 8px;
      }

      .viewer-btn {
        background: #f3f4f6;
        border: none;
        padding: 8px 12px;
        border-radius: 6px;
        font-size: 12px;
        cursor: pointer;
        transition: all 0.2s;
        display: flex;
        align-items: center;
        gap: 4px;
      }

      .viewer-btn:hover {
        background: #e5e7eb;
      }

      .viewer-btn.edit {
        background: #dbeafe;
        color: #1d4ed8;
      }

      .viewer-btn.copy {
        background: #ecfdf5;
        color: #065f46;
      }

      .viewer-btn.export {
        background: #fef3c7;
        color: #92400e;
      }

      .viewer-btn.delete {
        background: #fee2e2;
        color: #dc2626;
      }

      .document-viewer-content {
        flex: 1;
        padding: 30px;
        overflow-y: auto;
        display: flex;
        flex-direction: column;
        gap: 24px;
      }

      .document-metadata {
        background: white;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 20px;
      }

      .metadata-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
        gap: 16px;
        margin-bottom: 16px;
      }

      .metadata-item {
        display: flex;
        flex-direction: column;
        gap: 4px;
      }

      .metadata-label {
        font-size: 12px;
        color: #6b7280;
        font-weight: 500;
        text-transform: uppercase;
        letter-spacing: 0.05em;
      }

      .metadata-content {
        font-size: 12px;
        color: #232323ff;
        font-weight: 500;
      }

      .metadata-value {
        font-size: 14px;
        color: #374151;
        font-weight: 600;
      }

      .document-tags {
        display: flex;
        flex-wrap: wrap;
        gap: 6px;
        margin-top: 16px;
        padding-top: 16px;
        border-top: 1px solid #f3f4f6;
      }

      .document-content-wrapper {
        background: white;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        overflow: hidden;
        flex: 1;
      }

      .content-header {
        padding: 16px 20px;
        border-bottom: 1px solid #e2e8f0;
        display: flex;
        justify-content: space-between;
        align-items: center;
        background: #f8fafc;
      }

      .content-header h4 {
        margin: 0;
        font-size: 14px;
        color: #374151;
        font-weight: 600;
      }

      .content-controls {
        display: flex;
        gap: 8px;
      }

      .toggle-btn {
        background: #f3f4f6;
        border: none;
        padding: 4px 8px;
        border-radius: 4px;
        font-size: 11px;
        cursor: pointer;
        transition: background 0.2s;
      }

      .toggle-btn:hover {
        background: #e5e7eb;
      }

      .toggle-btn.active {
        background: #dbeafe;
        color: #1d4ed8;
      }

      .document-content-display {
        padding: 20px;
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        line-height: 1.6;
        color: #374151;
        white-space: pre-wrap;
        max-height: 400px;
        overflow-y: auto;
        background: white;
      }

      .document-content-display.word-wrap {
        white-space: pre-wrap;
        word-wrap: break-word;
      }

      .document-content-display.fullscreen {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        z-index: 20000;
        max-height: none;
        padding: 40px;
        background: white;
      }

      .classification-details {
        background: white;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 20px;
      }

      .classification-details h4 {
        margin: 0 0 16px 0;
        font-size: 14px;
        color: #374151;
        font-weight: 600;
      }

      .classification-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
        gap: 16px;
      }

      .classification-item {
        display: flex;
        flex-direction: column;
        gap: 4px;
      }

      .classification-label {
        font-size: 12px;
        color: #6b7280;
        font-weight: 500;
        text-transform: uppercase;
        letter-spacing: 0.05em;
      }

      .classification-value {
        font-size: 14px;
        color: #374151;
        font-weight: 600;
      }

      .related-documents {
        background: white;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 20px;
      }

      .related-documents h4 {
        margin: 0 0 16px 0;
        font-size: 14px;
        color: #374151;
        font-weight: 600;
      }

      .related-list {
        display: flex;
        flex-direction: column;
        gap: 12px;
      }

      .related-item {
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 6px;
        padding: 12px;
        cursor: pointer;
        transition: all 0.2s;
      }

      .related-item:hover {
        border-color: #4f46e5;
        background: #f0f0ff;
      }

      .related-item-title {
        font-size: 13px;
        font-weight: 500;
        color: #374151;
        margin-bottom: 4px;
      }

      .related-item-preview {
        font-size: 12px;
        color: #6b7280;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }

      /* Document Editor Modal */
      .document-editor-modal {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: rgba(0, 0, 0, 0.5);
        backdrop-filter: blur(4px);
        z-index: 15000;
        display: flex;
        align-items: center;
        justify-content: center;
        padding: 20px;
        opacity: 0;
        transition: opacity 0.3s ease;
      }

      .document-editor-modal:not(.hidden) {
        opacity: 1;
      }

      .document-editor-modal.hidden {
        display: none;
      }

      .editor-overlay {
        background: white;
        border-radius: 12px;
        max-width: 800px;
        width: 100%;
        max-height: 90vh;
        overflow: hidden;
        box-shadow: 0 25px 50px rgba(0, 0, 0, 0.3);
      }

      .editor-header {
        background: linear-gradient(135deg, #4f46e5, #7c3aed);
        color: white;
        padding: 20px 30px;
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
        padding: 30px;
        max-height: calc(90vh - 140px);
        overflow-y: auto;
        display: flex;
        flex-direction: column;
        gap: 20px;
      }

      .editor-metadata {
        display: flex;
        flex-direction: column;
        gap: 16px;
      }

      .metadata-row {
        display: flex;
        flex-direction: column;
        gap: 6px;
      }

      .metadata-row label {
        font-size: 14px;
        font-weight: 500;
        color: #374151;
      }

      .metadata-input {
        padding: 8px 12px;
        border: 1px solid #d1d5db;
        border-radius: 6px;
        font-size: 14px;
        transition: border-color 0.2s;
      }

      .metadata-input:focus {
        outline: none;
        border-color: #4f46e5;
        box-shadow: 0 0 0 2px rgba(79, 70, 229, 0.1);
      }

      .editor-textarea-container {
        display: flex;
        flex-direction: column;
        gap: 6px;
        flex: 1;
      }

      .editor-textarea {
        min-height: 300px;
        padding: 12px;
        border: 1px solid #d1d5db;
        border-radius: 6px;
        font-size: 14px;
        font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        line-height: 1.5;
        resize: vertical;
        transition: border-color 0.2s;
      }

      .editor-textarea:focus {
        outline: none;
        border-color: #4f46e5;
        box-shadow: 0 0 0 2px rgba(79, 70, 229, 0.1);
      }

      .editor-footer {
        padding: 20px 30px;
        border-top: 1px solid #e2e8f0;
        display: flex;
        justify-content: flex-end;
        gap: 12px;
      }

      .editor-btn {
        padding: 8px 16px;
        border: none;
        border-radius: 6px;
        font-size: 14px;
        font-weight: 500;
        cursor: pointer;
        transition: all 0.2s;
      }

      .editor-btn.secondary {
        background: #f3f4f6;
        color: #374151;
      }

      .editor-btn.secondary:hover {
        background: #e5e7eb;
      }

      .editor-btn.primary {
        background: linear-gradient(135deg, #4f46e5, #7c3aed);
        color: white;
      }

      .editor-btn.primary:hover {
        transform: translateY(-1px);
        box-shadow: 0 4px 12px rgba(79, 70, 229, 0.3);
      }

      /* List View Styles (existing) */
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

      .document-stats {
        display: flex;
        gap: 12px;
        font-size: 12px;
        color: #6b7280;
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

      .loading-placeholder {
        text-align: center;
        color: #6b7280;
        font-style: italic;
        padding: 40px;
      }

      /* Responsive Design */
      @media (max-width: 1024px) {
        .insight-stats {
          grid-template-columns: 1fr;
          gap: 12px;
        }

        .metadata-grid {
          grid-template-columns: 1fr;
        }

        .classification-grid {
          grid-template-columns: 1fr;
        }
      }

      @media (max-width: 768px) {
        .explorer-header {
          flex-direction: column;
          gap: 16px;
          align-items: stretch;
        }

        .explorer-controls {
          justify-content: space-between;
        }

        .documents-header {
          flex-direction: column;
          gap: 12px;
          align-items: stretch;
        }

        .viewer-controls {
          flex-wrap: wrap;
          gap: 4px;
        }

        .viewer-btn {
          font-size: 11px;
          padding: 6px 8px;
        }

        .document-viewer-content {
          padding: 20px;
        }

        .editor-overlay {
          margin: 10px;
          max-height: 95vh;
        }

        .editor-content {
          padding: 20px;
        }

        .editor-footer {
          padding: 15px 20px;
          flex-direction: column;
          gap: 8px;
        }

        .editor-btn {
          width: 100%;
          justify-content: center;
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

  // Document Viewer Methods
  showDocumentViewer(docId) {
    const doc = this.documents.find((d) => d.id == docId);
    if (!doc) {
      console.error("Document not found:", docId);
      return;
    }

    console.log("This is the doc:" + doc.content);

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

    // Update content
    const contentDisplay = document.getElementById("documentContent");
    contentDisplay.textContent = doc.content;

    // Update classification details
    if (doc.classification) {
      document.getElementById("classIntent").textContent =
        doc.classification.intent || "Unknown";
      document.getElementById("classSummary").textContent =
        doc.classification.summary || "No summary available";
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

  // Document actions
  // viewDocument(docId) {
  //   const doc = this.documents.find((d) => d.id == docId);
  //   if (doc) {
  //     console.log("View document:", doc);
  //     // Open document viewer modal
  //     alert(
  //       `Document Viewer\n\nContent: ${doc.content}\n\nTags: ${(
  //         doc.tags || []
  //       ).join(", ")}`
  //     );
  //   }
  // }

  // editDocument(docId) {
  //   const doc = this.documents.find((d) => d.id == docId);
  //   if (doc) {
  //     console.log("Edit document:", doc);

  //     // Create inline editor or modal
  //     const newContent = prompt("Edit document content:", doc.content);
  //     if (newContent && newContent !== doc.content) {
  //       this.updateDocument(docId, { content: newContent });
  //     }
  //   }
  // }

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
