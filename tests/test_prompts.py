"""
Unit tests for the prompt management module.
"""
from backend.agent.prompts import (
    DEFAULT_PROMPT,
    get_system_prompt,
    reset_system_prompt,
    set_system_prompt,
)


class TestPromptManagement:
    def setup_method(self):
        """Ensure each test starts from the default prompt."""
        reset_system_prompt()

    def test_default_prompt_on_reset(self):
        assert get_system_prompt() == DEFAULT_PROMPT

    def test_set_custom_prompt(self):
        set_system_prompt("Custom test prompt")
        assert get_system_prompt() == "Custom test prompt"

    def test_set_empty_string_resets_to_default(self):
        set_system_prompt("  ")  # whitespace only
        assert get_system_prompt() == DEFAULT_PROMPT

    def test_reset_after_custom(self):
        set_system_prompt("Another prompt")
        reset_system_prompt()
        assert get_system_prompt() == DEFAULT_PROMPT

    def test_prompt_is_trimmed(self):
        set_system_prompt("  trimmed  ")
        assert get_system_prompt() == "trimmed"
