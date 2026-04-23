"""
Dynamic prompt management.

The active prompt can be updated at runtime via the WebSocket control protocol
without restarting the server.  Each new WebSocket session uses whatever prompt
is current at connection time.
"""
import threading

DEFAULT_PROMPT: str = (
    "You are a helpful, friendly, and concise voice assistant. "
    "Respond naturally and conversationally. Keep your answers brief "
    "and clear. You are in a real-time voice conversation, so never "
    "use markdown, bullet points, or any text formatting. "
    "Speak naturally, as if talking to a person."
)

_lock = threading.Lock()
_active_prompt: str = DEFAULT_PROMPT


def get_system_prompt() -> str:
    """Return the currently active system prompt (thread-safe)."""
    with _lock:
        return _active_prompt


def set_system_prompt(prompt: str) -> None:
    """Replace the active system prompt (thread-safe).

    An empty string resets to the default.
    """
    global _active_prompt
    with _lock:
        _active_prompt = prompt.strip() if prompt.strip() else DEFAULT_PROMPT


def reset_system_prompt() -> None:
    """Reset the active system prompt to the built-in default (thread-safe)."""
    global _active_prompt
    with _lock:
        _active_prompt = DEFAULT_PROMPT
