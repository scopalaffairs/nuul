import Logger from '../utils/logger.js';

export class StateManager {
  constructor() {
    this.state = {
      session: {
        id: null,
        messageCount: 0,
        insightCount: 0,
        connectionCount: 0,
        memoryCount: 0
      },
      ui: {
        isAITyping: false,
        isDashboardOpen: false,
        isSearchVisible: false,
        currentView: 'conversation'
      },
      conversation: {
        messages: [],
        contextHistory: []
      },
      cache: new Map()
    };

    this.listeners = new Map();
    this.middleware = [];
  }

  // Get state
  getState(path = null) {
    if (!path) return { ...this.state };
    
    return path.split('.').reduce((obj, key) => obj?.[key], this.state);
  }

  // Set state with notifications
  setState(path, value, silent = false) {
    const pathArray = path.split('.');
    const lastKey = pathArray.pop();
    const target = pathArray.reduce((obj, key) => obj[key], this.state);
    
    const oldValue = target[lastKey];
    target[lastKey] = value;

    if (!silent) {
      this.notifyListeners(path, value, oldValue);
    }

    Logger.debug(`State updated: ${path}`, { old: oldValue, new: value });
  }

  // Update nested state
  updateState(updates, silent = false) {
    Object.entries(updates).forEach(([path, value]) => {
      this.setState(path, value, true);
    });

    if (!silent) {
      this.notifyListeners('*', this.state, null);
    }
  }

  // Subscribe to state changes
  subscribe(path, callback) {
    if (!this.listeners.has(path)) {
      this.listeners.set(path, new Set());
    }
    this.listeners.get(path).add(callback);

    // Return unsubscribe function
    return () => {
      const listeners = this.listeners.get(path);
      if (listeners) {
        listeners.delete(callback);
        if (listeners.size === 0) {
          this.listeners.delete(path);
        }
      }
    };
  }

  // Notify listeners of state changes
  notifyListeners(path, newValue, oldValue) {
    // Notify specific path listeners
    const listeners = this.listeners.get(path);
    if (listeners) {
      listeners.forEach(callback => {
        try {
          callback(newValue, oldValue, path);
        } catch (error) {
          Logger.error('Error in state listener:', error);
        }
      });
    }

    // Notify wildcard listeners
    const wildcardListeners = this.listeners.get('*');
    if (wildcardListeners && path !== '*') {
      wildcardListeners.forEach(callback => {
        try {
          callback(this.state, oldValue, path);
        } catch (error) {
          Logger.error('Error in wildcard state listener:', error);
        }
      });
    }
  }

  // Add middleware for state changes
  addMiddleware(middleware) {
    this.middleware.push(middleware);
  }

  // Apply middleware before state changes
  applyMiddleware(path, value, oldValue) {
    return this.middleware.reduce((result, middleware) => {
      return middleware(result, path, oldValue);
    }, value);
  }

  // Session management
  initializeSession(sessionId) {
    this.setState('session.id', sessionId);
    Logger.info(`Session initialized: ${sessionId}`);
  }

  updateSessionStats(stats) {
    this.updateState({
      'session.messageCount': stats.messageCount || 0,
      'session.insightCount': stats.insightCount || 0,
      'session.connectionCount': stats.connectionCount || 0,
      'session.memoryCount': stats.memoryCount || 0
    });
  }

  // Message management
  addMessage(message) {
    const messages = [...this.getState('conversation.messages'), message];
    this.setState('conversation.messages', messages);
    
    if (message.role === 'user') {
      this.setState('session.messageCount', this.getState('session.messageCount') + 1);
    }
  }

  clearMessages() {
    this.setState('conversation.messages', []);
    this.setState('session.messageCount', 0);
  }

  // UI state management
  setAITyping(isTyping) {
    this.setState('ui.isAITyping', isTyping);
  }

  setCurrentView(view) {
    this.setState('ui.currentView', view);
  }

  toggleDashboard() {
    const isOpen = this.getState('ui.isDashboardOpen');
    this.setState('ui.isDashboardOpen', !isOpen);
  }

  // Cache management
  setCache(key, value, ttl = 300000) { // 5 minutes default
    this.state.cache.set(key, {
      value,
      timestamp: Date.now(),
      ttl
    });
  }

  getCache(key) {
    const cached = this.state.cache.get(key);
    if (!cached) return null;

    if (Date.now() - cached.timestamp > cached.ttl) {
      this.state.cache.delete(key);
      return null;
    }

    return cached.value;
  }

  clearCache(pattern = null) {
    if (!pattern) {
      this.state.cache.clear();
      return;
    }

    const regex = new RegExp(pattern);
    for (const key of this.state.cache.keys()) {
      if (regex.test(key)) {
        this.state.cache.delete(key);
      }
    }
  }

  // Persistence
  saveToLocalStorage(key = 'agentic-state') {
    try {
      // Limit conversation messages to last 20 to prevent quota exceeded
      const limitedConversation = {
        ...this.state.conversation,
        messages: (this.state.conversation.messages || []).slice(-20)
      };
      
      const persistableState = {
        session: this.state.session,
        conversation: limitedConversation
      };
      
      const stateString = JSON.stringify(persistableState);
      
      // Check size and clear if too large (> 4MB, localStorage limit is usually 5-10MB)
      if (stateString.length > 4 * 1024 * 1024) {
        console.warn('State too large, clearing localStorage');
        localStorage.removeItem(key);
        // Save minimal state
        localStorage.setItem(key, JSON.stringify({
          session: this.state.session,
          conversation: { messages: [] }
        }));
      } else {
        localStorage.setItem(key, stateString);
      }
      
      Logger.debug('State saved to localStorage');
    } catch (error) {
      if (error.name === 'QuotaExceededError') {
        Logger.warn('LocalStorage quota exceeded, clearing and retrying...');
        localStorage.clear();
        try {
          // Try again with minimal data
          localStorage.setItem(key, JSON.stringify({
            session: this.state.session,
            conversation: { messages: [] }
          }));
        } catch (retryError) {
          Logger.error('Failed to save even minimal state:', retryError);
        }
      } else {
        Logger.error('Failed to save state to localStorage:', error);
      }
    }
  }

  loadFromLocalStorage(key = 'agentic-state') {
    try {
      const saved = localStorage.getItem(key);
      if (saved) {
        const parsed = JSON.parse(saved);
        this.updateState({
          'session': parsed.session || this.state.session,
          'conversation': parsed.conversation || this.state.conversation
        });
        Logger.debug('State loaded from localStorage');
        return true;
      }
    } catch (error) {
      Logger.error('Failed to load state from localStorage:', error);
    }
    return false;
  }

  // Reset state
  reset() {
    this.state = {
      session: {
        id: null,
        messageCount: 0,
        insightCount: 0,
        connectionCount: 0,
        memoryCount: 0
      },
      ui: {
        isAITyping: false,
        isDashboardOpen: false,
        isSearchVisible: false,
        currentView: 'conversation'
      },
      conversation: {
        messages: [],
        contextHistory: []
      },
      cache: new Map()
    };
    
    this.notifyListeners('*', this.state, null);
    Logger.info('State reset');
  }

  // Debug helpers
  dumpState() {
    console.log('Current State:', this.state);
  }

  getStateSnapshot() {
    return JSON.parse(JSON.stringify(this.state));
  }
}

// Create singleton instance
const stateManager = new StateManager();

// Auto-save state periodically
if (typeof window !== 'undefined') {
  setInterval(() => {
    stateManager.saveToLocalStorage();
  }, 30000); // Save every 30 seconds

  // Save on page unload
  window.addEventListener('beforeunload', () => {
    stateManager.saveToLocalStorage();
  });
}

export default stateManager;