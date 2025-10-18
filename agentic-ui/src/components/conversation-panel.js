import { DomUtils } from '../utils/dom-utils.js';
import Logger from '../utils/logger.js';
import StateManager from '../services/state-manager.js';
import Services from '../services/api-service.js';
import { RichTextEditor } from './rich-text-editor.js';
import markdownRenderer from '../utils/markdownRenderer.js';

export class ConversationPanel {
  constructor(containerId) {
    this.containerId = containerId;
    this.container = DomUtils.getElementById(containerId);
    
    if (!this.container) {
      throw new Error(`Conversation panel container '${containerId}' not found`);
    }

    this.elements = {};
    this.isInitialized = false;
    this.richEditor = null;
    this.useRichEditor = false;
    this.memoryEnabled = true; // T7: Memory prelude enabled by default

    this.init();
  }

  init() {
    this.createElements();
    this.setupEventListeners();
    this.setupStateSubscriptions();
    this.startInputMonitor();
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

      <!-- T7: Memory Prelude Toggle -->
      <div class="memory-toggle-container">
        <span class="memory-toggle-label">
          <span>🧠</span> Memory Prelude
        </span>
        <div class="memory-toggle-switch active" id="memoryToggle"></div>
      </div>

      <div class="input-container">
        <div class="input-wrapper">
          <textarea class="message-input" id="messageInput"
            placeholder="Teil deine Gedanken, eine Idee oder stell eine Frage..." rows="1"></textarea>
          <div class="rich-editor-container" id="richEditorContainer" style="display: none;"></div>
        </div>
        <div class="input-controls">
          <button class="toggle-editor-btn" id="toggleEditor" title="Rich Text Editor umschalten">
            📝
          </button>
          <button class="send-button hover-glow" id="sendButton">
            <svg viewBox="0 0 24 24">
              <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
            </svg>
          </button>
        </div>
      </div>
    `;

    // Cache element references
    this.elements = {
      conversationArea: DomUtils.getElementById('conversationArea'),
      aiThinking: DomUtils.getElementById('aiThinking'),
      messageInput: DomUtils.getElementById('messageInput'),
      richEditorContainer: DomUtils.getElementById('richEditorContainer'),
      toggleEditor: DomUtils.getElementById('toggleEditor'),
      sendButton: DomUtils.getElementById('sendButton'),
      memoryToggle: DomUtils.getElementById('memoryToggle') // T7: Memory toggle element
    };
  }

  setupEventListeners() {
    // Send button click
    this.elements.sendButton.addEventListener('click', () => {
      this.sendMessage();
    });

    // Toggle editor button
    this.elements.toggleEditor.addEventListener('click', () => {
      this.toggleEditor();
    });

    // T7: Memory toggle
    this.elements.memoryToggle.addEventListener('click', () => {
      this.toggleMemory();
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

    // Rich editor send event
    this.elements.richEditorContainer.addEventListener('send', (e) => {
      this.sendMessage(e.detail.plainText);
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
      console.log('🔧 DEBUG: renderMessages triggered, ensuring input persists...');
      this.renderMessages(messages);
      
      // CRITICAL: Ensure input elements persist after rendering messages
      setTimeout(() => {
        console.log('🔧 DEBUG: Post-render input check...');
        this.ensureInputVisible();
      }, 50);
    });

    // Subscribe to conversation controls state
    StateManager.subscribe('conversation.showControls', (showControls) => {
      this.toggleConversationControls(showControls);
    });
  }

  toggleMemory() {
    this.memoryEnabled = !this.memoryEnabled;

    if (this.memoryEnabled) {
      this.elements.memoryToggle.classList.add('active');
      Logger.info('Memory prelude enabled');
    } else {
      this.elements.memoryToggle.classList.remove('active');
      Logger.info('Memory prelude disabled');
    }
  }

  toggleEditor() {
    this.useRichEditor = !this.useRichEditor;

    if (this.useRichEditor) {
      // Switch to rich text editor
      this.elements.messageInput.style.display = 'none';
      this.elements.richEditorContainer.style.display = 'block';
      this.elements.toggleEditor.textContent = '📄';
      this.elements.toggleEditor.title = 'Einfachen Texteditor verwenden';
      
      // Initialize rich editor if not exists
      if (!this.richEditor) {
        this.richEditor = new RichTextEditor('richEditorContainer', {
          placeholder: 'Teil deine Gedanken mit formatiertem Text...',
          maxLength: 2000
        });
      }
      
      this.richEditor.focus();
      Logger.info('Switched to rich text editor');
    } else {
      // Switch to simple textarea
      this.elements.messageInput.style.display = 'block';
      this.elements.richEditorContainer.style.display = 'none';
      this.elements.toggleEditor.textContent = '📝';
      this.elements.toggleEditor.title = 'Rich Text Editor verwenden';
      
      // Copy content if rich editor has content
      if (this.richEditor) {
        const richContent = this.richEditor.getPlainText();
        if (richContent) {
          this.elements.messageInput.value = richContent;
          this.richEditor.clear();
        }
      }
      
      this.elements.messageInput.focus();
      Logger.info('Switched to simple text editor');
    }
  }

  async sendMessage(overrideText = null) {
    let text;
    
    if (overrideText) {
      text = overrideText.trim();
    } else if (this.useRichEditor && this.richEditor) {
      text = this.richEditor.getPlainText().trim();
    } else {
      text = this.elements.messageInput.value.trim();
    }
    
    if (!text || StateManager.getState('ui.isAITyping')) return;

    try {
      // Clear input and update UI
      if (this.useRichEditor && this.richEditor) {
        this.richEditor.clear();
      } else {
        this.elements.messageInput.value = '';
        DomUtils.autoResize(this.elements.messageInput);
      }

      // Add user message to state
      const userMessage = {
        id: Date.now(),
        content: text,
        role: 'user',
        timestamp: new Date().toISOString()
      };
      
      StateManager.addMessage(userMessage);
      StateManager.setAITyping(true);

      // Send to API with memory prelude flag (T7)
      const sessionId = StateManager.getState('session.id');
      console.log('🔧 DEBUG: Sending message with sessionId:', sessionId);
      console.log('🔧 DEBUG: Message text:', text);
      console.log('🔧 DEBUG: Memory enabled:', this.memoryEnabled);

      const metadata = {
        enable_memory: this.memoryEnabled
      };

      const response = await Services.messages.sendMessage(sessionId, text, 'user', 'text', metadata);
      console.log('🔧 DEBUG: Full API Response:', JSON.stringify(response, null, 2));
      console.log('🔧 DEBUG: Response keys:', Object.keys(response));
      console.log('🔧 DEBUG: Response.success:', response.success);
      console.log('🔧 DEBUG: Response.content:', response.content);
      console.log('🔧 DEBUG: Response.role:', response.role);
      console.log('🔧 DEBUG: Response.ai_response:', response.ai_response);
      console.log('🔧 DEBUG: Response.fallback:', response.fallback);

      // Handle response - support both chat endpoint and fallback endpoint structures
      if (response.success) {
        let aiMessage;
        
        if (response.ai_response) {
          // Chat endpoint structure
          aiMessage = {
            id: Date.now() + 1,
            content: response.ai_response.content,
            role: 'assistant',
            timestamp: new Date().toISOString(),
            metadata: {
              contextUsed: response.ai_response.context_used,
              insightsExtracted: response.ai_response.insights_extracted
            }
          };
          
          // Update context indicators
          if (response.ai_response.context_used) {
            this.updateContextFromAPI(response.ai_response.context_used);
          }
        } else if (response.fallback && response.data) {
          // Fallback endpoint only created user message, no AI response
          console.log('🔧 DEBUG: Fallback endpoint used, no AI response generated');
          console.log('🔧 DEBUG: originalError was:', response.originalError);
          
          // The fallback endpoint doesn't provide AI responses
          // With the longer timeout, this should happen much less often
          throw new Error('Chat-Endpoint war zu langsam und ist auf Fallback gefallen, der keine AI-Antworten generiert. Bitte versuche es nochmal - mit dem längeren Timeout sollte es jetzt funktionieren.');
        } else if (response.content) {
          // Direct fallback response (unwrapped) - but this is actually USER content!
          console.log('🔧 DEBUG: Direct response detected, but this is likely USER input, not AI response');
          console.log('🔧 DEBUG: Response content:', response.content);
          console.log('🔧 DEBUG: Response role:', response.role);
          
          // Check if this response content is the same as user input (indicates backend issue)
          if (response.content === text) {
            throw new Error('API returned your input instead of an AI response. This indicates a backend problem. Please try again in a few moments.');
          }
          
          // If content is different from user input, treat as valid AI response
          aiMessage = {
            id: response.message_id || Date.now() + 1,
            content: response.content,
            role: 'assistant', 
            timestamp: response.created_at || new Date().toISOString(),
            metadata: {
              contextUsed: response.context_used || null,
              insightsExtracted: 0
            }
          };
          
          // Update context indicators if available
          if (response.context_used) {
            this.updateContextFromAPI(response.context_used);
          }
          
          console.log('🔧 DEBUG: Created AI message:', aiMessage);
          Logger.info('Using direct fallback response structure');
        } else {
          throw new Error('Invalid response structure: no ai_response or fallback data found');
        }
        
        StateManager.addMessage(aiMessage);
        Logger.success('AI response received and processed');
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
      
      // Ensure input is still there and focus it
      setTimeout(() => {
        console.log('🔧 DEBUG: Post-send cleanup - ensuring input visible...');
        this.ensureInputVisible();
        this.focus();
      }, 100);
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
    
    // Add highlighting if this message is highlighted
    if (message.isHighlighted) {
      messageDiv.classList.add('highlighted');
    }

    const contentDiv = DomUtils.createElement('div', 'message-content');

    if (message.role === 'assistant') {
      contentDiv.innerHTML = `
        <span class="ai-avatar">🤖</span>
        <div class="ai-response markdown-content">
          ${markdownRenderer.render(message.content)}
          ${message.metadata ? this.createContextBadge(message.metadata) : ''}
        </div>
      `;
    } else if (message.role === 'user') {
      contentDiv.innerHTML = `
        <div class="user-message">${DomUtils.sanitizeHTML(message.content)}</div>
        <span class="user-avatar">👤</span>
      `;
    } else {
      // For system messages, error messages, and other types, also use markdown rendering
      contentDiv.innerHTML = markdownRenderer.render(message.content);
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
      console.log('🔧 DEBUG: loadConversation called for sessionId:', sessionId);
      
      // Check if we already have messages loaded for this session
      const existingMessages = StateManager.getState('conversation.messages') || [];
      console.log('🔧 DEBUG: Existing messages count:', existingMessages.length);
      
      // If we already have messages loaded, don't reload (prevents duplicates)
      if (existingMessages.length > 0) {
        console.log('🔧 DEBUG: Messages already loaded, skipping reload');
        return;
      }
      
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

        console.log('🔧 DEBUG: Setting', messages.length, 'messages from API');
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

  // Toggle conversation controls
  toggleConversationControls(showControls) {
    const existingControls = this.container.querySelector('.conversation-controls');
    
    if (showControls && !existingControls) {
      const controlsDiv = DomUtils.createElement('div', 'conversation-controls');
      controlsDiv.innerHTML = `
        <button class="btn-reset-conversation hover-glow" onclick="window.agenticApp?.resetToCurrentSession?.()">
          🔄 Zurück zur aktuellen Session
        </button>
        <button class="btn-continue-conversation hover-glow" onclick="window.agenticApp?.continueFromHere?.('${StateManager.getState('conversation.viewingSession')}')">
          ▶️ Hier weitermachen
        </button>
        <button class="btn-find-similar hover-glow" onclick="window.agenticApp?.findSimilarMessages?.()">
          🔍 Ähnliche Messages
        </button>
      `;
      
      // Insert controls before input container
      const inputContainer = this.container.querySelector('.input-container');
      inputContainer.parentNode.insertBefore(controlsDiv, inputContainer);
      
    } else if (!showControls && existingControls) {
      existingControls.remove();
    }
  }

  // Reset to current session
  resetToCurrentSession() {
    StateManager.setState('conversation.showControls', false);
    StateManager.setState('conversation.viewingSession', null);
    this.loadConversation(); // Reload current session
    Logger.info('Reset to current session');
  }

  // Continue from viewed session
  continueFromHere(sessionId) {
    // Switch to the viewed session as the current session
    StateManager.setState('session.id', sessionId);
    StateManager.setState('conversation.showControls', false);
    StateManager.setState('conversation.viewingSession', null);
    Logger.info(`Continuing from session: ${sessionId}`);
  }

  // Find similar messages
  async findSimilarMessages() {
    const messages = StateManager.getState('conversation.messages');
    if (!messages || messages.length === 0) return;
    
    // Find the last user message
    const lastUserMessage = messages.reverse().find(msg => msg.role === 'user');
    if (lastUserMessage) {
      try {
        const response = await Services.api.get(`/api/analytics/messages/similar/${lastUserMessage.id}?limit=10`);
        if (response.similar_messages && response.similar_messages.length > 0) {
          const similarMessage = {
            id: Date.now(),
            content: `🔍 Gefunden ${response.similar_messages.length} ähnliche Messages aus anderen Conversations`,
            role: 'system',
            timestamp: new Date().toISOString()
          };
          StateManager.addMessage(similarMessage);
          
          // Add each similar message as context
          response.similar_messages.slice(0, 3).forEach((sim, index) => {
            const simMessage = {
              id: Date.now() + index + 1,
              content: `💬 ${Math.round(sim.similarity_score * 100)}% ähnlich: "${sim.content.substring(0, 200)}..."`,
              role: 'system',
              timestamp: new Date().toISOString()
            };
            StateManager.addMessage(simMessage);
          });
        }
      } catch (error) {
        Logger.error('Failed to find similar messages:', error);
      }
    }
  }

  // Clear conversation
  clearConversation() {
    StateManager.clearMessages();
    StateManager.setState('conversation.showControls', false);
    StateManager.setState('conversation.viewingSession', null);
    this.elements.conversationArea.innerHTML = `
      <div class="message system">
        <div class="message-content">
          Session wurde zurückgesetzt. Bereit für neue Erkenntnisse.
        </div>
      </div>
    `;
    Logger.info('Conversation cleared');
  }

  // Ensure input controls are visible and functional
  ensureInputVisible() {
    console.log('🔧 DEBUG: ensureInputVisible called');
    console.log('🔧 DEBUG: Container:', this.container);
    
    // Check if the input-container exists in DOM
    let inputContainer = this.container.querySelector('.input-container');
    console.log('🔧 DEBUG: inputContainer found:', !!inputContainer);
    
    // If input container doesn't exist, the panel was cleared, recreate ONLY input part
    if (!inputContainer) {
      console.log('🔧 DEBUG: Input container missing, creating...');
      
      const inputContainerHTML = `
        <div class="input-container">
          <div class="input-wrapper">
            <textarea class="message-input" id="messageInput"
              placeholder="Teil deine Gedanken, eine Idee oder stell eine Frage..." rows="1"></textarea>
            <div class="rich-editor-container" id="richEditorContainer" style="display: none;"></div>
          </div>
          <div class="input-controls">
            <button class="toggle-editor-btn" id="toggleEditor" title="Rich Text Editor umschalten">
              📝
            </button>
            <button class="send-button hover-glow" id="sendButton">
              <svg viewBox="0 0 24 24">
                <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
              </svg>
            </button>
          </div>
        </div>
      `;
      
      // Append to container (don't overwrite everything)
      this.container.insertAdjacentHTML('beforeend', inputContainerHTML);
      
      // Re-cache element references
      this.elements.messageInput = DomUtils.getElementById('messageInput');
      this.elements.sendButton = DomUtils.getElementById('sendButton');
      this.elements.richEditorContainer = DomUtils.getElementById('richEditorContainer');
      this.elements.toggleEditor = DomUtils.getElementById('toggleEditor');
      
      // Re-setup event listeners for new elements
      this.setupInputEventListeners();
      
      inputContainer = this.container.querySelector('.input-container');
      console.log('🔧 DEBUG: Input container recreated');
    }
    
    // Ensure visibility
    if (inputContainer) {
      inputContainer.style.display = 'flex';
      inputContainer.style.visibility = 'visible';
      inputContainer.style.opacity = '1';
    }
    
    // Also ensure individual elements are visible
    if (this.elements.messageInput) {
      console.log('🔧 DEBUG: Making messageInput visible');
      this.elements.messageInput.style.display = 'block';
      this.elements.messageInput.style.visibility = 'visible';
    }
    
    if (this.elements.sendButton) {
      console.log('🔧 DEBUG: Making sendButton visible');
      this.elements.sendButton.style.display = 'flex';
      this.elements.sendButton.style.visibility = 'visible';
      this.elements.sendButton.disabled = false;
    }
    
    Logger.info('Input controls ensured visible');
  }
  
  // Separate method to setup input event listeners
  setupInputEventListeners() {
    if (this.elements.sendButton) {
      this.elements.sendButton.addEventListener('click', () => {
        this.sendMessage();
      });
    }

    if (this.elements.toggleEditor) {
      this.elements.toggleEditor.addEventListener('click', () => {
        this.toggleEditor();
      });
    }

    if (this.elements.messageInput) {
      this.elements.messageInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
          e.preventDefault();
          this.sendMessage();
        }
      });

      this.elements.messageInput.addEventListener('input', () => {
        DomUtils.autoResize(this.elements.messageInput);
      });
    }

    if (this.elements.richEditorContainer) {
      this.elements.richEditorContainer.addEventListener('send', (e) => {
        this.sendMessage(e.detail.plainText);
      });
    }
    
    console.log('🔧 DEBUG: Input event listeners setup');
  }


  // Input monitor - checks every 2 seconds if input elements are still there
  startInputMonitor() {
    this.inputMonitorInterval = setInterval(() => {
      if (!this.isInitialized) return;
      
      const inputContainer = this.container.querySelector('.input-container');
      const messageInput = document.getElementById('messageInput');
      const sendButton = document.getElementById('sendButton');
      
      if (!inputContainer || !messageInput || !sendButton) {
        console.warn('🔧 DEBUG: Input elements missing! Auto-restoring...');
        this.ensureInputVisible();
      }
    }, 2000);
    
    console.log('🔧 DEBUG: Input monitor started');
  }

  // Focus input
  focus() {
    // First ensure input is visible
    this.ensureInputVisible();
    
    // Then focus
    if (this.useRichEditor && this.richEditor) {
      this.richEditor.focus();
    } else {
      this.elements.messageInput.focus();
    }
  }

  // Cleanup
  destroy() {
    if (this.richEditor) {
      this.richEditor.destroy();
      this.richEditor = null;
    }
    
    if (this.inputMonitorInterval) {
      clearInterval(this.inputMonitorInterval);
      this.inputMonitorInterval = null;
    }
    
    this.isInitialized = false;
    Logger.info('Conversation panel destroyed');
  }
}