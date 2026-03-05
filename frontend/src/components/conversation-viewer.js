import { DomUtils } from '../utils/dom-utils.js';
import Logger from '../utils/logger.js';
import StateManager from '../services/state-manager.js';
import Services from '../services/api-service.js';
import markdownRenderer from '../utils/markdownRenderer.js';
import TokenRenderer from '../utils/token-renderer.js';

/**
 * ConversationViewer - Midnight-UX two-column conversation display
 *
 * Architecture:
 * - Two-column responsive layout (Main Messages | Meta Rail)
 * - Virtualization for 200+ messages
 * - Keyboard navigation (j/k, Cmd+F, Cmd+K)
 * - Deep linking with #msg-{id}
 * - Midnight-UX design tokens only
 *
 * Design Tokens:
 * - Uses existing CSS variables from design-tokens.css
 * - No inline styles, no global CSS pollution
 * - Component-scoped styling only
 */
export class ConversationViewer {
  constructor(containerId, options = {}) {
    this.containerId = containerId;
    this.container = DomUtils.getElementById(containerId);

    if (!this.container) {
      throw new Error(`Conversation viewer container '${containerId}' not found`);
    }

    this.options = {
      showMetadata: true,
      enableExport: true,
      autoScroll: true,
      highlightSearchTerms: true,
      virtualizationThreshold: 200,
      rightRailWidth: 280,
      enableKeyboardShortcuts: true,
      ...options
    };

    this.elements = {};
    this.state = {
      isInitialized: false,
      currentConversation: null,
      filterState: {
        participants: [],
        tags: [],
        dateRange: null,
        searchQuery: ''
      },
      scrollPosition: 0,
      virtualizedMessages: [],
      visibleRange: { start: 0, end: 50 },
      searchMatches: [],
      currentMatchIndex: -1
    };
    this.searchTerms = [];
    this.keyboardShortcuts = new Map();

    this.init();
  }

  init() {
    this.createElements();
    this.setupEventListeners();
    if (this.options.enableKeyboardShortcuts) {
      this.setupKeyboardShortcuts();
    }
    this.state.isInitialized = true;

    Logger.info('Conversation viewer initialized (Midnight-UX)');
  }

  createElements() {
    this.container.innerHTML = `
      <div class="cv-midnight-layout" id="conversationViewer" role="main" aria-label="Conversation Viewer">
        <!-- Sticky Header -->
        <header class="cv-header" id="cvHeader">
          <div class="cv-header-content">
            <div class="cv-header-main">
              <h1 class="cv-title" id="cvTitle">Conversation</h1>
              <div class="cv-meta" id="cvMeta"></div>
            </div>
            <div class="cv-header-actions">
              <div class="cv-search-wrapper">
                <input
                  type="search"
                  class="cv-search-input"
                  id="cvSearchInput"
                  placeholder="Suche (⌘K)"
                  aria-label="Conversation durchsuchen"
                  aria-describedby="cvSearchCount"
                  role="searchbox"
                />
                <span class="cv-search-count" id="cvSearchCount" role="status" aria-live="polite"></span>
              </div>
              <button class="cv-btn-action" id="cvBtnExport" title="Exportieren" aria-label="Conversation exportieren">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
                  <path d="M19 9h-4V3H9v6H5l7 7 7-7zM5 18v2h14v-2H5z"/>
                </svg>
              </button>
              <button class="cv-btn-action" id="cvBtnShare" title="Teilen" aria-label="Conversation teilen">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
                  <path d="M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92s2.92-1.31 2.92-2.92-1.31-2.92-2.92-2.92z"/>
                </svg>
              </button>
              <button class="cv-btn-action cv-btn-close" id="cvBtnClose" title="Schließen (Esc)" aria-label="Viewer schließen">
                <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
                  <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
                </svg>
              </button>
            </div>
          </div>
          <div class="cv-filter-bar" id="cvFilterBar" style="display: none;">
            <!-- Filter controls populated dynamically -->
          </div>
        </header>

        <!-- Two-column layout: Messages + Right Rail -->
        <div class="cv-main-grid">
          <!-- Main Pane: Messages (fluid, virtualized) -->
          <main class="cv-main-pane" id="cvMainPane" role="region" aria-label="Messages">
            <div class="cv-messages-viewport" id="cvMessagesViewport">
              <div class="cv-messages-container" id="cvMessagesContainer">
                <!-- Messages rendered here (virtualized if > 200) -->
              </div>
            </div>
            <div class="cv-load-more" id="cvLoadMore" style="display: none;">
              <button class="cv-btn-load-more" id="cvBtnLoadMore">Weitere Nachrichten laden</button>
            </div>
          </main>

          <!-- Right Rail: Meta/Tags/Actions (collapsible) -->
          <aside class="cv-right-rail" id="cvRightRail" aria-label="Message Details">
            <div class="cv-rail-header">
              <h2 class="cv-rail-title">Details</h2>
              <button class="cv-rail-toggle" id="cvRightRailToggle" aria-label="Toggle details panel">
                <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                  <path d="M8.59 16.59L10 18l6-6-6-6-1.41 1.41L13.17 12z"/>
                </svg>
              </button>
            </div>
            <div class="cv-rail-content" id="cvRightRailContent">
              <!-- Meta data, tags, stats populated here -->
            </div>
          </aside>
        </div>

        <!-- Footer (optional) -->
        <footer class="cv-footer" id="cvFooter">
          <div class="cv-footer-content">
            <button class="cv-btn-secondary" id="cvBtnBack">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                <path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.42-1.41L7.83 13H20v-2z"/>
              </svg>
              Zurück
            </button>
            <div class="cv-footer-meta" id="cvFooterMeta"></div>
            <button class="cv-btn-primary" id="cvBtnContinue">
              Hier fortsetzen
              <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor">
                <path d="M8 5v14l11-7z"/>
              </svg>
            </button>
          </div>
        </footer>
      </div>
    `;

    // Cache element references (Two-column layout)
    this.elements = {
      viewer: DomUtils.getElementById('conversationViewer'),
      header: DomUtils.getElementById('cvHeader'),
      title: DomUtils.getElementById('cvTitle'),
      meta: DomUtils.getElementById('cvMeta'),
      searchInput: DomUtils.getElementById('cvSearchInput'),
      searchCount: DomUtils.getElementById('cvSearchCount'),
      filterBar: DomUtils.getElementById('cvFilterBar'),

      mainPane: DomUtils.getElementById('cvMainPane'),
      messagesViewport: DomUtils.getElementById('cvMessagesViewport'),
      messagesContainer: DomUtils.getElementById('cvMessagesContainer'),
      loadMore: DomUtils.getElementById('cvLoadMore'),
      btnLoadMore: DomUtils.getElementById('cvBtnLoadMore'),

      rightRail: DomUtils.getElementById('cvRightRail'),
      rightRailToggle: DomUtils.getElementById('cvRightRailToggle'),
      rightRailContent: DomUtils.getElementById('cvRightRailContent'),

      footer: DomUtils.getElementById('cvFooter'),
      footerMeta: DomUtils.getElementById('cvFooterMeta'),

      // Action buttons
      btnExport: DomUtils.getElementById('cvBtnExport'),
      btnShare: DomUtils.getElementById('cvBtnShare'),
      btnClose: DomUtils.getElementById('cvBtnClose'),
      btnBack: DomUtils.getElementById('cvBtnBack'),
      btnContinue: DomUtils.getElementById('cvBtnContinue')
    };
  }

  setupEventListeners() {
    // Header actions
    this.elements.btnExport.addEventListener('click', () => this.exportConversation());
    this.elements.btnShare.addEventListener('click', () => this.shareConversation());
    this.elements.btnClose.addEventListener('click', () => this.hide());

    // Right rail toggle (responsive collapse)
    this.elements.rightRailToggle.addEventListener('click', () => this.toggleRightRail());

    // Search with debounce
    let searchTimeout;
    this.elements.searchInput.addEventListener('input', (e) => {
      clearTimeout(searchTimeout);
      searchTimeout = setTimeout(() => {
        this.handleSearch(e.target.value);
      }, 200);
    });

    // Footer actions
    this.elements.btnBack.addEventListener('click', () => this.backToSearch());
    this.elements.btnContinue.addEventListener('click', () => this.continueFromHere());

    // Load more (for virtualization)
    this.elements.btnLoadMore.addEventListener('click', () => this.loadMoreMessages());

    // Viewport scroll (for virtualization)
    this.elements.messagesViewport.addEventListener('scroll', () => {
      this.handleScroll();
    });

    // Deep link handling (URL hash)
    window.addEventListener('hashchange', () => {
      this.handleDeepLink();
    });
  }

  setupKeyboardShortcuts() {
    // Global keyboard handler
    this._keydownHandler = (e) => {
      if (!this.isVisible()) return;

      // Escape: Close viewer or clear search
      if (e.key === 'Escape') {
        if (this.state.filterState.searchQuery) {
          this.elements.searchInput.value = '';
          this.handleSearch('');
        } else {
          this.hide();
        }
        return;
      }

      // Cmd/Ctrl + K: Focus search
      if (e.key === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        this.focusSearch();
        return;
      }

      // Cmd/Ctrl + F: Focus search
      if (e.key === 'f' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        this.focusSearch();
        return;
      }

      // Enter: Next search result (Shift+Enter: Previous)
      if (e.key === 'Enter' && this.state.searchMatches.length > 0) {
        e.preventDefault();
        if (e.shiftKey) {
          this.navigateToMatch('prev');
        } else {
          this.navigateToMatch('next');
        }
        return;
      }

      // j/k navigation (when search not focused)
      if (document.activeElement !== this.elements.searchInput) {
        if (e.key === 'j') {
          this.navigateMessages('next');
        } else if (e.key === 'k') {
          this.navigateMessages('prev');
        }
      }
    };

    document.addEventListener('keydown', this._keydownHandler);
  }

  // Rail toggle method
  toggleRightRail() {
    this.elements.rightRail.classList.toggle('cv-rail-collapsed');
    Logger.debug('Right rail toggled');
  }

  // Normalization utility for search (case-insensitive + diacritic-tolerant)
  normalizeForSearch(text) {
    if (!text) return '';
    // NFKD decomposition separates base characters from diacritics
    let normalized = text.normalize('NFKD')
      .replace(/\p{Diacritic}/gu, '')  // Remove diacritics
      .replace(/ß/g, 'ss');            // German ß normalization
    // Use German locale for proper lowercasing
    return normalized.toLocaleLowerCase('de');
  }

  // Extract plain text from message card content element
  extractPlainText(contentEl) {
    if (!contentEl) return '';
    return contentEl.textContent || '';
  }

  // Search handler with debounce
  handleSearch(query) {
    this.state.filterState.searchQuery = query;

    if (!query) {
      this.clearSearchHighlights();
      this.elements.searchCount.textContent = '';
      this.state.searchMatches = [];
      this.state.currentMatchIndex = -1;
      return;
    }

    // First, clear previous highlights
    this.clearSearchHighlights();

    // Normalize query for case-insensitive + diacritic-tolerant search
    const normalizedQuery = this.normalizeForSearch(query.trim());
    this.searchTerms = [query.trim()]; // Store original for highlight preservation

    const messageCards = Array.from(this.elements.messagesContainer.querySelectorAll('.cv-message-card'));
    this.state.searchMatches = [];

    messageCards.forEach((card, cardIndex) => {
      const contentEl = card.querySelector('.cv-message-content');
      if (!contentEl) return;

      // Store original HTML for restoration
      if (!card.dataset.originalContent) {
        card.dataset.originalContent = contentEl.innerHTML;
      }

      // Get full text content (not fragmented)
      const rawText = this.extractPlainText(contentEl);
      const normalizedText = this.normalizeForSearch(rawText);

      // Check if normalized search query exists in normalized text
      if (normalizedText.includes(normalizedQuery)) {
        // Mark card as match
        card.classList.add('cv-search-match');

        // Store match reference
        this.state.searchMatches.push({
          card,
          contentEl,
          index: cardIndex,
          rawText,
          normalizedText
        });

        // Highlight all occurrences in the content (Unicode-safe)
        this.highlightTextInElement(contentEl, normalizedQuery, rawText, normalizedText);
      } else {
        card.classList.remove('cv-search-match');
      }
    });

    // Update counter and navigate to first match
    const matchCount = this.state.searchMatches.length;
    if (matchCount > 0) {
      this.state.currentMatchIndex = 0;
      this.elements.searchCount.textContent = `1 / ${matchCount}`;
      this.scrollToCurrentMatch();
    } else {
      this.elements.searchCount.textContent = 'Keine Treffer';
      this.state.currentMatchIndex = -1;
    }

    Logger.debug(`Search: "${query}" - ${matchCount} matches`);
  }

  // Navigate between search matches
  navigateToMatch(direction) {
    if (this.state.searchMatches.length === 0) return;

    if (direction === 'next') {
      this.state.currentMatchIndex = (this.state.currentMatchIndex + 1) % this.state.searchMatches.length;
    } else {
      this.state.currentMatchIndex = this.state.currentMatchIndex - 1;
      if (this.state.currentMatchIndex < 0) {
        this.state.currentMatchIndex = this.state.searchMatches.length - 1;
      }
    }

    this.elements.searchCount.textContent = `${this.state.currentMatchIndex + 1} / ${this.state.searchMatches.length}`;
    this.scrollToCurrentMatch();
  }

  // Scroll to current match
  scrollToCurrentMatch() {
    if (this.state.currentMatchIndex < 0 || this.state.currentMatchIndex >= this.state.searchMatches.length) return;

    const match = this.state.searchMatches[this.state.currentMatchIndex];

    // Remove previous focus
    this.state.searchMatches.forEach(m => m.card.classList.remove('cv-message-focused'));

    // Add focus to current match
    match.card.classList.add('cv-message-focused');

    // Scroll into view
    match.card.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  // Focus search input
  focusSearch() {
    this.elements.searchInput.focus();
    this.elements.searchInput.select();
  }

  // Highlight text in element (Unicode-safe, diacritic-tolerant)
  highlightTextInElement(element, normalizedQuery, rawText, normalizedText) {
    const walker = document.createTreeWalker(
      element,
      NodeFilter.SHOW_TEXT,
      {
        acceptNode: (node) => {
          // Skip if parent is already a highlight mark
          if (node.parentElement?.classList.contains('cv-search-highlight')) {
            return NodeFilter.FILTER_REJECT;
          }
          // Skip code blocks and pre elements to avoid breaking syntax highlighting
          const parent = node.parentElement;
          if (parent?.tagName === 'CODE' || parent?.tagName === 'PRE') {
            return NodeFilter.FILTER_SKIP;
          }
          return NodeFilter.FILTER_ACCEPT;
        }
      }
    );

    const nodesToReplace = [];
    let node;

    while (node = walker.nextNode()) {
      const text = node.textContent;
      const normalizedNodeText = this.normalizeForSearch(text);

      if (normalizedNodeText.includes(normalizedQuery)) {
        nodesToReplace.push({ node, text, normalizedNodeText });
      }
    }

    // Replace text nodes with highlighted versions (Unicode-safe)
    nodesToReplace.forEach(({ node, text, normalizedNodeText }) => {
      const fragment = document.createDocumentFragment();

      // Find all match positions in the normalized text
      let lastIndex = 0;
      let normalizedIndex = normalizedNodeText.indexOf(normalizedQuery);

      while (normalizedIndex !== -1) {
        // Map normalized index to original text position (Unicode-safe)
        const actualStartIndex = this.mapNormalizedIndexToOriginal(
          text,
          normalizedNodeText,
          normalizedIndex
        );
        const actualEndIndex = this.mapNormalizedIndexToOriginal(
          text,
          normalizedNodeText,
          normalizedIndex + normalizedQuery.length
        );

        // Add text before match
        if (actualStartIndex > lastIndex) {
          fragment.appendChild(document.createTextNode(text.substring(lastIndex, actualStartIndex)));
        }

        // Add highlighted match with original text (preserves diacritics)
        const mark = document.createElement('mark');
        mark.className = 'cv-search-highlight cv-hit';
        mark.textContent = text.substring(actualStartIndex, actualEndIndex);
        fragment.appendChild(mark);

        lastIndex = actualEndIndex;
        normalizedIndex = normalizedNodeText.indexOf(normalizedQuery, normalizedIndex + normalizedQuery.length);
      }

      // Add remaining text
      if (lastIndex < text.length) {
        fragment.appendChild(document.createTextNode(text.substring(lastIndex)));
      }

      node.parentNode.replaceChild(fragment, node);
    });
  }

  // Map normalized string index to original text index (Unicode-safe)
  mapNormalizedIndexToOriginal(originalText, normalizedText, normalizedIndex) {
    // Build normalized version character by character to track positions
    let originalIndex = 0;
    let currentNormalizedPos = 0;

    // Convert to arrays for proper Unicode handling
    const originalChars = Array.from(originalText);

    for (let i = 0; i < originalChars.length; i++) {
      if (currentNormalizedPos >= normalizedIndex) {
        return originalIndex;
      }

      const char = originalChars[i];
      const normalizedChar = this.normalizeForSearch(char);

      currentNormalizedPos += normalizedChar.length;
      originalIndex += char.length;
    }

    return originalIndex;
  }

  clearSearchHighlights() {
    if (!this.elements.messagesContainer) return;

    const messageCards = this.elements.messagesContainer.querySelectorAll('.cv-message-card');

    messageCards.forEach(card => {
      // Remove classes
      card.classList.remove('cv-search-match', 'cv-message-focused');

      // Restore original content if it was saved
      const contentEl = card.querySelector('.cv-message-content');
      if (contentEl && card.dataset.originalContent) {
        contentEl.innerHTML = card.dataset.originalContent;
        delete card.dataset.originalContent;
      } else if (contentEl) {
        // Fallback: manually remove highlights
        const highlights = contentEl.querySelectorAll('.cv-search-highlight');
        highlights.forEach(mark => {
          const text = document.createTextNode(mark.textContent);
          mark.parentNode.replaceChild(text, mark);
        });
      }
    });

    // Clear state
    this.searchTerms = [];
    this.state.searchMatches = [];
    this.state.currentMatchIndex = -1;
  }

  escapeRegex(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  // Keyboard navigation between messages
  navigateMessages(direction) {
    const messages = Array.from(this.elements.messagesContainer.querySelectorAll('.cv-message-card'));
    const currentIndex = messages.findIndex(msg => msg.classList.contains('cv-message-focused'));

    let nextIndex;
    if (direction === 'next') {
      nextIndex = currentIndex < messages.length - 1 ? currentIndex + 1 : currentIndex;
    } else {
      nextIndex = currentIndex > 0 ? currentIndex - 1 : 0;
    }

    if (messages[nextIndex]) {
      messages.forEach(msg => msg.classList.remove('cv-message-focused'));
      messages[nextIndex].classList.add('cv-message-focused');
      messages[nextIndex].scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  // Keyboard navigation between threads
  navigateThreads(direction) {
    // Implementation for thread navigation
    Logger.debug(`Navigate threads: ${direction}`);
  }

  // Scroll handler for virtualization
  handleScroll() {
    const viewport = this.elements.messagesViewport;
    this.state.scrollPosition = viewport.scrollTop;

    // Check if virtualization is active
    if (this.state.currentConversation &&
        this.state.currentConversation.messages.length > this.options.virtualizationThreshold) {
      this.updateVirtualizedView();
    }

    // Save scroll position for restoration
    this.saveScrollPosition();
  }

  // Deep link handler (#msg-{id})
  handleDeepLink() {
    const hash = window.location.hash;
    if (hash.startsWith('#msg-')) {
      const messageId = hash.substring(5);
      this.scrollToMessage(messageId);
    }
  }

  scrollToMessage(messageId) {
    const messageEl = this.elements.messagesContainer.querySelector(`[data-message-id="${messageId}"]`);
    if (messageEl) {
      messageEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      messageEl.classList.add('cv-message-highlighted');
      setTimeout(() => {
        messageEl.classList.remove('cv-message-highlighted');
      }, 2000);
      Logger.debug(`Scrolled to message: ${messageId}`);
    }
  }

  // Save/restore scroll position
  saveScrollPosition() {
    if (this.state.currentConversation) {
      sessionStorage.setItem(
        `cv-scroll-${this.state.currentConversation.sessionId}`,
        this.state.scrollPosition
      );
    }
  }

  restoreScrollPosition() {
    if (this.state.currentConversation) {
      const savedPosition = sessionStorage.getItem(
        `cv-scroll-${this.state.currentConversation.sessionId}`
      );
      if (savedPosition) {
        this.elements.messagesViewport.scrollTop = parseInt(savedPosition, 10);
      }
    }
  }

  // Virtualization methods (placeholder for future implementation)
  updateVirtualizedView() {
    // TODO: Implement virtual scrolling for large message lists
    // For now, we render all messages (optimization for 200+ messages deferred)
    Logger.debug('Virtualization not yet implemented - rendering all messages');
  }

  loadMoreMessages() {
    // TODO: Implement pagination/lazy loading
    // For now, all messages are loaded at once
    Logger.debug('Load more messages - not yet implemented');
    DomUtils.hide(this.elements.loadMore);
  }

  async loadConversation(sessionId, options = {}) {
    try {
      Logger.info(`Loading conversation: ${sessionId}`);

      // Clear previous conversation data
      this.state.currentConversation = null;
      this.searchTerms = [];

      this.showLoadingState();
      this.show();

      const response = await Services.messages.getConversation(sessionId);

      if (!response.messages || response.messages.length === 0) {
        this.showEmptyState();
        return;
      }

      this.state.currentConversation = {
        sessionId,
        messages: response.messages,
        meta: response.meta || {},
        highlightMessageId: options.highlightMessageId || null
      };

      this.searchTerms = options.searchTerms || [];

      // Render all three columns
      this.renderConversation();

      // Handle deep link if present
      if (options.highlightMessageId || window.location.hash) {
        setTimeout(() => this.handleDeepLink(), 100);
      } else {
        this.restoreScrollPosition();
      }

      Logger.success(`Loaded conversation: ${response.messages.length} messages`);

    } catch (error) {
      Logger.error('Failed to load conversation:', error);
      this.showErrorState(error.message);
    }
  }

  renderConversation() {
    if (!this.state.currentConversation) return;

    const { sessionId, messages, meta, highlightMessageId } = this.state.currentConversation;

    // Render header
    this.renderHeader(sessionId, messages, meta);

    // Render main pane (messages)
    this.renderMessages(messages, highlightMessageId);

    // Render right rail (meta data, tags, stats)
    this.renderMetaRail(messages, meta);

    // Render footer
    this.renderFooter(messages);
  }

  renderHeader(sessionId, messages, meta) {
    this.elements.title.textContent = meta.title || `Conversation ${sessionId.substring(0, 8)}`;
    this.elements.meta.innerHTML = `
      <span class="cv-meta-item">
        <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor">
          <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15l-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z"/>
        </svg>
        ${messages.length} Nachrichten
      </span>
      ${meta.created_at ? `
      <span class="cv-meta-item">
        <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor">
          <path d="M11.99 2C6.47 2 2 6.48 2 12s4.47 10 9.99 10C17.52 22 22 17.52 22 12S17.52 2 11.99 2zM12 20c-4.42 0-8-3.58-8-8s3.58-8 8-8 8 3.58 8 8-3.58 8-8 8zm.5-13H11v6l5.25 3.15.75-1.23-4.5-2.67z"/>
        </svg>
        ${this.formatDate(meta.created_at)}
      </span>` : ''}
    `;
  }

  // renderThreadList removed - left rail no longer exists

  renderMetaRail(messages, meta) {
    const stats = this.computeStats(messages);
    const tags = this.extractAllTags(messages);

    this.elements.rightRailContent.innerHTML = `
      <div class="cv-meta-section">
        <h3 class="cv-meta-section-title">Statistiken</h3>
        <div class="cv-stats-grid">
          <div class="cv-stat-card">
            <div class="cv-stat-icon">👤</div>
            <div class="cv-stat-value">${stats.userMessages}</div>
            <div class="cv-stat-label">Nutzer</div>
          </div>
          <div class="cv-stat-card">
            <div class="cv-stat-icon">🤖</div>
            <div class="cv-stat-value">${stats.aiMessages}</div>
            <div class="cv-stat-label">KI</div>
          </div>
          <div class="cv-stat-card">
            <div class="cv-stat-icon">🏷️</div>
            <div class="cv-stat-value">${tags.length}</div>
            <div class="cv-stat-label">Tags</div>
          </div>
          <div class="cv-stat-card">
            <div class="cv-stat-icon">🔗</div>
            <div class="cv-stat-value">${messages.length}</div>
            <div class="cv-stat-label">Gesamt</div>
          </div>
        </div>
      </div>

      ${tags.length > 0 ? `
      <div class="cv-meta-section">
        <h3 class="cv-meta-section-title">Tags</h3>
        <div class="cv-tag-cloud">
          ${tags.map(tag => `<span class="cv-tag">${tag}</span>`).join('')}
        </div>
      </div>` : ''}

      ${meta.model ? `
      <div class="cv-meta-section">
        <h3 class="cv-meta-section-title">Modell</h3>
        <div class="cv-model-badge">${meta.model}</div>
      </div>` : ''}
    `;
  }

  renderFooter(messages) {
    const tokenCount = messages.reduce((sum, msg) => sum + (msg.tokens || msg.content.length / 4), 0);

    this.elements.footerMeta.innerHTML = `
      <span class="cv-footer-meta-item">
        ~${Math.round(tokenCount)} Tokens
      </span>
      <span class="cv-footer-meta-item">
        ${messages.length} Nachrichten
      </span>
    `;
  }

  computeStats(messages) {
    return {
      userMessages: messages.filter(msg => msg.role === 'user').length,
      aiMessages: messages.filter(msg => msg.role === 'assistant').length,
      systemMessages: messages.filter(msg => msg.role === 'system').length
    };
  }

  extractAllTags(messages) {
    const tagSet = new Set();
    messages.forEach(msg => {
      if (msg.classification && msg.classification.tags) {
        msg.classification.tags.forEach(tag => tagSet.add(tag));
      }
    });
    return Array.from(tagSet);
  }

  renderMessages(messages, highlightMessageId = null) {
    // Clear container first
    this.elements.messagesContainer.innerHTML = '';

    // Create document fragment for better performance
    const fragment = document.createDocumentFragment();

    messages.forEach(message => {
      const isHighlighted = message.id === highlightMessageId;
      const messageEl = this.createMessageElement(message, isHighlighted);
      fragment.appendChild(messageEl);
    });

    this.elements.messagesContainer.appendChild(fragment);

    // Add copy buttons to code blocks
    this.addCopyButtons();
  }

  createMessageElement(message, isHighlighted = false) {
    const timestamp = this.formatTimestamp(message.created_at);
    const isEdited = message.updated_at && message.updated_at !== message.created_at;
    const editedTimestamp = isEdited ? this.formatTimestamp(message.updated_at) : null;
    const avatarIcon = message.role === 'user' ? '👤' : message.role === 'assistant' ? '🤖' : '📄';

    // Create main message wrapper with proper class handling
    const messageWrapper = DomUtils.createElement('div', {
      class: DomUtils.cx('cv-message-card', `cv-role-${message.role}`, isHighlighted && 'cv-message-highlighted'),
      'data-message-id': message.id
    });

    // Create message header
    const messageHeader = DomUtils.createElement('div', { class: 'cv-message-header' });
    messageHeader.innerHTML = `
      <div class="cv-message-avatar">${avatarIcon}</div>
      <div class="cv-message-info">
        <span class="cv-message-role">${this.getRoleDisplayName(message.role)}</span>
        <span class="cv-message-timestamp">${timestamp}</span>
        ${isEdited ? `<span class="cv-message-edited" title="bearbeitet am ${editedTimestamp}">bearbeitet</span>` : ''}
      </div>
    `;

    // Create message content container with markdown styling
    const messageContentContainer = DomUtils.createElement('div', { class: 'cv-message-content' });

    // Process message content with token rendering and other enhancements
    let processedContent = message.content;

    // Apply search term highlighting first (before token rendering)
    if (this.searchTerms.length > 0 && this.options.highlightSearchTerms) {
      this.searchTerms.forEach(term => {
        processedContent = DomUtils.highlightSearchTerms(processedContent, term);
      });
    }

    // Check if content has image tokens
    if (TokenRenderer.hasImageTokens(processedContent)) {
      // Use token renderer for content with image tokens
      Logger.debug(`Rendering message with image tokens: ${message.id}`);

      // For assistant messages, we need to handle markdown AND tokens
      if (message.role === 'assistant') {
        // First render markdown, then handle tokens in the result
        const markdownHTML = markdownRenderer.render(processedContent);

        // Create a temporary container to work with the HTML
        const tempDiv = document.createElement('div');
        tempDiv.innerHTML = markdownHTML;

        // Process text nodes for tokens
        this.processTextNodesForTokens(tempDiv);

        // Add the processed content
        while (tempDiv.firstChild) {
          messageContentContainer.appendChild(tempDiv.firstChild);
        }
      } else {
        // For user messages, render tokens directly
        TokenRenderer.renderToElement(processedContent, messageContentContainer, {
          imageKind: 'fit_1024',
          imageClass: 'message-image',
          preserveWhitespace: true
        });
      }
    } else {
      // No image tokens - use standard rendering
      if (message.role === 'assistant') {
        // Render markdown and set as innerHTML (this ensures proper HTML parsing)
        const markdownHTML = markdownRenderer.render(processedContent);
        messageContentContainer.innerHTML = markdownHTML;
      } else {
        // Format plain text for user messages
        const formattedText = DomUtils.formatText(processedContent);
        messageContentContainer.innerHTML = formattedText;
      }
    }

    // Create classification section
    const classificationElement = this.createClassificationElement(message.classification);

    // Create message actions
    const messageActions = DomUtils.createElement('div', { class: 'cv-message-actions' });
    messageActions.innerHTML = `
      <button class="cv-message-action-btn" title="Nachricht kopieren">
        <svg viewBox="0 0 24 24" width="14" height="14">
          <path d="M16 1H4c-1.1 0-2 .9-2 2v14h2V3h12V1zm3 4H8c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h11c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm0 16H8V7h11v14z"/>
        </svg>
      </button>
      <button class="cv-message-action-btn" title="Ähnliches suchen">
        <svg viewBox="0 0 24 24" width="14" height="14">
          <path d="M15.5 14h-.79l-.28-.27C15.41 12.59 16 11.11 16 9.5 16 5.91 13.09 3 9.5 3S3 5.91 3 9.5 5.91 16 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/>
        </svg>
      </button>
    `;

    // Add event listeners for actions
    const copyBtn = messageActions.querySelector('.cv-message-action-btn:first-child');
    const searchBtn = messageActions.querySelector('.cv-message-action-btn:last-child');

    copyBtn.addEventListener('click', () => {
      navigator.clipboard.writeText(message.content).then(() => {
        const originalIcon = copyBtn.innerHTML;
        copyBtn.innerHTML = '✅';
        setTimeout(() => {
          copyBtn.innerHTML = originalIcon;
        }, 1000);
      });
    });

    searchBtn.addEventListener('click', () => {
      if (window.agenticApp?.search) {
        window.agenticApp.search(message.content.substring(0, 50));
      }
    });

    // Assemble the complete message element
    messageWrapper.appendChild(messageHeader);
    messageWrapper.appendChild(messageContentContainer);
    if (classificationElement) {
      messageWrapper.appendChild(classificationElement);
    }

    // Add "Show More" functionality for long messages (> 1000 chars)
    if (message.content.length > 1000) {
      const showMoreBtn = DomUtils.createElement('button', { class: 'cv-show-more-btn' });
      showMoreBtn.textContent = 'Mehr anzeigen';
      showMoreBtn.setAttribute('aria-expanded', 'false');

      // Initially truncate content
      messageContentContainer.classList.add('cv-message-truncated');

      showMoreBtn.addEventListener('click', () => {
        const isExpanded = messageContentContainer.classList.toggle('cv-message-truncated');
        showMoreBtn.textContent = isExpanded ? 'Mehr anzeigen' : 'Weniger anzeigen';
        showMoreBtn.setAttribute('aria-expanded', !isExpanded);
      });

      messageWrapper.appendChild(showMoreBtn);
    }

    messageWrapper.appendChild(messageActions);

    return messageWrapper;
  }

  createClassificationElement(classification) {
    if (!classification || !this.options.showMetadata) return null;

    const { intent, confidence, summary, tags } = classification;

    const classificationDiv = DomUtils.createElement('div', { class: 'cv-message-classification' });

    if (intent) {
      const intentDiv = DomUtils.createElement('div', { class: 'cv-classification-intent' });
      intentDiv.innerHTML = `
        <span class="cv-intent-label">Intent:</span>
        <span class="cv-intent-value">${intent}</span>
        ${confidence ? `<span class="cv-confidence-score">${Math.round(confidence)}%</span>` : ''}
      `;
      classificationDiv.appendChild(intentDiv);
    }

    if (summary) {
      const summaryDiv = DomUtils.createElement('div', { class: 'cv-classification-summary' });
      summaryDiv.innerHTML = `
        <span class="cv-summary-label">Zusammenfassung:</span>
        <span class="cv-summary-value">${summary}</span>
      `;
      classificationDiv.appendChild(summaryDiv);
    }

    if (tags && tags.length > 0) {
      const tagsDiv = DomUtils.createElement('div', { class: 'cv-classification-tags' });
      tags.forEach(tag => {
        const tagSpan = DomUtils.createElement('span', { class: 'cv-tag' });
        tagSpan.textContent = tag;
        tagsDiv.appendChild(tagSpan);
      });
      classificationDiv.appendChild(tagsDiv);
    }

    return classificationDiv.children.length > 0 ? classificationDiv : null;
  }

  /**
   * Process text nodes within an element to handle image tokens
   * This is used when markdown has already been rendered but we need to handle tokens
   * @param {HTMLElement} element - Element to process
   */
  processTextNodesForTokens(element) {
    const walker = document.createTreeWalker(
      element,
      NodeFilter.SHOW_TEXT,
      null,
      false
    );

    const textNodes = [];
    let node;
    while (node = walker.nextNode()) {
      textNodes.push(node);
    }

    textNodes.forEach(textNode => {
      const content = textNode.textContent;
      if (TokenRenderer.hasImageTokens(content)) {
        // Create a fragment with token-rendered content
        const fragment = TokenRenderer.renderWithMediaTokens(content, {
          imageKind: 'fit_1024',
          imageClass: 'message-image'
        });

        // Replace the text node with the fragment
        const parent = textNode.parentNode;
        parent.insertBefore(fragment, textNode);
        parent.removeChild(textNode);
      }
    });
  }

  getRoleDisplayName(role) {
    const roleNames = {
      user: 'Du',
      assistant: 'KI Assistent',
      system: 'System'
    };
    return roleNames[role] || role;
  }

  formatTimestamp(dateString) {
    if (!dateString) return '';
    return new Date(dateString).toLocaleString('de-DE', {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  }

  formatDate(dateString) {
    if (!dateString) return '';
    return new Date(dateString).toLocaleDateString('de-DE', {
      year: 'numeric',
      month: 'long',
      day: 'numeric'
    });
  }

  updatePagination(totalPages) {
    if (totalPages <= 1) {
      this.elements.pagination.style.display = 'none';
      return;
    }

    this.elements.pagination.style.display = 'flex';
    this.elements.pageInfo.textContent = `Seite ${this.currentPage} von ${totalPages}`;
    this.elements.btnPrevPage.disabled = this.currentPage <= 1;
    this.elements.btnNextPage.disabled = this.currentPage >= totalPages;
  }

  goToPage(page) {
    if (!this.currentConversation) return;
    
    const totalPages = Math.ceil(this.currentConversation.messages.length / this.options.maxMessagesPerPage);
    if (page < 1 || page > totalPages) return;
    
    this.currentPage = page;
    this.renderConversation();
  }

  addCopyButtons() {
    // Add copy functionality to code blocks
    this.elements.messagesContainer.querySelectorAll('pre code').forEach(codeBlock => {
      const copyBtn = DomUtils.createElement('button', 'copy-code-btn', '📋');
      copyBtn.onclick = () => {
        navigator.clipboard.writeText(codeBlock.textContent);
        copyBtn.textContent = '✅';
        setTimeout(() => copyBtn.textContent = '📋', 1000);
      };
      codeBlock.parentElement.style.position = 'relative';
      codeBlock.parentElement.appendChild(copyBtn);
    });
  }

  async exportConversation() {
    if (!this.currentConversation) return;

    try {
      const response = await Services.messages.extractKnowledge(
        this.currentConversation.sessionId,
        'markdown'
      );

      if (response.knowledge_document) {
        const blob = new Blob([response.knowledge_document], { type: 'text/markdown' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `conversation_${this.currentConversation.sessionId.substring(0, 8)}.md`;
        a.click();
        URL.revokeObjectURL(url);

        Logger.success('Conversation exported');
      }
    } catch (error) {
      Logger.error('Export failed:', error);
    }
  }

  async shareConversation() {
    if (!this.currentConversation) return;

    const shareUrl = `${window.location.origin}/conversation/${this.currentConversation.sessionId}`;
    
    if (navigator.share) {
      try {
        await navigator.share({
          title: 'Agentic Conversation',
          text: `Schaue dir diese Conversation an: ${this.currentConversation.sessionId.substring(0, 8)}`,
          url: shareUrl
        });
        Logger.success('Conversation shared');
      } catch (error) {
        if (error.name !== 'AbortError') {
          Logger.error('Share failed:', error);
        }
      }
    } else {
      // Fallback: copy to clipboard
      await navigator.clipboard.writeText(shareUrl);
      Logger.success('Share URL copied to clipboard');
    }
  }

  continueFromHere() {
    if (!this.state.currentConversation) return;

    Logger.info(`[ConversationViewer] Hydrating main chat with session: ${this.state.currentConversation.sessionId}`);

    // Use SessionContext hydration mechanism
    const sessionContext = window.sessionContext;
    if (sessionContext) {
      // Hydrate with session context
      const chatContext = sessionContext.hydrateMainChat(
        this.state.currentConversation.sessionId,
        {
          insightSummary: this.generateInsightSummary()
        }
      );

      Logger.success(`[ConversationViewer] Session hydrated: ${chatContext.contextMessages.length} messages`);
    } else {
      // Fallback to old method if session context not available
      Logger.warn('[ConversationViewer] SessionContext not available, using fallback');

      const messages = this.state.currentConversation.messages.map(msg => ({
        id: msg.id || Date.now() + Math.random(),
        content: msg.content,
        role: msg.role,
        timestamp: msg.created_at || new Date().toISOString(),
        metadata: msg.classification || {}
      }));

      StateManager.setState('session.id', this.state.currentConversation.sessionId);
      StateManager.setState('conversation.messages', messages);

      const feedbackMessage = {
        id: Date.now() + 999,
        content: `📝 Conversation geladen (${messages.length} Nachrichten) - Du kannst jetzt hier weiterschreiben!`,
        role: 'system',
        timestamp: new Date().toISOString()
      };

      StateManager.addMessage(feedbackMessage);
    }

    // Hide the conversation viewer overlay
    this.hide();

    // Focus the input after a short delay to allow rendering
    setTimeout(() => {
      const conversationPanel = window.agenticApp?.components?.conversation;
      if (conversationPanel) {
        conversationPanel.ensureInputVisible();
        conversationPanel.focus();
      }
    }, 100);
  }

  generateInsightSummary() {
    if (!this.state.currentConversation) return null;

    const messages = this.state.currentConversation.messages;
    const userMessages = messages.filter(m => m.role === 'user').length;
    const aiMessages = messages.filter(m => m.role === 'assistant').length;
    const tags = this.extractAllTags(messages);

    return `Session with ${messages.length} messages (${userMessages} user, ${aiMessages} AI), ${tags.length} unique tags`;
  }

  backToSearch() {
    this.hide();
    // Focus search panel and clear previous search
    setTimeout(() => {
      window.agenticApp?.components?.search?.focus();
    }, 100);
  }

  showLoadingState() {
    this.elements.messagesContainer.innerHTML = `
      <div class="conversation-loading">
        <div class="loading-spinner"></div>
        <div class="loading-text">Lade Conversation...</div>
      </div>
    `;
  }

  showEmptyState() {
    this.elements.messagesContainer.innerHTML = `
      <div class="conversation-empty">
        <div class="empty-icon">💬</div>
        <div class="empty-text">Keine Nachrichten in dieser Conversation</div>
      </div>
    `;
  }

  showErrorState(errorMessage) {
    this.elements.messagesContainer.innerHTML = `
      <div class="conversation-error">
        <div class="error-icon">❌</div>
        <div class="error-text">Fehler beim Laden der Conversation</div>
        <div class="error-details">${errorMessage}</div>
      </div>
    `;
  }

  show() {
    console.log('🎭 ConversationViewer.show() called');
    console.log('  📦 Container element:', this.container);
    console.log('  👁️ Container visibility before:', this.container ? this.container.style.display : 'container null');
    
    DomUtils.show(this.container);
    document.body.classList.add('conversation-viewer-open');
    
    console.log('  👁️ Container visibility after:', this.container ? this.container.style.display : 'container null');
    console.log('  🎯 Body class added:', document.body.classList.contains('conversation-viewer-open'));
  }

  hide() {
    DomUtils.hide(this.container);
    document.body.classList.remove('conversation-viewer-open');
  }

  isVisible() {
    return this.container.style.display !== 'none';
  }

  // Cleanup
  destroy() {
    this.currentConversation = null;
    this.searchTerms = [];
    this.isInitialized = false;
    document.body.classList.remove('conversation-viewer-open');
    Logger.info('Conversation viewer destroyed');
  }
}