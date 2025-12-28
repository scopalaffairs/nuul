/**
 * Toast Notification System
 *
 * Modern, non-blocking notifications for user feedback
 */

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

    const iconMap = {
      success: 'fa-circle-check',
      error: 'fa-circle-xmark',
      warning: 'fa-triangle-exclamation',
      info: 'fa-circle-info',
      loading: 'fa-spinner fa-spin'
    };

    toast.innerHTML = `
      <i class="fa-solid ${iconMap[type] || iconMap.info}"></i>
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
        const icon = toast.querySelector('i');
        if (messageEl) messageEl.textContent = newMessage;
        if (icon && newType) {
          icon.className = `fa-solid ${iconMap[newType] || iconMap.info}`;
        }
        if (newType) {
          toast.className = `toast toast-${newType} toast-show`;
        }
      }
    };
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
            <button class="toast-prompt-close" aria-label="Schließen">
              <i class="fa-solid fa-xmark"></i>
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
            <button class="toast-prompt-btn toast-prompt-cancel">Abbrechen</button>
            <button class="toast-prompt-btn toast-prompt-confirm">OK</button>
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
