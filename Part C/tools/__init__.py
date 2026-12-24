"""Tool registry, schemas, Gemini declarations, and validated execution layer."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Callable

from google.genai import types
from pydantic import BaseModel, ValidationError

from config import AgentSettings
from tools.calculator import CalculatorInput, safe_calculate
from tools.documents import DocumentSearchInput, get_index_status, search_documents
from tools.web_search import WebSearchInput, web_search


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    json_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class ToolResult:
    tool_name: str
    arguments: dict[str, Any]
    ok: bool
    data: dict[str, Any]
    duration_ms: float
    error_type: str | None = None


def _clean_schema_for_gemini(schema: dict[str, Any]) -> dict[str, Any]:
    """Strip Pydantic metadata keys that some Gemini schema validators reject."""
    disallowed = {"additionalProperties", "$defs", "title"}

    def _strip(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {
                k: _strip(v)
                for k, v in obj.items()
                if k not in disallowed
            }
        if isinstance(obj, list):
            return [_strip(item) for item in obj]
        return obj

    cleaned = _strip(schema)
    # Remove nullable anyOf[T, null] -> simple T for broad Gemini compatibility
    props = cleaned.get("properties", {})
    for prop_name, prop_schema in list(props.items()):
        if isinstance(prop_schema, dict) and "anyOf" in prop_schema:
            non_null = [s for s in prop_schema["anyOf"] if s.get("type") != "null"]
            if len(non_null) == 1:
                merged = dict(non_null[0])
                if "description" in prop_schema:
                    merged["description"] = prop_schema["description"]
                props[prop_name] = merged
    return cleaned


class ToolRegistry:
    """Central registry holding validated tool specs and safe execution logic."""

    def __init__(self, settings: AgentSettings) -> None:
        self.settings = settings
        self._tools: dict[str, ToolSpec] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        self.register(
            ToolSpec(
                name="calculator",
                description=(
                    "Safely evaluate arithmetic expressions (AST-based, no eval). "
                    "Use this for ALL mathematical calculations, percentages, GST/tax, "
                    "unit conversions, totals, differences, square roots, and rounding."
                ),
                input_model=CalculatorInput,
                json_schema=_clean_schema_for_gemini(CalculatorInput.model_json_schema()),
                handler=lambda args: safe_calculate(expression=args["expression"]),
            )
        )
        self.register(
            ToolSpec(
                name="web_search",
                description=(
                    "Search the live web using Tavily API for current events, recent news, "
                    "up-to-date prices, rates, policies, or facts not present in the local documents."
                ),
                input_model=WebSearchInput,
                json_schema=_clean_schema_for_gemini(WebSearchInput.model_json_schema()),
                handler=lambda args: web_search(
                    query=args["query"],
                    max_results=args.get("max_results", 4),
                    search_depth=args.get("search_depth", "basic"),
                    api_key=self.settings.tavily_api_key,
                ),
            )
        )
        self.register(
            ToolSpec(
                name="search_documents",
                description=(
                    "Semantically search the local Week 2 DocuMind PDF knowledge base "
                    "(ChromaDB + all-MiniLM-L6-v2). Contains 'Employee Leave.pdf' "
                    "(Northstar Services leave & attendance policy) and 'Document 2.pdf' "
                    "(BluePeak Analytics information security & data handling policy)."
                ),
                input_model=DocumentSearchInput,
                json_schema=_clean_schema_for_gemini(DocumentSearchInput.model_json_schema()),
                handler=lambda args: search_documents(
                    query=args["query"],
                    top_k=args.get("top_k", 4),
                    source_filter=args.get("source_filter"),
                    chroma_path=self.settings.chroma_path,
                    collection_name=self.settings.chroma_collection,
                    embedding_model_name=self.settings.embedding_model,
                ),
            )
        )

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    @property
    def names(self) -> list[str]:
        return list(self._tools.keys())

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def gemini_declarations(self) -> list[types.FunctionDeclaration]:
        return [
            types.FunctionDeclaration(
                name=spec.name,
                description=spec.description,
                parameters_json_schema=spec.json_schema,
            )
            for spec in self._tools.values()
        ]

    def gemini_tool(self) -> types.Tool:
        return types.Tool(function_declarations=self.gemini_declarations())

    def index_status(self) -> dict[str, Any]:
        return get_index_status(self.settings.chroma_path, self.settings.chroma_collection)

    def execute(self, tool_name: str, raw_args: dict[str, Any] | None) -> ToolResult:
        """Validate arguments against Pydantic schema and run tool with error containment."""
        started = time.perf_counter()
        args_dict = dict(raw_args) if isinstance(raw_args, dict) else {}

        spec = self._tools.get(tool_name)
        if spec is None:
            elapsed = (time.perf_counter() - started) * 1000
            return ToolResult(
                tool_name=tool_name,
                arguments=args_dict,
                ok=False,
                data={
                    "error": f"Unknown tool '{tool_name}'. Available tools: {', '.join(self.names)}",
                    "error_type": "UnknownToolError",
                },
                duration_ms=round(elapsed, 2),
                error_type="UnknownToolError",
            )

        if not isinstance(raw_args, dict) and raw_args is not None:
            elapsed = (time.perf_counter() - started) * 1000
            return ToolResult(
                tool_name=tool_name,
                arguments={},
                ok=False,
                data={
                    "error": f"Invalid arguments payload: expected dict, got {type(raw_args).__name__}.",
                    "error_type": "ValidationError",
                },
                duration_ms=round(elapsed, 2),
                error_type="ValidationError",
            )

        try:
            validated = spec.input_model.model_validate(args_dict)
            clean_args = validated.model_dump()
        except ValidationError as exc:
            elapsed = (time.perf_counter() - started) * 1000
            details = "; ".join(
                f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
                for err in exc.errors()
            )
            return ToolResult(
                tool_name=tool_name,
                arguments=args_dict,
                ok=False,
                data={
                    "error": f"Argument validation failed for '{tool_name}': {details}",
                    "error_type": "ValidationError",
                },
                duration_ms=round(elapsed, 2),
                error_type="ValidationError",
            )

        try:
            output = spec.handler(clean_args)
            elapsed = (time.perf_counter() - started) * 1000
            return ToolResult(
                tool_name=tool_name,
                arguments=clean_args,
                ok=True,
                data=output,
                duration_ms=round(elapsed, 2),
            )
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000
            return ToolResult(
                tool_name=tool_name,
                arguments=clean_args,
                ok=False,
                data={
                    "error": f"{type(exc).__name__}: {exc}",
                    "error_type": type(exc).__name__,
                },
                duration_ms=round(elapsed, 2),
                error_type=type(exc).__name__,
            )


__all__ = [
    "ToolRegistry",
    "ToolResult",
    "ToolSpec",
    "CalculatorInput",
    "WebSearchInput",
    "DocumentSearchInput",
    "safe_calculate",
    "web_search",
    "search_documents",
]
