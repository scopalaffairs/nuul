export class DomUtils {
  /**
   * Class name builder - combines strings, arrays, and conditional objects
   * Usage: cx('base', { 'active': isActive }, conditional && 'extra')
   */
  static cx(...args) {
    return args.flat().filter(Boolean).map(a => {
      if (typeof a === 'string') return a;
      if (Array.isArray(a)) return a.filter(Boolean).join(' ');
      if (a && typeof a === 'object') {
        // Object syntax like { foo: true, bar: condition }
        return Object.keys(a).filter(k => a[k]).join(' ');
      }
      return '';
    }).filter(Boolean).join(' ');
  }

  /**
   * Create element - supports both signatures:
   * 1. createElement(tag, className, content) - legacy string signature
   * 2. createElement(tag, attributes) - object with attributes including 'class'
   */
  static createElement(tag, classNameOrAttrs, content) {
    const element = document.createElement(tag);

    // Handle object attributes (new signature)
    if (typeof classNameOrAttrs === 'object' && classNameOrAttrs !== null) {
      Object.entries(classNameOrAttrs).forEach(([key, value]) => {
        if (key === 'class') {
          element.className = value;
        } else {
          element.setAttribute(key, value);
        }
      });
    }
    // Handle string className (legacy signature)
    else if (classNameOrAttrs) {
      element.className = classNameOrAttrs;
    }

    if (content) element.innerHTML = content;
    return element;
  }

  static getElementById(id) {
    const element = document.getElementById(id);
    if (!element) {
      console.warn(`Element with id '${id}' not found`);
    }
    return element;
  }

  static querySelector(selector) {
    return document.querySelector(selector);
  }

  static querySelectorAll(selector) {
    return document.querySelectorAll(selector);
  }

  static addEventListeners(element, events) {
    if (!element) return;
    
    Object.entries(events).forEach(([event, handler]) => {
      element.addEventListener(event, handler);
    });
  }

  static removeEventListeners(element, events) {
    if (!element) return;
    
    Object.entries(events).forEach(([event, handler]) => {
      element.removeEventListener(event, handler);
    });
  }

  static show(element) {
    if (element) {
      element.classList.remove('hidden');
      element.style.display = '';
    }
  }

  static hide(element) {
    if (element) {
      element.classList.add('hidden');
      element.style.display = 'none';
    }
  }

  static toggle(element) {
    if (!element) return;
    
    if (element.classList.contains('hidden')) {
      this.show(element);
    } else {
      this.hide(element);
    }
  }

  static isVisible(element) {
    if (!element) return false;
    return !element.classList.contains('hidden') && element.style.display !== 'none';
  }

  static scrollToBottom(element) {
    if (element) {
      element.scrollTop = element.scrollHeight;
    }
  }

  static autoResize(textarea, maxHeight = 120) {
    if (!textarea) return;
    
    textarea.style.height = 'auto';
    textarea.style.height = Math.min(textarea.scrollHeight, maxHeight) + 'px';
  }

  static debounce(func, delay) {
    let timeoutId;
    return function (...args) {
      clearTimeout(timeoutId);
      timeoutId = setTimeout(() => func.apply(this, args), delay);
    };
  }

  static throttle(func, delay) {
    let inThrottle;
    return function (...args) {
      if (!inThrottle) {
        func.apply(this, args);
        inThrottle = true;
        setTimeout(() => inThrottle = false, delay);
      }
    };
  }

  static async loadScript(src) {
    return new Promise((resolve, reject) => {
      if (document.querySelector(`script[src="${src}"]`)) {
        resolve();
        return;
      }

      const script = document.createElement('script');
      script.src = src;
      script.onload = resolve;
      script.onerror = reject;
      document.head.appendChild(script);
    });
  }

  static async loadStylesheet(href) {
    return new Promise((resolve, reject) => {
      if (document.querySelector(`link[href="${href}"]`)) {
        resolve();
        return;
      }

      const link = document.createElement('link');
      link.rel = 'stylesheet';
      link.href = href;
      link.onload = resolve;
      link.onerror = reject;
      document.head.appendChild(link);
    });
  }

  static addStyles(css, id) {
    if (id && document.getElementById(id)) return;

    const style = document.createElement('style');
    if (id) style.id = id;
    style.textContent = css;
    document.head.appendChild(style);
  }

  static formatText(text) {
    if (typeof text !== 'string') return '';
    
    return text
      .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.*?)\*/g, '<em>$1</em>')
      .replace(/`(.*?)`/g, '<code>$1</code>')
      .replace(/\n/g, '<br>');
  }

  static sanitizeHTML(html) {
    const div = document.createElement('div');
    div.textContent = html;
    return div.innerHTML;
  }

  static downloadFile(content, filename, mimeType = 'text/plain') {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);

    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();

    URL.revokeObjectURL(url);
  }

  static generateSessionId() {
    return 'session_' + Date.now() + '_' + Math.random().toString(36).substr(2, 9);
  }

  static truncateText(text, maxLength = 200) {
    if (!text || text.length <= maxLength) return text;
    return text.substring(0, maxLength) + '...';
  }

  static highlightSearchTerms(text, query) {
    if (!text || !query) return text;

    const searchTerms = query.toLowerCase().split(' ').filter(term => term.length > 1);
    let highlightedText = text;

    searchTerms.forEach(term => {
      const regex = new RegExp(`(${term})`, 'gi');
      highlightedText = highlightedText.replace(regex, '<mark>$1</mark>');
    });

    return this.truncateText(highlightedText);
  }
}