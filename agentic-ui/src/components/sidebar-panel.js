import { DomUtils } from '../utils/dom-utils.js';
import Logger from '../utils/logger.js';
import StateManager from '../services/state-manager.js';
import Services from '../services/api-service.js';

export class SidebarPanel {
  constructor(containerId) {
    this.containerId = containerId;
    this.container = DomUtils.getElementById(containerId);
    
    if (!this.container) {
      throw new Error(`Sidebar panel container '${containerId}' not found`);
    }

    this.elements = {};
    this.isInitialized = false;
    
    this.init();
  }

  init() {
    this.createElements();
    this.setupEventListeners();
    this.setupStateSubscriptions();
    this.isInitialized = true;
    
    Logger.info('Sidebar panel initialized');
  }

  createElements() {
    this.container.innerHTML = `
      <!-- Session Status -->
      <div class="control-panel glass-panel">
        <h3 class="panel-title">
          <span class="panel-icon">⚡</span>
          Session Status
        </h3>
        <div class="status-grid">
          <div class="status-item">
            <span class="status-value" id="messageCount">0</span>
            <div class="status-label">Nachrichten</div>
          </div>
          <div class="status-item">
            <span class="status-value" id="insightCount">0</span>
            <div class="status-label">Erkenntnisse</div>
          </div>
          <div class="status-item">
            <span class="status-value" id="connectionCount">0</span>
            <div class="status-label">Verbindungen</div>
          </div>
          <div class="status-item">
            <span class="status-value" id="memoryCount">0</span>
            <div class="status-label">Erinnerungen</div>
          </div>
        </div>
      </div>

      <!-- Tools -->
      <div class="control-panel glass-panel">
        <h3 class="panel-title">
          <span class="panel-icon">🧠</span>
          Werkzeuge
        </h3>
        <div class="action-buttons">
          <button class="action-button primary" id="extractInsights">
            <span>✨</span>
            Erkenntnisse extrahieren
          </button>
          <button class="action-button hover-lift" id="openDashboard">
            <span>📊</span>
            Analytics Dashboard
          </button>
          <button class="action-button hover-lift" id="exportKnowledge">
            <span>📄</span>
            Wissen exportieren
          </button>
          <button class="action-button hover-lift" id="clearSession">
            <span>🗑️</span>
            Session zurücksetzen
          </button>
        </div>
      </div>

      <!-- Context Awareness -->
      <div class="control-panel context-awareness">
        <h3 class="panel-title">
          <span class="panel-icon">🕸️</span>
          Kontext
        </h3>
        <div class="action-buttons">
          <button class="action-button hover-lift" id="showConnections">
            <span>🔗</span>
            Verbindungen anzeigen
          </button>
          <button class="action-button hover-lift" id="exploreMemory">
            <span>🧭</span>
            Gedächtnis erkunden
          </button>
        </div>
      </div>
    `;

    // Cache element references
    this.elements = {
      messageCount: DomUtils.getElementById('messageCount'),
      insightCount: DomUtils.getElementById('insightCount'),
      connectionCount: DomUtils.getElementById('connectionCount'),
      memoryCount: DomUtils.getElementById('memoryCount'),
      extractInsights: DomUtils.getElementById('extractInsights'),
      openDashboard: DomUtils.getElementById('openDashboard'),
      exportKnowledge: DomUtils.getElementById('exportKnowledge'),
      clearSession: DomUtils.getElementById('clearSession'),
      showConnections: DomUtils.getElementById('showConnections'),
      exploreMemory: DomUtils.getElementById('exploreMemory')
    };
  }

  setupEventListeners() {
    // Tools buttons
    this.elements.extractInsights.addEventListener('click', () => {
      this.extractInsights();
    });

    this.elements.openDashboard.addEventListener('click', () => {
      this.openDashboard();
    });

    this.elements.exportKnowledge.addEventListener('click', () => {
      this.exportKnowledge();
    });

    this.elements.clearSession.addEventListener('click', () => {
      this.clearSession();
    });

    // Context buttons
    this.elements.showConnections.addEventListener('click', () => {
      this.showConnections();
    });

    this.elements.exploreMemory.addEventListener('click', () => {
      this.exploreMemory();
    });
  }

  setupStateSubscriptions() {
    // Subscribe to session stats updates
    StateManager.subscribe('session', (sessionState) => {
      this.updateStatusDisplay(sessionState);
    });
  }

  updateStatusDisplay(sessionState) {
    this.elements.messageCount.textContent = sessionState.messageCount || 0;
    this.elements.insightCount.textContent = sessionState.insightCount || 0;
    this.elements.connectionCount.textContent = sessionState.connectionCount || 0;
    this.elements.memoryCount.textContent = sessionState.memoryCount || 0;
  }

  async extractInsights() {
    try {
      this.addSystemMessage('🧠 Extrahiere Erkenntnisse aus unserem Gespräch...');

      const sessionId = StateManager.getState('session.id');
      const response = await Services.messages.getInsights(sessionId, 20);

      if (response.insights && response.insights.length > 0) {
        const newInsightCount = response.insights.length;
        const currentInsightCount = StateManager.getState('session.insightCount');
        
        StateManager.setState('session.insightCount', currentInsightCount + newInsightCount);

        this.addSystemMessage(
          `✨ ${newInsightCount} neue Erkenntnisse extrahiert! Verbindungen zwischen deinen Gedanken wurden entdeckt.`,
          'success'
        );

        // Show sample insights
        const sampleInsights = response.insights.slice(0, 2);
        sampleInsights.forEach(insight => {
          if (insight.type === 'cross_domain_connection') {
            this.addSystemMessage(
              `🔗 Verbindung entdeckt: ${insight.concepts?.join(' ↔ ')} - ${insight.connection_type}`,
              'system'
            );
          }
        });

        Logger.success(`Extracted ${newInsightCount} insights`);
      } else {
        this.addSystemMessage(
          '💭 Noch keine Erkenntnisse gefunden. Führe mehr Gespräche für tiefere Einsichten!',
          'system'
        );
      }
    } catch (error) {
      Logger.error('Insight extraction failed:', error);
      this.addSystemMessage('❌ Konnte Erkenntnisse nicht extrahieren', 'error');
    }
  }

  openDashboard() {
    Logger.info('Opening analytics dashboard');
    
    // Import dashboard dynamically to avoid circular dependencies
    import('../dashboard.js').then(({ DashboardModule }) => {
      const dashboard = new DashboardModule();
      dashboard.show();
    }).catch(error => {
      Logger.error('Failed to load dashboard:', error);
      this.addSystemMessage('❌ Dashboard konnte nicht geladen werden', 'error');
    });
  }

  async exportKnowledge() {
    try {
      this.addSystemMessage('📄 Erstelle Wissens-Dokument...', 'system');

      const sessionId = StateManager.getState('session.id');
      const response = await fetch(
        `http://localhost:8000/api/messages/extract-knowledge?session_id=${sessionId}&format_type=markdown`,
        { method: 'POST' }
      );

      if (response.ok) {
        const data = await response.json();
        
        DomUtils.downloadFile(
          data.document,
          `knowledge_${sessionId.substring(-8)}.md`,
          'text/markdown'
        );

        this.addSystemMessage(
          `✅ Wissens-Dokument erstellt! ${data.message_count} Nachrichten und ${data.insight_count} Erkenntnisse wurden extrahiert.`,
          'success'
        );

        Logger.success('Knowledge document exported');
      } else {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }
    } catch (error) {
      Logger.error('Knowledge export failed:', error);
      this.addSystemMessage('❌ Konnte Wissens-Dokument nicht erstellen', 'error');
    }
  }

  clearSession() {
    const confirmed = confirm('Möchtest du wirklich die aktuelle Session zurücksetzen?');
    if (confirmed) {
      // Reset state
      StateManager.reset();
      
      // Generate new session ID
      const newSessionId = DomUtils.generateSessionId();
      StateManager.initializeSession(newSessionId);
      
      // Clear conversation
      StateManager.clearMessages();
      
      this.addSystemMessage(
        'Session wurde zurückgesetzt. Bereit für neue Erkenntnisse.',
        'system'
      );

      Logger.info('Session cleared and reset');
    }
  }

  async showConnections() {
    try {
      this.addSystemMessage('🔗 Analysiere Verbindungen zwischen deinen Gedanken...', 'system');

      const response = await Services.analytics.search('*', 5, 'dynamic');

      if (response.results && response.results.length > 0) {
        const connectionCount = response.results.length;
        StateManager.setState('session.connectionCount', connectionCount);

        this.addSystemMessage(
          `🕸️ ${connectionCount} thematische Verbindungen in deinem Wissensnetzwerk gefunden.`,
          'success'
        );

        Logger.success(`Found ${connectionCount} connections`);
      } else {
        this.addSystemMessage('🤔 Noch keine Verbindungen gefunden. Mehr Inhalte helfen beim Aufbau des Netzwerks.', 'system');
      }
    } catch (error) {
      Logger.error('Connection analysis failed:', error);
      this.addSystemMessage('❌ Konnte Verbindungen nicht laden', 'error');
    }
  }

  async exploreMemory() {
    try {
      this.addSystemMessage('🧭 Durchsuche dein Gedächtnis nach relevanten Erinnerungen...', 'system');

      const sessionId = StateManager.getState('session.id');
      const response = await Services.messages.getConversation(sessionId);

      const memoryItems = response.messages?.length || 0;
      StateManager.setState('session.memoryCount', memoryItems);

      this.addSystemMessage(
        `💡 ${memoryItems} Erinnerungen in deinem Wissensspeicher gefunden und mit dem aktuellen Kontext verknüpft.`,
        'success'
      );

      Logger.success(`Explored memory: ${memoryItems} items`);
    } catch (error) {
      Logger.error('Memory exploration failed:', error);
      this.addSystemMessage('❌ Konnte Gedächtnis nicht erkunden', 'error');
    }
  }

  addSystemMessage(content, type = 'system') {
    const message = {
      id: Date.now(),
      content,
      role: type,
      timestamp: new Date().toISOString()
    };
    
    StateManager.addMessage(message);
  }

  // Public API
  updateStats(stats) {
    StateManager.updateSessionStats(stats);
  }

  getStats() {
    return StateManager.getState('session');
  }

  // Cleanup
  destroy() {
    this.isInitialized = false;
    Logger.info('Sidebar panel destroyed');
  }
}