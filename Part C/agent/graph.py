"""LangGraph multi-tool agent supporting Single-Agent and Two-Agent (Researcher -> Writer) flows."""

from __future__ import annotations

import time
from datetime import date
from typing import Any, Literal, Protocol, TypedDict

from google.genai import types
from langgraph.graph import END, START, StateGraph

from agent.budget import BudgetExceededError, BudgetTracker
from agent.llm import GeminiLLMClient, LLMResponse, ToolCallRequest
from agent.logger import RunTrace, shorten
from agent.memory import ConversationMemory
from config import AgentSettings
from tools import ToolRegistry

AgentMode = Literal["two_agent", "single_agent"]

SINGLE_AGENT_SYSTEM_PROMPT = """You are a helpful, accurate multi-tool assistant.
You have access to three tools:
1. `calculator` — Safe AST arithmetic evaluator. ALWAYS use this for any math, GST/percentages, sums, differences, or unit calculations. Never do mental arithmetic for non-trivial numbers.
2. `web_search` — Live Tavily web search for current events, recent news, up-to-date facts, prices, or rates.
3. `search_documents` — Semantic retriever over the user's Week 2 PDF knowledge base ('Employee Leave.pdf' for Northstar Services leave/attendance policy, 'Document 2.pdf' for BluePeak Analytics security policy).

Rules:
- Use the conversation history to resolve follow-up references like "and what about last year?", "that amount", or "the same policy".
- If a tool returns an error, read the error carefully, correct the arguments if possible, or explain the limitation clearly.
- If a question requires combining information from two sources (e.g., policy/web + calculation), call the required tools before answering.
- Do not fabricate facts or citations. Cite document names/pages for `search_documents` and URLs/titles for `web_search`.
- Be concise, accurate, and clearly structured."""

RESEARCHER_SYSTEM_PROMPT = """You are the Researcher agent in a two-agent workflow (Researcher -> Writer).
Your job is to gather verified facts, policy passages, and exact calculations using tools so the Writer can produce the final user-facing answer.

Available tools:
1. `calculator` — Safe AST evaluator. ALWAYS use this for ANY math, GST/tax, percentage, difference, total, or conversion.
2. `web_search` — Live Tavily web search for current events, recent news, live rates, or external information.
3. `search_documents` — Semantic search over the user's Week 2 DocuMind PDFs ('Employee Leave.pdf' and 'Document 2.pdf').

Instructions:
- Use the conversation history to resolve follow-up questions (e.g., "and what about last year?").
- When a question combines retrieval and math, call the retrieval/search tool(s) FIRST, then call `calculator` with exact extracted values.
- If a tool returns an error, fix the arguments if appropriate or note the error clearly in your research brief.
- Once you have enough verified evidence, STOP calling tools and output a concise, structured RESEARCH BRIEF containing:
  1. Key verified facts (with source names/pages or URLs).
  2. Exact calculator outputs (showing the expression used).
  3. Any missing data, caveats, or tool errors."""

WRITER_SYSTEM_PROMPT = """You are the Writer agent in a two-agent workflow (Researcher -> Writer).
You receive the user's question, the recent conversation history, and the Researcher's verified research brief.

Instructions:
- Produce a clear, concise, direct final answer strictly grounded in the Researcher's brief and conversation history.
- Preserve every number, percentage, date, formula, source name, page number, and URL accurately.
- Never invent new facts or alter calculated values.
- If the Researcher reported a tool error or missing information, state it transparently and concisely.
- Format cleanly with short bullets or bold key figures when helpful."""


class LLMProtocol(Protocol):
    model: str

    def generate(
        self,
        *,
        system_instruction: str,
        contents: list[Any],
        tool: types.Tool | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse: ...


class AgentState(TypedDict, total=False):
    question: str
    history_text: str
    messages: list[Any]
    pending_tool_calls: list[ToolCallRequest]
    research_brief: str
    sources_used: list[str]
    final_answer: str
    stopped_reason: str | None


def _build_user_prompt(question: str, history_text: str) -> str:
    today = date.today().isoformat()
    return (
        f"Current date: {today}\n\n"
        f"Conversation history:\n{history_text}\n\n"
        f"Current user question:\n{question}"
    )


def _content_from_user_text(text: str) -> types.Content:
    return types.Content(role="user", parts=[types.Part(text=text)])


def _content_from_tool_responses(responses: list[tuple[str, dict[str, Any]]]) -> types.Content:
    parts = [
        types.Part.from_function_response(name=tool_name, response=payload)
        for tool_name, payload in responses
    ]
    return types.Content(role="user", parts=parts)


def build_agent_graph(
    *,
    mode: AgentMode,
    llm: LLMProtocol,
    registry: ToolRegistry,
    budget: BudgetTracker,
    trace: RunTrace,
    settings: AgentSettings,
):
    """Compile a LangGraph state machine for either single-agent or two-agent mode."""
    tool_decl = registry.gemini_tool()
    system_prompt = RESEARCHER_SYSTEM_PROMPT if mode == "two_agent" else SINGLE_AGENT_SYSTEM_PROMPT
    actor_label = "Researcher" if mode == "two_agent" else "Agent"

    def reasoning_node(state: AgentState) -> dict[str, Any]:
        try:
            budget.check_before_step()
        except BudgetExceededError as exc:
            trace.add_step(
                agent=actor_label,
                event_type="budget_stop",
                tool=exc.reason,
                result=exc.detail,
                status="stopped",
                max_chars=settings.result_log_max_chars,
            )
            return {
                "pending_tool_calls": [],
                "stopped_reason": exc.reason,
                "research_brief": state.get("research_brief") or f"Stopped early: {exc.detail}",
                "final_answer": (
                    f"Stopped early due to safety limit (`{exc.reason}`): {exc.detail}"
                ),
            }

        started = time.perf_counter()
        try:
            response = llm.generate(
                system_instruction=system_prompt,
                contents=state["messages"],
                tool=tool_decl,
                temperature=0.1,
            )
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000
            err_msg = f"LLM call failed: {type(exc).__name__}: {exc}"
            trace.add_step(
                agent=actor_label,
                event_type="error",
                tool="gemini_llm",
                result=err_msg,
                status="error",
                duration_ms=elapsed,
                max_chars=settings.result_log_max_chars,
            )
            return {
                "pending_tool_calls": [],
                "stopped_reason": "llm_error",
                "research_brief": err_msg,
                "final_answer": f"Unable to complete request: {err_msg}",
            }

        elapsed = (time.perf_counter() - started) * 1000
        budget.record_llm_call(response.input_tokens, response.output_tokens)

        updated_messages = list(state["messages"])
        if response.raw_content is not None:
            updated_messages.append(response.raw_content)
        elif response.text:
            updated_messages.append(
                types.Content(role="model", parts=[types.Part(text=response.text)])
            )

        if response.tool_calls:
            tool_names = ", ".join(tc.name for tc in response.tool_calls)
            trace.add_step(
                agent=actor_label,
                event_type="llm_response",
                tool=f"plan_tools({tool_names})",
                arguments={"tool_calls": [tc.name for tc in response.tool_calls]},
                result=response.text or f"Requested tool(s): {tool_names}",
                status="ok",
                duration_ms=elapsed,
                tokens_in=response.input_tokens,
                tokens_out=response.output_tokens,
                max_chars=settings.result_log_max_chars,
            )
        else:
            trace.add_step(
                agent=actor_label,
                event_type="llm_response",
                tool="research_brief" if mode == "two_agent" else "final_draft",
                result=response.text or "(empty response)",
                status="ok",
                duration_ms=elapsed,
                tokens_in=response.input_tokens,
                tokens_out=response.output_tokens,
                max_chars=settings.result_log_max_chars,
            )

        try:
            budget.check_after_usage()
        except BudgetExceededError as exc:
            trace.add_step(
                agent=actor_label,
                event_type="budget_stop",
                tool=exc.reason,
                result=exc.detail,
                status="stopped",
                max_chars=settings.result_log_max_chars,
            )
            return {
                "messages": updated_messages,
                "pending_tool_calls": [],
                "stopped_reason": exc.reason,
                "research_brief": response.text or f"Stopped early: {exc.detail}",
                "final_answer": response.text or f"Stopped early (`{exc.reason}`): {exc.detail}",
            }

        updates: dict[str, Any] = {
            "messages": updated_messages,
            "pending_tool_calls": response.tool_calls,
        }
        if not response.tool_calls:
            if mode == "two_agent":
                updates["research_brief"] = response.text or "No findings produced."
            else:
                updates["final_answer"] = response.text or "I could not generate an answer."
        return updates

    def tools_node(state: AgentState) -> dict[str, Any]:
        calls = state.get("pending_tool_calls") or []
        tool_responses: list[tuple[str, dict[str, Any]]] = []
        sources = list(state.get("sources_used") or [])
        stopped_reason = state.get("stopped_reason")

        for tc in calls:
            try:
                budget.check_before_step()
            except BudgetExceededError as exc:
                trace.add_step(
                    agent=actor_label,
                    event_type="budget_stop",
                    tool=exc.reason,
                    arguments={"skipped_tool": tc.name},
                    result=exc.detail,
                    status="stopped",
                    max_chars=settings.result_log_max_chars,
                )
                stopped_reason = exc.reason
                tool_responses.append(
                    (tc.name, {"error": exc.detail, "error_type": "BudgetExceededError"})
                )
                break

            budget.record_tool_step()
            result = registry.execute(tc.name, tc.arguments)
            status = "ok" if result.ok else "error"
            if result.ok and tc.name not in sources:
                sources.append(tc.name)

            trace.add_step(
                agent=actor_label,
                event_type="tool_call",
                tool=tc.name,
                arguments=result.arguments,
                result=result.data,
                status=status,
                duration_ms=result.duration_ms,
                max_chars=settings.result_log_max_chars,
            )
            tool_responses.append((tc.name, result.data))

        updated_messages = list(state["messages"])
        if tool_responses:
            updated_messages.append(_content_from_tool_responses(tool_responses))

        updates: dict[str, Any] = {
            "messages": updated_messages,
            "pending_tool_calls": [],
            "sources_used": sources,
        }
        if stopped_reason:
            updates["stopped_reason"] = stopped_reason
            updates["research_brief"] = (
                f"Research stopped early due to `{stopped_reason}` after using tools: {sources}."
            )
            updates["final_answer"] = (
                f"Stopped early due to safety limit (`{stopped_reason}`). "
                f"Tools completed before stop: {', '.join(sources) or 'none'}."
            )
        return updates

    def handoff_node(state: AgentState) -> dict[str, Any]:
        brief = state.get("research_brief") or "No research brief produced."
        sources = state.get("sources_used") or []
        trace.add_step(
            agent="Researcher -> Writer",
            event_type="handoff",
            tool="handoff_to_writer",
            arguments={"tools_used": sources, "brief_chars": len(brief)},
            result=shorten(brief, settings.result_log_max_chars),
            status="ok",
            duration_ms=0.0,
            max_chars=settings.result_log_max_chars,
        )
        return {"research_brief": brief}

    def writer_node(state: AgentState) -> dict[str, Any]:
        try:
            budget.check_before_step()
        except BudgetExceededError as exc:
            trace.add_step(
                agent="Writer",
                event_type="budget_stop",
                tool=exc.reason,
                result=exc.detail,
                status="stopped",
                max_chars=settings.result_log_max_chars,
            )
            fallback = state.get("research_brief") or f"Stopped early: {exc.detail}"
            return {
                "stopped_reason": exc.reason,
                "final_answer": fallback,
            }

        writer_prompt = (
            f"Conversation history:\n{state['history_text']}\n\n"
            f"User question:\n{state['question']}\n\n"
            f"Researcher's verified brief (tools used: {', '.join(state.get('sources_used') or ['none'])}):\n"
            f"{state.get('research_brief', '')}\n\n"
            "Write the final answer for the user now."
        )
        started = time.perf_counter()
        try:
            response = llm.generate(
                system_instruction=WRITER_SYSTEM_PROMPT,
                contents=[_content_from_user_text(writer_prompt)],
                tool=None,
                temperature=0.25,
            )
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000
            err_msg = f"Writer LLM call failed: {type(exc).__name__}: {exc}"
            trace.add_step(
                agent="Writer",
                event_type="error",
                tool="gemini_llm",
                result=err_msg,
                status="error",
                duration_ms=elapsed,
                max_chars=settings.result_log_max_chars,
            )
            return {
                "stopped_reason": "llm_error",
                "final_answer": state.get("research_brief") or err_msg,
            }

        elapsed = (time.perf_counter() - started) * 1000
        budget.record_llm_call(response.input_tokens, response.output_tokens)
        trace.add_step(
            agent="Writer",
            event_type="llm_response",
            tool="compose_final_answer",
            arguments={"grounded_in_tools": state.get("sources_used") or []},
            result=response.text or "(empty answer)",
            status="ok",
            duration_ms=elapsed,
            tokens_in=response.input_tokens,
            tokens_out=response.output_tokens,
            max_chars=settings.result_log_max_chars,
        )
        return {"final_answer": response.text or state.get("research_brief") or "No answer generated."}

    def route_after_reasoning(state: AgentState) -> str:
        if state.get("stopped_reason"):
            return "stop"
        if state.get("pending_tool_calls"):
            return "tools"
        return "handoff" if mode == "two_agent" else "done"

    def route_after_tools(state: AgentState) -> str:
        if state.get("stopped_reason"):
            return "stop"
        return "reasoning"

    workflow = StateGraph(AgentState)
    workflow.add_node("reasoning", reasoning_node)
    workflow.add_node("tools", tools_node)
    workflow.add_edge(START, "reasoning")

    if mode == "two_agent":
        workflow.add_node("handoff", handoff_node)
        workflow.add_node("writer", writer_node)
        workflow.add_conditional_edges(
            "reasoning",
            route_after_reasoning,
            {
                "tools": "tools",
                "handoff": "handoff",
                "stop": END,
            },
        )
        workflow.add_conditional_edges(
            "tools",
            route_after_tools,
            {
                "reasoning": "reasoning",
                "stop": END,
            },
        )
        workflow.add_edge("handoff", "writer")
        workflow.add_edge("writer", END)
    else:
        workflow.add_conditional_edges(
            "reasoning",
            route_after_reasoning,
            {
                "tools": "tools",
                "done": END,
                "stop": END,
            },
        )
        workflow.add_conditional_edges(
            "tools",
            route_after_tools,
            {
                "reasoning": "reasoning",
                "stop": END,
            },
        )

    return workflow.compile()


class MultiToolAgent:
    """High-level facade wrapping LangGraph execution, memory, logging, and budgets."""

    def __init__(
        self,
        settings: AgentSettings,
        *,
        mode: AgentMode = "two_agent",
        llm: LLMProtocol | None = None,
        registry: ToolRegistry | None = None,
        memory: ConversationMemory | None = None,
    ) -> None:
        self.settings = settings
        self.mode: AgentMode = mode
        self.registry = registry or ToolRegistry(settings)
        self.memory = memory or ConversationMemory(max_turns=settings.memory_max_turns)
        self._llm = llm

    def _get_llm(self) -> LLMProtocol:
        if self._llm is None:
            self._llm = GeminiLLMClient(
                api_key=self.settings.gemini_api_key,
                model=self.settings.model,
            )
        return self._llm

    def reset_memory(self) -> None:
        self.memory.clear()

    def ask(self, question: str) -> RunTrace:
        clean_question = question.strip()
        if not clean_question:
            raise ValueError("Question cannot be empty.")

        trace = RunTrace(
            question=clean_question,
            mode=self.mode,
            model=self.settings.model,
            answer="",
        )
        budget = BudgetTracker(
            max_steps=self.settings.max_steps,
            max_tokens=self.settings.max_tokens_per_question,
            max_cost_usd=self.settings.max_cost_usd_per_question,
            model=self.settings.model,
        )

        started = time.perf_counter()
        try:
            llm = self._get_llm()
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000
            err_msg = str(exc)
            trace.add_step(
                agent="System",
                event_type="error",
                tool="init_llm",
                result=err_msg,
                status="error",
                duration_ms=elapsed,
                max_chars=self.settings.result_log_max_chars,
            )
            trace.answer = err_msg
            trace.stopped_reason = "config_error"
            trace.total_duration_ms = round(elapsed, 2)
            return trace

        history_text = self.memory.format_for_prompt()
        initial_state: AgentState = {
            "question": clean_question,
            "history_text": history_text,
            "messages": [_content_from_user_text(_build_user_prompt(clean_question, history_text))],
            "pending_tool_calls": [],
            "sources_used": [],
            "research_brief": "",
            "final_answer": "",
            "stopped_reason": None,
        }

        graph = build_agent_graph(
            mode=self.mode,
            llm=llm,
            registry=self.registry,
            budget=budget,
            trace=trace,
            settings=self.settings,
        )

        # LangGraph recursion_limit acts as an extra hard guard above our BudgetTracker.
        final_state = graph.invoke(
            initial_state,
            config={"recursion_limit": max(20, self.settings.max_steps * 3)},
        )

        elapsed = (time.perf_counter() - started) * 1000
        answer = str(final_state.get("final_answer") or "No answer produced.").strip()
        trace.answer = answer
        trace.total_steps = budget.steps_used
        trace.total_input_tokens = budget.input_tokens
        trace.total_output_tokens = budget.output_tokens
        trace.total_tokens = budget.total_tokens
        trace.estimated_cost_usd = round(budget.cost_usd, 6)
        trace.total_duration_ms = round(elapsed, 2)
        trace.stopped_reason = final_state.get("stopped_reason")

        if trace.stopped_reason not in {"config_error", "llm_error"}:
            self.memory.add_pair(clean_question, answer)

        return trace
