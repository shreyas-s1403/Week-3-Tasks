"""Tavily web search tool with strict argument validation and error handling."""

from __future__ import annotations

import os
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class WebSearchInput(BaseModel):
    """Schema for live web search via Tavily API."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(
        ...,
        min_length=2,
        max_length=300,
        description="Search query for current events, live facts, news, or external web data.",
    )
    max_results: int = Field(
        default=4,
        ge=1,
        le=8,
        description="Maximum number of web search results to return (1 to 8).",
    )
    search_depth: Literal["basic", "advanced"] = Field(
        default="basic",
        description="Tavily search depth: 'basic' (fast, default) or 'advanced' (deeper).",
    )

    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < 2:
            raise ValueError("Search query must contain at least 2 non-whitespace characters.")
        return cleaned


def web_search(
    query: str,
    max_results: int = 4,
    search_depth: Literal["basic", "advanced"] = "basic",
    *,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Run a live web search using the Tavily Search API."""
    params = WebSearchInput(
        query=query,
        max_results=max_results,
        search_depth=search_depth,
    )

    resolved_key = (api_key if api_key is not None else os.getenv("TAVILY_API_KEY", "")).strip()
    if not resolved_key or resolved_key.startswith("your_"):
        raise RuntimeError(
            "TAVILY_API_KEY is missing or still set to the placeholder value. "
            "Add your real Tavily API key to Part_C/.env to enable web_search."
        )

    try:
        from tavily import TavilyClient
    except ImportError as exc:
        raise RuntimeError(
            "The 'tavily-python' package is not installed. Run: pip install tavily-python"
        ) from exc

    try:
        client = TavilyClient(api_key=resolved_key)
        response = client.search(
            query=params.query,
            max_results=params.max_results,
            search_depth=params.search_depth,
            include_answer=True,
        )
    except Exception as exc:
        raise RuntimeError(f"Tavily web search failed: {exc}") from exc

    raw_results = response.get("results") or []
    results = []
    for item in raw_results[: params.max_results]:
        content = " ".join(str(item.get("content", "")).split())
        if len(content) > 400:
            content = content[:397] + "..."
        results.append(
            {
                "title": str(item.get("title", "Untitled")).strip(),
                "url": str(item.get("url", "")).strip(),
                "snippet": content,
                "score": round(float(item.get("score", 0.0) or 0.0), 3),
            }
        )

    return {
        "query": params.query,
        "provider": "tavily",
        "answer_summary": str(response.get("answer") or "").strip(),
        "result_count": len(results),
        "results": results,
    }
