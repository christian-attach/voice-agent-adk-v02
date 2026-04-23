/**
 * player-processor.js — AudioWorkletProcessor for low-latency audio playback.
 *
 * Receives PCM16 ArrayBuffers from the main thread (transferable, zero-copy),
 * converts them to Float32, and drains from an internal queue into the Web
 * Audio output buffer on every render quantum.  Outputs silence when the
 * queue is empty (no underrun clicks).
 *
 * Messages from main thread
 * ─────────────────────────
 *   { type: 'audio', buffer: ArrayBuffer }  — enqueue PCM16 chunk
 *   { type: 'clear' }                        — flush queue (e.g., on barge-in)
 */
class PlayerProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    /** @type {Float32Array[]} */
    this._queue = [];
    this._currentChunk = null;
    this._chunkOffset = 0;

    this.port.onmessage = ({ data }) => {
      if (data.type === "audio") {
        const int16 = new Int16Array(data.buffer);
        const f32 = new Float32Array(int16.length);
        for (let i = 0; i < int16.length; i++) {
          f32[i] = int16[i] / (int16[i] < 0 ? 0x8000 : 0x7fff);
        }
        this._queue.push(f32);
      } else if (data.type === "clear") {
        this._queue = [];
        this._currentChunk = null;
        this._chunkOffset = 0;
      }
    };
  }

  process(/* inputs, */ _inputs, outputs /*, parameters */) {
    const outputChannel = outputs[0] && outputs[0][0];
    if (!outputChannel) return true;

    let outOffset = 0;

    while (outOffset < outputChannel.length) {
      // Refill current chunk from queue
      if (
        !this._currentChunk ||
        this._chunkOffset >= this._currentChunk.length
      ) {
        if (this._queue.length === 0) {
          // Silence for the remainder
          outputChannel.fill(0, outOffset);
          return true;
        }
        this._currentChunk = this._queue.shift();
        this._chunkOffset = 0;
      }

      const available = this._currentChunk.length - this._chunkOffset;
      const needed = outputChannel.length - outOffset;
      const toCopy = Math.min(available, needed);

      outputChannel.set(
        this._currentChunk.subarray(
          this._chunkOffset,
          this._chunkOffset + toCopy,
        ),
        outOffset,
      );

      this._chunkOffset += toCopy;
      outOffset += toCopy;
    }

    return true;
  }
}

registerProcessor("player-processor", PlayerProcessor);
