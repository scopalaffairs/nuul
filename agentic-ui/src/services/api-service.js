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
    const config = {
      timeout: this.timeout,
      headers: {
        'Content-Type': 'application/json',
        ...options.headers
      },
      ...options
    };

    // Add timeout using AbortController
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), this.timeout);
    config.signal = controller.signal;

    try {
      Logger.debug(`API Request: ${options.method || 'GET'} ${url}`);
      
      const response = await fetch(url, config);
      clearTimeout(timeoutId);

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }

      const data = await response.json();
      Logger.debug(`API Response: ${response.status}`, data);
      
      return data;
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
  async sendMessage(sessionId, content, role = 'user', messageType = 'text') {
    const payload = {
      session_id: sessionId,
      content,
      role,
      message_type: messageType
    };

    try {
      // Try enhanced chat endpoint first
      const response = await this.post(this.endpoints.chat, payload);
      Logger.success('Message sent via chat endpoint');
      return response;
    } catch (error) {
      Logger.warn('Chat endpoint failed, falling back to messages endpoint');
      
      // Fallback to original endpoint
      const fallbackResponse = await this.post(this.endpoints.messages, payload);
      Logger.success('Message sent via fallback endpoint');
      return { 
        success: true, 
        fallback: true,
        data: fallbackResponse 
      };
    }
  }

  async getConversation(sessionId) {
    try {
      return await this.get(`${this.endpoints.conversations}/${sessionId}`);
    } catch (error) {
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

  async search(query, limit = 10, searchType = null) {
    try {
      const params = { query, limit };
      
      // Only add search_type if it's explicitly provided and supported
      if (searchType && ['dynamic'].includes(searchType)) {
        params.search_type = searchType;
      }
      
      return await this.get(this.endpoints.analytics.search, params);
    } catch (error) {
      // Handle common search errors gracefully
      if (error.message && error.message.includes('422')) {
        Logger.debug(`Search validation error for query: "${query}"`);
        return { results: [], result_count: 0, message: 'Invalid search query' };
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