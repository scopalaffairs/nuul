import { AppConfig } from '../config/app-config.js';
import Logger from '../utils/logger.js';

export class MediaService {
  constructor(config = AppConfig.api) {
    this.baseUrl = config.baseUrl;
    this.cache = new Map();
  }

  /**
   * Get presigned URL for media with caching and automatic cleanup
   * @param {string} idOrAlias - Media ID or alias
   * @param {string} kind - Media transformation kind (default: fit_1024)
   * @returns {Promise<{url: string, expiresIn: number, fetchedAt: number}>}
   */
  async getPresignedUrl(idOrAlias, kind = 'fit_1024') {
    const cacheKey = `${idOrAlias}-${kind}`;

    // Check cache first
    const cached = this.cache.get(cacheKey);
    if (cached && this.isUrlStillValid(cached)) {
      Logger.debug(`Using cached presigned URL for ${idOrAlias}`);
      return cached;
    }

    try {
      const url = `${this.baseUrl}/api/media/${encodeURIComponent(idOrAlias)}/url`;
      const params = new URLSearchParams({ kind });

      Logger.debug(`Fetching presigned URL: ${url}?${params}`);

      const response = await fetch(`${url}?${params}`, {
        method: 'GET',
        headers: {
          'Content-Type': 'application/json'
        }
      });

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}: ${response.statusText}`);
      }

      const data = await response.json();

      // Create result object with fetchedAt timestamp
      const result = {
        url: data.url,
        expiresIn: data.expires_in,
        fetchedAt: Date.now(),
        kind: data.kind,
        idOrAlias: data.id_or_alias
      };

      // Cache the result
      this.cache.set(cacheKey, result);

      // Schedule cleanup when URL expires
      this.scheduleCleanup(cacheKey, data.expires_in * 1000);

      Logger.success(`Presigned URL fetched for ${idOrAlias}`);
      return result;

    } catch (error) {
      Logger.error(`Failed to fetch presigned URL for ${idOrAlias}:`, error);

      // Remove from cache if fetch failed
      this.cache.delete(cacheKey);

      throw new Error(`Failed to load media: ${error.message}`);
    }
  }

  /**
   * Check if a cached URL is still valid (with safety margin)
   * @param {Object} cached - Cached URL data
   * @returns {boolean}
   */
  isUrlStillValid(cached) {
    const now = Date.now();
    const expiresAt = cached.fetchedAt + (cached.expiresIn * 1000);
    const safetyMargin = 30 * 1000; // 30 seconds safety margin

    return now < (expiresAt - safetyMargin);
  }

  /**
   * Schedule automatic cleanup of expired URLs
   * @param {string} cacheKey - Cache key to clean up
   * @param {number} expiresInMs - Expiration time in milliseconds
   */
  scheduleCleanup(cacheKey, expiresInMs) {
    setTimeout(() => {
      if (this.cache.has(cacheKey)) {
        this.cache.delete(cacheKey);
        Logger.debug(`Cleaned up expired presigned URL: ${cacheKey}`);
      }
    }, expiresInMs);
  }

  /**
   * Manually clear cache for specific media or all
   * @param {string} [idOrAlias] - Specific media to clear, or all if not provided
   */
  clearCache(idOrAlias = null) {
    if (idOrAlias) {
      // Clear all variants of this media
      const keysToDelete = Array.from(this.cache.keys()).filter(key =>
        key.startsWith(`${idOrAlias}-`)
      );
      keysToDelete.forEach(key => this.cache.delete(key));
      Logger.debug(`Cleared cache for media: ${idOrAlias}`);
    } else {
      // Clear all cache
      this.cache.clear();
      Logger.debug('Cleared all media cache');
    }
  }

  /**
   * Get cache statistics for debugging
   * @returns {Object}
   */
  getCacheStats() {
    const stats = {
      size: this.cache.size,
      entries: Array.from(this.cache.entries()).map(([key, value]) => ({
        key,
        expiresAt: new Date(value.fetchedAt + (value.expiresIn * 1000)),
        isValid: this.isUrlStillValid(value)
      }))
    };

    return stats;
  }
}

// Export singleton instance
export default new MediaService();