// Refactored main.js - Clean entry point using modular architecture
import "./styles/styles.css";
import AgenticApp from './app.js';
import Logger from './utils/logger.js';
import { WellnessDashboard } from './wellness-dashboard.js';
import { RelatedContentWidget } from './components/related-content-widget.js';
import { KnowledgeGraphExplorer } from './knowledge-graph-explorer.js';
import enhanceWithKBIntegration from './knowledge-graph-kb-integration.js';

// Simple initialization that leverages the new modular structure
class RefactoredMainInterface {
  constructor() {
    this.app = null;
    this.init();
  }

  async init() {
    try {
      Logger.system('Starting Agentic Interface...');
      
      // Create and initialize the main app
      this.app = new AgenticApp();
      await this.app.init();
      
      // Initialize wellness dashboard
      this.wellnessDashboard = new WellnessDashboard();
      window.wellnessDashboard = this.wellnessDashboard;

      // Initialize Related Content Widget
      this.relatedContentWidget = new RelatedContentWidget();
      window.relatedContentWidget = this.relatedContentWidget;

      // Initialize Knowledge Graph Explorer
      this.knowledgeGraphExplorer = new KnowledgeGraphExplorer();
      window.knowledgeGraphExplorer = this.knowledgeGraphExplorer;

      // Enhance Knowledge Graph with KB integration
      setTimeout(() => {
        enhanceWithKBIntegration(this.knowledgeGraphExplorer);
        Logger.success('Knowledge Graph enhanced with KB integration');
      }, 100);

      // Setup wellness button
      this.setupWellnessButton();

      // Make methods available for backward compatibility
      this.setupBackwardCompatibility();

      Logger.success('Refactored Agentic Interface loaded successfully! 🧠✨');
      
    } catch (error) {
      Logger.error('Failed to initialize interface:', error);
      this.showErrorState(error);
    }
  }

  setupWellnessButton() {
    const wellnessBtn = document.getElementById('openWellness');
    if (wellnessBtn) {
      wellnessBtn.addEventListener('click', () => {
        this.wellnessDashboard.show();
      });
      
      // Add CSS for the wellness button
      const style = document.createElement('style');
      style.textContent = `
        .wellness-btn {
          background: rgba(16, 185, 129, 0.1);
          border: 1px solid rgba(16, 185, 129, 0.3);
          color: #10b981;
          padding: 8px 12px;
          border-radius: 6px;
          cursor: pointer;
          transition: all 0.2s ease;
          font-size: 1rem;
          margin-left: 12px;
        }
        .wellness-btn:hover {
          background: rgba(16, 185, 129, 0.2);
          transform: translateY(-1px);
        }
      `;
      document.head.appendChild(style);
    }
  }

  // Setup methods for backward compatibility with existing code
  setupBackwardCompatibility() {
    // Expose common methods globally for any existing integrations
    window.agenticInterface = {
      sendMessage: (message) => this.app.sendMessage(message),
      extractInsights: () => this.app.extractInsights(),
      openDashboard: () => this.app.openDashboard(),
      exportKnowledge: () => this.app.exportKnowledge(),
      clearSession: () => this.app.clearSession(),
      search: (query) => this.app.search(query),
      openWellness: () => this.wellnessDashboard.show(),
      openRelatedContent: (messageId) => this.relatedContentWidget.show(messageId),
      openKnowledgeGraph: () => this.knowledgeGraphExplorer.show(),

      // State access
      getState: () => this.app.getState(),
      
      // Debug methods
      debug: () => this.app.debug(),
      
      // Legacy property access
      get sessionId() { return this.app.sessionId; },
      get messageCount() { return this.app.getState().state.session.messageCount; },
      get insightCount() { return this.app.getState().state.session.insightCount; }
    };

    // Dashboard and cluster explorer compatibility
    window.dashboard = this.app.components?.sidebar || null;
    window.clusterExplorer = null; // Will be set when dashboard is opened
  }

  showErrorState(error) {
    document.body.innerHTML = `
      <div class="error-state">
        <div class="error-container">
          <h1>🚨 Initialization Failed</h1>
          <p>The Agentic Interface could not be initialized.</p>
          <details>
            <summary>Error Details</summary>
            <pre>${error.message}\n${error.stack}</pre>
          </details>
          <button onclick="location.reload()">Retry</button>
        </div>
      </div>
      <style>
        .error-state {
          display: flex;
          align-items: center;
          justify-content: center;
          min-height: 100vh;
          padding: 2rem;
          background: linear-gradient(135deg, #0a0b0d 0%, #1a1d21 50%, #2a2f35 100%);
          color: #f8fafc;
        }
        .error-container {
          max-width: 500px;
          text-align: center;
          background: rgba(239, 68, 68, 0.1);
          border: 1px solid rgba(239, 68, 68, 0.3);
          border-radius: 12px;
          padding: 2rem;
        }
        .error-container h1 {
          margin: 0 0 1rem 0;
          color: #fecaca;
        }
        .error-container button {
          background: #3b82f6;
          border: none;
          color: white;
          padding: 0.5rem 1rem;
          border-radius: 8px;
          cursor: pointer;
          margin-top: 1rem;
        }
        details {
          margin-top: 1rem;
          text-align: left;
        }
        pre {
          background: rgba(0,0,0,0.3);
          padding: 1rem;
          border-radius: 4px;
          font-size: 0.8rem;
          overflow: auto;
        }
      </style>
    `;
  }
}

// Initialize when DOM is loaded
let mainInterface;

document.addEventListener('DOMContentLoaded', () => {
  mainInterface = new RefactoredMainInterface();
});

export default RefactoredMainInterface;