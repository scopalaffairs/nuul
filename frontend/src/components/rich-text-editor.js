/**
 * Minimalist Rich Text Editor
 * Lightweight WYSIWYG editor for enhanced message composition
 */

import { DomUtils } from '../utils/dom-utils.js';
import Logger from '../utils/logger.js';

export class RichTextEditor {
  constructor(containerId, options = {}) {
    this.containerId = containerId;
    this.container = DomUtils.getElementById(containerId);
    
    if (!this.container) {
      throw new Error(`Rich text editor container '${containerId}' not found`);
    }

    this.options = {
      placeholder: 'Schreibe deine Nachricht...',
      maxLength: 2000,
      toolbar: ['bold', 'italic', 'link', 'list'],
      ...options
    };

    this.elements = {};
    this.isEnabled = false;
    this.content = '';
    
    this.init();
  }

  init() {
    this.createEditor();
    this.setupEventListeners();
    this.isEnabled = true;
    
    Logger.info('Rich text editor initialized');
  }

  createEditor() {
    this.container.innerHTML = `
      <div class="rich-editor" id="${this.containerId}_editor">
        <div class="editor-toolbar" id="${this.containerId}_toolbar">
          <div class="toolbar-group">
            <button class="toolbar-btn" data-command="bold" title="Fett (Ctrl+B)">
              <strong>B</strong>
            </button>
            <button class="toolbar-btn" data-command="italic" title="Kursiv (Ctrl+I)">
              <em>I</em>
            </button>
            <button class="toolbar-btn" data-command="underline" title="Unterstrichen (Ctrl+U)">
              <u>U</u>
            </button>
          </div>
          <div class="toolbar-group">
            <button class="toolbar-btn" data-command="insertUnorderedList" title="Liste">
              ≡
            </button>
            <button class="toolbar-btn" data-command="insertOrderedList" title="Nummerierte Liste">
              1.
            </button>
          </div>
          <div class="toolbar-group">
            <button class="toolbar-btn" data-command="createLink" title="Link">
              🔗
            </button>
            <button class="toolbar-btn" data-command="removeFormat" title="Formatierung entfernen">
              ✗
            </button>
          </div>
        </div>
        
        <div class="editor-content" 
             id="${this.containerId}_content" 
             contenteditable="true" 
             data-placeholder="${this.options.placeholder}">
        </div>
        
        <div class="editor-footer">
          <span class="char-count" id="${this.containerId}_count">0 / ${this.options.maxLength}</span>
          <button class="toggle-mode-btn" id="${this.containerId}_toggle">📝 → 📄</button>
        </div>
      </div>
    `;

    // Cache elements
    this.elements = {
      editor: DomUtils.getElementById(`${this.containerId}_editor`),
      toolbar: DomUtils.getElementById(`${this.containerId}_toolbar`),
      content: DomUtils.getElementById(`${this.containerId}_content`),
      count: DomUtils.getElementById(`${this.containerId}_count`),
      toggle: DomUtils.getElementById(`${this.containerId}_toggle`)
    };
  }

  setupEventListeners() {
    // Toolbar buttons
    this.elements.toolbar.addEventListener('click', (e) => {
      if (e.target.classList.contains('toolbar-btn')) {
        e.preventDefault();
        const command = e.target.dataset.command;
        this.executeCommand(command);
      }
    });

    // Content changes
    this.elements.content.addEventListener('input', () => {
      this.updateCharCount();
      this.content = this.getContent();
      this.dispatchChangeEvent();
    });

    // Keyboard shortcuts
    this.elements.content.addEventListener('keydown', (e) => {
      this.handleKeyboardShortcuts(e);
    });

    // Toggle mode
    this.elements.toggle.addEventListener('click', () => {
      this.toggleMode();
    });

    // Paste handling
    this.elements.content.addEventListener('paste', (e) => {
      this.handlePaste(e);
    });
  }

  executeCommand(command) {
    if (command === 'createLink') {
      const url = prompt('URL eingeben:');
      if (url) {
        document.execCommand('createLink', false, url);
      }
    } else {
      document.execCommand(command, false, null);
    }
    
    this.elements.content.focus();
    this.updateCharCount();
  }

  handleKeyboardShortcuts(e) {
    if (e.ctrlKey || e.metaKey) {
      switch (e.key) {
        case 'b':
          e.preventDefault();
          this.executeCommand('bold');
          break;
        case 'i':
          e.preventDefault();
          this.executeCommand('italic');
          break;
        case 'u':
          e.preventDefault();
          this.executeCommand('underline');
          break;
        case 'Enter':
          // Send message with Ctrl+Enter
          e.preventDefault();
          this.dispatchSendEvent();
          break;
      }
    }
    
    // Prevent exceeding max length
    if (this.getTextLength() >= this.options.maxLength && 
        !['Backspace', 'Delete', 'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) {
      e.preventDefault();
    }
  }

  handlePaste(e) {
    e.preventDefault();
    
    // Get paste data and clean it
    const paste = (e.clipboardData || window.clipboardData).getData('text');
    const cleanText = DomUtils.sanitizeHTML(paste);
    
    // Insert cleaned text
    document.execCommand('insertText', false, cleanText);
    this.updateCharCount();
  }

  toggleMode() {
    const isRichMode = this.elements.toolbar.style.display !== 'none';
    
    if (isRichMode) {
      // Switch to plain text
      this.elements.toolbar.style.display = 'none';
      this.elements.toggle.textContent = '📄 → 📝';
      this.elements.content.innerHTML = this.getPlainText();
    } else {
      // Switch to rich text
      this.elements.toolbar.style.display = 'flex';
      this.elements.toggle.textContent = '📝 → 📄';
      this.elements.content.innerHTML = DomUtils.formatText(this.elements.content.textContent);
    }
    
    this.elements.content.focus();
  }

  updateCharCount() {
    const length = this.getTextLength();
    this.elements.count.textContent = `${length} / ${this.options.maxLength}`;
    
    if (length > this.options.maxLength * 0.9) {
      this.elements.count.style.color = 'var(--warning-color)';
    } else if (length >= this.options.maxLength) {
      this.elements.count.style.color = 'var(--error-color)';
    } else {
      this.elements.count.style.color = 'var(--text-muted)';
    }
  }

  getContent() {
    return this.elements.content.innerHTML.trim();
  }

  getPlainText() {
    return this.elements.content.textContent.trim();
  }

  getTextLength() {
    return this.getPlainText().length;
  }

  setContent(html) {
    this.elements.content.innerHTML = html;
    this.updateCharCount();
    this.content = html;
  }

  clear() {
    this.elements.content.innerHTML = '';
    this.updateCharCount();
    this.content = '';
  }

  focus() {
    this.elements.content.focus();
  }

  disable() {
    this.elements.content.contentEditable = false;
    this.elements.toolbar.style.opacity = '0.5';
    this.isEnabled = false;
  }

  enable() {
    this.elements.content.contentEditable = true;
    this.elements.toolbar.style.opacity = '1';
    this.isEnabled = true;
  }

  dispatchChangeEvent() {
    const event = new CustomEvent('contentchange', {
      detail: {
        content: this.getContent(),
        plainText: this.getPlainText(),
        length: this.getTextLength()
      }
    });
    this.container.dispatchEvent(event);
  }

  dispatchSendEvent() {
    if (this.getTextLength() === 0) return;
    
    const event = new CustomEvent('send', {
      detail: {
        content: this.getContent(),
        plainText: this.getPlainText()
      }
    });
    this.container.dispatchEvent(event);
  }

  // Public API
  getValue() {
    return {
      html: this.getContent(),
      text: this.getPlainText(),
      length: this.getTextLength()
    };
  }

  setValue(content, isHtml = true) {
    if (isHtml) {
      this.setContent(content);
    } else {
      this.elements.content.textContent = content;
      this.updateCharCount();
    }
  }

  // Cleanup
  destroy() {
    this.isEnabled = false;
    this.container.innerHTML = '';
    Logger.info('Rich text editor destroyed');
  }
}

// CSS styles for the rich text editor
const editorStyles = `
  .rich-editor {
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-lg);
    background: var(--surface-glass);
    overflow: hidden;
  }

  .editor-toolbar {
    display: flex;
    padding: var(--space-sm);
    background: rgba(255, 255, 255, 0.02);
    border-bottom: 1px solid var(--border-subtle);
    gap: var(--space-sm);
    flex-wrap: wrap;
  }

  .toolbar-group {
    display: flex;
    gap: var(--space-xs);
  }

  .toolbar-btn {
    background: var(--surface-glass);
    border: 1px solid var(--border-subtle);
    color: var(--text-secondary);
    padding: var(--space-xs) var(--space-sm);
    border-radius: var(--radius-sm);
    cursor: pointer;
    font-size: var(--text-sm);
    transition: all var(--transition-fast);
    min-width: 28px;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .toolbar-btn:hover {
    background: var(--surface-glass-hover);
    color: var(--text-primary);
    transform: translateY(-1px);
  }

  .toolbar-btn:active {
    transform: translateY(0);
  }

  .editor-content {
    padding: var(--space-md);
    min-height: 80px;
    max-height: 200px;
    overflow-y: auto;
    line-height: 1.5;
    color: var(--text-primary);
    font-size: var(--text-base);
  }

  .editor-content:empty::before {
    content: attr(data-placeholder);
    color: var(--text-muted);
    font-style: italic;
    pointer-events: none;
  }

  .editor-content:focus {
    outline: none;
  }

  .editor-content p {
    margin: 0 0 var(--space-sm) 0;
  }

  .editor-content strong {
    color: var(--text-primary);
    font-weight: 600;
  }

  .editor-content em {
    color: var(--accent-cyan);
  }

  .editor-content a {
    color: var(--accent-blue);
    text-decoration: underline;
  }

  .editor-content ul, .editor-content ol {
    padding-left: var(--space-lg);
    margin: var(--space-sm) 0;
  }

  .editor-footer {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: var(--space-sm) var(--space-md);
    background: rgba(255, 255, 255, 0.02);
    border-top: 1px solid var(--border-subtle);
  }

  .char-count {
    font-size: var(--text-xs);
    color: var(--text-muted);
  }

  .toggle-mode-btn {
    background: none;
    border: none;
    color: var(--text-muted);
    font-size: var(--text-xs);
    cursor: pointer;
    padding: var(--space-xs) var(--space-sm);
    border-radius: var(--radius-sm);
    transition: all var(--transition-fast);
  }

  .toggle-mode-btn:hover {
    color: var(--text-secondary);
    background: var(--surface-glass);
  }
`;

// Add styles to document
DomUtils.addStyles(editorStyles, 'rich-text-editor-styles');