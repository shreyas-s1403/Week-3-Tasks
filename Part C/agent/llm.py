"""Google GenAI wrapper with explicit tool calling and token usage tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from google import genai
from google.genai import types


@dataclass
class ToolCallRequest:
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCallRequest] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    raw_content: Any = None


class GeminiLLMClient:
    """Thin wrapper over google-genai with automatic function calling disabled."""

    def __init__(self, api_key: str, model: str) -> None:
        if not api_key or api_key.startswith("your_"):
            raise RuntimeError(
                "GEMINI_API_KEY is missing or still set to the placeholder value. "
                "Add your real Gemini API key to Part_C/.env."
            )
        self.model = model
        self._client = genai.Client(api_key=api_key)

    def generate(
        self,
        *,
        system_instruction: str,
        contents: list[Any],
        tool: types.Tool | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        config_kwargs: dict[str, Any] = {
            "system_instruction": system_instruction,
            "temperature": temperature,
        }
        if tool is not None:
            config_kwargs["tools"] = [tool]
            config_kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(
                disable=True
            )

        response = self._client.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(**config_kwargs),
        )

        usage = getattr(response, "usage_metadata", None)
        input_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)

        candidates = getattr(response, "candidates", None) or []
        if not candidates or getattr(candidates[0], "content", None) is None:
            return LLMResponse(
                text="",
                tool_calls=[],
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                raw_content=None,
            )

        raw_content = candidates[0].content
        parts = getattr(raw_content, "parts", None) or []

        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for part in parts:
            fc = getattr(part, "function_call", None)
            if fc is not None and getattr(fc, "name", None):
                args = dict(fc.args) if getattr(fc, "args", None) else {}
                tool_calls.append(ToolCallRequest(name=str(fc.name), arguments=args))
            elif getattr(part, "text", None):
                if not getattr(part, "thought", False):
                    text_parts.append(str(part.text))

        return LLMResponse(
            text="\n".join(text_parts).strip(),
            tool_calls=tool_calls,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            raw_content=raw_content,
        )
