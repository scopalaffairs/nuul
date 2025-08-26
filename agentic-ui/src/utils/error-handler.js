import Logger from './logger.js';
import { AppConfig } from '../config/app-config.js';

export class ErrorHandler {
  constructor() {
    this.setupGlobalErrorHandlers();
  }

  setupGlobalErrorHandlers() {
    window.addEventListener('error', (event) => {
      this.handleError(event.error, 'JavaScript Error');
    });

    window.addEventListener('unhandledrejection', (event) => {
      this.handleError(event.reason, 'Unhandled Promise Rejection');
      event.preventDefault();
    });
  }

  handleError(error, context = 'Unknown') {
    Logger.error(`${context}:`, error);
    
    const errorInfo = this.analyzeError(error);
    this.notifyUser(errorInfo);
    
    return errorInfo;
  }

  analyzeError(error) {
    if (!error) {
      return {
        type: 'unknown',
        message: AppConfig.messages.errors.unknownError,
        severity: 'low'
      };
    }

    // Network errors
    if (error.name === 'TypeError' && error.message.includes('fetch')) {
      return {
        type: 'network',
        message: AppConfig.messages.errors.networkError,
        severity: 'medium',
        retry: true
      };
    }

    // Timeout errors
    if (error.name === 'AbortError' || error.message.includes('timeout')) {
      return {
        type: 'timeout',
        message: AppConfig.messages.errors.timeoutError,
        severity: 'medium',
        retry: true
      };
    }

    // HTTP errors
    if (error.status) {
      if (error.status >= 500) {
        return {
          type: 'server',
          message: AppConfig.messages.errors.serverError,
          severity: 'high',
          retry: true
        };
      } else if (error.status >= 400) {
        return {
          type: 'client',
          message: AppConfig.messages.errors.validationError,
          severity: 'medium',
          retry: false
        };
      }
    }

    // Validation errors
    if (error.message.includes('validation') || error.message.includes('invalid')) {
      return {
        type: 'validation',
        message: AppConfig.messages.errors.validationError,
        severity: 'low',
        retry: false
      };
    }

    // Default case
    return {
      type: 'unknown',
      message: error.message || AppConfig.messages.errors.unknownError,
      severity: 'medium',
      retry: false
    };
  }

  notifyUser(errorInfo) {
    // Create or update error notification
    this.showErrorNotification(errorInfo.message, errorInfo.severity);
  }

  showErrorNotification(message, severity = 'medium') {
    // Remove existing error notifications
    const existing = document.querySelectorAll('.error-notification');
    existing.forEach(el => el.remove());

    const notification = document.createElement('div');
    notification.className = `error-notification severity-${severity}`;
    notification.innerHTML = `
      <div class="error-content">
        <span class="error-icon">${this.getSeverityIcon(severity)}</span>
        <span class="error-message">${message}</span>
        <button class="error-close" onclick="this.parentElement.parentElement.remove()">×</button>
      </div>
    `;

    document.body.appendChild(notification);

    // Auto-remove after delay based on severity
    const delay = severity === 'high' ? 10000 : severity === 'medium' ? 5000 : 3000;
    setTimeout(() => {
      if (notification.parentElement) {
        notification.remove();
      }
    }, delay);

    // Add styles if not already present
    this.addErrorNotificationStyles();
  }

  getSeverityIcon(severity) {
    const icons = {
      low: '⚠️',
      medium: '❌',
      high: '🚨'
    };
    return icons[severity] || '❌';
  }

  addErrorNotificationStyles() {
    const styleId = 'error-notification-styles';
    if (document.getElementById(styleId)) return;

    const style = document.createElement('style');
    style.id = styleId;
    style.textContent = `
      .error-notification {
        position: fixed;
        top: 20px;
        right: 20px;
        background: rgba(239, 68, 68, 0.9);
        backdrop-filter: blur(20px);
        border: 1px solid rgba(239, 68, 68, 0.3);
        border-radius: 12px;
        padding: 1rem;
        color: white;
        z-index: 10000;
        max-width: 400px;
        animation: slideIn 0.3s ease-out;
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.3);
      }

      .error-notification.severity-low {
        background: rgba(251, 191, 36, 0.9);
        border-color: rgba(251, 191, 36, 0.3);
      }

      .error-notification.severity-medium {
        background: rgba(239, 68, 68, 0.9);
        border-color: rgba(239, 68, 68, 0.3);
      }

      .error-notification.severity-high {
        background: rgba(153, 27, 27, 0.9);
        border-color: rgba(153, 27, 27, 0.5);
        animation: pulse 0.5s ease-in-out infinite alternate;
      }

      .error-content {
        display: flex;
        align-items: center;
        gap: 0.5rem;
      }

      .error-message {
        flex: 1;
        font-size: 0.9rem;
        line-height: 1.4;
      }

      .error-close {
        background: none;
        border: none;
        color: white;
        font-size: 1.2rem;
        cursor: pointer;
        padding: 0;
        margin-left: 0.5rem;
        opacity: 0.8;
        transition: opacity 0.2s;
      }

      .error-close:hover {
        opacity: 1;
      }

      @keyframes slideIn {
        from {
          transform: translateX(100%);
          opacity: 0;
        }
        to {
          transform: translateX(0);
          opacity: 1;
        }
      }

      @keyframes pulse {
        from {
          transform: scale(1);
        }
        to {
          transform: scale(1.02);
        }
      }

      @media (max-width: 768px) {
        .error-notification {
          top: 10px;
          right: 10px;
          left: 10px;
          max-width: none;
        }
      }
    `;
    document.head.appendChild(style);
  }

  async withErrorHandling(asyncFunction, context = 'Operation') {
    try {
      return await asyncFunction();
    } catch (error) {
      const errorInfo = this.handleError(error, context);
      throw errorInfo;
    }
  }

  createRetryableOperation(operation, maxAttempts = 3, delay = 1000) {
    return async (...args) => {
      let lastError;
      
      for (let attempt = 1; attempt <= maxAttempts; attempt++) {
        try {
          return await operation(...args);
        } catch (error) {
          lastError = error;
          const errorInfo = this.analyzeError(error);
          
          if (!errorInfo.retry || attempt === maxAttempts) {
            throw error;
          }
          
          Logger.warn(`Attempt ${attempt} failed, retrying in ${delay}ms...`);
          await new Promise(resolve => setTimeout(resolve, delay));
          delay *= 2; // Exponential backoff
        }
      }
      
      throw lastError;
    };
  }
}

export default new ErrorHandler();