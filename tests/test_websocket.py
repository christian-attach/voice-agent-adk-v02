"""
Integration-style tests for the WebSocket voice endpoint.

These tests use FastAPI's ``TestClient`` with ``httpx`` + ``anyio`` WebSocket
support.  The ADK runner is fully mocked so no real Google API calls are made.
"""
import json
import struct
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend.main import app


def _make_pcm16_chunk(num_samples: int = 4000) -> bytes:
    """Generate silent (zero) PCM16 bytes."""
    return struct.pack(f"<{num_samples}h", *([0] * num_samples))


# ── HTTP endpoint tests ──────────────────────────────────────────────────────

class TestHttpEndpoints:
    def setup_method(self):
        self.client = TestClient(app)

    def test_health_ok(self):
        resp = self.client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert "model" in data

    def test_get_prompt(self):
        resp = self.client.get("/prompt")
        assert resp.status_code == 200
        assert "prompt" in resp.json()

    def test_post_prompt(self):
        resp = self.client.post("/prompt", json={"prompt": "Say hello only"})
        assert resp.status_code == 200
        assert resp.json()["prompt"] == "Say hello only"

    def test_delete_prompt_resets(self):
        self.client.post("/prompt", json={"prompt": "custom"})
        resp = self.client.delete("/prompt")
        assert resp.status_code == 200
        assert resp.json()["status"] == "reset"

    def test_root_returns_html(self):
        resp = self.client.get("/")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]


# ── WebSocket tests ──────────────────────────────────────────────────────────

class TestWebSocketSession:
    """Smoke-test the WebSocket handshake and control message flow using mocked ADK."""

    @pytest.fixture(autouse=True)
    def _mock_adk(self):
        """Patch the ADK runner so no real model calls happen."""
        async def fake_run_live(*args, **kwargs):
            # Yield nothing — simulates agent silence
            return
            yield  # make it an async generator

        with patch("backend.transport.websocket_handler._get_runner") as mock_get_runner:
            mock_runner = MagicMock()
            mock_runner.run_live = fake_run_live
            mock_runner.session_service = AsyncMock()
            mock_runner.session_service.create_session = AsyncMock(return_value=MagicMock())
            mock_get_runner.return_value = mock_runner
            yield

    def test_connected_message(self):
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            msg = json.loads(ws.receive_text())
            assert msg["type"] == "connected"
            assert "session_id" in msg

    def test_ping_pong(self):
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.receive_text()  # consume 'connected'
            ws.send_text(json.dumps({"type": "ping"}))
            resp = json.loads(ws.receive_text())
            assert resp["type"] == "pong"

    def test_config_update(self):
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.receive_text()  # consume 'connected'
            ws.send_text(json.dumps({"type": "config", "prompt": "New test prompt"}))
            resp = json.loads(ws.receive_text())
            assert resp["type"] == "config_applied"

    def test_audio_chunk_accepted(self):
        """Sending a valid PCM16 binary frame should not raise."""
        client = TestClient(app)
        with client.websocket_connect("/ws") as ws:
            ws.receive_text()  # consume 'connected'
            ws.send_bytes(_make_pcm16_chunk())
            # No assertion beyond not raising — chunk is forwarded to ADK queue
