/**
 * ws-client.js — WebSocket client with automatic reconnection.
 *
 * Emits DOM-style CustomEvents on `self` (the module scope) so other modules
 * can subscribe without tight coupling:
 *
 *   wsClient.on('connected',    ({ sessionId }) => …)
 *   wsClient.on('audio',        (ArrayBuffer)  => …)
 *   wsClient.on('ctrl',         (Object)       => …)
 *   wsClient.on('disconnected', ()             => …)
 *   wsClient.on('error',        (Error)        => …)
 */

export class WsClient extends EventTarget {
  /**
   * @param {string} url       WebSocket URL, e.g. 'wss://host/ws'
   * @param {object} [opts]
   * @param {number} [opts.maxRetries=10]         Max reconnection attempts
   * @param {number} [opts.baseDelayMs=500]       Initial backoff delay
   * @param {number} [opts.maxDelayMs=16000]      Maximum backoff delay
   */
  constructor(
    url,
    { maxRetries = 10, baseDelayMs = 500, maxDelayMs = 16000 } = {},
  ) {
    super();
    this._url = url;
    this._maxRetries = maxRetries;
    this._baseDelay = baseDelayMs;
    this._maxDelay = maxDelayMs;

    /** @type {WebSocket|null} */
    this._ws = null;
    this._retryCount = 0;
    this._retryTimer = null;
    this._intentionalClose = false;
    this._connected = false;
  }

  // ── Public API ──────────────────────────────────────────────────────────

  connect() {
    this._intentionalClose = false;
    this._doConnect();
  }

  disconnect() {
    this._intentionalClose = true;
    this._cancelRetry();
    if (this._ws) {
      this._ws.close(1000, "Client requested disconnect");
      this._ws = null;
    }
    this._connected = false;
  }

  /**
   * Send raw PCM16 bytes to the server.
   * @param {ArrayBuffer} buffer
   */
  sendAudio(buffer) {
    if (this._ws && this._ws.readyState === WebSocket.OPEN) {
      this._ws.send(buffer);
    }
  }

  /**
   * Send a JSON control message to the server.
   * @param {object} payload
   */
  sendCtrl(payload) {
    if (this._ws && this._ws.readyState === WebSocket.OPEN) {
      this._ws.send(JSON.stringify(payload));
    }
  }

  get isConnected() {
    return this._connected;
  }

  // ── Private ─────────────────────────────────────────────────────────────

  _doConnect() {
    try {
      this._ws = new WebSocket(this._url);
      this._ws.binaryType = "arraybuffer";

      this._ws.onopen = () => {
        this._connected = true;
        this._retryCount = 0;
        // connection greeting will arrive as a ctrl message
      };

      this._ws.onmessage = (evt) => {
        if (evt.data instanceof ArrayBuffer) {
          this.dispatchEvent(
            Object.assign(new Event("audio"), { detail: evt.data }),
          );
        } else {
          try {
            const msg = JSON.parse(evt.data);
            if (msg.type === "connected") {
              this.dispatchEvent(
                Object.assign(new Event("connected"), { detail: msg }),
              );
            } else {
              this.dispatchEvent(
                Object.assign(new Event("ctrl"), { detail: msg }),
              );
            }
          } catch {
            console.warn("[WsClient] Received non-JSON text frame");
          }
        }
      };

      this._ws.onerror = (evt) => {
        this.dispatchEvent(Object.assign(new Event("error"), { detail: evt }));
      };

      this._ws.onclose = (evt) => {
        this._connected = false;
        this.dispatchEvent(new Event("disconnected"));
        if (!this._intentionalClose) {
          this._scheduleRetry();
        }
      };
    } catch (err) {
      this.dispatchEvent(Object.assign(new Event("error"), { detail: err }));
      this._scheduleRetry();
    }
  }

  _scheduleRetry() {
    if (this._retryCount >= this._maxRetries) {
      console.error("[WsClient] Max reconnection attempts reached");
      return;
    }
    const delay = Math.min(
      this._baseDelay * 2 ** this._retryCount,
      this._maxDelay,
    );
    this._retryCount++;
    console.info(
      `[WsClient] Reconnecting in ${delay}ms (attempt ${this._retryCount})`,
    );
    this._retryTimer = setTimeout(() => this._doConnect(), delay);
  }

  _cancelRetry() {
    if (this._retryTimer !== null) {
      clearTimeout(this._retryTimer);
      this._retryTimer = null;
    }
  }
}
