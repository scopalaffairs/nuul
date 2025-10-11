import MediaService from '../services/media.js';
import Logger from './logger.js';

/**
 * Hook-like utility for managing presigned media URLs with auto-renewal
 * Since this is Vanilla JS, we simulate React hooks behavior with custom events
 */
export class MediaHook {
  constructor() {
    this.subscriptions = new Map();
    this.renewalTimers = new Map();
  }

  /**
   * Subscribe to presigned media URL with auto-renewal
   * @param {string} idOrAlias - Media ID or alias
   * @param {string} kind - Media transformation kind
   * @param {Function} callback - Callback function to receive updates
   * @returns {Object} - { url, error, refresh, unsubscribe }
   */
  usePresignedMedia(idOrAlias, kind = 'fit_1024', callback) {
    const subscriptionKey = `${idOrAlias}-${kind}`;

    // Create subscription object
    const subscription = {
      idOrAlias,
      kind,
      callback,
      url: null,
      error: null,
      isLoading: true,
      lastFetched: null
    };

    this.subscriptions.set(subscriptionKey, subscription);

    // Initial fetch
    this.fetchUrl(subscriptionKey);

    // Return control object
    return {
      get url() {
        return subscription.url;
      },
      get error() {
        return subscription.error;
      },
      get isLoading() {
        return subscription.isLoading;
      },
      refresh: () => this.refreshUrl(subscriptionKey),
      unsubscribe: () => this.unsubscribe(subscriptionKey)
    };
  }

  /**
   * Fetch URL and setup auto-renewal
   * @param {string} subscriptionKey - Subscription key
   */
  async fetchUrl(subscriptionKey) {
    const subscription = this.subscriptions.get(subscriptionKey);
    if (!subscription) return;

    try {
      subscription.isLoading = true;
      subscription.error = null;

      const result = await MediaService.getPresignedUrl(
        subscription.idOrAlias,
        subscription.kind
      );

      subscription.url = result.url;
      subscription.isLoading = false;
      subscription.lastFetched = Date.now();

      // Setup auto-renewal timer (30 seconds before expiration)
      this.setupAutoRenewal(subscriptionKey, result.expiresIn);

      // Notify callback
      if (subscription.callback) {
        subscription.callback({
          url: subscription.url,
          error: null,
          isLoading: false
        });
      }

      Logger.debug(`Media URL loaded for ${subscription.idOrAlias}`);

    } catch (error) {
      subscription.error = error.message;
      subscription.isLoading = false;
      subscription.url = null;

      // Notify callback
      if (subscription.callback) {
        subscription.callback({
          url: null,
          error: error.message,
          isLoading: false
        });
      }

      Logger.error(`Failed to load media URL for ${subscription.idOrAlias}:`, error);
    }
  }

  /**
   * Setup automatic renewal timer
   * @param {string} subscriptionKey - Subscription key
   * @param {number} expiresIn - Expiration time in seconds
   */
  setupAutoRenewal(subscriptionKey, expiresIn) {
    // Clear existing timer
    this.clearRenewalTimer(subscriptionKey);

    // Schedule renewal 30 seconds before expiration
    const renewalDelay = Math.max((expiresIn - 30) * 1000, 5000); // Minimum 5 seconds

    const timerId = setTimeout(() => {
      Logger.debug(`Auto-renewing media URL: ${subscriptionKey}`);
      this.refreshUrl(subscriptionKey);
    }, renewalDelay);

    this.renewalTimers.set(subscriptionKey, timerId);

    Logger.debug(
      `Auto-renewal scheduled for ${subscriptionKey} in ${renewalDelay / 1000}s`
    );
  }

  /**
   * Manually refresh URL
   * @param {string} subscriptionKey - Subscription key
   */
  async refreshUrl(subscriptionKey) {
    Logger.debug(`Manually refreshing media URL: ${subscriptionKey}`);
    await this.fetchUrl(subscriptionKey);
  }

  /**
   * Clear renewal timer
   * @param {string} subscriptionKey - Subscription key
   */
  clearRenewalTimer(subscriptionKey) {
    const timerId = this.renewalTimers.get(subscriptionKey);
    if (timerId) {
      clearTimeout(timerId);
      this.renewalTimers.delete(subscriptionKey);
    }
  }

  /**
   * Unsubscribe from media URL updates
   * @param {string} subscriptionKey - Subscription key
   */
  unsubscribe(subscriptionKey) {
    this.clearRenewalTimer(subscriptionKey);
    this.subscriptions.delete(subscriptionKey);
    Logger.debug(`Unsubscribed from media URL: ${subscriptionKey}`);
  }

  /**
   * Unsubscribe all subscriptions
   */
  unsubscribeAll() {
    this.renewalTimers.forEach((timerId) => clearTimeout(timerId));
    this.renewalTimers.clear();
    this.subscriptions.clear();
    Logger.debug('Unsubscribed from all media URLs');
  }

  /**
   * Get subscription statistics for debugging
   * @returns {Object}
   */
  getStats() {
    return {
      activeSubscriptions: this.subscriptions.size,
      activeTimers: this.renewalTimers.size,
      subscriptions: Array.from(this.subscriptions.entries()).map(([key, sub]) => ({
        key,
        idOrAlias: sub.idOrAlias,
        kind: sub.kind,
        hasUrl: !!sub.url,
        hasError: !!sub.error,
        isLoading: sub.isLoading,
        lastFetched: sub.lastFetched
      }))
    };
  }
}

// Export singleton instance
export default new MediaHook();