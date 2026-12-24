"""Conversation memory for multi-turn follow-up questions."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ChatTurn:
    role: str  # "user" or "assistant"
    content: str


@dataclass
class ConversationMemory:
    """Bounded sliding-window conversation memory shared across turns."""

    max_turns: int = 8  # number of user+assistant turn pairs
    turns: list[ChatTurn] = field(default_factory=list)

    def add_user(self, content: str) -> None:
        text = content.strip()
        if not text:
            return
        self.turns.append(ChatTurn(role="user", content=text))
        self._trim()

    def add_assistant(self, content: str) -> None:
        text = content.strip()
        if not text:
            return
        self.turns.append(ChatTurn(role="assistant", content=text))
        self._trim()

    def add_pair(self, user_message: str, assistant_message: str) -> None:
        self.add_user(user_message)
        self.add_assistant(assistant_message)

    def _trim(self) -> None:
        max_messages = max(2, self.max_turns * 2)
        if len(self.turns) > max_messages:
            self.turns = self.turns[-max_messages:]

    def clear(self) -> None:
        self.turns.clear()

    def format_for_prompt(self, max_chars_per_msg: int = 1200) -> str:
        """Return compact plain-text transcript for grounding follow-up questions."""
        if not self.turns:
            return "None (first turn of the conversation)."
        lines: list[str] = []
        for turn in self.turns:
            label = "User" if turn.role == "user" else "Assistant"
            text = turn.content.strip()
            if len(text) > max_chars_per_msg:
                text = text[: max_chars_per_msg - 3] + "..."
            lines.append(f"{label}: {text}")
        return "\n".join(lines)

    def to_gemini_contents(self) -> list[dict[str, object]]:
        """Format history for google-genai contents if needed."""
        out: list[dict[str, object]] = []
        for turn in self.turns:
            role = "user" if turn.role == "user" else "model"
            out.append({"role": role, "parts": [{"text": turn.content}]})
        return out
