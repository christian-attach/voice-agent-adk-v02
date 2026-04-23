/**
 * audio-capture.js — Microphone capture via AudioWorklet.
 *
 * Creates an AudioContext at 16 kHz (matching Gemini Live API input rate)
 * so the browser handles resampling internally.  Uses echo cancellation,
 * noise suppression, and automatic gain control by default.
 *
 * Usage
 * ─────
 *   const capture = new AudioCapture(onChunk);
 *   await capture.start();
 *   // … onChunk(ArrayBuffer pcm16) called for every ~250 ms chunk
 *   capture.stop();
 */
export class AudioCapture {
  /**
   * @param {function(ArrayBuffer): void} onChunk  Called with each PCM16 chunk
   * @param {object}  [opts]
   * @param {number}  [opts.sampleRate=16000]       Must match Gemini Live input rate
   * @param {number}  [opts.chunkMs=250]            Chunk duration in milliseconds
   * @param {boolean} [opts.echoCancellation=true]
   * @param {boolean} [opts.noiseSuppression=true]
   * @param {boolean} [opts.autoGainControl=true]
   */
  constructor(
    onChunk,
    {
      sampleRate = 16000,
      chunkMs = 250,
      echoCancellation = true,
      noiseSuppression = true,
      autoGainControl = true,
    } = {},
  ) {
    this._onChunk = onChunk;
    this._sampleRate = sampleRate;
    this._chunkSamples = Math.floor((sampleRate * chunkMs) / 1000);
    this._mediaConstraints = {
      audio: {
        echoCancellation,
        noiseSuppression,
        autoGainControl,
        sampleRate,
      },
      video: false,
    };

    /** @type {AudioContext|null} */
    this._ctx = null;
    /** @type {MediaStream|null} */
    this._stream = null;
    /** @type {AudioWorkletNode|null} */
    this._workletNode = null;
    this._running = false;
  }

  // ── Public API ──────────────────────────────────────────────────────────

  async start() {
    if (this._running) return;

    this._stream = await navigator.mediaDevices.getUserMedia(
      this._mediaConstraints,
    );

    this._ctx = new AudioContext({
      sampleRate: this._sampleRate,
      latencyHint: "interactive",
    });

    // Register worklet processor
    await this._ctx.audioWorklet.addModule("/static/js/capture-processor.js");

    this._workletNode = new AudioWorkletNode(this._ctx, "capture-processor", {
      processorOptions: { chunkSamples: this._chunkSamples },
      numberOfOutputs: 0, // no audio output — capture only
    });

    this._workletNode.port.onmessage = ({ data }) => {
      if (data.type === "audio") {
        this._onChunk(data.buffer);
      }
    };

    const source = this._ctx.createMediaStreamSource(this._stream);
    source.connect(this._workletNode);

    this._running = true;
  }

  stop() {
    if (!this._running) return;
    this._running = false;

    if (this._workletNode) {
      this._workletNode.disconnect();
      this._workletNode = null;
    }
    if (this._stream) {
      this._stream.getTracks().forEach((t) => t.stop());
      this._stream = null;
    }
    if (this._ctx) {
      this._ctx.close();
      this._ctx = null;
    }
  }

  get isRunning() {
    return this._running;
  }
}
