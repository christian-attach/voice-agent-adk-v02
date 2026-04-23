"""
Unit tests for the audio pipeline utilities.

No external dependencies — pure logic only.
"""
import struct

import pytest

from backend.audio.pipeline import (
    AudioChunker,
    float32_to_pcm16,
    pcm16_to_float32,
    validate_pcm16,
)


# ── validate_pcm16 ──────────────────────────────────────────────────────────

class TestValidatePcm16:
    def test_valid_even_length(self):
        assert validate_pcm16(b"\x00\x01") is True

    def test_invalid_empty(self):
        assert validate_pcm16(b"") is False

    def test_invalid_odd_length(self):
        assert validate_pcm16(b"\x00\x01\x02") is False

    def test_valid_large_chunk(self):
        assert validate_pcm16(bytes(8000)) is True  # 4000 PCM16 samples


# ── PCM conversion round-trip ───────────────────────────────────────────────

class TestPcmConversion:
    def test_silence(self):
        silence = bytes(8)
        floats = pcm16_to_float32(silence)
        assert floats == [0.0] * 4

    def test_round_trip_positive(self):
        original = [0.5, 0.25, 0.0, -0.25, -0.5]
        pcm = float32_to_pcm16(original)
        recovered = pcm16_to_float32(pcm)
        for a, b in zip(original, recovered):
            assert abs(a - b) < 0.0001, f"Round-trip mismatch: {a} vs {b}"

    def test_clamp_over(self):
        pcm = float32_to_pcm16([1.5])
        val = struct.unpack_from("<h", pcm)[0]
        assert val == 32767

    def test_clamp_under(self):
        pcm = float32_to_pcm16([-1.5])
        val = struct.unpack_from("<h", pcm)[0]
        assert val == -32768

    def test_empty_input(self):
        assert pcm16_to_float32(b"") == []


# ── AudioChunker ────────────────────────────────────────────────────────────

class TestAudioChunker:
    def test_constructor_rejects_invalid_size(self):
        with pytest.raises(ValueError):
            AudioChunker(0)
        with pytest.raises(ValueError):
            AudioChunker(3)  # odd

    def test_single_exact_chunk(self):
        ch = AudioChunker(4)
        chunks = list(ch.push(b"\x00" * 4))
        assert len(chunks) == 1
        assert len(chunks[0]) == 4

    def test_partial_no_emit(self):
        ch = AudioChunker(8)
        chunks = list(ch.push(b"\x00" * 4))
        assert chunks == []

    def test_two_pushes_yield_chunk(self):
        ch = AudioChunker(8)
        list(ch.push(b"\x01" * 4))
        chunks = list(ch.push(b"\x02" * 4))
        assert len(chunks) == 1
        assert len(chunks[0]) == 8

    def test_large_push_multiple_chunks(self):
        ch = AudioChunker(4)
        chunks = list(ch.push(b"\x00" * 17))
        assert len(chunks) == 4           # 4 complete chunks of 4 bytes
        assert ch.buffered_bytes == 1     # 1 byte left over

    def test_flush(self):
        ch = AudioChunker(8)
        list(ch.push(b"\xAB" * 5))
        remaining = ch.flush()
        assert remaining == b"\xAB" * 5
        assert ch.buffered_bytes == 0

    def test_reset(self):
        ch = AudioChunker(8)
        list(ch.push(b"\x00" * 6))
        ch.reset()
        assert ch.buffered_bytes == 0
