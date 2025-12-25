/**
 * URL Router - Real URL routing for the Agentic Knowledge System
 *
 * Provides bookmarkable URLs, browser back/forward support, and clean navigation
 * instead of modal-based architecture.
 *
 * Routes:
 * - / - Main chat view
 * - /search?q=... - Search results
 * - /tag/:tagname - Tag-filtered view
 * - /message/:id - Single message detail
 * - /graph - Knowledge graph visualization
 * - /settings/memory - Memory management UI
 */

export class URLRouter {
  constructor() {
    this.routes = new Map();
    this.currentView = null;
    this.currentParams = {};

    // Define routes
    this.registerRoutes();

    // Setup browser event listeners
    this.setupListeners();

    console.log('📍 URL Router initialized');
  }

  registerRoutes() {
    // Main views
    this.routes.set('/', {
      view: 'chat',
      title: 'Chat - Agentic',
      component: null // Will be set by app.js
    });

    this.routes.set('/search', {
      view: 'search',
      title: 'Search - Agentic',
      component: null
    });

    this.routes.set('/graph', {
      view: 'graph',
      title: 'Knowledge Graph - Agentic',
      component: null
    });

    // Parameterized routes
    this.routes.set('/tag/:tagname', {
      view: 'tag',
      title: 'Tag - Agentic',
      component: null
    });

    this.routes.set('/message/:id', {
      view: 'message',
      title: 'Message - Agentic',
      component: null
    });

    // Settings
    this.routes.set('/settings/memory', {
      view: 'memory',
      title: 'Memory Settings - Agentic',
      component: null
    });
  }

  /**
   * Navigate to a path
   * @param {string} path - URL path to navigate to
   * @param {boolean} pushState - Whether to push to browser history
   */
  navigate(path, pushState = true) {
    console.log(`📍 Navigating to: ${path}`);

    const route = this.matchRoute(path);

    if (!route) {
      console.warn(`⚠️ No route found for path: ${path}`);
      // Fallback to home
      this.navigate('/', pushState);
      return;
    }

    // Update browser history
    if (pushState) {
      history.pushState({ path }, route.title, path);
    }

    // Update document title
    document.title = route.title;

    // Store current view
    this.currentView = route.view;

    // Render the route
    this.renderRoute(route, path);
  }

  /**
   * Match a path to a route definition
   * @param {string} path - URL path
   * @returns {Object|null} Matched route with params
   */
  matchRoute(path) {
    // Extract query parameters
    const [pathname, queryString] = path.split('?');
    const queryParams = this.parseQuery(queryString);

    // Try exact match first
    if (this.routes.has(pathname)) {
      const route = this.routes.get(pathname);
      return {
        ...route,
        params: {},
        query: queryParams,
        path: pathname
      };
    }

    // Try parameterized routes
    for (const [pattern, route] of this.routes.entries()) {
      if (pattern.includes(':')) {
        const params = this.matchPattern(pattern, pathname);
        if (params) {
          return {
            ...route,
            params,
            query: queryParams,
            path: pathname
          };
        }
      }
    }

    return null;
  }

  /**
   * Match a parameterized route pattern
   * @param {string} pattern - Route pattern like "/tag/:tagname"
   * @param {string} pathname - Actual pathname like "/tag/javascript"
   * @returns {Object|null} Params object or null if no match
   */
  matchPattern(pattern, pathname) {
    const patternParts = pattern.split('/');
    const pathnameParts = pathname.split('/');

    if (patternParts.length !== pathnameParts.length) {
      return null;
    }

    const params = {};

    for (let i = 0; i < patternParts.length; i++) {
      const patternPart = patternParts[i];
      const pathnamePart = pathnameParts[i];

      if (patternPart.startsWith(':')) {
        // Parameter
        const paramName = patternPart.slice(1);
        params[paramName] = decodeURIComponent(pathnamePart);
      } else if (patternPart !== pathnamePart) {
        // Literal part doesn't match
        return null;
      }
    }

    return params;
  }

  /**
   * Parse query string into object
   * @param {string} queryString - Query string (without ?)
   * @returns {Object} Query parameters
   */
  parseQuery(queryString) {
    if (!queryString) return {};

    const params = {};
    const pairs = queryString.split('&');

    for (const pair of pairs) {
      const [key, value] = pair.split('=');
      if (key) {
        params[decodeURIComponent(key)] = value ? decodeURIComponent(value) : '';
      }
    }

    return params;
  }

  /**
   * Render a matched route
   * @param {Object} route - Matched route object
   * @param {string} path - Full path
   */
  renderRoute(route, path) {
    this.currentParams = { ...route.params, ...route.query };

    console.log(`🎨 Rendering view: ${route.view}`, this.currentParams);

    // Hide all views
    this.hideAllViews();

    // Show the target view
    const viewElement = document.getElementById(`view-${route.view}`);

    if (viewElement) {
      viewElement.classList.remove('hidden');
    } else {
      console.warn(`⚠️ View element not found: view-${route.view}`);
    }

    // Call component render if available
    if (route.component && typeof route.component.render === 'function') {
      route.component.render(this.currentParams);
    }

    // Dispatch route change event
    window.dispatchEvent(new CustomEvent('routechange', {
      detail: {
        view: route.view,
        params: route.params,
        query: route.query,
        path
      }
    }));
  }

  /**
   * Hide all view elements
   */
  hideAllViews() {
    const views = document.querySelectorAll('[id^="view-"]');
    views.forEach(view => view.classList.add('hidden'));
  }

  /**
   * Setup browser event listeners
   */
  setupListeners() {
    // Handle browser back/forward buttons
    window.addEventListener('popstate', (e) => {
      const path = e.state?.path || location.pathname;
      console.log('← Back/Forward navigation:', path);
      this.navigate(path, false);
    });

    // Intercept internal link clicks
    document.addEventListener('click', (e) => {
      const link = e.target.closest('a[href^="/"]');

      if (link && !link.hasAttribute('target') && !link.hasAttribute('data-external')) {
        e.preventDefault();
        const href = link.getAttribute('href');
        this.navigate(href);
      }
    });

    // Handle initial page load
    window.addEventListener('DOMContentLoaded', () => {
      const initialPath = location.pathname + location.search;
      console.log('📍 Initial navigation:', initialPath);
      this.navigate(initialPath, false);
    });
  }

  /**
   * Register a component for a route
   * @param {string} path - Route path
   * @param {Object} component - Component instance with render() method
   */
  registerComponent(path, component) {
    const route = this.routes.get(path);
    if (route) {
      route.component = component;
      console.log(`✅ Component registered for route: ${path}`);
    } else {
      console.warn(`⚠️ Route not found: ${path}`);
    }
  }

  /**
   * Get current route information
   * @returns {Object} Current route info
   */
  getCurrentRoute() {
    return {
      view: this.currentView,
      params: this.currentParams,
      path: location.pathname
    };
  }

  /**
   * Build a URL with parameters
   * @param {string} pattern - Route pattern
   * @param {Object} params - Parameters to fill in
   * @param {Object} query - Query parameters
   * @returns {string} Built URL
   */
  buildUrl(pattern, params = {}, query = {}) {
    let url = pattern;

    // Replace parameters
    for (const [key, value] of Object.entries(params)) {
      url = url.replace(`:${key}`, encodeURIComponent(value));
    }

    // Add query string
    const queryString = Object.entries(query)
      .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`)
      .join('&');

    if (queryString) {
      url += `?${queryString}`;
    }

    return url;
  }
}

// Export for use in app.js
export default URLRouter;
