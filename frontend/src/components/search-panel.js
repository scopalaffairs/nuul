import { DomUtils } from "../utils/dom-utils.js";
import Logger from "../utils/logger.js";
import StateManager from "../services/state-manager.js";
import Services from "../services/api-service.js";
import { AppConfig } from "../config/app-config.js";
import { ConversationViewer } from "./conversation-viewer.js";

export class SearchPanel {
  constructor(containerId) {
    this.containerId = containerId;
    this.container = DomUtils.getElementById(containerId);

    if (!this.container) {
      throw new Error(`Search panel container '${containerId}' not found`);
    }

    this.elements = {};
    this.isInitialized = false;
    this.searchTimeout = null;
    this.currentQuery = "";
    this.conversationViewer = null;

    // Pagination state
    this.allResults = [];
    this.currentPage = 1;
    this.resultsPerPage = 20;

    // Search history (persisted in localStorage)
    this.searchHistory = this._loadHistory();
    this.historyVisible = false;

    // Active filters
    this.activeFilters = {};
    this.filtersVisible = false;

    this.init();
  }

  init() {
    this.createElements();
    this.setupEventListeners();
    this.initializeConversationViewer();
    this.isInitialized = true;

    Logger.info("Search panel initialized");
  }

  initializeConversationViewer() {
    console.log("🚀 Initializing ConversationViewer...");

    // Create conversation viewer container if it doesn't exist
    let viewerContainer = document.getElementById(
      "conversationViewerContainer"
    );
    console.log("📦 Existing container:", viewerContainer);

    if (!viewerContainer) {
      console.log("📦 Creating new container...");
      viewerContainer = DomUtils.createElement("div", "", "");
      viewerContainer.id = "conversationViewerContainer";
      viewerContainer.style.display = "none";
      document.body.appendChild(viewerContainer);
      console.log("📦 Container created and appended to body");
    }

    console.log("📦 Final container element:", viewerContainer);

    try {
      // Initialize conversation viewer
      console.log("🔧 Creating ConversationViewer instance...");
      this.conversationViewer = new ConversationViewer(
        "conversationViewerContainer",
        {
          showMetadata: true,
          enableExport: true,
          autoScroll: false,
          highlightSearchTerms: true,
        }
      );
      console.log(
        "✅ ConversationViewer created successfully:",
        this.conversationViewer
      );
    } catch (error) {
      console.error("❌ Failed to create ConversationViewer:", error);
      this.conversationViewer = null;
    }
  }

  createElements() {
    this.container.innerHTML = `
      <div class="global-search-container">
        <div class="search-input-wrapper">
          <textarea class="global-search-input" id="globalSearchInput" rows="1"
            placeholder="suche..."></textarea>
          <button class="search-filter-toggle hover-glow" id="searchFilterToggle" title="Filter">
            <svg viewBox="0 0 24 24" width="16" height="16">
              <path d="M4.25 5.61C6.27 8.2 10 13 10 13v6c0 .55.45 1 1 1h2c.55 0 1-.45 1-1v-6s3.72-4.8 5.74-7.39C20.25 4.95 19.78 4 18.95 4H5.04c-.83 0-1.3.95-.79 1.61z"/>
            </svg>
          </button>
          <button class="search-button hover-glow" id="globalSearchButton">
            <svg viewBox="0 0 24 24">
              <path d="M15.5 14h-.79l-.28-.27C15.41 12.59 16 11.11 16 9.5 16 5.91 13.09 3 9.5 3S3 5.91 3 9.5 5.91 16 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z" />
            </svg>
          </button>
        </div>
        <div class="search-filter-panel" id="searchFilterPanel" style="display: none;">
          <div class="filter-row">
            <div class="filter-group">
              <label class="filter-label">Von</label>
              <input type="date" class="filter-input" id="filterDateFrom" />
            </div>
            <div class="filter-group">
              <label class="filter-label">Bis</label>
              <input type="date" class="filter-input" id="filterDateTo" />
            </div>
            <div class="filter-group">
              <label class="filter-label">Rolle</label>
              <select class="filter-input filter-select" id="filterRole">
                <option value="">Alle</option>
                <option value="user">User</option>
                <option value="assistant">Assistant</option>
              </select>
            </div>
            <div class="filter-group filter-group-tags">
              <label class="filter-label">Tags (kommagetrennt)</label>
              <input type="text" class="filter-input" id="filterTags" placeholder="z.B. dream, projekt" />
            </div>
            <button class="filter-clear-btn" id="filterClearBtn">Zurücksetzen</button>
          </div>
          <div class="filter-active-indicator" id="filterActiveIndicator" style="display:none;">
            <span class="filter-active-text">Filter aktiv</span>
          </div>
        </div>
        <div class="search-history-dropdown" id="searchHistoryDropdown" style="display: none;"></div>
        <div class="search-results" id="searchResults" style="display: none;">
          <div class="search-results-header">
            <span class="results-count" id="resultsCount">0 Ergebnisse</span>
            <button class="close-search" id="closeSearchResults">×</button>
          </div>
          <div class="search-results-list" id="searchResultsList">
            <!-- Search results will be populated here -->
          </div>
        </div>
      </div>
    `;

    // Cache element references
    this.elements = {
      searchInput: DomUtils.getElementById("globalSearchInput"),
      searchButton: DomUtils.getElementById("globalSearchButton"),
      searchResults: DomUtils.getElementById("searchResults"),
      searchResultsList: DomUtils.getElementById("searchResultsList"),
      resultsCount: DomUtils.getElementById("resultsCount"),
      closeButton: DomUtils.getElementById("closeSearchResults"),
      historyDropdown: DomUtils.getElementById("searchHistoryDropdown"),
      filterToggle: DomUtils.getElementById("searchFilterToggle"),
      filterPanel: DomUtils.getElementById("searchFilterPanel"),
      filterDateFrom: DomUtils.getElementById("filterDateFrom"),
      filterDateTo: DomUtils.getElementById("filterDateTo"),
      filterRole: DomUtils.getElementById("filterRole"),
      filterTags: DomUtils.getElementById("filterTags"),
      filterClearBtn: DomUtils.getElementById("filterClearBtn"),
      filterActiveIndicator: DomUtils.getElementById("filterActiveIndicator"),
    };
  }

  setupEventListeners() {
    // Search button click
    this.elements.searchButton.addEventListener("click", () => {
      this.performSearch();
    });

    // Enter key to search
    this.elements.searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        this.performSearch();
      }
    });

    // Auto-search while typing (debounced)
    this.elements.searchInput.addEventListener("input", () => {
      this.handleSearchInput();
    });

    // Close search results
    this.elements.closeButton.addEventListener("click", () => {
      this.hideSearchResults();
    });

    // Auto-resize search input
    this.elements.searchInput.addEventListener("input", () => {
      DomUtils.autoResize(this.elements.searchInput);
    });

    // Show history on focus when input is empty
    this.elements.searchInput.addEventListener("focus", () => {
      if (!this.elements.searchInput.value.trim()) {
        this._showHistory();
      }
    });

    // Hide history when clicking outside
    document.addEventListener("click", (e) => {
      if (!this.container.contains(e.target)) {
        this._hideHistory();
      }
    });

    // Filter toggle button
    this.elements.filterToggle?.addEventListener("click", () => {
      this._toggleFilters();
    });

    // Filter inputs — re-search on change
    const filterChangeHandler = () => {
      this._collectFilters();
      if (this.currentQuery) {
        this.currentQuery = ""; // force re-search
        this.performSearch();
      }
    };
    this.elements.filterDateFrom?.addEventListener("change", filterChangeHandler);
    this.elements.filterDateTo?.addEventListener("change", filterChangeHandler);
    this.elements.filterRole?.addEventListener("change", filterChangeHandler);
    this.elements.filterTags?.addEventListener("change", filterChangeHandler);

    // Clear filters
    this.elements.filterClearBtn?.addEventListener("click", () => {
      this._clearFilters();
      if (this.currentQuery) {
        this.currentQuery = "";
        this.performSearch();
      }
    });
  }

  handleSearchInput() {
    clearTimeout(this.searchTimeout);

    const query = this.elements.searchInput.value.trim();

    if (query.length === 0) {
      this._showHistory();
      this.hideSearchResults();
    } else {
      this._hideHistory();
      if (query.length >= 2) {
        this.searchTimeout = setTimeout(() => {
          this.performSearch();
        }, AppConfig.ui.searchDebounceDelay);
      }
    }
  }

  async performSearch() {
    const rawQuery = this.elements.searchInput.value.trim();
    if (!rawQuery) {
      this.hideSearchResults();
      return;
    }

    // Clean and validate search query
    const query = this.sanitizeSearchQuery(rawQuery);
    if (!query || query.length < 2) {
      Logger.debug(
        `Search query too short or invalid after sanitization: "${rawQuery}" -> "${query}"`
      );
      this.hideSearchResults();
      return;
    }

    // Avoid duplicate searches
    if (query === this.currentQuery) {
      return;
    }
    this.currentQuery = query;

    try {
      this.showLoadingState();

      Logger.debug(`Performing intelligent search with query: "${query}"`);
      const filters = Object.keys(this.activeFilters).length ? this.activeFilters : null;

      // Phase 1 — fast lexical-only pass (~200ms; skips the embedding API call).
      // Render immediately so the user isn't blocked on a cold embedding.
      const lexResponse = await Services.analytics.search(query, 200, null, filters, { semantic: false });
      if (query !== this.currentQuery) return; // a newer search superseded us
      const lexResults = lexResponse.results || [];
      this.allResults = lexResults;
      this.currentPage = 1;
      this.displaySearchResults(lexResults, query);

      // Short queries skip the embedding server-side anyway, so the hybrid pass
      // would return identical results — finalize here, no second request.
      if (query.length < 10) {
        this._saveToHistory(query);
        return;
      }

      // Signal that semantic refinement is still loading.
      this.elements.resultsCount.textContent += " · verfeinere…";

      // Phase 2 — full hybrid (lexical + semantic, RRF-ranked). Replaces phase 1.
      const response = await Services.analytics.search(query, 200, null, filters);
      if (query !== this.currentQuery) return; // stale
      const results = response.results || [];
      this.allResults = results;
      this._saveToHistory(query);
      this.displaySearchResults(results, query);

      Logger.debug(
        `Search completed: ${results.length} results for "${query}"`
      );
    } catch (error) {
      Logger.error("Search failed:", error);
      this.displaySearchError(error.message);
    }
  }

  showLoadingState() {
    this.showSearchResults();
    this.elements.resultsCount.textContent = "Suche...";
    this.elements.searchResultsList.innerHTML = `
      <div class="search-loading">
        <div class="loading-spinner"></div>
        <span>Durchsuche Inhalte...</span>
      </div>
    `;
  }

  displaySearchResults(results, query) {
    // Calculate pagination
    const totalResults = results.length;
    const totalPages = Math.ceil(totalResults / this.resultsPerPage);
    const startIndex = (this.currentPage - 1) * this.resultsPerPage;
    const endIndex = Math.min(startIndex + this.resultsPerPage, totalResults);
    const paginatedResults = results.slice(startIndex, endIndex);

    // Update results count with pagination info
    this.elements.resultsCount.textContent = `${totalResults} Ergebnisse für "${query}" (Seite ${this.currentPage}/${totalPages})`;

    if (results.length === 0) {
      this.elements.searchResultsList.innerHTML = `
        <div class="no-results">
          <div class="no-results-icon">🔍</div>
          <div class="no-results-text">Keine Ergebnisse gefunden</div>
          <div class="no-results-suggestion">Versuche andere Begriffe</div>
        </div>
      `;
      return;
    }

    // Render paginated results
    const resultsHTML = paginatedResults
      .map((result) => this.createSearchResultHTML(result, query))
      .join("");

    // Add pagination controls if needed
    const paginationHTML =
      totalPages > 1 ? this.createPaginationHTML(totalPages) : "";

    this.elements.searchResultsList.innerHTML = resultsHTML + paginationHTML;

    // Add click listeners to results
    this.setupResultClickListeners();

    // Add pagination click listeners
    if (totalPages > 1) {
      this.setupPaginationListeners();
    }
  }

  createSearchResultHTML(result, query) {
    const content = result.content || result.summary || "";
    const snippet = DomUtils.highlightSearchTerms(content, query);
    const score = Math.round((result.score || 0) * 100);
    const typeIcon = this.getResultTypeIcon(result.type || "message");

    // Auto-expand if search term is found in content
    const queryLower = query.toLowerCase();
    const contentLower = content.toLowerCase();
    const isMatch = contentLower.includes(queryLower);
    const expandedClass = isMatch ? "expanded" : "collapsed";

    // Escape JSON for HTML attribute to prevent quote-related parsing errors
    const escapedResultJson = JSON.stringify(result)
      .replace(/'/g, "&#39;") // Escape single quotes for HTML attribute
      .replace(/"/g, "&quot;"); // Escape double quotes for HTML attribute

    return `
      <div class="search-result-item ${expandedClass}" data-result-id="${
      result.id || ""
    }" data-result='${escapedResultJson}'>
        <div class="result-header">
          <span class="result-type">${typeIcon} ${
      result.type || "Nachricht"
    }</span>
          <span class="result-score">${score}% Match</span>
          <button class="result-expand-toggle" onclick="event.stopPropagation(); this.closest('.search-result-item').classList.toggle('expanded')">
            ${isMatch ? "▼ Collapse" : "▶ Expand"}
          </button>
        </div>
        <div class="result-content">${snippet}</div>
        <div class="result-meta">
          ${
            result.session_id
              ? `<span class="result-session">Session: ${result.session_id.substring(
                  0,
                  8
                )}</span>`
              : ""
          }
          ${
            result.created_at
              ? `<span class="result-date">${this.formatDate(
                  result.created_at
                )}</span>`
              : ""
          }
          ${
            result.tags && result.tags.length > 0
              ? `<span class="result-tags">${result.tags
                  .slice(0, 3)
                  .join(", ")}</span>`
              : ""
          }
        </div>
      </div>
    `;
  }

  getResultTypeIcon(type) {
    const icons = {
      message: "💬",
      insight: "💡",
      connection: "🔗",
      cluster: "📊",
      document: "📄",
    };
    return icons[type] || "📄";
  }

  formatDate(dateString) {
    return new Date(dateString).toLocaleDateString("de-DE", {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  }

  setupResultClickListeners() {
    this.elements.searchResultsList
      .querySelectorAll(".search-result-item")
      .forEach((item) => {
        item.addEventListener("click", () => {
          try {
            // Decode HTML entities before parsing JSON
            const escapedJson = item.dataset.result;
            const unescapedJson = escapedJson
              .replace(/&quot;/g, '"') // Unescape double quotes
              .replace(/&#39;/g, "'"); // Unescape single quotes

            const resultData = JSON.parse(unescapedJson);
            this.openSearchResult(resultData);
          } catch (error) {
            console.error(
              "🔧 DEBUG: Failed to parse search result data:",
              error.message
            );
            console.error("🔧 DEBUG: Raw dataset.result:", item.dataset.result);
            Logger.error("Failed to open search result:", error.message);
          }
        });
      });
  }

  createPaginationHTML(totalPages) {
    const maxPageButtons = 5;
    let startPage = Math.max(
      1,
      this.currentPage - Math.floor(maxPageButtons / 2)
    );
    let endPage = Math.min(totalPages, startPage + maxPageButtons - 1);

    // Adjust startPage if we're near the end
    if (endPage - startPage < maxPageButtons - 1) {
      startPage = Math.max(1, endPage - maxPageButtons + 1);
    }

    const pages = [];
    for (let i = startPage; i <= endPage; i++) {
      pages.push(i);
    }

    return `
      <div class="search-pagination">
        <button class="pagination-btn" data-page="1" ${
          this.currentPage === 1 ? "disabled" : ""
        }>
          ⟨⟨ First
        </button>
        <button class="pagination-btn" data-page="${this.currentPage - 1}" ${
      this.currentPage === 1 ? "disabled" : ""
    }>
          ⟨ Prev
        </button>
        ${pages
          .map(
            (page) => `
          <button class="pagination-btn ${
            page === this.currentPage ? "active" : ""
          }" data-page="${page}">
            ${page}
          </button>
        `
          )
          .join("")}
        <button class="pagination-btn" data-page="${this.currentPage + 1}" ${
      this.currentPage === totalPages ? "disabled" : ""
    }>
          Next ⟩
        </button>
        <button class="pagination-btn" data-page="${totalPages}" ${
      this.currentPage === totalPages ? "disabled" : ""
    }>
          Last ⟩⟩
        </button>
      </div>
    `;
  }

  setupPaginationListeners() {
    this.elements.searchResultsList
      .querySelectorAll(".pagination-btn")
      .forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const page = parseInt(btn.dataset.page);
          if (page && !btn.disabled) {
            this.currentPage = page;
            this.displaySearchResults(this.allResults, this.currentQuery);
          }
        });
      });
  }

  openSearchResult(result) {
    Logger.info("Opening search result:", result);

    // Debug logging
    console.log("🔍 Search result clicked:", result);
    console.log("🔗 Session ID:", result.session_id);
    console.log("💬 Message ID:", result.message_id);
    console.log("🎯 Conversation viewer available:", !!this.conversationViewer);

    // Hide search results
    this.hideSearchResults();

    // Always try to load full conversation if we have a session_id
    if (result.session_id) {
      console.log(
        "🚀 Loading full conversation for session:",
        result.session_id
      );
      this.loadFullConversation(result.session_id, result.message_id);
    } else {
      console.warn(
        "⚠️ No session_id in result, showing context message instead"
      );
      // Show result in current conversation context
      const contextMessage = {
        id: Date.now(),
        content: `🔍 Suchergebnis: "${
          result.content || result.summary || "Inhalt"
        }"`,
        role: "system",
        timestamp: new Date().toISOString(),
      };

      StateManager.addMessage(contextMessage);
    }
  }

  async loadFullConversation(sessionId, highlightMessageId = null) {
    try {
      Logger.info(`Loading full conversation: ${sessionId}`);

      console.log("🔧 Debugging loadFullConversation:");
      console.log("  📋 Session ID:", sessionId);
      console.log("  🎯 Highlight Message ID:", highlightMessageId);
      console.log("  🔍 Current Query:", this.currentQuery);
      console.log("  🖥️ Conversation Viewer:", this.conversationViewer);

      if (!this.conversationViewer) {
        throw new Error("ConversationViewer not initialized");
      }

      // Use the new conversation viewer
      await this.conversationViewer.loadConversation(sessionId, {
        highlightMessageId,
        searchTerms: this.currentQuery ? [this.currentQuery] : [],
      });

      Logger.success(`Opened conversation viewer for session: ${sessionId}`);
      console.log("✅ Conversation viewer should now be visible");
    } catch (error) {
      Logger.error("Failed to load full conversation:", error);
      console.error("❌ Conversation loading error:", error);

      // Show error in current interface as fallback
      const errorMessage = {
        id: Date.now(),
        content: `❌ Fehler beim Laden der Conversation: ${error.message}`,
        role: "error",
        timestamp: new Date().toISOString(),
      };
      StateManager.addMessage(errorMessage);
    }
  }

  displaySearchError(errorMessage = null) {
    this.elements.resultsCount.textContent = "0 Ergebnisse";

    // Determine user-friendly error message
    let userMessage = "Fehler beim Suchen";
    let suggestion = "Versuche es erneut";

    if (errorMessage) {
      if (
        errorMessage.includes("Failed to fetch") ||
        errorMessage.includes("CORS")
      ) {
        userMessage = "Verbindungsfehler";
        suggestion = "Prüfe deine Internetverbindung und versuche es erneut";
      } else if (errorMessage.includes("Network error")) {
        userMessage = "Netzwerkfehler";
        suggestion = "Warte einen Moment und versuche es erneut";
      } else if (errorMessage.includes("Invalid search query")) {
        userMessage = "Ungültige Suchanfrage";
        suggestion = "Verwende andere Suchbegriffe ohne Sonderzeichen";
      }
    }

    this.elements.searchResultsList.innerHTML = `
      <div class="search-error">
        <div class="error-icon">❌</div>
        <div class="error-text">${userMessage}</div>
        <div class="error-suggestion">${suggestion}</div>
        ${
          errorMessage
            ? `<div class="error-details" style="font-size: 0.75rem; color: var(--text-muted); margin-top: 0.5rem;">Technischer Fehler: ${errorMessage}</div>`
            : ""
        }
      </div>
    `;
  }

  showSearchResults() {
    DomUtils.show(this.elements.searchResults);
    StateManager.setState("ui.isSearchVisible", true);
  }

  hideSearchResults() {
    DomUtils.hide(this.elements.searchResults);
    this.elements.searchInput.value = "";
    this.currentQuery = "";
    StateManager.setState("ui.isSearchVisible", false);
  }

  // Public API
  focus() {
    this.elements.searchInput.focus();
  }

  clear() {
    this.elements.searchInput.value = "";
    this.hideSearchResults();
  }

  search(query) {
    this.elements.searchInput.value = query;
    this.performSearch();
  }

  // --- Filters ---

  _toggleFilters() {
    this.filtersVisible = !this.filtersVisible;
    if (this.elements.filterPanel) {
      this.elements.filterPanel.style.display = this.filtersVisible ? "block" : "none";
    }
    if (this.elements.filterToggle) {
      this.elements.filterToggle.classList.toggle("active", this.filtersVisible);
    }
  }

  _collectFilters() {
    const filters = {};
    const dateFrom = this.elements.filterDateFrom?.value;
    const dateTo = this.elements.filterDateTo?.value;
    const role = this.elements.filterRole?.value;
    const tags = this.elements.filterTags?.value?.trim();

    if (dateFrom) filters.date_from = dateFrom;
    if (dateTo) filters.date_to = dateTo;
    if (role) filters.role = role;
    if (tags) filters.tags = tags;

    this.activeFilters = filters;
    const hasFilters = Object.keys(filters).length > 0;

    if (this.elements.filterActiveIndicator) {
      this.elements.filterActiveIndicator.style.display = hasFilters ? "block" : "none";
    }
    if (this.elements.filterToggle) {
      this.elements.filterToggle.classList.toggle("has-active-filters", hasFilters);
    }
  }

  _clearFilters() {
    if (this.elements.filterDateFrom) this.elements.filterDateFrom.value = "";
    if (this.elements.filterDateTo) this.elements.filterDateTo.value = "";
    if (this.elements.filterRole) this.elements.filterRole.value = "";
    if (this.elements.filterTags) this.elements.filterTags.value = "";
    this.activeFilters = {};
    if (this.elements.filterActiveIndicator) {
      this.elements.filterActiveIndicator.style.display = "none";
    }
    if (this.elements.filterToggle) {
      this.elements.filterToggle.classList.remove("has-active-filters");
    }
  }

  // --- Search History ---

  _loadHistory() {
    try {
      return JSON.parse(localStorage.getItem("agentic_search_history") || "[]");
    } catch {
      return [];
    }
  }

  _saveToHistory(query) {
    const trimmed = query.trim();
    if (!trimmed) return;
    this.searchHistory = [trimmed, ...this.searchHistory.filter((q) => q !== trimmed)].slice(0, 10);
    try {
      localStorage.setItem("agentic_search_history", JSON.stringify(this.searchHistory));
    } catch {
      // storage full or unavailable
    }
  }

  _showHistory() {
    if (!this.elements.historyDropdown || this.searchHistory.length === 0) return;
    this.historyVisible = true;

    const items = this.searchHistory
      .map(
        (q, i) =>
          `<div class="search-history-item" data-index="${i}">${this.escapeHtml(q)}</div>`
      )
      .join("");

    this.elements.historyDropdown.innerHTML = `
      <div class="search-history-header">
        <span>Zuletzt gesucht</span>
        <button class="search-history-clear" id="clearSearchHistory">Löschen</button>
      </div>
      ${items}
    `;
    this.elements.historyDropdown.style.display = "block";

    // Click handlers
    this.elements.historyDropdown.querySelectorAll(".search-history-item").forEach((item) => {
      item.addEventListener("click", () => {
        const idx = parseInt(item.dataset.index, 10);
        const q = this.searchHistory[idx];
        this.elements.searchInput.value = q;
        this._hideHistory();
        this.performSearch();
      });
    });

    document.getElementById("clearSearchHistory")?.addEventListener("click", (e) => {
      e.stopPropagation();
      this.searchHistory = [];
      localStorage.removeItem("agentic_search_history");
      this._hideHistory();
    });
  }

  _hideHistory() {
    this.historyVisible = false;
    if (this.elements.historyDropdown) {
      this.elements.historyDropdown.style.display = "none";
    }
  }

  escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }

  // Cleanup
  /**
   * Sanitize search query to prevent URL encoding issues and invalid characters
   * @param {string} query - Raw search query
   * @returns {string} - Sanitized query safe for API calls
   */
  sanitizeSearchQuery(query) {
    if (!query || typeof query !== "string") {
      return "";
    }

    // Remove or replace problematic characters
    let sanitized = query
      // Remove standalone brackets that could be tokens
      .replace(/\[\s*\]/g, "")
      // Replace incomplete image tokens with searchable text
      .replace(/\[img\[\s*\]\s*\]/g, "image")
      .replace(/\[img\[([^\]]*)\]\]/g, "image $1")
      // Remove other problematic brackets
      .replace(/[\[\]]/g, "")
      // Replace multiple spaces with single space
      .replace(/\s+/g, " ")
      // Trim whitespace
      .trim();

    // Ensure minimum length
    if (sanitized.length < 2) {
      return "";
    }

    // Ensure maximum length (prevent overly long queries)
    if (sanitized.length > 100) {
      sanitized = sanitized.substring(0, 100).trim();
    }

    Logger.debug(`Sanitized search query: "${query}" -> "${sanitized}"`);
    return sanitized;
  }

  destroy() {
    if (this.searchTimeout) {
      clearTimeout(this.searchTimeout);
    }

    if (this.conversationViewer) {
      this.conversationViewer.destroy();
      this.conversationViewer = null;
    }

    // Remove viewer container
    const viewerContainer = document.getElementById(
      "conversationViewerContainer"
    );
    if (viewerContainer) {
      viewerContainer.remove();
    }

    this.isInitialized = false;
    Logger.info("Search panel destroyed");
  }
}
