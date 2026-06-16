/**
 * WebSocket service — singleton that connects to the backend and dispatches events.
 *
 * Usage:
 *   import wsService from './services/ws-service.js';
 *   const unsub = wsService.on('context_ready', (msg) => { ... });
 *   unsub(); // to unsubscribe
 *
 * Events emitted by backend:
 *   context_ready — { type, note_id, session_id } — after embedding + edge build
 */

class WebSocketService {
  constructor() {
    this.ws = null;
    this.listeners = new Map();
    this.reconnectDelay = 2000;
    this.reconnectTimer = null;
    this.intentionallyClosed = false;
    this._connect();
  }

  _connect() {
    if (this.intentionallyClosed) return;

    const protocol = location.protocol === 'https:' ? 'wss' : 'ws';
    const host = location.hostname === 'localhost' ? 'localhost:8000' : location.host;
    const url = `${protocol}://${host}/ws`;

    try {
      this.ws = new WebSocket(url);
    } catch (e) {
      console.warn('[WS] Could not create WebSocket:', e);
      this._scheduleReconnect();
      return;
    }

    this.ws.onopen = () => {
      console.log('[WS] Connected');
      if (this.reconnectTimer) {
        clearTimeout(this.reconnectTimer);
        this.reconnectTimer = null;
      }
    };

    this.ws.onmessage = (event) => {
      try {
        const message = JSON.parse(event.data);
        const handlers = this.listeners.get(message.type) || [];
        handlers.forEach((cb) => cb(message));
      } catch (e) {
        console.warn('[WS] Parse error:', e);
      }
    };

    this.ws.onclose = () => {
      if (!this.intentionallyClosed) {
        console.log('[WS] Disconnected — reconnecting in', this.reconnectDelay, 'ms');
        this._scheduleReconnect();
      }
    };

    this.ws.onerror = () => {
      // onclose will handle reconnection
    };
  }

  _scheduleReconnect() {
    if (this.reconnectTimer) return;
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this._connect();
    }, this.reconnectDelay);
  }

  /**
   * Subscribe to an event type.
   * @param {string} type - Event type, e.g. 'context_ready'
   * @param {function} callback - Called with the parsed message object
   * @returns {function} Unsubscribe function
   */
  on(type, callback) {
    if (!this.listeners.has(type)) {
      this.listeners.set(type, []);
    }
    this.listeners.get(type).push(callback);
    return () => this.off(type, callback);
  }

  off(type, callback) {
    const handlers = this.listeners.get(type) || [];
    this.listeners.set(type, handlers.filter((cb) => cb !== callback));
  }

  destroy() {
    this.intentionallyClosed = true;
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer);
    if (this.ws) this.ws.close();
  }
}

export const wsService = new WebSocketService();
export default wsService;
