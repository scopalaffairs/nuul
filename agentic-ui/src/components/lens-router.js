import { DomUtils } from '../utils/dom-utils.js';
import Logger from '../utils/logger.js';
import sessionContext from '../services/session-context.js';

/**
 * LensRouter - Top-level navigation for "One Thread - Many Lenses"
 *
 * Manages switching between different views of the same session:
 * - Chat: Content/Timeline view
 * - Analytics: Statistics/Semantic view
 * - Graph: Contextual/Connective view
 * - Insights: Interpretive/Metacognitive view
 *
 * All lenses share the same session context and data
 */
export class LensRouter {
  constructor(containerId) {
    this.container = DomUtils.getElementById(containerId);
    if (!this.container) {
      throw new Error(`Lens router container '${containerId}' not found`);
    }

    this.lenses = new Map();
    this.currentLens = null;
    this.persistScroll = true; // Preserve scroll position when switching
    this.scrollPositions = new Map();

    this.init();
  }

  init() {
    this.createNavigationTabs();
    this.createLensContainers();
    this.setupEventListeners();

    Logger.info('[LensRouter] Initialized');
  }

  createNavigationTabs() {
    const navContainer = DomUtils.createElement('nav', 'lens-nav');
    navContainer.setAttribute('role', 'navigation');
    navContainer.setAttribute('aria-label', 'View Lenses');

    navContainer.innerHTML = `
      <div class="lens-nav-tabs">
        <button class="lens-tab active" data-lens="chat" title="Chat View">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
            <path d="M20 2H4c-1.1 0-2 .9-2 2v18l4-4h14c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2z"/>
          </svg>
          <span>Chat</span>
        </button>

        <button class="lens-tab" data-lens="analytics" title="Analytics View">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
            <path d="M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zM9 17H7v-7h2v7zm4 0h-2V7h2v10zm4 0h-2v-4h2v4z"/>
          </svg>
          <span>Analytics</span>
        </button>

        <button class="lens-tab" data-lens="graph" title="Knowledge Graph View">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
            <path d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm-2 15l-5-5 1.41-1.41L10 14.17l7.59-7.59L19 8l-9 9z"/>
            <circle cx="12" cy="12" r="2"/>
            <circle cx="6" cy="6" r="2"/>
            <circle cx="18" cy="6" r="2"/>
            <circle cx="6" cy="18" r="2"/>
            <circle cx="18" cy="18" r="2"/>
          </svg>
          <span>Graph</span>
        </button>

        <button class="lens-tab" data-lens="insights" title="Insights View">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
            <path d="M9 21c0 .55.45 1 1 1h4c.55 0 1-.45 1-1v-1H9v1zm3-19C8.14 2 5 5.14 5 9c0 2.38 1.19 4.47 3 5.74V17c0 .55.45 1 1 1h6c.55 0 1-.45 1-1v-2.26c1.81-1.27 3-3.36 3-5.74 0-3.86-3.14-7-7-7z"/>
          </svg>
          <span>Insights</span>
        </button>
      </div>

      <!-- Persistent Search Bar (universal across lenses) -->
      <div class="lens-search-bar">
        <svg class="search-icon" viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
          <path d="M15.5 14h-.79l-.28-.27C15.41 12.59 16 11.11 16 9.5 16 5.91 13.09 3 9.5 3S3 5.91 3 9.5 5.91 16 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/>
        </svg>
        <input
          type="search"
          class="lens-search-input"
          id="lensSearchInput"
          placeholder="Search across all views... (⌘K)"
          aria-label="Universal search"
        />
        <button class="lens-search-clear" id="lensSearchClear" style="display: none;" title="Clear search">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
            <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
          </svg>
        </button>
      </div>

      <!-- Active Filter Badges -->
      <div class="lens-filter-badges" id="lensFilterBadges" style="display: none;">
        <!-- Filter badges will be added here dynamically -->
      </div>
    `;

    this.container.insertBefore(navContainer, this.container.firstChild);
    this.navContainer = navContainer;
  }

  createLensContainers() {
    const lensViewport = DomUtils.createElement('div', 'lens-viewport');
    lensViewport.setAttribute('role', 'region');
    lensViewport.setAttribute('aria-live', 'polite');

    // Create containers for each lens
    const lensIds = ['chat', 'analytics', 'graph', 'insights'];

    lensIds.forEach(lensId => {
      const lensContainer = DomUtils.createElement('div', 'lens-container');
      lensContainer.id = `lens-${lensId}`;
      lensContainer.dataset.lens = lensId;
      lensContainer.style.display = lensId === 'chat' ? 'block' : 'none';
      lensContainer.setAttribute('role', 'tabpanel');
      lensContainer.setAttribute('aria-labelledby', `lens-tab-${lensId}`);

      lensViewport.appendChild(lensContainer);

      this.lenses.set(lensId, {
        container: lensContainer,
        component: null,
        isLoaded: false
      });
    });

    this.container.appendChild(lensViewport);
    this.lensViewport = lensViewport;
    this.currentLens = 'chat';
  }

  setupEventListeners() {
    // Tab click handlers
    const tabs = this.navContainer.querySelectorAll('.lens-tab');
    tabs.forEach(tab => {
      tab.addEventListener('click', () => {
        const lens = tab.dataset.lens;
        this.switchLens(lens);
      });
    });

    // Universal search
    const searchInput = DomUtils.getElementById('lensSearchInput');
    const searchClear = DomUtils.getElementById('lensSearchClear');

    let searchTimeout;
    searchInput.addEventListener('input', (e) => {
      const query = e.target.value.trim();

      // Show/hide clear button
      searchClear.style.display = query ? 'block' : 'none';

      // Debounced search
      clearTimeout(searchTimeout);
      searchTimeout = setTimeout(() => {
        this.handleUniversalSearch(query);
      }, 300);
    });

    searchClear.addEventListener('click', () => {
      searchInput.value = '';
      searchClear.style.display = 'none';
      this.handleUniversalSearch('');
      searchInput.focus();
    });

    // Keyboard shortcut (Cmd/Ctrl + K)
    document.addEventListener('keydown', (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault();
        searchInput.focus();
        searchInput.select();
      }
    });

    // Subscribe to session context changes
    sessionContext.subscribeLensChange((newLens, oldLens) => {
      this.updateActiveTab(newLens);
    });

    // Subscribe to filter changes
    sessionContext.subscribeDataChange('messages', () => {
      this.updateFilterBadges();
    });
  }

  /**
   * Switch to a different lens
   */
  async switchLens(lens) {
    if (lens === this.currentLens) {
      Logger.debug(`[LensRouter] Already on lens: ${lens}`);
      return;
    }

    Logger.info(`[LensRouter] Switching lens: ${this.currentLens} → ${lens}`);

    // Save scroll position of current lens
    if (this.persistScroll) {
      this.saveScrollPosition(this.currentLens);
    }

    // Hide current lens
    const currentLensData = this.lenses.get(this.currentLens);
    if (currentLensData) {
      currentLensData.container.style.display = 'none';
    }

    // Show new lens
    const newLensData = this.lenses.get(lens);
    if (!newLensData) {
      Logger.error(`[LensRouter] Lens not found: ${lens}`);
      return;
    }

    newLensData.container.style.display = 'block';

    // Load lens component if not loaded
    if (!newLensData.isLoaded) {
      await this.loadLensComponent(lens);
    }

    // Update session context
    sessionContext.switchLens(lens);

    // Update active tab
    this.updateActiveTab(lens);

    // Restore scroll position
    if (this.persistScroll) {
      this.restoreScrollPosition(lens);
    }

    this.currentLens = lens;

    Logger.success(`[LensRouter] Switched to lens: ${lens}`);
  }

  /**
   * Load lens component dynamically
   */
  async loadLensComponent(lens) {
    Logger.info(`[LensRouter] Loading lens component: ${lens}`);

    const lensData = this.lenses.get(lens);
    if (!lensData) return;

    try {
      switch (lens) {
        case 'chat':
          // Chat lens is already loaded in ConversationPanel
          lensData.isLoaded = true;
          break;

        case 'analytics':
          // Load Analytics module
          const { AnalyticsLens } = await import('../lenses/analytics-lens.js');
          lensData.component = new AnalyticsLens(lensData.container);
          lensData.isLoaded = true;
          break;

        case 'graph':
          // Load Graph module
          const { GraphLens } = await import('../lenses/graph-lens.js');
          lensData.component = new GraphLens(lensData.container);
          lensData.isLoaded = true;
          break;

        case 'insights':
          // Load Insights module
          const { InsightsLens } = await import('../lenses/insights-lens.js');
          lensData.component = new InsightsLens(lensData.container);
          lensData.isLoaded = true;
          break;

        default:
          Logger.warn(`[LensRouter] Unknown lens: ${lens}`);
      }

      Logger.success(`[LensRouter] Lens component loaded: ${lens}`);
    } catch (error) {
      Logger.error(`[LensRouter] Failed to load lens component: ${lens}`, error);
    }
  }

  /**
   * Universal search handler - applies to all lenses
   */
  handleUniversalSearch(query) {
    Logger.debug(`[LensRouter] Universal search: "${query}"`);

    // Update session context filter
    sessionContext.setFilter('searchQuery', query);

    // Notify current lens component to update
    const currentLensData = this.lenses.get(this.currentLens);
    if (currentLensData?.component?.handleSearch) {
      currentLensData.component.handleSearch(query);
    }

    // Update filter badges
    this.updateFilterBadges();
  }

  /**
   * Update active tab styling
   */
  updateActiveTab(lens) {
    const tabs = this.navContainer.querySelectorAll('.lens-tab');
    tabs.forEach(tab => {
      if (tab.dataset.lens === lens) {
        tab.classList.add('active');
        tab.setAttribute('aria-selected', 'true');
      } else {
        tab.classList.remove('active');
        tab.setAttribute('aria-selected', 'false');
      }
    });
  }

  /**
   * Update filter badges
   */
  updateFilterBadges() {
    const badgesContainer = DomUtils.getElementById('lensFilterBadges');
    if (!badgesContainer) return;

    const filters = sessionContext.getFilters();
    const hasFilters = sessionContext.hasActiveFilters();

    if (!hasFilters) {
      badgesContainer.style.display = 'none';
      badgesContainer.innerHTML = '';
      return;
    }

    badgesContainer.style.display = 'flex';
    badgesContainer.innerHTML = '';

    // Search query badge
    if (filters.searchQuery) {
      const badge = this.createFilterBadge('Search', filters.searchQuery, () => {
        const searchInput = DomUtils.getElementById('lensSearchInput');
        searchInput.value = '';
        this.handleUniversalSearch('');
      });
      badgesContainer.appendChild(badge);
    }

    // Tags badges
    if (filters.tags.length > 0) {
      filters.tags.forEach(tag => {
        const badge = this.createFilterBadge('Tag', tag, () => {
          const updatedTags = filters.tags.filter(t => t !== tag);
          sessionContext.setFilter('tags', updatedTags);
        });
        badgesContainer.appendChild(badge);
      });
    }

    // Cluster badges
    if (filters.clusters.length > 0) {
      filters.clusters.forEach(clusterId => {
        const badge = this.createFilterBadge('Cluster', `#${clusterId}`, () => {
          const updatedClusters = filters.clusters.filter(c => c !== clusterId);
          sessionContext.setFilter('clusters', updatedClusters);
        });
        badgesContainer.appendChild(badge);
      });
    }

    // Clear all button
    const clearAllBtn = DomUtils.createElement('button', 'lens-filter-clear-all');
    clearAllBtn.textContent = 'Clear All';
    clearAllBtn.addEventListener('click', () => {
      sessionContext.clearFilters();
      const searchInput = DomUtils.getElementById('lensSearchInput');
      searchInput.value = '';
    });
    badgesContainer.appendChild(clearAllBtn);
  }

  /**
   * Create a filter badge element
   */
  createFilterBadge(label, value, onRemove) {
    const badge = DomUtils.createElement('span', 'lens-filter-badge');
    badge.innerHTML = `
      <span class="badge-label">${label}:</span>
      <span class="badge-value">${value}</span>
      <button class="badge-remove" title="Remove filter">
        <svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor">
          <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
        </svg>
      </button>
    `;

    badge.querySelector('.badge-remove').addEventListener('click', onRemove);

    return badge;
  }

  /**
   * Save scroll position for a lens
   */
  saveScrollPosition(lens) {
    const lensData = this.lenses.get(lens);
    if (lensData) {
      const scrollTop = lensData.container.scrollTop;
      this.scrollPositions.set(lens, scrollTop);
      Logger.debug(`[LensRouter] Saved scroll position for ${lens}: ${scrollTop}`);
    }
  }

  /**
   * Restore scroll position for a lens
   */
  restoreScrollPosition(lens) {
    const scrollTop = this.scrollPositions.get(lens);
    if (scrollTop !== undefined) {
      const lensData = this.lenses.get(lens);
      if (lensData) {
        setTimeout(() => {
          lensData.container.scrollTop = scrollTop;
          Logger.debug(`[LensRouter] Restored scroll position for ${lens}: ${scrollTop}`);
        }, 50);
      }
    }
  }

  /**
   * Get current lens
   */
  getCurrentLens() {
    return this.currentLens;
  }

  /**
   * Get lens component
   */
  getLensComponent(lens) {
    return this.lenses.get(lens)?.component || null;
  }

  /**
   * Register a lens component manually (for already-loaded components)
   */
  registerLensComponent(lens, component) {
    const lensData = this.lenses.get(lens);
    if (lensData) {
      lensData.component = component;
      lensData.isLoaded = true;
      Logger.info(`[LensRouter] Registered lens component: ${lens}`);
    }
  }

  /**
   * Destroy lens router
   */
  destroy() {
    this.lenses.forEach((lensData, lens) => {
      if (lensData.component?.destroy) {
        lensData.component.destroy();
      }
    });

    this.lenses.clear();
    this.scrollPositions.clear();

    Logger.info('[LensRouter] Destroyed');
  }
}

export default LensRouter;
