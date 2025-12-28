import { PresignedImage, createPresignedImageElement } from '../components/presigned-image.js';
import { DomUtils } from './dom-utils.js';
import Logger from './logger.js';

/**
 * Token Renderer Utility
 * Renders TiddlyWiki-like tokens in text content, specifically [img[name.jpg]] tokens
 */
export class TokenRenderer {
  constructor() {
    // Regex pattern for image tokens: [img[filename.ext]]
    this.imageTokenRegex = /\[img\[([^\]]+)\]\]/g;

    // Cache for created components to avoid duplicates
    this.componentCache = new Map();
  }

  /**
   * Render text content with media tokens replaced by actual components
   * @param {string} content - Text content containing tokens
   * @param {Object} options - Rendering options
   * @returns {DocumentFragment} - Document fragment with text and image elements
   */
  renderWithMediaTokens(content, options = {}) {
    if (!content || typeof content !== 'string') {
      return this.createTextFragment('');
    }

    const defaultOptions = {
      imageKind: 'fit_1024',
      imageClass: 'token-image',
      preserveWhitespace: false,
      ...options
    };

    // Split content by image tokens while preserving the tokens
    const parts = this.splitContentByTokens(content);

    // Create document fragment to hold all parts
    const fragment = document.createDocumentFragment();

    parts.forEach((part, index) => {
      if (part.type === 'text') {
        // Add text node
        const textElement = this.createTextElement(part.content, defaultOptions);
        fragment.appendChild(textElement);
      } else if (part.type === 'image') {
        // Create presigned image component
        const imageElement = this.createImageElement(part.refId, defaultOptions);
        fragment.appendChild(imageElement);
      }
    });

    Logger.debug(`Rendered content with ${parts.filter(p => p.type === 'image').length} image tokens`);
    return fragment;
  }

  /**
   * Split content into text and image token parts
   * @param {string} content - Content to split
   * @returns {Array} - Array of {type, content/refId} objects
   */
  splitContentByTokens(content) {
    const parts = [];
    let lastIndex = 0;
    let match;

    // Reset regex
    this.imageTokenRegex.lastIndex = 0;

    while ((match = this.imageTokenRegex.exec(content)) !== null) {
      // Add text before the token (if any)
      if (match.index > lastIndex) {
        const textContent = content.slice(lastIndex, match.index);
        if (textContent) {
          parts.push({
            type: 'text',
            content: textContent
          });
        }
      }

      // Add the image token
      parts.push({
        type: 'image',
        refId: match[1].trim(), // Remove any whitespace
        fullMatch: match[0]
      });

      lastIndex = match.index + match[0].length;
    }

    // Add remaining text after last token (if any)
    if (lastIndex < content.length) {
      const textContent = content.slice(lastIndex);
      if (textContent) {
        parts.push({
          type: 'text',
          content: textContent
        });
      }
    }

    // If no tokens found, return the whole content as text
    if (parts.length === 0) {
      parts.push({
        type: 'text',
        content: content
      });
    }

    return parts;
  }

  /**
   * Create text element with proper formatting
   * @param {string} textContent - Text content
   * @param {Object} options - Rendering options
   * @returns {HTMLElement}
   */
  createTextElement(textContent, options) {
    const span = DomUtils.createElement('span', {
      class: 'token-text'
    });

    if (options.preserveWhitespace) {
      span.style.whiteSpace = 'pre-wrap';
    }

    span.textContent = textContent;
    return span;
  }

  /**
   * Create image element using PresignedImage component
   * @param {string} refId - Image reference ID
   * @param {Object} options - Rendering options
   * @returns {HTMLElement}
   */
  createImageElement(refId, options) {
    const cacheKey = `${refId}-${options.imageKind}`;

    // Check cache first
    if (this.componentCache.has(cacheKey)) {
      const cachedComponent = this.componentCache.get(cacheKey);
      // Return a clone of the element to avoid DOM issues
      return cachedComponent.getElement().cloneNode(true);
    }

    // Create new presigned image component (cache the component object, not the element)
    const imageComponent = new PresignedImage({
      refId: refId,
      kind: options.imageKind,
      alt: `Image: ${refId}`,
      className: options.imageClass,
      loading: 'lazy',
      decoding: 'async',
      referrerPolicy: 'no-referrer'
    });

    // Cache the component object
    this.componentCache.set(cacheKey, imageComponent);

    // Wrap in container for better styling control
    const container = DomUtils.createElement('span', {
      class: 'token-image-container',
      style: `
        display: inline-block;
        margin: 0.25rem;
        vertical-align: middle;
        max-width: 100%;
      `
    });

    container.appendChild(imageComponent.getElement());
    return container;
  }

  /**
   * Create simple text fragment (fallback)
   * @param {string} text - Text content
   * @returns {DocumentFragment}
   */
  createTextFragment(text) {
    const fragment = document.createDocumentFragment();
    const textNode = document.createTextNode(text || '');
    fragment.appendChild(textNode);
    return fragment;
  }

  /**
   * Render content directly to a DOM element
   * @param {string} content - Content to render
   * @param {HTMLElement} targetElement - Target DOM element
   * @param {Object} options - Rendering options
   */
  renderToElement(content, targetElement, options = {}) {
    if (!targetElement) {
      Logger.error('TokenRenderer.renderToElement: targetElement is required');
      return;
    }

    // Clear existing content
    targetElement.innerHTML = '';

    // Render and append
    const fragment = this.renderWithMediaTokens(content, options);
    targetElement.appendChild(fragment);

    Logger.debug(`Content rendered to element: ${targetElement.tagName}${targetElement.id ? '#' + targetElement.id : ''}`);
  }

  /**
   * Extract all image references from content
   * @param {string} content - Content to analyze
   * @returns {Array<string>} - Array of image reference IDs
   */
  extractImageReferences(content) {
    if (!content || typeof content !== 'string') {
      return [];
    }

    const references = [];
    let match;

    // Reset regex
    this.imageTokenRegex.lastIndex = 0;

    while ((match = this.imageTokenRegex.exec(content)) !== null) {
      const refId = match[1].trim();
      if (refId && !references.includes(refId)) {
        references.push(refId);
      }
    }

    return references;
  }

  /**
   * Check if content contains image tokens
   * @param {string} content - Content to check
   * @returns {boolean}
   */
  hasImageTokens(content) {
    if (!content || typeof content !== 'string') {
      return false;
    }

    this.imageTokenRegex.lastIndex = 0;
    return this.imageTokenRegex.test(content);
  }

  /**
   * Replace tokens with placeholder text (for exports/plain text)
   * @param {string} content - Content with tokens
   * @param {string} placeholder - Placeholder text (default: "[Image: {refId}]")
   * @returns {string}
   */
  replaceTokensWithPlaceholder(content, placeholder = '[Image: {refId}]') {
    if (!content || typeof content !== 'string') {
      return content || '';
    }

    return content.replace(this.imageTokenRegex, (match, refId) => {
      return placeholder.replace('{refId}', refId.trim());
    });
  }

  /**
   * Clear component cache
   */
  clearCache() {
    // Destroy any cached components
    this.componentCache.forEach((component) => {
      if (component && typeof component.destroy === 'function') {
        component.destroy();
      }
    });

    this.componentCache.clear();
    Logger.debug('TokenRenderer cache cleared');
  }

  /**
   * Get cache statistics for debugging
   * @returns {Object}
   */
  getCacheStats() {
    return {
      size: this.componentCache.size,
      keys: Array.from(this.componentCache.keys())
    };
  }
}

// Export singleton instance
export default new TokenRenderer();