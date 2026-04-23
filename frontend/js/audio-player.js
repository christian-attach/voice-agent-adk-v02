/**
 * audio-player.js — Low-latency PCM16 playback via AudioWorklet.
 *
 * Creates an AudioContext at 24 kHz (Gemini Live API output rate) so the
 * browser handles any downstream resampling.  Audio chunks are pushed into
 * a dedicated AudioWorkletProcessor queue and drained smoothly on every
 * render quantum, eliminating gaps and click artefacts.
 *
 * Usage
 * ─────
 *   const player = new AudioPlayer();
 *   await player.init();
 *   player.enqueue(pcm16ArrayBuffer);
 *   player.clear();   // flush queue (e.g., barge-in)
 */
export class AudioPlayer {
  /**
   * @param {object} [opts]
   * @param {number} [opts.sampleRate=24000]  Must match Gemini Live output rate
   */
  constructor({ sampleRate = 24000 } = {}) {
    this._sampleRate = sampleRate;
    /** @type {AudioContext|null} */
    this._ctx = null;
    /** @type {AudioWorkletNode|null} */
    this._workletNode = null;
    this._ready = false;
  }

  // ── Public API ──────────────────────────────────────────────────────────

  async init() {
    if (this._ready) return;

    this._ctx = new AudioContext({
      sampleRate: this._sampleRate,
      latencyHint: "interactive",
    });
    await this._ctx.audioWorklet.addModule("/static/js/player-processor.js");

    this._workletNode = new AudioWorkletNode(this._ctx, "player-processor", {
      numberOfInputs: 0,
    });
    this._workletNode.connect(this._ctx.destination);

    this._ready = true;
  }

  /**
   * Enqueue a PCM16 ArrayBuffer for immediate playback.
   * @param {ArrayBuffer} buffer
   */
  enqueue(buffer) {
    if (!this._ready) return;
    // Transfer ownership to the worklet thread (zero-copy)
    const copy = buffer.slice(0);
    this._workletNode.port.postMessage({ type: "audio", buffer: copy }, [copy]);
  }

  /** Flush the playback queue (e.g., when the user interrupts). */
  clear() {
    if (!this._ready) return;
    this._workletNode.port.postMessage({ type: "clear" });
  }

  /** Resume the AudioContext if suspended (required after user gesture on some browsers). */
  async resume() {
    if (this._ctx && this._ctx.state === "suspended") {
      await this._ctx.resume();
    }
  }

  get isReady() {
    return this._ready;
  }
}
