import { AppConfig } from './config/app-config.js';
import Logger from './utils/logger.js';
import { DomUtils } from './utils/dom-utils.js';
import ErrorHandler from './utils/error-handler.js';
import StateManager from './services/state-manager.js';
import Services from './services/api-service.js';

import { ConversationPanel } from './components/conversation-panel.js';
import { SearchPanel } from './components/search-panel.js';
import { SidebarPanel } from './components/sidebar-panel.js';

// Router and Views
import URLRouter from './router/url-router.js';
import { TagView } from './views/tag-view.js';
import { MessageView } from './views/message-view.js';
import { MemorySettingsView } from './views/memory-settings-view.js';

export class AgenticApp {
  constructor() {
    this.isInitialized = false;
    this.components = {};
    this.sessionId = DomUtils.generateSessionId();
    
    Logger.system('Initializing Agentic Knowledge System...');
  }

  async init() {
    try {
      await this.initializeApp();
      this.isInitialized = true;
      Logger.system('🚀 Agentic Knowledge System initialized successfully!');
    } catch (error) {
      ErrorHandler.handleError(error, 'App Initialization');
      throw error;
    }
  }

  async initializeApp() {
    // Initialize state
    this.initializeState();
    
    // Load persistent state
    this.loadPersistedState();
    
    // Check API health
    await this.checkApiHealth();
    
    // Initialize components
    this.initializeComponents();
    
    // Setup global event listeners
    this.setupGlobalEventListeners();
    
    // Load existing conversation if available
    await this.loadExistingData();
    
    // Apply theme and styling
    this.applyTheme();
    
    Logger.success('App initialization completed');
  }

  initializeState() {
    // Initialize session in state manager
    StateManager.initializeSession(this.sessionId);
    
    // Update UI with session ID
    const sessionIdElement = DomUtils.getElementById('sessionId');
    if (sessionIdElement) {
      sessionIdElement.textContent = this.sessionId.substring(-8);
    }
    
    Logger.info(`Session initialized: ${this.sessionId}`);
  }

  loadPersistedState() {
    try {
      const loaded = StateManager.loadFromLocalStorage();
      if (loaded) {
        Logger.info('Persistent state loaded');
      }
    } catch (error) {
      Logger.warn('Failed to load persistent state:', error);
    }
  }

  async checkApiHealth() {
    try {
      await Services.api.checkHealth();
      Logger.success('API connection established');
    } catch (error) {
      Logger.warn('API health check failed - running in offline mode');
      // App can still function with limited capabilities
    }
  }

  initializeComponents() {
    try {
      // Initialize URL Router
      this.components.router = new URLRouter();
      Logger.info('🧭 URL Router initialized');

      // Initialize view components
      this.components.tagView = new TagView();
      this.components.messageView = new MessageView();
      this.components.memoryView = new MemorySettingsView();

      // Register views with router
      this.components.router.registerComponent('/tag/:tagname', this.components.tagView);
      this.components.router.registerComponent('/message/:id', this.components.messageView);
      this.components.router.registerComponent('/settings/memory', this.components.memoryView);

      Logger.success('Views registered with router');

      // Initialize chat view components (main view)
      this.components.conversation = new ConversationPanel('conversationArea');
      this.components.search = new SearchPanel('globalSearchContainer');
      this.components.sidebar = new SidebarPanel('sidebar');

      Logger.success('UI components initialized');
    } catch (error) {
      Logger.error('Component initialization failed:', error);
      throw error;
    }
  }

  setupGlobalEventListeners() {
    // Keyboard shortcuts
    document.addEventListener('keydown', (e) => {
      this.handleKeyboardShortcuts(e);
    });

    // Auto-save state periodically
    setInterval(() => {
      StateManager.saveToLocalStorage();
    }, AppConfig.ui.autoRefreshInterval);

    // Handle visibility changes
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) {
        this.handleAppFocus();
      }
    });

    // Handle online/offline status
    window.addEventListener('online', () => {
      Logger.info('Connection restored');
      this.handleConnectionRestore();
    });

    window.addEventListener('offline', () => {
      Logger.warn('Connection lost - switching to offline mode');
      this.handleConnectionLoss();
    });

    Logger.debug('Global event listeners setup');
  }

  handleKeyboardShortcuts(e) {
    // Ctrl/Cmd + K for search
    if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
      e.preventDefault();
      this.components.search.focus();
    }
    
    // Ctrl/Cmd + D for dashboard
    if ((e.ctrlKey || e.metaKey) && e.key === 'd') {
      e.preventDefault();
      this.components.sidebar.openDashboard();
    }
    
    // Escape to close modals/panels
    if (e.key === 'Escape') {
      this.closeAllPanels();
    }
    
    // Focus conversation input with any key (if not in input already)
    if (!e.target.matches('input, textarea') && e.key.length === 1 && !e.ctrlKey && !e.metaKey) {
      this.components.conversation.focus();
    }
  }

  closeAllPanels() {
    if (StateManager.getState('ui.isSearchVisible')) {
      this.components.search.hideSearchResults();
    }
    
    if (StateManager.getState('ui.isDashboardOpen')) {
      StateManager.setState('ui.isDashboardOpen', false);
    }
  }

  handleAppFocus() {
    // Refresh data when app regains focus
    if (this.isInitialized) {
      Logger.debug('App focused - refreshing data');
      // Could trigger data refresh here if needed
    }
  }

  async handleConnectionRestore() {
    try {
      await Services.api.checkHealth();
      // Sync any pending changes or refresh data
    } catch (error) {
      Logger.warn('Connection test failed after restore');
    }
  }

  handleConnectionLoss() {
    // Switch to offline mode
    StateManager.setState('ui.isOffline', true);
    
    // Show offline indicator
    this.showOfflineIndicator();
  }

  showOfflineIndicator() {
    const indicator = DomUtils.createElement('div', 'offline-indicator', '🔌 Offline Modus');
    document.body.appendChild(indicator);
    
    setTimeout(() => {
      indicator.remove();
    }, 3000);
  }

  async loadExistingData() {
    try {
      // Load conversation history
      await this.components.conversation.loadConversation();
      
      Logger.success('Existing data loaded');
    } catch (error) {
      Logger.warn('Could not load existing data:', error);
    }
  }

  applyTheme() {
    // Apply theme based on configuration
    document.documentElement.setAttribute('data-theme', AppConfig.defaults.theme);
    
    // Add dynamic styles
    DomUtils.addStyles(`
      .offline-indicator {
        position: fixed;
        top: 20px;
        left: 50%;
        transform: translateX(-50%);
        background: rgba(251, 191, 36, 0.9);
        color: white;
        padding: 0.5rem 1rem;
        border-radius: 20px;
        font-size: 0.9rem;
        z-index: 10000;
        backdrop-filter: blur(10px);
        animation: slideDown 0.3s ease;
      }
      
      @keyframes slideDown {
        from {
          transform: translateX(-50%) translateY(-100%);
          opacity: 0;
        }
        to {
          transform: translateX(-50%) translateY(0);
          opacity: 1;
        }
      }
      
      .search-loading {
        display: flex;
        align-items: center;
        gap: 0.5rem;
        padding: 1rem;
        color: #64748b;
      }
      
      .loading-spinner {
        width: 16px;
        height: 16px;
        border: 2px solid transparent;
        border-top: 2px solid #3b82f6;
        border-radius: 50%;
        animation: spin 1s linear infinite;
      }
      
      @keyframes spin {
        0% { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
      }
    `, 'app-dynamic-styles');
  }

  // Public API methods
  
  sendMessage(message) {
    return this.components.conversation.sendMessage(message);
  }

  search(query) {
    return this.components.search.search(query);
  }

  openDashboard() {
    return this.components.sidebar.openDashboard();
  }

  extractInsights() {
    return this.components.sidebar.extractInsights();
  }

  exportKnowledge() {
    return this.components.sidebar.exportKnowledge();
  }

  clearSession() {
    this.components.sidebar.clearSession();
    this.sessionId = DomUtils.generateSessionId();
    StateManager.initializeSession(this.sessionId);
    
    // Ensure layout integrity after session reset
    this.fixLayoutAfterReset();
  }

  // Fix layout issues that can occur after session reset
  fixLayoutAfterReset() {
    setTimeout(() => {
      const portalContainer = document.querySelector('.portal-container');
      const contentGrid = document.querySelector('.content-grid');
      
      if (portalContainer) {
        // Force layout recalculation by temporarily changing width
        const originalWidth = portalContainer.style.width;
        portalContainer.style.width = 'auto';
        
        // Trigger reflow
        portalContainer.offsetHeight;
        
        // Restore and ensure proper styling
        portalContainer.style.width = originalWidth || '';
        portalContainer.style.maxWidth = '1400px';
        portalContainer.style.margin = '0 auto';
        portalContainer.style.padding = '2rem';
      }
      
      if (contentGrid) {
        // Force grid recalculation
        contentGrid.style.display = 'block';
        contentGrid.offsetHeight; // Force reflow
        contentGrid.style.display = 'grid';
        contentGrid.style.gridTemplateColumns = '1fr 380px';
      }
      
      Logger.info('Layout fixed after session reset');
    }, 100);
  }

  // Conversation control methods
  resetToCurrentSession() {
    if (this.components.conversation) {
      this.components.conversation.resetToCurrentSession();
    }
  }

  continueFromHere(sessionId) {
    if (this.components.conversation) {
      this.components.conversation.continueFromHere(sessionId);
    }
  }

  findSimilarMessages() {
    if (this.components.conversation) {
      this.components.conversation.findSimilarMessages();
    }
  }

  // Get current app state
  getState() {
    return {
      sessionId: this.sessionId,
      isInitialized: this.isInitialized,
      state: StateManager.getState(),
      components: Object.keys(this.components)
    };
  }

  // Debug helpers
  debug() {
    console.group('🔧 Agentic App Debug Info');
    console.log('Session ID:', this.sessionId);
    console.log('Initialized:', this.isInitialized);
    console.log('Components:', Object.keys(this.components));
    console.log('State:', StateManager.getState());
    console.groupEnd();
  }

  // Cleanup
  destroy() {
    // Destroy components
    Object.values(this.components).forEach(component => {
      if (component.destroy) {
        component.destroy();
      }
    });
    
    // Save final state
    StateManager.saveToLocalStorage();
    
    this.isInitialized = false;
    Logger.info('App destroyed');
  }
}

// Auto-initialize when DOM is ready
let appInstance = null;

document.addEventListener('DOMContentLoaded', async () => {
  try {
    appInstance = new AgenticApp();
    await appInstance.init();
    
    // Make instance available globally for debugging
    window.agenticApp = appInstance;
    
  } catch (error) {
    Logger.error('Failed to initialize app:', error);
    ErrorHandler.handleError(error, 'App Initialization');
  }
});

// Export for manual initialization if needed
export default AgenticApp;