/**
 * capture-processor.js — AudioWorkletProcessor for microphone capture.
 *
 * Runs in the dedicated AudioWorklet thread (separate from the main thread).
 * Accumulates 128-sample Web Audio API render quanta into a configurable
 * buffer, converts Float32 → PCM16 in-place, then posts the buffer to the
 * main thread as a transferable ArrayBuffer (zero-copy).
 *
 * processorOptions
 * ─────────────────
 *   chunkSamples  {number}  Samples per emitted chunk. Default: 4000 (= 250ms @ 16 kHz)
 */
class CaptureProcessor extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const opts = (options && options.processorOptions) || {};
    this._chunkSamples = opts.chunkSamples || 4000;
    this._buffer = new Float32Array(this._chunkSamples);
    this._filled = 0;
  }

  process(inputs /*, outputs, parameters */) {
    const channel = inputs[0] && inputs[0][0];
    if (!channel) return true;

    let srcOffset = 0;

    while (srcOffset < channel.length) {
      const space = this._chunkSamples - this._filled;
      const toCopy = Math.min(space, channel.length - srcOffset);

      this._buffer.set(
        channel.subarray(srcOffset, srcOffset + toCopy),
        this._filled,
      );
      this._filled += toCopy;
      srcOffset += toCopy;

      if (this._filled === this._chunkSamples) {
        this._emit();
        this._filled = 0;
      }
    }

    return true; // keep processor alive
  }

  _emit() {
    // Convert Float32 → PCM16 into a transferable Int16Array
    const pcm16 = new Int16Array(this._chunkSamples);
    for (let i = 0; i < this._chunkSamples; i++) {
      const s = Math.max(-1, Math.min(1, this._buffer[i]));
      pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
    this.port.postMessage({ type: "audio", buffer: pcm16.buffer }, [
      pcm16.buffer,
    ]);
  }
}

registerProcessor("capture-processor", CaptureProcessor);
