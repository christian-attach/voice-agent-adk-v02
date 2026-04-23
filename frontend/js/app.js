/**
 * app.js — Main application orchestrator.
 *
 * Wires together WsClient, AudioCapture, and AudioPlayer.
 * Exposes a minimal API for the UI layer (index.html).
 */
import { WsClient } from "./ws-client.js";
import { AudioCapture } from "./audio-capture.js";
import { AudioPlayer } from "./audio-player.js";

// ── Derive WebSocket URL from current page origin ──────────────────────────
function getWsUrl() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  return `${proto}//${location.host}/ws`;
}

// ── State ──────────────────────────────────────────────────────────────────
const State = Object.freeze({
  IDLE: "idle",
  CONNECTING: "connecting",
  READY: "ready",
  SPEAKING: "speaking",
  AGENT_TURN: "agent_turn",
  ERROR: "error",
  DISCONNECTED: "disconnected",
});

class VoiceApp {
  constructor() {
    this._state = State.IDLE;

    this._ws = new WsClient(getWsUrl());
    this._capture = null; // created on first start()
    this._player = new AudioPlayer({ sampleRate: 24000 });

    this._sessionId = null;

    // ── DOM refs ─────────────────────────────────────────────────────────
    this._btnStart = document.getElementById("btn-start");
    this._btnStop = document.getElementById("btn-stop");
    this._statusEl = document.getElementById("status");
    this._promptInput = document.getElementById("prompt-input");
    this._promptBtn = document.getElementById("btn-set-prompt");
    this._logEl = document.getElementById("log");

    this._bindUi();
    this._bindWs();
  }

  // ── UI bindings ───────────────────────────────────────────────────────

  _bindUi() {
    this._btnStart.addEventListener("click", () => this.start());
    this._btnStop.addEventListener("click", () => this.stop());
    this._promptBtn.addEventListener("click", () => this._applyPrompt());
  }

  _bindWs() {
    this._ws.addEventListener("connected", (e) => {
      this._sessionId = e.detail.session_id;
      this._log(`Connected — session ${this._sessionId}`);
      this._setState(State.READY);
    });

    this._ws.addEventListener("audio", (e) => {
      this._player.enqueue(e.detail);
      if (this._state !== State.AGENT_TURN) {
        this._setState(State.AGENT_TURN);
      }
    });

    this._ws.addEventListener("ctrl", (e) => {
      const msg = e.detail;
      if (msg.type === "turn_complete") {
        this._setState(State.READY);
        this._log("Agent finished speaking");
      } else if (msg.type === "config_applied") {
        this._log(`Prompt updated: ${msg.prompt}`);
      } else if (msg.type === "error") {
        this._log(`Server error: ${msg.message}`, "error");
        this._setState(State.ERROR);
      }
    });

    this._ws.addEventListener("disconnected", () => {
      this._setState(State.DISCONNECTED);
      this._log("Disconnected — reconnecting…", "warn");
    });

    this._ws.addEventListener("error", (e) => {
      this._log(`Connection error: ${e.detail}`, "error");
    });
  }

  // ── Public API ────────────────────────────────────────────────────────

  async start() {
    if (this._state === State.SPEAKING || this._state === State.CONNECTING)
      return;

    this._setState(State.CONNECTING);
    this._log("Requesting microphone…");

    try {
      // Init player (requires user gesture)
      await this._player.init();
      await this._player.resume();

      // Init capture (requests microphone permission)
      this._capture = new AudioCapture((buffer) => this._ws.sendAudio(buffer), {
        sampleRate: 16000,
        chunkMs: 250,
      });

      // Connect WS (will trigger State.READY via 'connected' event)
      this._ws.connect();

      // Start capturing after connection is established (or immediately for local dev)
      await this._capture.start();

      this._setState(State.SPEAKING);
      this._log("Microphone active — speak now");
    } catch (err) {
      this._log(`Failed to start: ${err.message}`, "error");
      this._setState(State.ERROR);
    }
  }

  stop() {
    if (this._capture) {
      this._capture.stop();
      this._capture = null;
    }
    this._ws.sendCtrl({ type: "stop" });
    this._ws.disconnect();
    this._player.clear();
    this._setState(State.IDLE);
    this._log("Session stopped");
  }

  // ── Private helpers ───────────────────────────────────────────────────

  _applyPrompt() {
    const prompt = this._promptInput.value.trim();
    if (!prompt) return;
    this._ws.sendCtrl({ type: "config", prompt });
    this._log(`Prompt sent to server`);
  }

  _setState(newState) {
    this._state = newState;
    this._statusEl.textContent = newState.replace("_", " ").toUpperCase();
    this._statusEl.className = `status status--${newState}`;

    const active =
      newState === State.SPEAKING ||
      newState === State.AGENT_TURN ||
      newState === State.READY;
    this._btnStart.disabled = active || newState === State.CONNECTING;
    this._btnStop.disabled = !active;
  }

  _log(msg, level = "info") {
    const now = new Date().toISOString().slice(11, 23);
    const line = document.createElement("div");
    line.className = `log-line log-line--${level}`;
    line.textContent = `[${now}] ${msg}`;
    this._logEl.prepend(line);
    // Keep log bounded
    while (this._logEl.children.length > 100) {
      this._logEl.lastChild.remove();
    }
  }
}

// Boot on DOMContentLoaded
window.addEventListener("DOMContentLoaded", () => {
  window._voiceApp = new VoiceApp();
});
