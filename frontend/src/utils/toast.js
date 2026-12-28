/**
 * Toast Notification System
 *
 * Modern, non-blocking notifications for user feedback
 */

import { icon } from "../assets/icons.js";
import { t } from "../i18n.js";

/**
 * Toast type → sprite name. These were Font Awesome class fragments until the
 * CDN stylesheet was dropped; they are bare sprite names now, and `loading`
 * carries the spin as a class because the sprite has no animated variant.
 *
 * Shared by show() and action(), which previously kept two copies that had to
 * agree.
 */
const ICON_FOR_TYPE = {
  success: { name: 'circle-check' },
  error: { name: 'circle-xmark' },
  warning: { name: 'triangle-exclamation' },
  info: { name: 'circle-info' },
  loading: { name: 'spinner', className: 'icon-spin' },
};

/** 20px on every viewport, pinned: toast icons carried 1.25rem from toast.css
 *  under Font Awesome, and an SVG ignores font-size. */
function typeIcon(type) {
  const { name, className = '' } = ICON_FOR_TYPE[type] || ICON_FOR_TYPE.info;
  return icon(name, { size: 20, className });
}

class Toast {
  constructor() {
    this.container = null;
    this.init();
  }

  init() {
    // Create toast container
    this.container = document.createElement('div');
    this.container.className = 'toast-container';
    document.body.appendChild(this.container);
  }

  show(message, type = 'info', duration = 3000) {
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;

    toast.innerHTML = `
      ${typeIcon(type)}
      <span class="toast-message">${message}</span>
    `;

    this.container.appendChild(toast);

    // Animate in
    setTimeout(() => toast.classList.add('toast-show'), 10);

    // Auto remove (unless it's a loading toast)
    if (type !== 'loading' && duration > 0) {
      setTimeout(() => {
        toast.classList.remove('toast-show');
        setTimeout(() => toast.remove(), 300);
      }, duration);
    }

    return {
      remove: () => {
        toast.classList.remove('toast-show');
        setTimeout(() => toast.remove(), 300);
      },
      update: (newMessage, newType) => {
        const messageEl = toast.querySelector('.toast-message');
        // Swapping the whole element, not its class: the icon is an <svg> with
        // baked-in path data now, so re-typing it means re-rendering it.
        const iconEl = toast.querySelector('.icon');
        if (messageEl) messageEl.textContent = newMessage;
        if (iconEl && newType) {
          iconEl.outerHTML = typeIcon(newType);
        }
        if (newType) {
          toast.className = `toast toast-${newType} toast-show`;
        }
      }
    };
  }

  /**
   * Rich toast with optional title and action buttons (non-blocking alert replacement).
   * @param {string} message
   * @param {{type?:string, title?:string, icon?:string, duration?:number,
   *          actions?:Array<{label:string, primary?:boolean, onClick?:(handle)=>any}>}} options
   * Action onClick may return `true` to keep the toast open (e.g. while a follow-up runs).
   */
  action(message, options = {}) {
    const { type = 'info', title = null, actions = [], duration = 0 } = options;

    const toast = document.createElement('div');
    toast.className = `toast toast-${type} toast-rich`;

    // `options.icon` is a sprite name now, not a Font Awesome class. Redefining
    // it was safe: at the time of the swap the only caller (context-panel.js)
    // did not pass it.
    const iconEl = document.createElement('span');
    iconEl.className = 'toast-icon';
    iconEl.innerHTML = options.icon
      ? icon(options.icon, { size: 20 })
      : typeIcon(type);

    const body = document.createElement('div');
    body.className = 'toast-body';
    if (title) {
      const t = document.createElement('b');
      t.className = 'toast-title';
      t.textContent = title;
      body.appendChild(t);
    }
    const msg = document.createElement('span');
    msg.className = 'toast-message';
    msg.textContent = message; // textContent => safe against injected error strings
    body.appendChild(msg);

    const handle = {
      // The element itself, so a caller can tell a toast it is still showing
      // from one the user closed with the ✕ — the close button calls remove()
      // directly and there is no callback for it. sw-register.js needs that
      // distinction: it shows at most one update prompt, and must be able to
      // offer a new one after the old was dismissed.
      el: toast,
      remove: () => {
        toast.classList.remove('toast-show');
        setTimeout(() => toast.remove(), 300);
      }
    };

    if (actions.length) {
      const acts = document.createElement('div');
      acts.className = 'toast-actions';
      actions.forEach((a) => {
        const btn = document.createElement('button');
        btn.className = 'toast-action-btn' + (a.primary ? ' primary' : '');
        btn.textContent = a.label;
        btn.addEventListener('click', () => {
          const keepOpen = a.onClick && a.onClick(handle);
          if (keepOpen !== true) handle.remove();
        });
        acts.appendChild(btn);
      });
      body.appendChild(acts);
    }

    const close = document.createElement('button');
    close.className = 'toast-close';
    close.setAttribute('aria-label', t('misc.close'));
    close.innerHTML = icon('xmark', { size: 14 });
    close.addEventListener('click', () => handle.remove());

    toast.appendChild(iconEl);
    toast.appendChild(body);
    toast.appendChild(close);
    this.container.appendChild(toast);

    setTimeout(() => toast.classList.add('toast-show'), 10);
    if (duration > 0) setTimeout(() => handle.remove(), duration);

    return handle;
  }

  success(message, duration = 3000) {
    return this.show(message, 'success', duration);
  }

  error(message, duration = 4000) {
    return this.show(message, 'error', duration);
  }

  warning(message, duration = 3500) {
    return this.show(message, 'warning', duration);
  }

  info(message, duration = 3000) {
    return this.show(message, 'info', duration);
  }

  loading(message) {
    return this.show(message, 'loading', 0);
  }

  async prompt(message, defaultValue = '', placeholder = '') {
    return new Promise((resolve) => {
      const modal = document.createElement('div');
      modal.className = 'toast-prompt-overlay';

      modal.innerHTML = `
        <div class="toast-prompt">
          <div class="toast-prompt-header">
            <span class="toast-prompt-title">${message}</span>
            <button class="toast-prompt-close" aria-label="${t('misc.close')}">
              ${icon("xmark")}
            </button>
          </div>
          <div class="toast-prompt-body">
            <input
              type="text"
              class="toast-prompt-input"
              value="${defaultValue}"
              placeholder="${placeholder}"
              autofocus
            />
          </div>
          <div class="toast-prompt-footer">
            <button class="toast-prompt-btn toast-prompt-cancel">${t('misc.cancel')}</button>
            <button class="toast-prompt-btn toast-prompt-confirm">${t('misc.ok')}</button>
          </div>
        </div>
      `;

      document.body.appendChild(modal);

      const input = modal.querySelector('.toast-prompt-input');
      const confirmBtn = modal.querySelector('.toast-prompt-confirm');
      const cancelBtn = modal.querySelector('.toast-prompt-cancel');
      const closeBtn = modal.querySelector('.toast-prompt-close');

      const close = (value = null) => {
        modal.classList.add('toast-prompt-hiding');
        setTimeout(() => {
          modal.remove();
          resolve(value);
        }, 200);
      };

      confirmBtn.addEventListener('click', () => close(input.value || null));
      cancelBtn.addEventListener('click', () => close(null));
      closeBtn.addEventListener('click', () => close(null));

      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') close(input.value || null);
        if (e.key === 'Escape') close(null);
      });

      modal.addEventListener('click', (e) => {
        if (e.target === modal) close(null);
      });

      // Animate in
      setTimeout(() => modal.classList.add('toast-prompt-show'), 10);
      input.focus();
      input.select();
    });
  }
}

// Create singleton instance
const toast = new Toast();

export default toast;
