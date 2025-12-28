/**
 * MediaViewer Component
 * Universal media display component with error boundaries and fallbacks
 * Supports: images, audio, PDF, video, download-only
 */

import { PresignedImage } from './presigned-image.js';
import MediaService from '../services/media.js';
import Logger from '../utils/logger.js';

export class MediaViewer {
  constructor(mediaType, mediaId, options = {}) {
    this.mediaType = mediaType; // 'image', 'audio', 'pdf', 'video', 'unknown'
    this.mediaId = mediaId; // SHA256 or alias
    this.options = {
      kind: 'fit_1024', // Default rendition
      className: '',
      autoplay: false,
      controls: true,
      ...options
    };

    this.element = null;
    this.errorBoundary = new MediaErrorBoundary();
    this.isDestroyed = false;
  }

  /**
   * Render the appropriate media viewer based on type
   * @returns {Promise<HTMLElement>}
   */
  async render() {
    if (this.isDestroyed) {
      throw new Error('Cannot render destroyed MediaViewer');
    }

    try {
      this.element = await this.errorBoundary.wrap(async () => {
        switch (this.mediaType.toLowerCase()) {
          case 'image':
          case 'img':
            return await this.createImageViewer();

          case 'audio':
          case 'mp3':
          case 'wav':
          case 'flac':
            return await this.createAudioPlayer();

          case 'pdf':
          case 'document':
            return await this.createPdfViewer();

          case 'video':
          case 'mp4':
          case 'webm':
            return await this.createVideoPlayer();

          default:
            return this.createDownloadOnly();
        }
      });

      return this.element;

    } catch (error) {
      Logger.error('MediaViewer render error:', error);
      return this.errorBoundary.renderFallback(error);
    }
  }

  /**
   * Create image viewer using PresignedImage component
   * @returns {Promise<HTMLElement>}
   */
  async createImageViewer() {
    const presignedImage = new PresignedImage({
      refId: this.mediaId,
      kind: this.options.kind,
      alt: this.options.alt || 'Media image',
      className: `media-image ${this.options.className}`,
      loading: 'lazy'
    });

    return presignedImage.getElement();
  }

  /**
   * Create HTML5 audio player
   * @returns {Promise<HTMLElement>}
   */
  async createAudioPlayer() {
    const container = document.createElement('div');
    container.className = `media-audio-player ${this.options.className}`;

    const audio = document.createElement('audio');
    audio.controls = this.options.controls;
    audio.autoplay = this.options.autoplay;
    audio.preload = 'metadata';
    audio.className = 'audio-element';

    // Show loading state
    const loading = document.createElement('div');
    loading.className = 'media-loading';
    loading.innerHTML = `
      <div class="loading-spinner"></div>
      <span>Loading audio...</span>
    `;
    container.appendChild(loading);

    try {
      // Fetch presigned URL
      const { url } = await MediaService.getPresignedUrl(this.mediaId, 'original');
      audio.src = url;

      // Replace loading with audio player
      container.removeChild(loading);
      container.appendChild(audio);

      Logger.debug(`Audio player created for ${this.mediaId}`);

    } catch (error) {
      Logger.error(`Failed to load audio: ${error.message}`);
      container.innerHTML = this.errorBoundary.renderFallback(error).outerHTML;
    }

    return container;
  }

  /**
   * Create PDF viewer with iframe
   * @returns {Promise<HTMLElement>}
   */
  async createPdfViewer() {
    const container = document.createElement('div');
    container.className = `media-pdf-viewer ${this.options.className}`;

    // Loading state
    const loading = document.createElement('div');
    loading.className = 'media-loading';
    loading.innerHTML = `
      <div class="loading-spinner"></div>
      <span>Loading PDF...</span>
    `;
    container.appendChild(loading);

    try {
      const { url } = await MediaService.getPresignedUrl(this.mediaId, 'original');

      // Create iframe for PDF
      const iframe = document.createElement('iframe');
      iframe.className = 'pdf-frame';
      iframe.src = url;
      iframe.frameBorder = '0';
      iframe.style.width = '100%';
      iframe.style.height = this.options.height || '600px';
      iframe.style.border = 'none';
      iframe.style.borderRadius = '8px';

      // Download link as fallback
      const downloadLink = document.createElement('a');
      downloadLink.href = url;
      downloadLink.download = `document_${this.mediaId}.pdf`;
      downloadLink.className = 'pdf-download-link';
      downloadLink.innerHTML = '📥 Download PDF';
      downloadLink.style.display = 'inline-block';
      downloadLink.style.marginTop = '1rem';
      downloadLink.style.padding = '0.5rem 1rem';
      downloadLink.style.background = 'var(--color-accent-blue)';
      downloadLink.style.color = 'white';
      downloadLink.style.borderRadius = '4px';
      downloadLink.style.textDecoration = 'none';

      container.removeChild(loading);
      container.appendChild(iframe);
      container.appendChild(downloadLink);

      Logger.debug(`PDF viewer created for ${this.mediaId}`);

    } catch (error) {
      Logger.error(`Failed to load PDF: ${error.message}`);
      container.innerHTML = this.errorBoundary.renderFallback(error).outerHTML;
    }

    return container;
  }

  /**
   * Create HTML5 video player
   * @returns {Promise<HTMLElement>}
   */
  async createVideoPlayer() {
    const container = document.createElement('div');
    container.className = `media-video-player ${this.options.className}`;

    const video = document.createElement('video');
    video.controls = this.options.controls;
    video.autoplay = this.options.autoplay;
    video.preload = 'metadata';
    video.className = 'video-element';
    video.style.width = '100%';
    video.style.maxHeight = '600px';
    video.style.borderRadius = '8px';

    const loading = document.createElement('div');
    loading.className = 'media-loading';
    loading.innerHTML = `
      <div class="loading-spinner"></div>
      <span>Loading video...</span>
    `;
    container.appendChild(loading);

    try {
      const { url } = await MediaService.getPresignedUrl(this.mediaId, 'original');
      video.src = url;

      container.removeChild(loading);
      container.appendChild(video);

      Logger.debug(`Video player created for ${this.mediaId}`);

    } catch (error) {
      Logger.error(`Failed to load video: ${error.message}`);
      container.innerHTML = this.errorBoundary.renderFallback(error).outerHTML;
    }

    return container;
  }

  /**
   * Create download-only interface for unsupported types
   * @returns {HTMLElement}
   */
  createDownloadOnly() {
    const container = document.createElement('div');
    container.className = `media-download-only ${this.options.className}`;
    container.innerHTML = `
      <div class="download-prompt">
        <span class="icon">📥</span>
        <p class="message">This file type can't be previewed</p>
        <button class="btn-download">Download File</button>
      </div>
    `;

    const btn = container.querySelector('.btn-download');
    btn.addEventListener('click', async () => {
      try {
        btn.disabled = true;
        btn.textContent = 'Loading...';

        const { url } = await MediaService.getPresignedUrl(this.mediaId, 'original');
        window.open(url, '_blank');

        btn.disabled = false;
        btn.textContent = 'Download File';
      } catch (error) {
        Logger.error(`Download failed: ${error.message}`);
        alert(`Download failed: ${error.message}`);
        btn.disabled = false;
        btn.textContent = 'Download File';
      }
    });

    return container;
  }

  /**
   * Get the root DOM element
   * @returns {HTMLElement}
   */
  getElement() {
    return this.element;
  }

  /**
   * Destroy and cleanup
   */
  destroy() {
    this.isDestroyed = true;

    if (this.element && this.element.parentNode) {
      this.element.parentNode.removeChild(this.element);
    }

    this.element = null;
    Logger.debug(`MediaViewer destroyed for ${this.mediaId}`);
  }
}

/**
 * Error Boundary for Media Components
 * Catches and handles rendering errors gracefully
 */
class MediaErrorBoundary {
  /**
   * Wrap a function with error handling
   * @param {Function} fn - Async or sync function
   * @returns {Promise<any>}
   */
  async wrap(fn) {
    try {
      const result = await fn();
      return result;
    } catch (error) {
      Logger.error('MediaErrorBoundary caught:', error);
      return this.renderFallback(error);
    }
  }

  /**
   * Render error fallback UI
   * @param {Error} error
   * @returns {HTMLElement}
   */
  renderFallback(error) {
    const fallback = document.createElement('div');
    fallback.className = 'media-error-fallback';
    fallback.innerHTML = `
      <div class="error-content">
        <span class="error-icon">⚠️</span>
        <p class="error-message">Failed to load media</p>
        <p class="error-hint">The media file could not be displayed</p>
        <details class="error-details">
          <summary>Technical details</summary>
          <pre>${error.message || 'Unknown error'}</pre>
        </details>
      </div>
    `;

    return fallback;
  }
}

/**
 * Factory function for creating MediaViewer
 * @param {string} mediaType - Type of media
 * @param {string} mediaId - Media ID or alias
 * @param {Object} options - Configuration options
 * @returns {MediaViewer}
 */
export function createMediaViewer(mediaType, mediaId, options = {}) {
  return new MediaViewer(mediaType, mediaId, options);
}

/**
 * Detect media type from MIME string
 * @param {string} mimeType - MIME type string
 * @returns {string} - Media type category
 */
export function detectMediaType(mimeType) {
  if (!mimeType) return 'unknown';

  const mime = mimeType.toLowerCase();

  if (mime.startsWith('image/')) return 'image';
  if (mime.startsWith('audio/')) return 'audio';
  if (mime.startsWith('video/')) return 'video';
  if (mime.includes('pdf')) return 'pdf';

  return 'unknown';
}

export default MediaViewer;
