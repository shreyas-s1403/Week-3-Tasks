"""Offline verification suite (no Gemini or Tavily API calls required)."""

from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

from agent.budget import BudgetExceededError, BudgetTracker
from agent.graph import MultiToolAgent
from agent.llm import LLMResponse, ToolCallRequest
from agent.memory import ConversationMemory
from config import load_settings
from tools import ToolRegistry, safe_calculate


class ScriptedMockLLM:
    """Deterministic mock LLM for testing LangGraph routing, memory, and handoffs."""

    def __init__(self, responses: list[LLMResponse]) -> None:
        self.model = "gemini-3.5-flash-lite"
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        *,
        system_instruction: str,
        contents: list[Any],
        tool: Any = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        self.calls.append(
            {
                "system_instruction": system_instruction,
                "contents_len": len(contents),
                "has_tool": tool is not None,
            }
        )
        if not self._responses:
            return LLMResponse(text="Mock done.", input_tokens=10, output_tokens=5)
        return self._responses.pop(0)


class TestSafeCalculator(unittest.TestCase):
    def test_gst_and_percentages(self) -> None:
        r = safe_calculate("18% * 2,450")
        self.assertEqual(r["result"], 441)
        r2 = safe_calculate("2450 * (1 + 18/100)")
        self.assertEqual(r2["result"], 2891)

    def test_modulo_still_works(self) -> None:
        self.assertEqual(safe_calculate("10 % 3")["result"], 1)

    def test_currency_and_functions(self) -> None:
        self.assertEqual(safe_calculate("₹2,450 + round(sqrt(144), 2)")["result"], 2462)
        self.assertEqual(safe_calculate("max(10, 25, 17)")["result"], 25)

    def test_rejects_unsafe_expressions(self) -> None:
        bad_exprs = [
            "__import__('os').system('dir')",
            "open('secret.txt').read()",
            "1 / 0",
            "2 ** 10000",
            "foo(5)",
            "",
            "1 + 2; 3 + 4",
            "x + 1",
        ]
        for expr in bad_exprs:
            with self.assertRaises((ValueError, ZeroDivisionError, OverflowError), msg=expr):
                safe_calculate(expr)


class TestToolRegistryValidationAndErrors(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load_settings(gemini_api_key="", tavily_api_key="")
        self.registry = ToolRegistry(self.settings)

    def test_gemini_tool_schemas_compile(self) -> None:
        tool = self.registry.gemini_tool()
        names = [fd.name for fd in tool.function_declarations]
        self.assertEqual(names, ["calculator", "web_search", "search_documents"])

    def test_unknown_tool_handled(self) -> None:
        res = self.registry.execute("delete_database", {"confirm": True})
        self.assertFalse(res.ok)
        self.assertEqual(res.error_type, "UnknownToolError")

    def test_validation_rejects_extra_and_invalid_args(self) -> None:
        res_extra = self.registry.execute("calculator", {"expression": "2+2", "evil": 1})
        self.assertFalse(res_extra.ok)
        self.assertEqual(res_extra.error_type, "ValidationError")

        res_range = self.registry.execute("web_search", {"query": "AI news", "max_results": 99})
        self.assertFalse(res_range.ok)
        self.assertEqual(res_range.error_type, "ValidationError")

        res_type = self.registry.execute("calculator", "not-a-dict")  # type: ignore[arg-type]
        self.assertFalse(res_type.ok)
        self.assertEqual(res_type.error_type, "ValidationError")

    def test_missing_tavily_key_returns_clean_error(self) -> None:
        res = self.registry.execute("web_search", {"query": "latest AI news"})
        self.assertFalse(res.ok)
        self.assertIn("TAVILY_API_KEY", res.data["error"])

    def test_calculator_error_contained(self) -> None:
        res = self.registry.execute("calculator", {"expression": "10 / 0"})
        self.assertFalse(res.ok)
        self.assertEqual(res.error_type, "ZeroDivisionError")

    def test_week2_rag_index_and_retrieval(self) -> None:
        status = self.registry.index_status()
        self.assertTrue(status["ready"], msg=f"Week 2 ChromaDB not ready: {status}")
        self.assertGreaterEqual(status["total_chunks"], 1)

        # Perform a real semantic query if sentence-transformers cache is present locally
        res = self.registry.execute(
            "search_documents",
            {"query": "How many annual leave days do employees receive?", "top_k": 3},
        )
        self.assertTrue(res.ok, msg=f"search_documents failed: {res.data}")
        self.assertGreaterEqual(res.data["passage_count"], 1)
        joined = " ".join(p["text"].lower() for p in res.data["passages"])
        self.assertIn("annual leave", joined)


class TestMemoryAndBudget(unittest.TestCase):
    def test_memory_sliding_window(self) -> None:
        mem = ConversationMemory(max_turns=2)
        mem.add_pair("q1", "a1")
        mem.add_pair("q2", "a2")
        mem.add_pair("q3", "a3")
        txt = mem.format_for_prompt()
        self.assertNotIn("q1", txt)
        self.assertIn("q2", txt)
        self.assertIn("q3", txt)

    def test_budget_limits(self) -> None:
        b = BudgetTracker(max_steps=2, max_tokens=100, max_cost_usd=0.01, model="gemini-3.5-flash-lite")
        b.record_llm_call(40, 20)
        b.record_llm_call(30, 5)
        with self.assertRaises(BudgetExceededError) as ctx:
            b.check_before_step()
        self.assertEqual(ctx.exception.reason, "max_steps_reached")

        b_tok = BudgetTracker(max_steps=10, max_tokens=50, max_cost_usd=1.0, model="gemini-3.5-flash-lite")
        b_tok.record_llm_call(40, 20)
        with self.assertRaises(BudgetExceededError) as ctx2:
            b_tok.check_after_usage()
        self.assertEqual(ctx2.exception.reason, "max_tokens_reached")

        b_cost = BudgetTracker(max_steps=10, max_tokens=100000, max_cost_usd=0.000001, model="gemini-3.8-flash")
        b_cost.record_llm_call(5000, 1000)
        with self.assertRaises(BudgetExceededError) as ctx3:
            b_cost.check_after_usage()
        self.assertEqual(ctx3.exception.reason, "max_cost_reached")


class TestLangGraphFlows(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = load_settings(
            gemini_api_key="dummy-offline-test",
            tavily_api_key="",
            max_steps=8,
            max_tokens_per_question=10000,
            max_cost_usd_per_question=0.05,
        )

    def test_two_agent_handoff_and_calculator(self) -> None:
        mock = ScriptedMockLLM(
            [
                # Researcher step 1: calls calculator
                LLMResponse(
                    text="",
                    tool_calls=[ToolCallRequest(name="calculator", arguments={"expression": "2450 * 0.18"})],
                    input_tokens=120,
                    output_tokens=20,
                ),
                # Researcher step 2: produces brief
                LLMResponse(
                    text="Verified via calculator: 2450 * 0.18 = 441.",
                    tool_calls=[],
                    input_tokens=180,
                    output_tokens=25,
                ),
                # Writer step 3: composes final answer
                LLMResponse(
                    text="18% GST on ₹2,450 is **₹441**.",
                    tool_calls=[],
                    input_tokens=150,
                    output_tokens=18,
                ),
            ]
        )
        agent = MultiToolAgent(settings=self.settings, mode="two_agent", llm=mock)
        trace = agent.ask("What is 18% GST on 2,450 rupees?")

        self.assertIsNone(trace.stopped_reason)
        self.assertIn("441", trace.answer)
        self.assertEqual(trace.total_steps, 4)  # LLM + tool + LLM + Writer
        events = [s.event_type for s in trace.steps]
        self.assertIn("tool_call", events)
        self.assertIn("handoff", events)
        handoff = next(s for s in trace.steps if s.event_type == "handoff")
        self.assertEqual(handoff.agent, "Researcher -> Writer")
        self.assertEqual(handoff.tool, "handoff_to_writer")
        # Memory recorded for follow-up turn
        self.assertEqual(len(agent.memory.turns), 2)

    def test_single_agent_step_limit_stops_loop(self) -> None:
        infinite_tool_calls = [
            LLMResponse(
                text="",
                tool_calls=[ToolCallRequest(name="calculator", arguments={"expression": "1 + 1"})],
                input_tokens=50,
                output_tokens=10,
            )
            for _ in range(10)
        ]
        tight_settings = load_settings(
            gemini_api_key="dummy-offline-test",
            tavily_api_key="",
            max_steps=3,
        )
        agent = MultiToolAgent(
            settings=tight_settings,
            mode="single_agent",
            llm=ScriptedMockLLM(infinite_tool_calls),
        )
        trace = agent.ask("Loop forever")
        self.assertEqual(trace.stopped_reason, "max_steps_reached")
        self.assertLessEqual(trace.total_steps, 3)

    def test_two_agent_follow_up_uses_memory(self) -> None:
        mock = ScriptedMockLLM(
            [
                LLMResponse(text="Brief 1: ₹441 GST.", input_tokens=40, output_tokens=10),
                LLMResponse(text="Answer 1: ₹441.", input_tokens=40, output_tokens=10),
                LLMResponse(text="Brief 2: Uses previous turn.", input_tokens=40, output_tokens=10),
                LLMResponse(text="Answer 2: Follow-up answered.", input_tokens=40, output_tokens=10),
            ]
        )
        agent = MultiToolAgent(settings=self.settings, mode="two_agent", llm=mock)
        agent.ask("First question about 2450")
        trace2 = agent.ask("And what about last year?")
        self.assertIn("Follow-up answered", trace2.answer)
        self.assertEqual(len(agent.memory.turns), 4)


if __name__ == "__main__":
    print(f"Running offline tests from: {Path(__file__).resolve()}")
    unittest.main(verbosity=2)
