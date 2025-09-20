import { DomUtils } from '../utils/dom-utils.js';
import Logger from '../utils/logger.js';
import StateManager from '../services/state-manager.js';
import Services from '../services/api-service.js';
import markdownRenderer from '../utils/markdownRenderer.js';
import TokenRenderer from '../utils/token-renderer.js';

/**
 * ConversationViewer - Production-ready conversation display component
 * 
 * Features:
 * - Full conversation threading and chronological display
 * - Message classification and tag display
 * - Rich text rendering with markdown support
 * - Context indicators and metadata
 * - Export and sharing functionality
 * - Responsive design for all devices
 * - Accessibility compliance
 */
export class ConversationViewer {
  constructor(containerId, options = {}) {
    this.containerId = containerId;
    this.container = DomUtils.getElementById(containerId);
    
    if (!this.container) {
      throw new Error(`Conversation viewer container '${containerId}' not found`);
    }

    this.options = {
      showMetadata: true,
      enableExport: true,
      autoScroll: true,
      highlightSearchTerms: true,
      maxMessagesPerPage: 50,
      ...options
    };

    this.elements = {};
    this.isInitialized = false;
    this.currentConversation = null;
    this.currentPage = 1;
    this.searchTerms = [];
    
    this.init();
  }

  init() {
    this.createElements();
    this.setupEventListeners();
    this.isInitialized = true;
    
    Logger.info('Conversation viewer initialized');
  }

  createElements() {
    this.container.innerHTML = `
      <div class="conversation-viewer" id="conversationViewer">
        <div class="conversation-header" id="conversationHeader">
          <div class="header-content">
            <div class="conversation-title">
              <h2 id="conversationTitle">Conversation</h2>
              <span class="conversation-meta" id="conversationMeta"></span>
            </div>
            <div class="conversation-actions">
              <button class="btn-action" id="btnExport" title="Conversation exportieren">
                <svg viewBox="0 0 24 24" width="16" height="16">
                  <path d="M19 9h-4V3H9v6H5l7 7 7-7zM5 18v2h14v-2H5z"/>
                </svg>
                Export
              </button>
              <button class="btn-action" id="btnShare" title="Conversation teilen">
                <svg viewBox="0 0 24 24" width="16" height="16">
                  <path d="M18 16.08c-.76 0-1.44.3-1.96.77L8.91 12.7c.05-.23.09-.46.09-.7s-.04-.47-.09-.7l7.05-4.11c.54.5 1.25.81 2.04.81 1.66 0 3-1.34 3-3s-1.34-3-3-3-3 1.34-3 3c0 .24.04.47.09.7L8.04 9.81C7.5 9.31 6.79 9 6 9c-1.66 0-3 1.34-3 3s1.34 3 3 3c.79 0 1.5-.31 2.04-.81l7.12 4.16c-.05.21-.08.43-.08.65 0 1.61 1.31 2.92 2.92 2.92s2.92-1.31 2.92-2.92-1.31-2.92-2.92-2.92z"/>
                </svg>
                Teilen
              </button>
              <button class="btn-action btn-close" id="btnClose" title="Schließen">
                <svg viewBox="0 0 24 24" width="16" height="16">
                  <path d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
                </svg>
              </button>
            </div>
          </div>
          <div class="conversation-stats" id="conversationStats">
            <!-- Stats will be populated here -->
          </div>
        </div>

        <div class="conversation-body" id="conversationBody">
          <div class="messages-container" id="messagesContainer">
            <!-- Messages will be populated here -->
          </div>
          
          <div class="conversation-pagination" id="conversationPagination" style="display: none;">
            <button class="btn-page" id="btnPrevPage" disabled>← Vorherige</button>
            <span class="page-info" id="pageInfo">Seite 1</span>
            <button class="btn-page" id="btnNextPage">Nächste →</button>
          </div>
        </div>

        <div class="conversation-footer" id="conversationFooter">
          <div class="footer-actions">
            <button class="btn-secondary" id="btnBackToSearch">
              <svg viewBox="0 0 24 24" width="16" height="16">
                <path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.42-1.41L7.83 13H20v-2z"/>
              </svg>
              Zurück zur Suche
            </button>
            <button class="btn-primary" id="btnContinueHere">
              <svg viewBox="0 0 24 24" width="16" height="16">
                <path d="M8 5v14l11-7z"/>
              </svg>
              Hier weitermachen
            </button>
          </div>
        </div>
      </div>
    `;

    // Cache element references
    this.elements = {
      viewer: DomUtils.getElementById('conversationViewer'),
      title: DomUtils.getElementById('conversationTitle'),
      meta: DomUtils.getElementById('conversationMeta'),
      stats: DomUtils.getElementById('conversationStats'),
      messagesContainer: DomUtils.getElementById('messagesContainer'),
      pagination: DomUtils.getElementById('conversationPagination'),
      pageInfo: DomUtils.getElementById('pageInfo'),
      btnExport: DomUtils.getElementById('btnExport'),
      btnShare: DomUtils.getElementById('btnShare'),
      btnClose: DomUtils.getElementById('btnClose'),
      btnPrevPage: DomUtils.getElementById('btnPrevPage'),
      btnNextPage: DomUtils.getElementById('btnNextPage'),
      btnBackToSearch: DomUtils.getElementById('btnBackToSearch'),
      btnContinueHere: DomUtils.getElementById('btnContinueHere')
    };
  }

  setupEventListeners() {
    // Export conversation
    this.elements.btnExport.addEventListener('click', () => {
      this.exportConversation();
    });

    // Share conversation
    this.elements.btnShare.addEventListener('click', () => {
      this.shareConversation();
    });

    // Close viewer
    this.elements.btnClose.addEventListener('click', () => {
      this.hide();
    });

    // Pagination
    this.elements.btnPrevPage.addEventListener('click', () => {
      this.goToPage(this.currentPage - 1);
    });

    this.elements.btnNextPage.addEventListener('click', () => {
      this.goToPage(this.currentPage + 1);
    });

    // Footer actions
    this.elements.btnBackToSearch.addEventListener('click', () => {
      this.backToSearch();
    });

    this.elements.btnContinueHere.addEventListener('click', () => {
      this.continueFromHere();
    });

    // Keyboard shortcuts
    document.addEventListener('keydown', (e) => {
      if (!this.isVisible()) return;
      
      // Escape to close
      if (e.key === 'Escape') {
        this.hide();
      }
      
      // Arrow keys for navigation
      if (e.key === 'ArrowLeft' && !this.elements.btnPrevPage.disabled) {
        this.goToPage(this.currentPage - 1);
      } else if (e.key === 'ArrowRight' && !this.elements.btnNextPage.disabled) {
        this.goToPage(this.currentPage + 1);
      }
    });
  }

  async loadConversation(sessionId, options = {}) {
    try {
      console.log('🚀 ConversationViewer.loadConversation called');
      console.log('  📋 Session ID:', sessionId);
      console.log('  ⚙️ Options:', options);
      
      Logger.info(`Loading conversation for session: ${sessionId}`);
      
      // Clear previous conversation data FIRST
      console.log('  🧹 Clearing previous conversation...');
      this.currentConversation = null;
      this.searchTerms = [];
      this.currentPage = 1;
      
      this.showLoadingState();
      this.show();
      
      console.log('  📺 Viewer should now be visible');
      console.log('  🌐 Calling API to get conversation...');

      const response = await Services.messages.getConversation(sessionId);
      
      console.log('  📡 API Response:', response);
      console.log('  📊 Messages count:', response.messages ? response.messages.length : 'undefined');
      
      if (!response.messages || response.messages.length === 0) {
        console.log('  ⚠️ No messages found, showing empty state');
        this.showEmptyState();
        return;
      }

      this.currentConversation = {
        sessionId,
        messages: response.messages,
        meta: response.meta || {},
        ...options
      };

      this.searchTerms = options.searchTerms || [];
      console.log('  🔍 Search terms for highlighting:', this.searchTerms);
      
      console.log('  🎨 Rendering conversation...');
      this.renderConversation();
      
      Logger.success(`Loaded conversation with ${response.messages.length} messages`);
      console.log('  ✅ Conversation loaded successfully');

    } catch (error) {
      Logger.error('Failed to load conversation:', error);
      console.error('  ❌ Error loading conversation:', error);
      this.showErrorState(error.message);
    }
  }

  renderConversation() {
    if (!this.currentConversation) return;

    const { sessionId, messages, meta, highlightMessageId } = this.currentConversation;

    // Update header
    this.elements.title.textContent = meta.title || `Conversation ${sessionId.substring(0, 8)}`;
    this.elements.meta.innerHTML = `
      <span class="session-id">Session: ${sessionId.substring(0, 8)}</span>
      <span class="message-count">${messages.length} Nachrichten</span>
      ${meta.created_at ? `<span class="created-date">Erstellt: ${this.formatDate(meta.created_at)}</span>` : ''}
    `;

    // Update stats
    this.renderStats(messages);

    // Paginate messages if needed
    const totalPages = Math.ceil(messages.length / this.options.maxMessagesPerPage);
    const startIndex = (this.currentPage - 1) * this.options.maxMessagesPerPage;
    const endIndex = startIndex + this.options.maxMessagesPerPage;
    const pageMessages = messages.slice(startIndex, endIndex);

    // Render messages
    this.renderMessages(pageMessages, highlightMessageId);

    // Update pagination
    this.updatePagination(totalPages);

    // Auto-scroll to highlighted message or bottom
    if (highlightMessageId) {
      setTimeout(() => {
        const highlightedMsg = this.elements.messagesContainer.querySelector(`[data-message-id="${highlightMessageId}"]`);
        if (highlightedMsg) {
          highlightedMsg.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
      }, 100);
    } else if (this.options.autoScroll) {
      setTimeout(() => {
        DomUtils.scrollToBottom(this.elements.messagesContainer);
      }, 100);
    }
  }

  renderStats(messages) {
    const userMessages = messages.filter(msg => msg.role === 'user').length;
    const aiMessages = messages.filter(msg => msg.role === 'assistant').length;
    const totalTags = messages.reduce((acc, msg) => {
      if (msg.classification && msg.classification.tags) {
        return acc + msg.classification.tags.length;
      }
      return acc;
    }, 0);

    this.elements.stats.innerHTML = `
      <div class="stat-item">
        <span class="stat-icon">👤</span>
        <span class="stat-value">${userMessages}</span>
        <span class="stat-label">Benutzer</span>
      </div>
      <div class="stat-item">
        <span class="stat-icon">🤖</span>
        <span class="stat-value">${aiMessages}</span>
        <span class="stat-label">KI</span>
      </div>
      <div class="stat-item">
        <span class="stat-icon">🏷️</span>
        <span class="stat-value">${totalTags}</span>
        <span class="stat-label">Tags</span>
      </div>
    `;
  }

  renderMessages(messages, highlightMessageId = null) {
    // Clear container first
    this.elements.messagesContainer.innerHTML = '';

    // Create document fragment for better performance
    const fragment = document.createDocumentFragment();

    messages.forEach(message => {
      const isHighlighted = message.id === highlightMessageId;
      const messageEl = this.createMessageElement(message, isHighlighted);
      fragment.appendChild(messageEl);
    });

    this.elements.messagesContainer.appendChild(fragment);

    // Add copy buttons to code blocks
    this.addCopyButtons();
  }

  createMessageElement(message, isHighlighted = false) {
    const timestamp = this.formatTimestamp(message.created_at);
    const highlightClass = isHighlighted ? 'message-highlighted' : '';
    const avatarIcon = message.role === 'user' ? '👤' : message.role === 'assistant' ? '🤖' : '📄';

    // Create main message wrapper
    const messageWrapper = DomUtils.createElement('div', {
      class: `message-wrapper ${message.role} ${highlightClass}`,
      'data-message-id': message.id
    });

    // Create message header
    const messageHeader = DomUtils.createElement('div', { class: 'message-header' });
    messageHeader.innerHTML = `
      <div class="message-avatar">${avatarIcon}</div>
      <div class="message-info">
        <span class="message-role">${this.getRoleDisplayName(message.role)}</span>
        <span class="message-timestamp">${timestamp}</span>
      </div>
    `;

    // Create message content container with markdown styling
    const messageContentContainer = DomUtils.createElement('div', { class: 'message-content markdown-content' });

    // Process message content with token rendering and other enhancements
    let processedContent = message.content;

    // Apply search term highlighting first (before token rendering)
    if (this.searchTerms.length > 0 && this.options.highlightSearchTerms) {
      this.searchTerms.forEach(term => {
        processedContent = DomUtils.highlightSearchTerms(processedContent, term);
      });
    }

    // Check if content has image tokens
    if (TokenRenderer.hasImageTokens(processedContent)) {
      // Use token renderer for content with image tokens
      Logger.debug(`Rendering message with image tokens: ${message.id}`);

      // For assistant messages, we need to handle markdown AND tokens
      if (message.role === 'assistant') {
        // First render markdown, then handle tokens in the result
        const markdownHTML = markdownRenderer.render(processedContent);

        // Create a temporary container to work with the HTML
        const tempDiv = document.createElement('div');
        tempDiv.innerHTML = markdownHTML;

        // Process text nodes for tokens
        this.processTextNodesForTokens(tempDiv);

        // Add the processed content
        while (tempDiv.firstChild) {
          messageContentContainer.appendChild(tempDiv.firstChild);
        }
      } else {
        // For user messages, render tokens directly
        TokenRenderer.renderToElement(processedContent, messageContentContainer, {
          imageKind: 'fit_1024',
          imageClass: 'message-image',
          preserveWhitespace: true
        });
      }
    } else {
      // No image tokens - use standard rendering
      if (message.role === 'assistant') {
        // Render markdown and set as innerHTML (this ensures proper HTML parsing)
        const markdownHTML = markdownRenderer.render(processedContent);
        messageContentContainer.innerHTML = markdownHTML;
      } else {
        // Format plain text for user messages
        const formattedText = DomUtils.formatText(processedContent);
        messageContentContainer.innerHTML = formattedText;
      }
    }

    // Create classification section
    const classificationElement = this.createClassificationElement(message.classification);

    // Create message actions
    const messageActions = DomUtils.createElement('div', { class: 'message-actions' });
    messageActions.innerHTML = `
      <button class="btn-message-action" title="Nachricht kopieren">
        <svg viewBox="0 0 24 24" width="14" height="14">
          <path d="M16 1H4c-1.1 0-2 .9-2 2v14h2V3h12V1zm3 4H8c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h11c1.1 0 2-.9 2-2V7c0-1.1-.9-2-2-2zm0 16H8V7h11v14z"/>
        </svg>
      </button>
      <button class="btn-message-action" title="Ähnliches suchen">
        <svg viewBox="0 0 24 24" width="14" height="14">
          <path d="M15.5 14h-.79l-.28-.27C15.41 12.59 16 11.11 16 9.5 16 5.91 13.09 3 9.5 3S3 5.91 3 9.5 5.91 16 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/>
        </svg>
      </button>
    `;

    // Add event listeners for actions
    const copyBtn = messageActions.querySelector('.btn-message-action:first-child');
    const searchBtn = messageActions.querySelector('.btn-message-action:last-child');

    copyBtn.addEventListener('click', () => {
      navigator.clipboard.writeText(message.content).then(() => {
        const originalIcon = copyBtn.innerHTML;
        copyBtn.innerHTML = '✅';
        setTimeout(() => {
          copyBtn.innerHTML = originalIcon;
        }, 1000);
      });
    });

    searchBtn.addEventListener('click', () => {
      if (window.agenticApp?.search) {
        window.agenticApp.search(message.content.substring(0, 50));
      }
    });

    // Assemble the complete message element
    messageWrapper.appendChild(messageHeader);
    messageWrapper.appendChild(messageContentContainer);
    if (classificationElement) {
      messageWrapper.appendChild(classificationElement);
    }
    messageWrapper.appendChild(messageActions);

    return messageWrapper;
  }

  createClassificationElement(classification) {
    if (!classification || !this.options.showMetadata) return null;

    const { intent, confidence, summary, tags } = classification;

    const classificationDiv = DomUtils.createElement('div', { class: 'message-classification' });

    if (intent) {
      const intentDiv = DomUtils.createElement('div', { class: 'classification-intent' });
      intentDiv.innerHTML = `
        <span class="intent-label">Intent:</span>
        <span class="intent-value">${intent}</span>
        ${confidence ? `<span class="confidence-score">${Math.round(confidence)}%</span>` : ''}
      `;
      classificationDiv.appendChild(intentDiv);
    }

    if (summary) {
      const summaryDiv = DomUtils.createElement('div', { class: 'classification-summary' });
      summaryDiv.innerHTML = `
        <span class="summary-label">Zusammenfassung:</span>
        <span class="summary-value">${summary}</span>
      `;
      classificationDiv.appendChild(summaryDiv);
    }

    if (tags && tags.length > 0) {
      const tagsDiv = DomUtils.createElement('div', { class: 'classification-tags' });
      tags.forEach(tag => {
        const tagSpan = DomUtils.createElement('span', { class: 'tag' });
        tagSpan.textContent = tag;
        tagsDiv.appendChild(tagSpan);
      });
      classificationDiv.appendChild(tagsDiv);
    }

    return classificationDiv.children.length > 0 ? classificationDiv : null;
  }

  /**
   * Process text nodes within an element to handle image tokens
   * This is used when markdown has already been rendered but we need to handle tokens
   * @param {HTMLElement} element - Element to process
   */
  processTextNodesForTokens(element) {
    const walker = document.createTreeWalker(
      element,
      NodeFilter.SHOW_TEXT,
      null,
      false
    );

    const textNodes = [];
    let node;
    while (node = walker.nextNode()) {
      textNodes.push(node);
    }

    textNodes.forEach(textNode => {
      const content = textNode.textContent;
      if (TokenRenderer.hasImageTokens(content)) {
        // Create a fragment with token-rendered content
        const fragment = TokenRenderer.renderWithMediaTokens(content, {
          imageKind: 'fit_1024',
          imageClass: 'message-image'
        });

        // Replace the text node with the fragment
        const parent = textNode.parentNode;
        parent.insertBefore(fragment, textNode);
        parent.removeChild(textNode);
      }
    });
  }

  getRoleDisplayName(role) {
    const roleNames = {
      user: 'Du',
      assistant: 'KI Assistent',
      system: 'System'
    };
    return roleNames[role] || role;
  }

  formatTimestamp(dateString) {
    if (!dateString) return '';
    return new Date(dateString).toLocaleString('de-DE', {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  }

  formatDate(dateString) {
    if (!dateString) return '';
    return new Date(dateString).toLocaleDateString('de-DE', {
      year: 'numeric',
      month: 'long',
      day: 'numeric'
    });
  }

  updatePagination(totalPages) {
    if (totalPages <= 1) {
      this.elements.pagination.style.display = 'none';
      return;
    }

    this.elements.pagination.style.display = 'flex';
    this.elements.pageInfo.textContent = `Seite ${this.currentPage} von ${totalPages}`;
    this.elements.btnPrevPage.disabled = this.currentPage <= 1;
    this.elements.btnNextPage.disabled = this.currentPage >= totalPages;
  }

  goToPage(page) {
    if (!this.currentConversation) return;
    
    const totalPages = Math.ceil(this.currentConversation.messages.length / this.options.maxMessagesPerPage);
    if (page < 1 || page > totalPages) return;
    
    this.currentPage = page;
    this.renderConversation();
  }

  addCopyButtons() {
    // Add copy functionality to code blocks
    this.elements.messagesContainer.querySelectorAll('pre code').forEach(codeBlock => {
      const copyBtn = DomUtils.createElement('button', 'copy-code-btn', '📋');
      copyBtn.onclick = () => {
        navigator.clipboard.writeText(codeBlock.textContent);
        copyBtn.textContent = '✅';
        setTimeout(() => copyBtn.textContent = '📋', 1000);
      };
      codeBlock.parentElement.style.position = 'relative';
      codeBlock.parentElement.appendChild(copyBtn);
    });
  }

  async exportConversation() {
    if (!this.currentConversation) return;

    try {
      const response = await Services.messages.extractKnowledge(
        this.currentConversation.sessionId,
        'markdown'
      );

      if (response.knowledge_document) {
        const blob = new Blob([response.knowledge_document], { type: 'text/markdown' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `conversation_${this.currentConversation.sessionId.substring(0, 8)}.md`;
        a.click();
        URL.revokeObjectURL(url);

        Logger.success('Conversation exported');
      }
    } catch (error) {
      Logger.error('Export failed:', error);
    }
  }

  async shareConversation() {
    if (!this.currentConversation) return;

    const shareUrl = `${window.location.origin}/conversation/${this.currentConversation.sessionId}`;
    
    if (navigator.share) {
      try {
        await navigator.share({
          title: 'Agentic Conversation',
          text: `Schaue dir diese Conversation an: ${this.currentConversation.sessionId.substring(0, 8)}`,
          url: shareUrl
        });
        Logger.success('Conversation shared');
      } catch (error) {
        if (error.name !== 'AbortError') {
          Logger.error('Share failed:', error);
        }
      }
    } else {
      // Fallback: copy to clipboard
      await navigator.clipboard.writeText(shareUrl);
      Logger.success('Share URL copied to clipboard');
    }
  }

  continueFromHere() {
    if (!this.currentConversation) return;

    Logger.info(`Loading conversation content into main chat: ${this.currentConversation.sessionId}`);
    
    // Load the conversation messages into the main chat state
    const messages = this.currentConversation.messages.map(msg => ({
      id: msg.id || Date.now() + Math.random(),
      content: msg.content,
      role: msg.role,
      timestamp: msg.created_at || new Date().toISOString(),
      metadata: msg.classification || {}
    }));
    
    // Switch to the viewed session and load messages
    console.log('🔧 DEBUG: Setting new session ID:', this.currentConversation.sessionId);
    console.log('🔧 DEBUG: Loading', messages.length, 'messages into state');
    
    StateManager.setState('session.id', this.currentConversation.sessionId);
    StateManager.setState('conversation.messages', messages);
    
    // DON'T recreate elements - they should already exist
    // Just ensure they're visible and functional
    
    // Hide the overlay
    this.hide();
    
    // Show user feedback that conversation was loaded
    const feedbackMessage = {
      id: Date.now() + 999,
      content: `📝 Conversation geladen (${messages.length} Nachrichten) - Du kannst jetzt hier weiterschreiben!`,
      role: 'system',
      timestamp: new Date().toISOString()
    };
    
    StateManager.addMessage(feedbackMessage);
    
    // Ensure input is visible and focus for immediate continuation
    setTimeout(() => {
      console.log('🔧 DEBUG: Starting input visibility fixes...');
      
      const conversationPanel = window.agenticApp?.components?.conversation;
      console.log('🔧 DEBUG: ConversationPanel found:', !!conversationPanel);
      
      if (conversationPanel) {
        conversationPanel.ensureInputVisible();
        conversationPanel.focus();
      }
      
      // DEBUG: Log all input containers found
      const allInputContainers = document.querySelectorAll('.input-container');
      console.log('🔧 DEBUG: Input containers found:', allInputContainers.length);
      allInputContainers.forEach((container, index) => {
        console.log(`🔧 DEBUG: Container ${index}:`, {
          display: container.style.display,
          visibility: container.style.visibility,
          opacity: container.style.opacity,
          computed: window.getComputedStyle(container).display
        });
        
        container.style.display = 'flex';
        container.style.visibility = 'visible';
        container.style.opacity = '1';
      });
      
      // DEBUG: Check specific elements
      const messageInput = document.getElementById('messageInput');
      const sendButton = document.getElementById('sendButton');
      
      console.log('🔧 DEBUG: messageInput found:', !!messageInput);
      console.log('🔧 DEBUG: sendButton found:', !!sendButton);
      
      if (messageInput) {
        console.log('🔧 DEBUG: messageInput styles:', {
          display: messageInput.style.display,
          visibility: messageInput.style.visibility,
          computed: window.getComputedStyle(messageInput).display
        });
        messageInput.style.display = 'block';
        messageInput.style.visibility = 'visible';
      }
      
      if (sendButton) {
        console.log('🔧 DEBUG: sendButton styles:', {
          display: sendButton.style.display,
          visibility: sendButton.style.visibility,
          computed: window.getComputedStyle(sendButton).display
        });
        sendButton.style.display = 'block';
        sendButton.style.visibility = 'visible';
      }
      
      // Check the main conversation panel container
      const conversationAreaElement = document.getElementById('conversationArea');
      console.log('🔧 DEBUG: conversationArea found:', !!conversationAreaElement);
      
      if (conversationAreaElement) {
        const parentPanel = conversationAreaElement.closest('.conversation-panel');
        console.log('🔧 DEBUG: parent conversation-panel found:', !!parentPanel);
        
        if (parentPanel) {
          console.log('🔧 DEBUG: parent panel styles:', {
            display: parentPanel.style.display,
            visibility: parentPanel.style.visibility,
            computed: window.getComputedStyle(parentPanel).display
          });
          parentPanel.style.display = 'block';
          parentPanel.style.visibility = 'visible';
        }
      }
      
      Logger.info('All input controls forced visible with debug info');
    }, 100);
    
    Logger.success(`Conversation loaded into main chat with ${messages.length} messages`);
  }

  backToSearch() {
    this.hide();
    // Focus search panel and clear previous search
    setTimeout(() => {
      window.agenticApp?.components?.search?.focus();
    }, 100);
  }

  showLoadingState() {
    this.elements.messagesContainer.innerHTML = `
      <div class="conversation-loading">
        <div class="loading-spinner"></div>
        <div class="loading-text">Lade Conversation...</div>
      </div>
    `;
  }

  showEmptyState() {
    this.elements.messagesContainer.innerHTML = `
      <div class="conversation-empty">
        <div class="empty-icon">💬</div>
        <div class="empty-text">Keine Nachrichten in dieser Conversation</div>
      </div>
    `;
  }

  showErrorState(errorMessage) {
    this.elements.messagesContainer.innerHTML = `
      <div class="conversation-error">
        <div class="error-icon">❌</div>
        <div class="error-text">Fehler beim Laden der Conversation</div>
        <div class="error-details">${errorMessage}</div>
      </div>
    `;
  }

  show() {
    console.log('🎭 ConversationViewer.show() called');
    console.log('  📦 Container element:', this.container);
    console.log('  👁️ Container visibility before:', this.container ? this.container.style.display : 'container null');
    
    DomUtils.show(this.container);
    document.body.classList.add('conversation-viewer-open');
    
    console.log('  👁️ Container visibility after:', this.container ? this.container.style.display : 'container null');
    console.log('  🎯 Body class added:', document.body.classList.contains('conversation-viewer-open'));
  }

  hide() {
    DomUtils.hide(this.container);
    document.body.classList.remove('conversation-viewer-open');
  }

  isVisible() {
    return this.container.style.display !== 'none';
  }

  // Cleanup
  destroy() {
    this.currentConversation = null;
    this.searchTerms = [];
    this.isInitialized = false;
    document.body.classList.remove('conversation-viewer-open');
    Logger.info('Conversation viewer destroyed');
  }
}