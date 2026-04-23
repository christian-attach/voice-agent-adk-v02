"""
Low-level audio utilities for the streaming pipeline.

All functions are pure / side-effect-free so they are trivially testable.
"""
import struct
from typing import Generator


# ---------------------------------------------------------------------------
# PCM conversion helpers
# ---------------------------------------------------------------------------

def pcm16_to_float32(pcm_bytes: bytes) -> list[float]:
    """Decode little-endian PCM16 bytes to normalised float32 samples [-1, 1]."""
    num_samples = len(pcm_bytes) // 2
    if num_samples == 0:
        return []
    samples = struct.unpack_from(f"<{num_samples}h", pcm_bytes)
    return [s / 32768.0 for s in samples]


def float32_to_pcm16(samples: list[float]) -> bytes:
    """Encode normalised float32 samples to little-endian PCM16 bytes."""
    clamped = [max(-1.0, min(1.0, s)) for s in samples]
    ints = [-32768 if s == -1.0 else int(s * 32767) for s in clamped]
    return struct.pack(f"<{len(ints)}h", *ints)


def validate_pcm16(data: bytes) -> bool:
    """Return True if *data* is a non-empty, even-length byte string (valid PCM16)."""
    return bool(data) and len(data) % 2 == 0


# ---------------------------------------------------------------------------
# Chunker — buffers a raw byte stream and yields fixed-size chunks
# ---------------------------------------------------------------------------

class AudioChunker:
    """Buffer incoming PCM bytes and yield fixed-size chunks for ADK ingestion.

    This implements backpressure-safe chunking: partial frames are held in an
    internal buffer and only emitted once a complete chunk is accumulated.

    Args:
        chunk_bytes: Target chunk size in bytes.  Must be even (PCM16 frames).
    """

    def __init__(self, chunk_bytes: int) -> None:
        if chunk_bytes <= 0 or chunk_bytes % 2 != 0:
            raise ValueError("chunk_bytes must be a positive even integer")
        self.chunk_bytes = chunk_bytes
        self._buf = bytearray()

    # ------------------------------------------------------------------
    def push(self, data: bytes) -> Generator[bytes, None, None]:
        """Append *data* to the internal buffer and yield complete chunks."""
        self._buf.extend(data)
        while len(self._buf) >= self.chunk_bytes:
            chunk = bytes(self._buf[: self.chunk_bytes])
            del self._buf[: self.chunk_bytes]
            yield chunk

    def flush(self) -> bytes:
        """Return (and clear) any remaining bytes that don't fill a full chunk."""
        remaining = bytes(self._buf)
        self._buf.clear()
        return remaining

    def reset(self) -> None:
        """Discard all buffered data (call on session teardown)."""
        self._buf.clear()

    @property
    def buffered_bytes(self) -> int:
        return len(self._buf)
