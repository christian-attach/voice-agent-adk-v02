"""
Google ADK voice agent factory.

The agent is deliberately thin — it delegates all understanding and generation
to the Gemini Live model.  Tools can be injected here as the project grows.
"""
from typing import Optional

from google.adk.agents import Agent

from .prompts import get_system_prompt
from ..config import settings


def create_voice_agent(system_prompt: Optional[str] = None) -> Agent:
    """Instantiate and return a configured ADK ``Agent``.

    Args:
        system_prompt: Override the global active prompt for this instance.
                       Defaults to ``get_system_prompt()``.

    Returns:
        A ready-to-use ADK ``Agent`` configured for streaming voice.
    """
    instruction = system_prompt if system_prompt else get_system_prompt()

    return Agent(
        name="voice_agent",
        model=settings.agent_model,
        description=(
            "Real-time bidirectional voice conversational agent powered by "
            "Gemini Live API via Google ADK."
        ),
        instruction=instruction,
        # generation_config is passed through by ADK to the underlying model
        generate_content_config={
            "response_modalities": ["AUDIO"],
            "speech_config": {
                "voice_config": {
                    "prebuilt_voice_config": {"voice_name": "Aoede"}
                }
            },
        },
    )
