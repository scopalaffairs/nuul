import { DomUtils } from '../utils/dom-utils.js';
import Logger from '../utils/logger.js';
import StateManager from '../services/state-manager.js';
import Services from '../services/api-service.js';

export class ConversationPanel {
  constructor(containerId) {
    this.containerId = containerId;
    this.container = DomUtils.getElementById(containerId);
    
    if (!this.container) {
      throw new Error(`Conversation panel container '${containerId}' not found`);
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
    
    Logger.info('Conversation panel initialized');
  }

  createElements() {
    this.container.innerHTML = `
      <div class="conversation-area" id="conversationArea">
        <div class="message system">
          <div class="message-content">
            Willkommen in deinem Raum der Erkenntnis. Teil deine Gedanken, Träume oder Fragen –
            ich bin hier, um zu verstehen und zu unterstützen.
          </div>
        </div>
      </div>

      <div class="ai-thinking" id="aiThinking" style="display: none;">
        <span class="ai-avatar">🤖</span>
        <span>denkt nach</span>
        <div class="thinking-dots">
          <div class="thinking-dot"></div>
          <div class="thinking-dot"></div>
          <div class="thinking-dot"></div>
        </div>
      </div>

      <div class="input-container">
        <textarea class="message-input" id="messageInput"
          placeholder="Teil deine Gedanken, eine Idee oder stell eine Frage..." rows="1"></textarea>
        <button class="send-button hover-glow" id="sendButton">
          <svg viewBox="0 0 24 24">
            <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
          </svg>
        </button>
      </div>
    `;

    // Cache element references
    this.elements = {
      conversationArea: DomUtils.getElementById('conversationArea'),
      aiThinking: DomUtils.getElementById('aiThinking'),
      messageInput: DomUtils.getElementById('messageInput'),
      sendButton: DomUtils.getElementById('sendButton')
    };
  }

  setupEventListeners() {
    // Send button click
    this.elements.sendButton.addEventListener('click', () => {
      this.sendMessage();
    });

    // Enter key to send (Shift+Enter for new line)
    this.elements.messageInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        this.sendMessage();
      }
    });

    // Auto-resize textarea
    this.elements.messageInput.addEventListener('input', () => {
      DomUtils.autoResize(this.elements.messageInput);
    });
  }

  setupStateSubscriptions() {
    // Subscribe to AI typing state
    StateManager.subscribe('ui.isAITyping', (isTyping) => {
      if (isTyping) {
        this.showAIThinking();
      } else {
        this.hideAIThinking();
      }
    });

    // Subscribe to new messages
    StateManager.subscribe('conversation.messages', (messages) => {
      this.renderMessages(messages);
    });
  }

  async sendMessage() {
    const text = this.elements.messageInput.value.trim();
    if (!text || StateManager.getState('ui.isAITyping')) return;

    try {
      // Clear input and update UI
      this.elements.messageInput.value = '';
      DomUtils.autoResize(this.elements.messageInput);

      // Add user message to state
      const userMessage = {
        id: Date.now(),
        content: text,
        role: 'user',
        timestamp: new Date().toISOString()
      };
      
      StateManager.addMessage(userMessage);
      StateManager.setAITyping(true);

      // Send to API
      const sessionId = StateManager.getState('session.id');
      const response = await Services.messages.sendMessage(sessionId, text);

      // Handle response
      if (response.success && response.ai_response) {
        const aiMessage = {
          id: Date.now() + 1,
          content: response.ai_response.content,
          role: 'assistant',
          timestamp: new Date().toISOString(),
          metadata: {
            contextUsed: response.ai_response.context_used,
            insightsExtracted: response.ai_response.insights_extracted
          }
        };
        
        StateManager.addMessage(aiMessage);

        // Update context indicators
        if (response.ai_response.context_used) {
          this.updateContextFromAPI(response.ai_response.context_used);
        }

        Logger.success('AI response received');
      } else {
        throw new Error(response.message || 'Failed to get AI response');
      }

    } catch (error) {
      Logger.error('Send message failed:', error);
      
      const errorMessage = {
        id: Date.now() + 1,
        content: `Entschuldigung, es gab einen Fehler: ${error.message}`,
        role: 'error',
        timestamp: new Date().toISOString()
      };
      
      StateManager.addMessage(errorMessage);
    } finally {
      StateManager.setAITyping(false);
      this.elements.messageInput.focus();
    }
  }

  renderMessages(messages) {
    // Clear existing messages
    this.elements.conversationArea.innerHTML = '';

    // Render each message
    messages.forEach(message => {
      this.addMessageElement(message);
    });

    DomUtils.scrollToBottom(this.elements.conversationArea);
  }

  addMessageElement(message) {
    const messageDiv = DomUtils.createElement('div', `message ${message.role}`);

    const contentDiv = DomUtils.createElement('div', 'message-content');

    if (message.role === 'assistant') {
      contentDiv.innerHTML = `
        <span class="ai-avatar">🤖</span>
        <div class="ai-response">
          ${DomUtils.formatText(message.content)}
          ${message.metadata ? this.createContextBadge(message.metadata) : ''}
        </div>
      `;
    } else if (message.role === 'user') {
      contentDiv.innerHTML = `
        <div class="user-message">${DomUtils.sanitizeHTML(message.content)}</div>
        <span class="user-avatar">👤</span>
      `;
    } else {
      contentDiv.innerHTML = DomUtils.formatText(message.content);
    }

    messageDiv.appendChild(contentDiv);
    this.elements.conversationArea.appendChild(messageDiv);
  }

  createContextBadge(metadata) {
    if (!metadata.contextUsed) return '';

    const context = metadata.contextUsed;
    const insights = metadata.insightsExtracted || 0;

    return `
      <div class="context-badge">
        <span class="badge-item">💬 ${context.recent_messages || 0}</span>
        <span class="badge-item">🧠 ${context.relevant_memories || 0}</span>
        <span class="badge-item">🔗 ${context.related_topics || 0}</span>
        ${insights > 0 ? `<span class="badge-item">✨ ${insights} Erkenntnisse</span>` : ''}
      </div>
    `;
  }

  updateContextFromAPI(contextUsed) {
    const stats = {
      memoryCount: contextUsed.recent_messages || 0,
      connectionCount: contextUsed.related_topics || 0,
      insightCount: StateManager.getState('session.insightCount')
    };
    
    if (contextUsed.relevant_memories > 0) {
      stats.insightCount += 1;
    }
    
    StateManager.updateSessionStats(stats);
  }

  showAIThinking() {
    DomUtils.show(this.elements.aiThinking);
    this.elements.sendButton.disabled = true;
  }

  hideAIThinking() {
    DomUtils.hide(this.elements.aiThinking);
    this.elements.sendButton.disabled = false;
  }

  // Load existing conversation
  async loadConversation() {
    try {
      const sessionId = StateManager.getState('session.id');
      const response = await Services.messages.getConversation(sessionId);
      
      if (response.messages && response.messages.length > 0) {
        // Clear system welcome message
        this.elements.conversationArea.innerHTML = '';
        
        // Convert API messages to component format
        const messages = response.messages.map(msg => ({
          id: msg.id || Date.now(),
          content: msg.content,
          role: msg.role,
          timestamp: msg.created_at || new Date().toISOString(),
          metadata: msg.meta || {}
        }));

        StateManager.setState('conversation.messages', messages);
        Logger.success(`Loaded ${messages.length} messages`);
      }
    } catch (error) {
      // Only log if it's not a 404 (which is expected for new sessions)
      if (error.message && !error.message.includes('404')) {
        Logger.warn('Could not load conversation history:', error.message);
      } else {
        Logger.debug('No existing conversation found (new session)');
      }
    }
  }

  // Clear conversation
  clearConversation() {
    StateManager.clearMessages();
    this.elements.conversationArea.innerHTML = `
      <div class="message system">
        <div class="message-content">
          Session wurde zurückgesetzt. Bereit für neue Erkenntnisse.
        </div>
      </div>
    `;
    Logger.info('Conversation cleared');
  }

  // Focus input
  focus() {
    this.elements.messageInput.focus();
  }

  // Cleanup
  destroy() {
    // Remove event listeners and cleanup
    this.isInitialized = false;
    Logger.info('Conversation panel destroyed');
  }
}