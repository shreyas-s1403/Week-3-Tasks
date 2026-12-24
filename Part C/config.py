"""Central configuration and environment loading for the Week 3 Multi-Tool Agent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
WEEK2_CHROMA_DEFAULT = (
    PROJECT_ROOT.parent.parent / "Week 2" / "Part_C" / "chroma_store"
).resolve()

# Load .env from Week 3/Part_C/.env first, then fallback to Week 2/Part_C/.env
_ENV_CANDIDATES = [
    PROJECT_ROOT / ".env",
    PROJECT_ROOT.parent.parent / "Week 2" / "Part_C" / ".env",
]
for _env_path in _ENV_CANDIDATES:
    if _env_path.is_file():
        load_dotenv(dotenv_path=_env_path, override=False)

# Approximate USD pricing per 1M tokens (configurable/conservative estimates for budget tracking)
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    # model_name: (input_usd_per_1m, output_usd_per_1m)
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-3.8-flash": (0.30, 2.50),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "gemini-2.0-flash": (0.10, 0.40),
}
DEFAULT_PRICING = (0.30, 1.50)


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost for a model call from token counts."""
    in_price, out_price = MODEL_PRICING_PER_1M.get(model, DEFAULT_PRICING)
    return (input_tokens / 1_000_000.0) * in_price + (output_tokens / 1_000_000.0) * out_price


@dataclass(frozen=True)
class AgentSettings:
    gemini_api_key: str
    tavily_api_key: str
    model: str
    max_steps: int
    max_tokens_per_question: int
    max_cost_usd_per_question: float
    chroma_path: Path
    chroma_collection: str
    embedding_model: str = "all-MiniLM-L6-v2"
    memory_max_turns: int = 8
    result_log_max_chars: int = 260


def load_settings(
    *,
    gemini_api_key: str | None = None,
    tavily_api_key: str | None = None,
    model: str | None = None,
    max_steps: int | None = None,
    max_tokens_per_question: int | None = None,
    max_cost_usd_per_question: float | None = None,
) -> AgentSettings:
    """Build runtime settings from explicit overrides and environment variables."""
    chroma_raw = os.getenv("CHROMA_PATH", "").strip()
    chroma_path = Path(chroma_raw).resolve() if chroma_raw else WEEK2_CHROMA_DEFAULT

    return AgentSettings(
        gemini_api_key=(gemini_api_key if gemini_api_key is not None else os.getenv("GEMINI_API_KEY", "")).strip(),
        tavily_api_key=(tavily_api_key if tavily_api_key is not None else os.getenv("TAVILY_API_KEY", "")).strip(),
        model=(model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")).strip(),
        max_steps=int(max_steps if max_steps is not None else os.getenv("MAX_STEPS", "10")),
        max_tokens_per_question=int(
            max_tokens_per_question
            if max_tokens_per_question is not None
            else os.getenv("MAX_TOKENS_PER_QUESTION", "12000")
        ),
        max_cost_usd_per_question=float(
            max_cost_usd_per_question
            if max_cost_usd_per_question is not None
            else os.getenv("MAX_COST_USD_PER_QUESTION", "0.05")
        ),
        chroma_path=chroma_path,
        chroma_collection=os.getenv("CHROMA_COLLECTION", "documind_documents").strip(),
    )
