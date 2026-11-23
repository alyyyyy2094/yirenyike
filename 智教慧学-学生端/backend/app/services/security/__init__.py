"""安全包装与注入防护。"""
from .untrusted import (
    contains_prompt_injection,
    sanitize_assistant_reply,
    wrap_tool_output,
    wrap_untrusted,
)

__all__ = [
    "contains_prompt_injection", "sanitize_assistant_reply", "wrap_tool_output", "wrap_untrusted",
]
