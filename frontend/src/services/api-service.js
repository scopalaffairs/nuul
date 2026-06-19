import { AppConfig } from '../config/app-config.js';
import Logger from '../utils/logger.js';
import ErrorHandler from '../utils/error-handler.js';

export class ApiService {
  constructor(config = AppConfig.api) {
    this.baseUrl = config.baseUrl;
    this.timeout = config.timeout;
    this.retryAttempts = config.retryAttempts;
    this.endpoints = config.endpoints;
  }

  async request(endpoint, options = {}) {
    const url = `${this.baseUrl}${endpoint}`;
    
    // Use timeout from options if provided, otherwise use default
    const requestTimeout = options.timeout || this.timeout;
    
    const config = {
      timeout: requestTimeout,
      headers: {
        'Content-Type': 'application/json',
        ...options.headers
      },
      ...options
    };

    // Add timeout using AbortController with the proper timeout value
    const controller = new AbortController();
    const timeoutId = setTimeout(() => {
      console.log(`🔧 DEBUG: Request timeout after ${requestTimeout}ms for ${url}`);
      controller.abort();
    }, requestTimeout);
    config.signal = controller.signal;

    try {
      Logger.debug(`API Request: ${options.method || 'GET'} ${url}`);
      
      const response = await fetch(url, config);
      clearTimeout(timeoutId);

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }

      const text = await response.text();
      console.log(`🔧 DEBUG: Raw response length: ${text.length} chars`);
      console.log(`🔧 DEBUG: Response preview: ${text.substring(0, 100)}...`);
      
      try {
        const data = JSON.parse(text);
        Logger.debug(`API Response: ${response.status}`, data);
        return data;
      } catch (parseError) {
        console.error(`🔧 DEBUG: JSON parse error for ${url}:`, parseError.message);
        console.error(`🔧 DEBUG: Response text length: ${text.length}`);
        console.error(`🔧 DEBUG: First 200 chars: ${text.substring(0, 200)}`);
        console.error(`🔧 DEBUG: Last 200 chars: ${text.substring(text.length - 200)}`);
        throw new Error(`JSON parsing failed: ${parseError.message}`);
      }
    } catch (error) {
      clearTimeout(timeoutId);
      Logger.error(`API Error for ${url}:`, error);
      throw error;
    }
  }

  async get(endpoint, params = {}) {
    const queryString = new URLSearchParams(params).toString();
    const url = queryString ? `${endpoint}?${queryString}` : endpoint;
    return this.request(url, { method: 'GET' });
  }

  async post(endpoint, data = {}, options = {}) {
    return this.request(endpoint, {
      method: 'POST',
      body: JSON.stringify(data),
      ...options
    });
  }

  async put(endpoint, data = {}) {
    return this.request(endpoint, {
      method: 'PUT',
      body: JSON.stringify(data)
    });
  }

  async delete(endpoint) {
    return this.request(endpoint, { method: 'DELETE' });
  }

  // Retryable request wrapper
  createRetryableRequest(requestFn, maxAttempts = this.retryAttempts) {
    return ErrorHandler.createRetryableOperation(requestFn, maxAttempts);
  }

  // Health check
  async checkHealth() {
    try {
      const response = await this.get(this.endpoints.health);
      Logger.success('API health check passed');
      return response;
    } catch (error) {
      Logger.error('API health check failed:', error);
      throw error;
    }
  }
}

export class MessageService extends ApiService {
  async sendMessage(sessionId, content, role = 'user', messageType = 'text', metadata = {}) {
    const payload = {
      session_id: sessionId,
      content,
      role,
      message_type: messageType,
      meta: metadata // T7: Include metadata (enable_memory flag)
    };

    console.log('🔧 DEBUG: sendMessage called with sessionId:', sessionId);
    console.log('🔧 DEBUG: Payload:', payload);

    try {
      // Try enhanced chat endpoint first with longer timeout
      console.log('🔧 DEBUG: Attempting chat endpoint...');
      // Use much longer timeout for chat endpoint (AI responses take time)
      const chatResponse = await this.post(this.endpoints.chat, payload, {
        timeout: 120000  // 2 minutes timeout for AI responses
      });
      Logger.success('Message sent via chat endpoint');
      console.log('✅ Chat endpoint succeeded');
      return chatResponse;
    } catch (error) {
      console.log('❌ Chat endpoint failed:', error.name, error.message);
      console.log('🔧 DEBUG: Error details:', error);
      
      if (error.name === 'AbortError') {
        console.log('🔧 DEBUG: Chat endpoint was aborted - this might be a timeout or signal issue');
        console.log('🔧 DEBUG: This often happens with loaded sessions - investigating...');
      }
      
      Logger.warn('Chat endpoint failed, falling back to messages endpoint');
      
      // Only use fallback as last resort
      console.log('🔧 DEBUG: Using fallback messages endpoint...');
      const fallbackResponse = await this.post(this.endpoints.messages, payload);
      Logger.success('Message sent via fallback endpoint');
      
      // Important: Mark this as fallback so frontend knows it needs AI response
      return { 
        success: true, 
        fallback: true,
        needsAIResponse: true,  // Flag to indicate AI response is needed
        originalError: error.name,
        data: fallbackResponse 
      };
    }
  }

  async getConversation(sessionId) {
    try {
      console.log(`🔧 DEBUG: getConversation called for sessionId: ${sessionId}`);
      
      // Use longer timeout for conversation loading (60 seconds) due to potentially large response size
      const response = await this.request(`${this.endpoints.conversations}/${sessionId}`, {
        method: 'GET',
        timeout: 60000 // 60 seconds for large conversations
      });
      
      console.log(`🔧 DEBUG: getConversation response received, ${response.message_count || 0} messages`);
      return response;
    } catch (error) {
      console.log(`🔧 DEBUG: getConversation error:`, error.name, error.message);
      
      // Check if it's a JSON parsing error specifically
      if (error.message && error.message.includes('JSON')) {
        console.error('🔧 DEBUG: JSON parsing error detected:', error.message);
        throw new Error(`JSON parsing failed for conversation ${sessionId}: ${error.message}`);
      }
      
      // 404 is expected for new sessions - return empty conversation
      if (error.message && error.message.includes('404')) {
        Logger.debug(`New session - no existing conversation: ${sessionId}`);
        return { messages: [], message_count: 0 };
      }
      throw error;
    }
  }

  async getInsights(sessionId, limit = 20) {
    return this.get(`${this.endpoints.insights}/${sessionId}`, { limit });
  }

  async extractKnowledge(sessionId, formatType = 'markdown') {
    return this.post(`${this.endpoints.extractKnowledge}?session_id=${sessionId}&format_type=${formatType}`, {});
  }
}

export class AnalyticsService extends ApiService {
  async getStats() {
    return this.get(this.endpoints.analytics.stats);
  }

  async search(query, limit = 200, searchType = null, filters = null, options = {}) {
    try {
      // Validate query before sending
      if (!query || typeof query !== 'string') {
        Logger.debug('Invalid search query provided');
        return { results: [], result_count: 0, message: 'Invalid search query' };
      }

      // Basic query cleaning (additional safety layer)
      const cleanQuery = query.trim();
      if (cleanQuery.length < 1) {
        Logger.debug('Search query too short');
        return { results: [], result_count: 0, message: 'Search query too short' };
      }

      const params = { query: cleanQuery, limit };

      // Only add search_type if it's a backend-supported value
      if (searchType && ['hybrid', 'quick', 'lexical', 'qdrant'].includes(searchType)) {
        params.search_type = searchType;
      }

      // semantic=false → fast lexical-only path (skips the embedding API call).
      // Used for progressive 'lexical-first' rendering.
      if (options && options.semantic === false) {
        params.semantic = false;
      }

      // Optional filters
      if (filters) {
        if (filters.date_from) params.date_from = filters.date_from;
        if (filters.date_to) params.date_to = filters.date_to;
        if (filters.tags) params.tags = filters.tags;
        if (filters.role) params.role = filters.role;
        if (filters.session_id) params.session_id = filters.session_id;
      }

      Logger.debug(`Executing search API call with params:`, params);
      return await this.get(this.endpoints.analytics.search, params);
    } catch (error) {
      // Handle common search errors gracefully
      if (error.message && error.message.includes('422')) {
        Logger.debug(`Search validation error for query: "${query}"`);
        return { results: [], result_count: 0, message: 'Invalid search query' };
      }

      // Handle CORS errors specifically
      if (error.message && error.message.includes('Failed to fetch')) {
        Logger.error(`Network error during search - likely CORS issue for query: "${query}"`);
        return { results: [], result_count: 0, message: 'Network error - please try again' };
      }

      throw error;
    }
  }

  async getClusters() {
    return this.get(this.endpoints.analytics.clusters);
  }

  async updateClusters() {
    return this.post(this.endpoints.analytics.clusterUpdate);
  }

  async getClusterDetails(clusterId) {
    return this.get(`${this.endpoints.analytics.clusters}/${clusterId}`);
  }

  // Analytics Lens API endpoints
  async getSessionMetrics(sessionId) {
    try {
      return await this.get(`${this.endpoints.analytics.sessionMetrics}/${sessionId}`);
    } catch (error) {
      Logger.warn('[AnalyticsService] Session metrics not available:', error);
      return null;
    }
  }

  async getSessionTimeline(sessionId) {
    try {
      return await this.get(`${this.endpoints.analytics.sessionTimeline}/${sessionId}`);
    } catch (error) {
      Logger.warn('[AnalyticsService] Session timeline not available:', error);
      return null;
    }
  }

  async getSessionTopics(sessionId) {
    try {
      return await this.get(`${this.endpoints.analytics.sessionTopics}/${sessionId}`);
    } catch (error) {
      Logger.warn('[AnalyticsService] Session topics not available:', error);
      return null;
    }
  }

  async getConversationInsights(sessionId) {
    try {
      return await this.get(`${this.endpoints.analytics.conversationInsights}`, { session_id: sessionId });
    } catch (error) {
      Logger.warn('[AnalyticsService] Conversation insights not available:', error);
      return { insights: {} };
    }
  }
}

export class BulkImportService extends ApiService {
  async uploadFiles(files, options = {}) {
    const formData = new FormData();
    
    // Add files
    files.forEach(file => {
      formData.append('files', file);
    });

    // Add options
    Object.entries(options).forEach(([key, value]) => {
      formData.append(key, value);
    });

    return this.request(this.endpoints.bulkImport, {
      method: 'POST',
      headers: {}, // Let browser set content-type for FormData
      body: formData
    });
  }
}

// Factory function to create service instances
export function createServices(config = AppConfig.api) {
  return {
    api: new ApiService(config),
    messages: new MessageService(config),
    analytics: new AnalyticsService(config),
    bulkImport: new BulkImportService(config)
  };
}

export default createServices();