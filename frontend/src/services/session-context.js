import Logger from '../utils/logger.js';
import StateManager from './state-manager.js';
import Services from './api-service.js';

/**
 * SessionContext - Unified context for "One Thread - Many Lenses"
 *
 * Provides a single source of truth for session data across all lenses:
 * - Chat View (content/timeline)
 * - Analytics View (statistics/semantic)
 * - Cluster View (relational/patterns)
 * - Graph View (contextual/connective)
 * - Insights View (interpretive/metacognitive)
 *
 * All lenses access the same data objects: Session, Messages, Embeddings, Clusters, Relations
 */
export class SessionContext {
  constructor() {
    this.currentSessionId = null;
    this.currentLens = 'chat'; // Default lens
    this.sharedData = {
      session: null,
      messages: [],
      embeddings: null,
      clusters: [],
      relations: [],
      analytics: null,
      insights: null
    };

    this.lensSubscribers = new Map(); // Lens-specific subscribers
    this.dataSubscribers = new Map(); // Data change subscribers
    this.filters = {
      searchQuery: '',
      tags: [],
      dateRange: null,
      participants: [],
      clusters: []
    };

    this.cache = new Map();
    this.isLoading = false;
  }

  // ===== SESSION MANAGEMENT =====

  /**
   * Initialize or switch to a session - all lenses update automatically
   */
  async loadSession(sessionId, lens = 'chat') {
    try {
      Logger.info(`[SessionContext] Loading session: ${sessionId}, lens: ${lens}`);
      this.isLoading = true;
      this.currentSessionId = sessionId;
      this.currentLens = lens;

      // Load session data from API
      const [sessionData, messages, clusters] = await Promise.all([
        this.fetchSessionMetadata(sessionId),
        this.fetchMessages(sessionId),
        this.fetchClusters(sessionId)
      ]);

      // Update shared data
      this.sharedData.session = sessionData;
      this.sharedData.messages = messages;
      this.sharedData.clusters = clusters;

      // Update state manager
      StateManager.setState('session.id', sessionId);
      StateManager.setState('ui.currentView', lens);
      StateManager.setState('conversation.messages', messages);

      // Notify all subscribers
      this.notifyDataChange('session', sessionData);
      this.notifyDataChange('messages', messages);
      this.notifyDataChange('clusters', clusters);

      Logger.success(`[SessionContext] Session loaded: ${messages.length} messages, ${clusters.length} clusters`);

      return this.sharedData;
    } catch (error) {
      Logger.error('[SessionContext] Failed to load session:', error);
      throw error;
    } finally {
      this.isLoading = false;
    }
  }

  /**
   * Switch lens view without reloading data
   */
  switchLens(lens) {
    const validLenses = ['chat', 'analytics', 'graph', 'insights'];
    if (!validLenses.includes(lens)) {
      throw new Error(`Invalid lens: ${lens}`);
    }

    Logger.info(`[SessionContext] Switching lens: ${this.currentLens} → ${lens}`);

    const previousLens = this.currentLens;
    this.currentLens = lens;

    // Update state
    StateManager.setState('ui.currentView', lens);

    // Notify lens subscribers
    this.notifyLensChange(previousLens, lens);

    return lens;
  }

  /**
   * Get current lens
   */
  getCurrentLens() {
    return this.currentLens;
  }

  // ===== DATA ACCESS =====

  /**
   * Get all shared data
   */
  getData() {
    return { ...this.sharedData };
  }

  /**
   * Get specific data type
   */
  getDataType(type) {
    return this.sharedData[type];
  }

  /**
   * Get current session
   */
  getSession() {
    return this.sharedData.session;
  }

  /**
   * Get messages (optionally filtered)
   */
  getMessages(filters = null) {
    let messages = this.sharedData.messages;

    if (filters || this.hasActiveFilters()) {
      messages = this.applyFilters(messages, filters || this.filters);
    }

    return messages;
  }

  /**
   * Get clusters
   */
  getClusters() {
    return this.sharedData.clusters;
  }

  /**
   * Get analytics data (lazy load)
   */
  async getAnalytics() {
    if (!this.sharedData.analytics && this.currentSessionId) {
      this.sharedData.analytics = await this.fetchAnalytics(this.currentSessionId);
      this.notifyDataChange('analytics', this.sharedData.analytics);
    }
    return this.sharedData.analytics;
  }

  /**
   * Get insights (lazy load)
   */
  async getInsights() {
    if (!this.sharedData.insights && this.currentSessionId) {
      this.sharedData.insights = await this.fetchInsights(this.currentSessionId);
      this.notifyDataChange('insights', this.sharedData.insights);
    }
    return this.sharedData.insights;
  }

  // ===== FILTERING & SEARCH =====

  /**
   * Update filters - applies across all lenses
   */
  setFilter(filterType, value) {
    Logger.debug(`[SessionContext] Setting filter: ${filterType} =`, value);
    this.filters[filterType] = value;

    // Notify subscribers that filtered data has changed
    const filteredMessages = this.getMessages();
    this.notifyDataChange('messages', filteredMessages);
  }

  /**
   * Clear all filters
   */
  clearFilters() {
    this.filters = {
      searchQuery: '',
      tags: [],
      dateRange: null,
      participants: [],
      clusters: []
    };

    this.notifyDataChange('messages', this.sharedData.messages);
  }

  /**
   * Get current filters
   */
  getFilters() {
    return { ...this.filters };
  }

  /**
   * Check if any filters are active
   */
  hasActiveFilters() {
    return this.filters.searchQuery ||
           this.filters.tags.length > 0 ||
           this.filters.dateRange !== null ||
           this.filters.participants.length > 0 ||
           this.filters.clusters.length > 0;
  }

  /**
   * Apply filters to messages
   */
  applyFilters(messages, filters) {
    let filtered = [...messages];

    // Search query filter
    if (filters.searchQuery) {
      const query = filters.searchQuery.toLowerCase();
      filtered = filtered.filter(msg =>
        msg.content.toLowerCase().includes(query)
      );
    }

    // Tags filter
    if (filters.tags.length > 0) {
      filtered = filtered.filter(msg =>
        msg.classification?.tags?.some(tag => filters.tags.includes(tag))
      );
    }

    // Date range filter
    if (filters.dateRange) {
      const { start, end } = filters.dateRange;
      filtered = filtered.filter(msg => {
        const date = new Date(msg.created_at);
        return date >= start && date <= end;
      });
    }

    // Participants filter (role)
    if (filters.participants.length > 0) {
      filtered = filtered.filter(msg =>
        filters.participants.includes(msg.role)
      );
    }

    // Cluster filter
    if (filters.clusters.length > 0) {
      filtered = filtered.filter(msg =>
        msg.cluster_id && filters.clusters.includes(msg.cluster_id)
      );
    }

    return filtered;
  }

  // ===== SUBSCRIPTIONS =====

  /**
   * Subscribe to lens changes
   */
  subscribeLensChange(callback) {
    const id = Math.random().toString(36).substr(2, 9);
    this.lensSubscribers.set(id, callback);

    return () => this.lensSubscribers.delete(id); // Unsubscribe function
  }

  /**
   * Subscribe to data changes
   */
  subscribeDataChange(dataType, callback) {
    if (!this.dataSubscribers.has(dataType)) {
      this.dataSubscribers.set(dataType, new Set());
    }

    const subscribers = this.dataSubscribers.get(dataType);
    subscribers.add(callback);

    return () => subscribers.delete(callback); // Unsubscribe function
  }

  /**
   * Subscribe to all data changes (wildcard)
   */
  subscribeAll(callback) {
    return this.subscribeDataChange('*', callback);
  }

  /**
   * Notify lens change subscribers
   */
  notifyLensChange(previousLens, newLens) {
    this.lensSubscribers.forEach(callback => {
      try {
        callback(newLens, previousLens);
      } catch (error) {
        Logger.error('[SessionContext] Error in lens subscriber:', error);
      }
    });
  }

  /**
   * Notify data change subscribers
   */
  notifyDataChange(dataType, data) {
    // Notify specific subscribers
    const subscribers = this.dataSubscribers.get(dataType);
    if (subscribers) {
      subscribers.forEach(callback => {
        try {
          callback(data, dataType);
        } catch (error) {
          Logger.error('[SessionContext] Error in data subscriber:', error);
        }
      });
    }

    // Notify wildcard subscribers
    const wildcardSubscribers = this.dataSubscribers.get('*');
    if (wildcardSubscribers) {
      wildcardSubscribers.forEach(callback => {
        try {
          callback(data, dataType);
        } catch (error) {
          Logger.error('[SessionContext] Error in wildcard subscriber:', error);
        }
      });
    }
  }

  // ===== DATA FETCHING (with caching) =====

  async fetchSessionMetadata(sessionId) {
    const cacheKey = `session:${sessionId}`;
    const cached = this.cache.get(cacheKey);

    if (cached && Date.now() - cached.timestamp < 300000) { // 5 min cache
      return cached.data;
    }

    try {
      const data = await Services.messages.getConversation(sessionId);
      this.cache.set(cacheKey, { data: data.meta || {}, timestamp: Date.now() });
      return data.meta || {};
    } catch (error) {
      Logger.warn('[SessionContext] Failed to fetch session metadata:', error);
      return {};
    }
  }

  async fetchMessages(sessionId) {
    const cacheKey = `messages:${sessionId}`;
    const cached = this.cache.get(cacheKey);

    if (cached && Date.now() - cached.timestamp < 60000) { // 1 min cache
      return cached.data;
    }

    try {
      const response = await Services.messages.getConversation(sessionId);
      const messages = response.messages || [];
      this.cache.set(cacheKey, { data: messages, timestamp: Date.now() });
      return messages;
    } catch (error) {
      Logger.error('[SessionContext] Failed to fetch messages:', error);
      return [];
    }
  }

  async fetchClusters(sessionId) {
    try {
      const response = await Services.analytics.getClusters();
      return response.clusters || [];
    } catch (error) {
      Logger.warn('[SessionContext] Failed to fetch clusters:', error);
      return [];
    }
  }

  async fetchAnalytics(sessionId) {
    try {
      const [metrics, timeline, topics] = await Promise.all([
        Services.analytics.getSessionMetrics(sessionId),
        Services.analytics.getSessionTimeline(sessionId),
        Services.analytics.getSessionTopics(sessionId)
      ]);

      return { metrics, timeline, topics };
    } catch (error) {
      Logger.warn('[SessionContext] Failed to fetch analytics:', error);
      return null;
    }
  }

  async fetchInsights(sessionId) {
    try {
      const response = await Services.analytics.getConversationInsights(sessionId);
      return response.insights || {};
    } catch (error) {
      Logger.warn('[SessionContext] Failed to fetch insights:', error);
      return null;
    }
  }

  // ===== HYDRATION (Viewer → Main Chat) =====

  /**
   * Hydrate main chat with conversation data
   * This is the "Re-hydrate" mechanism from your requirements
   */
  hydrateMainChat(sessionId, options = {}) {
    Logger.info(`[SessionContext] Hydrating main chat with session: ${sessionId}`);

    const messages = this.getMessages();
    const insights = options.insightSummary || null;

    // Prepare context for main chat
    const chatContext = {
      sessionId,
      contextMessages: messages.map(msg => ({
        role: msg.role,
        content: msg.content,
        meta: msg.classification || {}
      })),
      insightSummary: insights
    };

    // Update state manager
    StateManager.setState('session.id', sessionId);
    StateManager.setState('conversation.messages', messages);

    // Switch to chat lens
    this.switchLens('chat');

    // Notify subscribers
    this.notifyDataChange('hydration', chatContext);

    Logger.success(`[SessionContext] Main chat hydrated with ${messages.length} messages`);

    return chatContext;
  }

  // ===== CACHE MANAGEMENT =====

  clearCache(pattern = null) {
    if (!pattern) {
      this.cache.clear();
      return;
    }

    const regex = new RegExp(pattern);
    for (const key of this.cache.keys()) {
      if (regex.test(key)) {
        this.cache.delete(key);
      }
    }
  }

  // ===== DEBUGGING =====

  debug() {
    console.group('🔍 SessionContext Debug');
    console.log('Current Session:', this.currentSessionId);
    console.log('Current Lens:', this.currentLens);
    console.log('Shared Data:', this.sharedData);
    console.log('Filters:', this.filters);
    console.log('Lens Subscribers:', this.lensSubscribers.size);
    console.log('Data Subscribers:', this.dataSubscribers);
    console.log('Cache Size:', this.cache.size);
    console.groupEnd();
  }
}

// Create singleton instance
const sessionContext = new SessionContext();

// Make available globally for debugging
if (typeof window !== 'undefined') {
  window.sessionContext = sessionContext;
}

export default sessionContext;
