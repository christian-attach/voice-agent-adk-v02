"""
WebSocket session handler — the heart of the real-time voice pipeline.

Protocol
--------
Binary frames  → raw PCM16 audio (client → server or server → client)
Text frames    → JSON control messages (bidirectional)

Client → Server control messages
---------------------------------
{"type": "config", "prompt": "<new system prompt>"}
    Apply a new system prompt for the current session.
{"type": "ping"}
    Keepalive; server replies with {"type": "pong"}.
{"type": "stop"}
    Graceful teardown requested by the client.

Server → Client control messages
---------------------------------
{"type": "connected",    "session_id": "<uuid>"}
{"type": "config_applied", "prompt": "<echoed prompt>"}
{"type": "turn_complete"}   — model finished its turn
{"type": "pong"}
{"type": "error",         "message": "<description>"}
"""
import asyncio
import json
import logging
import uuid
from typing import Optional

from fastapi import WebSocket, WebSocketDisconnect
from google.adk.agents import LiveRequestQueue
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types as genai_types

from ..agent.voice_agent import create_voice_agent
from ..agent.prompts import set_system_prompt
from ..audio.pipeline import AudioChunker, validate_pcm16
from ..config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Singleton runner — shared across all WebSocket sessions
# ---------------------------------------------------------------------------
_runner: Optional[Runner] = None
_session_service: Optional[InMemorySessionService] = None


def _get_runner() -> Runner:
    """Return (creating if necessary) the shared ADK Runner."""
    global _runner, _session_service
    if _runner is None:
        _session_service = InMemorySessionService()
        agent = create_voice_agent()
        _runner = Runner(
            agent=agent,
            app_name="voice_agent",
            session_service=_session_service,
        )
        logger.info("ADK Runner initialised (model=%s)", settings.agent_model)
    return _runner


# ---------------------------------------------------------------------------
# Per-connection handler
# ---------------------------------------------------------------------------

class VoiceWebSocketHandler:
    """Manages a single real-time voice session over a WebSocket connection.

    Lifecycle
    ---------
    1. ``connect()``  — accept WS, create ADK session, greet client.
    2. ``handle()``   — run input loop + output loop concurrently via asyncio.gather.
    3. ``_cleanup()`` — release resources on disconnect or error.
    """

    def __init__(self, websocket: WebSocket) -> None:
        self.ws = websocket
        self.session_id = str(uuid.uuid4())
        self.runner: Runner = _get_runner()
        self.live_queue: Optional[LiveRequestQueue] = None
        self.adk_session = None
        self.chunker = AudioChunker(settings.input_chunk_bytes)
        self._stop_event = asyncio.Event()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def connect(self) -> None:
        await self.ws.accept()
        logger.info("[%s] WebSocket connected", self.session_id)

        self.adk_session = await self.runner.session_service.create_session(
            app_name="voice_agent",
            user_id=self.session_id,
        )
        await self._send_ctrl({"type": "connected", "session_id": self.session_id})

    async def handle(self) -> None:
        """Run the bidirectional streaming pipeline until the session ends."""
        self.live_queue = LiveRequestQueue()
        try:
            await asyncio.gather(
                self._input_loop(),
                self._output_loop(),
            )
        except WebSocketDisconnect:
            logger.info("[%s] Client disconnected", self.session_id)
        except Exception as exc:
            logger.error("[%s] Unhandled session error: %s", self.session_id, exc, exc_info=True)
            await self._send_ctrl({"type": "error", "message": str(exc)})
        finally:
            await self._cleanup()

    # ------------------------------------------------------------------
    # Input loop (client → ADK)
    # ------------------------------------------------------------------

    async def _input_loop(self) -> None:
        try:
            while not self._stop_event.is_set():
                message = await self.ws.receive()

                if message["type"] == "websocket.disconnect":
                    break

                if "bytes" in message and message["bytes"]:
                    await self._handle_audio_in(message["bytes"])
                elif "text" in message and message["text"]:
                    await self._handle_ctrl_in(json.loads(message["text"]))
        except WebSocketDisconnect:
            pass
        finally:
            self._stop_event.set()
            if self.live_queue:
                self.live_queue.close()

    async def _handle_audio_in(self, data: bytes) -> None:
        """Buffer incoming PCM16 and forward complete chunks to the Live API."""
        for chunk in self.chunker.push(data):
            if validate_pcm16(chunk):
                self.live_queue.send_realtime(
                    genai_types.Blob(
                        data=chunk,
                        mime_type=f"audio/pcm;rate={settings.input_sample_rate}",
                    )
                )

    async def _handle_ctrl_in(self, msg: dict) -> None:
        msg_type = msg.get("type", "")

        if msg_type == "config":
            new_prompt = msg.get("prompt", "")
            set_system_prompt(new_prompt)
            await self._send_ctrl({"type": "config_applied", "prompt": new_prompt or "reset"})

        elif msg_type == "ping":
            await self._send_ctrl({"type": "pong"})

        elif msg_type == "stop":
            self._stop_event.set()

        else:
            logger.warning("[%s] Unknown control message type: %s", self.session_id, msg_type)

    # ------------------------------------------------------------------
    # Output loop (ADK → client)
    # ------------------------------------------------------------------

    async def _output_loop(self) -> None:
        try:
            async for event in self.runner.run_live(
                session=self.adk_session,
                live_request_queue=self.live_queue,
            ):
                if self._stop_event.is_set():
                    break
                await self._handle_adk_event(event)
        except Exception as exc:
            if not self._stop_event.is_set():
                logger.error("[%s] ADK output error: %s", self.session_id, exc, exc_info=True)

    async def _handle_adk_event(self, event) -> None:
        """Route an ADK / Gemini Live event to the correct client frame."""
        try:
            server_content = getattr(event, "server_content", None)
            if server_content is None:
                return

            model_turn = getattr(server_content, "model_turn", None)
            if model_turn:
                for part in getattr(model_turn, "parts", []):
                    inline_data = getattr(part, "inline_data", None)
                    if inline_data and getattr(inline_data, "data", None):
                        await self.ws.send_bytes(inline_data.data)

            if getattr(server_content, "turn_complete", False):
                await self._send_ctrl({"type": "turn_complete"})

        except Exception as exc:
            logger.error("[%s] Error dispatching ADK event: %s", self.session_id, exc, exc_info=True)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _send_ctrl(self, data: dict) -> None:
        try:
            await self.ws.send_text(json.dumps(data))
        except Exception:
            pass  # Connection may already be closing

    async def _cleanup(self) -> None:
        self.chunker.reset()
        logger.info("[%s] Session resources released", self.session_id)
