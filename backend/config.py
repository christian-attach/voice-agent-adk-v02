"""
Centralised configuration via pydantic-settings.
All values are read from environment variables or a .env file.
"""
from typing import List, Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # ── Google AI / ADK credentials ───────────────────────────────────────
    google_api_key: Optional[str] = None          # Used for direct Gemini API
    google_cloud_project: Optional[str] = None    # Used for Vertex AI
    google_cloud_location: str = "us-central1"
    # Set to "vertex" to route through Vertex AI, else uses Gemini API key
    adk_backend: str = "gemini"                   # "gemini" | "vertex"

    # ── Agent ─────────────────────────────────────────────────────────────
    agent_model: str = "gemini-2.0-flash-live-001"
    default_system_prompt: str = (
        "You are a helpful, friendly, and concise voice assistant. "
        "Respond naturally and conversationally. Keep your answers brief "
        "and clear. You are in a real-time voice conversation, so never "
        "use markdown, bullet points, or any text formatting."
    )

    # ── Audio pipeline ────────────────────────────────────────────────────
    input_sample_rate: int = 16000    # Hz — Gemini Live API input
    output_sample_rate: int = 24000   # Hz — Gemini Live API output
    audio_chunk_ms: int = 250         # ms per chunk sent to ADK

    # ── Server ────────────────────────────────────────────────────────────
    host: str = "0.0.0.0"
    port: int = 8080
    log_level: str = "info"
    allowed_origins: List[str] = ["*"]

    # ── WebSocket keepalive ───────────────────────────────────────────────
    ws_ping_interval: int = 20   # seconds
    ws_ping_timeout: int = 10    # seconds

    # ── Derived ───────────────────────────────────────────────────────────
    @property
    def input_chunk_bytes(self) -> int:
        """PCM16 bytes per chunk (2 bytes per sample)."""
        return int(self.input_sample_rate * (self.audio_chunk_ms / 1000) * 2)

    @field_validator("adk_backend")
    @classmethod
    def validate_backend(cls, v: str) -> str:
        allowed = {"gemini", "vertex"}
        if v not in allowed:
            raise ValueError(f"adk_backend must be one of {allowed}")
        return v


settings = Settings()
