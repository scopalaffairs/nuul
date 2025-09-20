import { DomUtils } from '../utils/dom-utils.js';
import Logger from '../utils/logger.js';
import MediaHook from '../utils/media-hook.js';

/**
 * PresignedImage Component
 * Renders images with presigned URLs that auto-renew before expiration
 */
export class PresignedImage {
  constructor(options = {}) {
    this.options = {
      refId: options.refId,
      kind: options.kind || 'fit_1024',
      alt: options.alt || '',
      className: options.className || '',
      loading: options.loading || 'lazy',
      decoding: options.decoding || 'async',
      referrerPolicy: options.referrerPolicy || 'no-referrer',
      ...options
    };

    if (!this.options.refId) {
      throw new Error('PresignedImage requires refId');
    }

    this.element = null;
    this.subscription = null;
    this.isDestroyed = false;

    this.init();
  }

  init() {
    this.createElement();
    this.setupSubscription();
    Logger.debug(`PresignedImage initialized for ${this.options.refId}`);
  }

  createElement() {
    this.element = DomUtils.createElement('img', {
      class: `presigned-image ${this.options.className}`.trim(),
      alt: this.options.alt || this.options.refId,
      loading: this.options.loading,
      decoding: this.options.decoding,
      referrerPolicy: this.options.referrerPolicy,
      'data-ref-id': this.options.refId,
      'data-kind': this.options.kind
    });

    // Show loading state initially
    this.showLoadingState();
  }

  setupSubscription() {
    this.subscription = MediaHook.usePresignedMedia(
      this.options.refId,
      this.options.kind,
      (state) => this.handleStateChange(state)
    );
  }

  handleStateChange(state) {
    if (this.isDestroyed) return;

    const { url, error, isLoading } = state;

    if (isLoading) {
      this.showLoadingState();
    } else if (error) {
      this.showErrorState(error);
    } else if (url) {
      this.showImage(url);
    }
  }

  showLoadingState() {
    if (!this.element) return;

    this.element.style.display = 'none';
    this.element.src = '';

    // Create or update loading placeholder
    if (!this.loadingElement) {
      this.loadingElement = DomUtils.createElement('div', {
        class: 'presigned-image-loading',
        style: `
          display: inline-flex;
          align-items: center;
          justify-content: center;
          min-width: 100px;
          min-height: 60px;
          background: rgba(255, 255, 255, 0.05);
          border: 1px dashed rgba(255, 255, 255, 0.2);
          border-radius: 8px;
          color: #64748b;
          font-size: 0.85rem;
          gap: 0.5rem;
        `
      });

      this.loadingElement.innerHTML = `
        <div class="loading-spinner" style="
          width: 16px;
          height: 16px;
          border: 2px solid transparent;
          border-top: 2px solid #3b82f6;
          border-radius: 50%;
          animation: spin 1s linear infinite;
        "></div>
        Lädt Bild...
      `;

      // Insert after the img element
      if (this.element.parentNode) {
        this.element.parentNode.insertBefore(this.loadingElement, this.element.nextSibling);
      }
    }

    if (this.loadingElement) {
      this.loadingElement.style.display = 'inline-flex';
    }

    if (this.errorElement) {
      this.errorElement.style.display = 'none';
    }
  }

  showErrorState(error) {
    if (!this.element) return;

    this.element.style.display = 'none';
    this.element.src = '';

    if (this.loadingElement) {
      this.loadingElement.style.display = 'none';
    }

    // Create or update error placeholder
    if (!this.errorElement) {
      this.errorElement = DomUtils.createElement('div', {
        class: 'presigned-image-error',
        style: `
          display: inline-flex;
          align-items: center;
          justify-content: center;
          min-width: 100px;
          min-height: 60px;
          background: rgba(239, 68, 68, 0.1);
          border: 1px dashed rgba(239, 68, 68, 0.3);
          border-radius: 8px;
          color: #ef4444;
          font-size: 0.85rem;
          gap: 0.5rem;
          cursor: pointer;
        `,
        title: `Fehler beim Laden: ${error}\nKlicken zum Wiederholen`
      });

      this.errorElement.innerHTML = `
        <span>⚠️</span>
        <span>Bild konnte nicht geladen werden</span>
      `;

      // Add click handler to retry
      this.errorElement.addEventListener('click', () => {
        Logger.debug(`Retrying image load for ${this.options.refId}`);
        this.subscription.refresh();
      });

      // Insert after the img element
      if (this.element.parentNode) {
        this.element.parentNode.insertBefore(this.errorElement, this.element.nextSibling);
      }
    }

    if (this.errorElement) {
      this.errorElement.style.display = 'inline-flex';
    }

    Logger.error(`Image load failed for ${this.options.refId}:`, error);
  }

  showImage(url) {
    if (!this.element) return;

    // Hide loading/error states
    if (this.loadingElement) {
      this.loadingElement.style.display = 'none';
    }
    if (this.errorElement) {
      this.errorElement.style.display = 'none';
    }

    // Set up image load handlers
    const handleLoad = () => {
      this.element.style.display = '';
      Logger.debug(`Image loaded successfully for ${this.options.refId}`);
    };

    const handleError = () => {
      Logger.warn(`Image failed to load from URL for ${this.options.refId}`);
      this.showErrorState('Bild konnte nicht angezeigt werden');
    };

    // Add load handlers
    this.element.addEventListener('load', handleLoad, { once: true });
    this.element.addEventListener('error', handleError, { once: true });

    // Set the URL
    this.element.src = url;
  }

  /**
   * Get the DOM element for this component
   * @returns {HTMLElement}
   */
  getElement() {
    return this.element;
  }

  /**
   * Update component options
   * @param {Object} newOptions - New options to merge
   */
  updateOptions(newOptions) {
    this.options = { ...this.options, ...newOptions };

    if (this.element) {
      // Update element attributes
      Object.entries(newOptions).forEach(([key, value]) => {
        if (key === 'className') {
          this.element.className = `presigned-image ${value}`.trim();
        } else if (key === 'alt') {
          this.element.alt = value;
        } else if (['loading', 'decoding', 'referrerPolicy'].includes(key)) {
          this.element[key] = value;
        }
      });
    }

    // If refId or kind changed, need new subscription
    if (newOptions.refId || newOptions.kind) {
      this.destroy();
      this.init();
    }
  }

  /**
   * Manually refresh the image
   */
  refresh() {
    if (this.subscription) {
      this.subscription.refresh();
    }
  }

  /**
   * Clean up resources
   */
  destroy() {
    this.isDestroyed = true;

    if (this.subscription) {
      this.subscription.unsubscribe();
      this.subscription = null;
    }

    if (this.loadingElement) {
      this.loadingElement.remove();
      this.loadingElement = null;
    }

    if (this.errorElement) {
      this.errorElement.remove();
      this.errorElement = null;
    }

    if (this.element) {
      this.element.remove();
      this.element = null;
    }

    Logger.debug(`PresignedImage destroyed for ${this.options.refId}`);
  }
}

/**
 * Factory function to create PresignedImage easily
 * @param {Object} options - Component options
 * @returns {PresignedImage}
 */
export function createPresignedImage(options) {
  return new PresignedImage(options);
}

/**
 * Helper function to create image element for direct DOM insertion
 * @param {Object} options - Component options
 * @returns {HTMLElement}
 */
export function createPresignedImageElement(options) {
  const component = new PresignedImage(options);
  return component.getElement();
}