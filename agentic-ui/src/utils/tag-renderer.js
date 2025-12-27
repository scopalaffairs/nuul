/**
 * Tag Renderer Utility
 *
 * Centralized tag rendering with consistent styling and click handlers.
 * Replaces scattered tag rendering code across the application.
 *
 * Features:
 * - Clickable tags that navigate to /tag/:tagname route
 * - Consistent styling across all components
 * - Optional badges for tag counts
 * - Hover effects and accessibility
 */

export class TagRenderer {
  /**
   * Render a list of tags as clickable elements
   *
   * @param {Array<string>|Array<Object>} tags - Array of tag strings or tag objects {tag, count}
   * @param {Object} options - Rendering options
   * @param {boolean} options.clickable - Make tags clickable (default: true)
   * @param {boolean} options.showCount - Show tag count badge (default: false)
   * @param {string} options.size - Tag size: 'small', 'medium', 'large' (default: 'medium')
   * @param {string} options.variant - Tag variant: 'default', 'primary', 'secondary' (default: 'default')
   * @param {Function} options.onClick - Custom click handler (optional)
   * @returns {string} HTML string of rendered tags
   */
  static render(tags, options = {}) {
    if (!tags || tags.length === 0) {
      return '';
    }

    const {
      clickable = true,
      showCount = false,
      size = 'medium',
      variant = 'default',
      onClick = null
    } = options;

    return tags.map(tagData => {
      // Handle both string arrays and object arrays
      const tag = typeof tagData === 'string' ? tagData : tagData.tag;
      const count = typeof tagData === 'object' ? tagData.count : null;

      return this.renderSingle(tag, {
        clickable,
        showCount: showCount && count !== null,
        count,
        size,
        variant,
        onClick
      });
    }).join('');
  }

  /**
   * Render a single tag
   *
   * @param {string} tag - Tag name
   * @param {Object} options - Rendering options
   * @returns {string} HTML string
   */
  static renderSingle(tag, options = {}) {
    const {
      clickable = true,
      showCount = false,
      count = null,
      size = 'medium',
      variant = 'default',
      onClick = null
    } = options;

    const escapedTag = this.escapeHTML(tag);
    const classes = this.getTagClasses(size, variant, clickable);

    if (clickable) {
      const href = `/tag/${encodeURIComponent(tag)}`;
      const onClickAttr = onClick ? `onclick="${onClick}(event, '${escapedTag}')"` : '';

      return `
        <a href="${href}"
           class="${classes}"
           data-tag="${escapedTag}"
           ${onClickAttr}
           title="View all content tagged with '${escapedTag}'">
          ${escapedTag}
          ${showCount && count ? `<span class="tag-count">${count}</span>` : ''}
        </a>
      `;
    } else {
      return `
        <span class="${classes}" data-tag="${escapedTag}">
          ${escapedTag}
          ${showCount && count ? `<span class="tag-count">${count}</span>` : ''}
        </span>
      `;
    }
  }

  /**
   * Render tags with co-occurrence information
   * Used in tag detail views to show related tags
   *
   * @param {Array<Object>} tags - Array of {tag, cooccurrence_count, cooccurrence_percentage}
   * @param {Object} options - Rendering options
   * @returns {string} HTML string
   */
  static renderWithCooccurrence(tags, options = {}) {
    if (!tags || tags.length === 0) {
      return '<p class="empty-state">No related tags found</p>';
    }

    return tags.map(tagData => {
      const { tag, cooccurrence_count, cooccurrence_percentage } = tagData;
      const escapedTag = this.escapeHTML(tag);
      const href = `/tag/${encodeURIComponent(tag)}`;

      return `
        <a href="${href}"
           class="tag tag-clickable tag-with-stats"
           data-tag="${escapedTag}"
           title="${cooccurrence_percentage}% co-occurrence">
          ${escapedTag}
          <span class="tag-stat">${cooccurrence_count}</span>
        </a>
      `;
    }).join('');
  }

  /**
   * Render tag cloud
   * Tags sized by frequency/importance
   *
   * @param {Array<Object>} tags - Array of {tag, count, size}
   * @param {Object} options - Rendering options
   * @returns {string} HTML string
   */
  static renderCloud(tags, options = {}) {
    if (!tags || tags.length === 0) {
      return '<p class="empty-state">No tags available</p>';
    }

    const { maxSize = 10, minSize = 1 } = options;

    return `
      <div class="tag-cloud">
        ${tags.map(tagData => {
          const { tag, count, size } = tagData;
          const escapedTag = this.escapeHTML(tag);
          const href = `/tag/${encodeURIComponent(tag)}`;

          // Normalize size to font-size range (0.8em - 2em)
          const fontSize = 0.8 + (size / maxSize) * 1.2;

          return `
            <a href="${href}"
               class="tag-cloud-item"
               data-tag="${escapedTag}"
               style="font-size: ${fontSize}em"
               title="${count} occurrences">
              ${escapedTag}
            </a>
          `;
        }).join('')}
      </div>
    `;
  }

  /**
   * Render tag filter/search interface
   *
   * @param {Array<string>} selectedTags - Currently selected tags
   * @param {Array<Object>} availableTags - Available tags to select from
   * @returns {string} HTML string
   */
  static renderFilter(selectedTags = [], availableTags = []) {
    const selectedHTML = selectedTags.length > 0
      ? `
        <div class="selected-tags">
          <h4>Selected Tags:</h4>
          ${selectedTags.map(tag => {
            const escapedTag = this.escapeHTML(tag);
            return `
              <span class="tag tag-selected" data-tag="${escapedTag}">
                ${escapedTag}
                <button class="tag-remove" onclick="removeTagFilter('${escapedTag}')" title="Remove filter">×</button>
              </span>
            `;
          }).join('')}
          <button class="btn-link" onclick="clearTagFilters()">Clear all</button>
        </div>
      `
      : '';

    const availableHTML = availableTags.length > 0
      ? `
        <div class="available-tags">
          <h4>Available Tags:</h4>
          ${this.render(availableTags, { clickable: true, showCount: true })}
        </div>
      `
      : '';

    return selectedHTML + availableHTML;
  }

  /**
   * Get CSS classes for tag rendering
   *
   * @param {string} size - Tag size
   * @param {string} variant - Tag variant
   * @param {boolean} clickable - Is clickable
   * @returns {string} CSS class string
   */
  static getTagClasses(size, variant, clickable) {
    const classes = ['tag'];

    // Size classes
    if (size === 'small') classes.push('tag-sm');
    if (size === 'large') classes.push('tag-lg');

    // Variant classes
    if (variant === 'primary') classes.push('tag-primary');
    if (variant === 'secondary') classes.push('tag-secondary');

    // Clickable class
    if (clickable) classes.push('tag-clickable');

    return classes.join(' ');
  }

  /**
   * Escape HTML to prevent XSS
   *
   * @param {string} text - Text to escape
   * @returns {string} Escaped text
   */
  static escapeHTML(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  /**
   * Initialize tag click handlers for dynamically loaded content
   * Call this after rendering tags to ensure proper routing
   */
  static initializeHandlers() {
    // Tags are handled by the URL router's link interception
    // This is just a placeholder for any custom tag behavior
    console.log('✅ Tag handlers initialized (using URL router)');
  }

  /**
   * Get tag frequency data from API
   *
   * @param {Object} options - Fetch options
   * @returns {Promise<Array>} Tag data
   */
  static async fetchTags(options = {}) {
    const {
      endpoint = '/api/analytics/tags/all',
      limit = 100,
      minCount = 1
    } = options;

    try {
      const response = await fetch(`${endpoint}?limit=${limit}&min_count=${minCount}`);
      if (!response.ok) {
        throw new Error(`Failed to fetch tags: ${response.status}`);
      }
      return await response.json();
    } catch (error) {
      console.error('❌ Failed to fetch tags:', error);
      return [];
    }
  }

  /**
   * Get tag co-occurrence data
   *
   * @param {string} tag - Tag to find co-occurrences for
   * @param {number} limit - Max related tags
   * @returns {Promise<Array>} Related tags
   */
  static async fetchCooccurrence(tag, limit = 20) {
    try {
      const response = await fetch(
        `/api/analytics/tags/cooccurrence/${encodeURIComponent(tag)}?limit=${limit}`
      );
      if (!response.ok) {
        throw new Error(`Failed to fetch co-occurrence: ${response.status}`);
      }
      return await response.json();
    } catch (error) {
      console.error('❌ Failed to fetch tag co-occurrence:', error);
      return [];
    }
  }

  /**
   * Get tag cloud data
   *
   * @param {Object} options - Cloud options
   * @returns {Promise<Object>} Tag cloud data
   */
  static async fetchTagCloud(options = {}) {
    const { maxTags = 100, minCount = 2 } = options;

    try {
      const response = await fetch(
        `/api/analytics/tags/cloud?max_tags=${maxTags}&min_count=${minCount}`
      );
      if (!response.ok) {
        throw new Error(`Failed to fetch tag cloud: ${response.status}`);
      }
      return await response.json();
    } catch (error) {
      console.error('❌ Failed to fetch tag cloud:', error);
      return { tags: [], total_tags: 0 };
    }
  }
}

// Export as default for convenience
export default TagRenderer;
