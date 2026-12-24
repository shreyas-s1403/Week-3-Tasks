"""Per-question step limit, token budget, and cost budget enforcement."""

from __future__ import annotations

from dataclasses import dataclass

from config import estimate_cost_usd


class BudgetExceededError(RuntimeError):
    """Raised when a run hits its step, token, or USD cost limit."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


@dataclass
class BudgetTracker:
    max_steps: int
    max_tokens: int
    max_cost_usd: float
    model: str
    steps_used: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def check_before_step(self) -> None:
        """Raise BudgetExceededError if starting another step would exceed limits."""
        if self.steps_used >= self.max_steps:
            raise BudgetExceededError(
                "max_steps_reached",
                f"Maximum step limit reached ({self.steps_used}/{self.max_steps} steps).",
            )
        if self.total_tokens >= self.max_tokens:
            raise BudgetExceededError(
                "max_tokens_reached",
                f"Token budget exhausted ({self.total_tokens:,}/{self.max_tokens:,} tokens).",
            )
        if self.cost_usd >= self.max_cost_usd:
            raise BudgetExceededError(
                "max_cost_reached",
                f"Cost budget exhausted (${self.cost_usd:.6f}/${self.max_cost_usd:.6f}).",
            )

    def record_llm_call(self, input_tokens: int, output_tokens: int) -> None:
        """Accumulate LLM step count, tokens, and estimated USD cost."""
        self.steps_used += 1
        self.input_tokens += max(0, int(input_tokens))
        self.output_tokens += max(0, int(output_tokens))
        self.cost_usd += estimate_cost_usd(self.model, input_tokens, output_tokens)

    def record_tool_step(self) -> None:
        """Count a tool execution toward step usage if desired."""
        # Keep steps_used counting agent reasoning/tool cycles consistently.
        self.steps_used += 1

    def check_after_usage(self) -> None:
        """Raise if token or cost budget was exceeded by the last LLM response."""
        if self.total_tokens > self.max_tokens:
            raise BudgetExceededError(
                "max_tokens_reached",
                f"Token budget exceeded ({self.total_tokens:,}/{self.max_tokens:,} tokens).",
            )
        if self.cost_usd > self.max_cost_usd:
            raise BudgetExceededError(
                "max_cost_reached",
                f"Cost budget exceeded (${self.cost_usd:.6f}/${self.max_cost_usd:.6f}).",
            )

    def summary(self) -> dict[str, int | float]:
        return {
            "steps_used": self.steps_used,
            "max_steps": self.max_steps,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "max_tokens": self.max_tokens,
            "cost_usd": round(self.cost_usd, 6),
            "max_cost_usd": self.max_cost_usd,
        }
