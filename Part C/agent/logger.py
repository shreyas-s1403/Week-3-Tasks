"""Structured step logging, shortening, and Markdown formatting for agent runs."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


def shorten(value: Any, max_chars: int = 240) -> str:
    """Convert any value to a single-line shortened preview string."""
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, default=str)
        except Exception:
            text = str(value)
    text = " ".join(text.split())
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3] + "..."


@dataclass
class StepLog:
    step: int
    agent: str  # e.g., "Agent", "Researcher", "Writer", "System"
    event_type: str  # "tool_call", "handoff", "llm_response", "budget_stop", "error"
    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)
    result_preview: str = ""
    status: str = "ok"  # "ok", "error", "stopped"
    duration_ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunTrace:
    question: str
    mode: str  # "two_agent" or "single_agent"
    model: str
    answer: str
    steps: list[StepLog] = field(default_factory=list)
    total_steps: int = 0
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    total_duration_ms: float = 0.0
    stopped_reason: str | None = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def add_step(
        self,
        *,
        agent: str,
        event_type: str,
        tool: str,
        arguments: dict[str, Any] | None = None,
        result: Any = "",
        status: str = "ok",
        duration_ms: float = 0.0,
        tokens_in: int = 0,
        tokens_out: int = 0,
        max_chars: int = 240,
    ) -> StepLog:
        entry = StepLog(
            step=len(self.steps) + 1,
            agent=agent,
            event_type=event_type,
            tool=tool,
            arguments=arguments or {},
            result_preview=shorten(result, max_chars=max_chars),
            status=status,
            duration_ms=round(duration_ms, 2),
            tokens_in=tokens_in,
            tokens_out=tokens_out,
        )
        self.steps.append(entry)
        return entry

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        """Render a clean Markdown block ready to inspect or paste into README.md."""
        lines = [
            f"**Question:** {self.question}",
            "",
            f"- **Mode:** `{self.mode}` | **Model:** `{self.model}`",
            f"- **Steps:** {self.total_steps} | **Tokens:** {self.total_tokens:,} "
            f"(in: {self.total_input_tokens:,}, out: {self.total_output_tokens:,}) | "
            f"**Est. Cost:** ${self.estimated_cost_usd:.6f} | **Total Time:** {self.total_duration_ms:.1f} ms",
        ]
        if self.stopped_reason:
            lines.append(f"- **Stopped Reason:** `{self.stopped_reason}`")
        lines.extend(
            [
                "",
                "**Step Log:**",
                "",
                "| # | Agent | Action / Tool | Arguments | Result (shortened) | Status | Time (ms) |",
                "|---:|---|---|---|---|---|---:|",
            ]
        )
        for s in self.steps:
            args_str = shorten(s.arguments, 120).replace("|", "\\|")
            res_str = s.result_preview.replace("|", "\\|")
            lines.append(
                f"| {s.step} | {s.agent} | `{s.tool}` | `{args_str}` | {res_str} | {s.status} | {s.duration_ms:.1f} |"
            )
        lines.extend(["", "**Final Answer:**", "", self.answer, ""])
        return "\n".join(lines)
