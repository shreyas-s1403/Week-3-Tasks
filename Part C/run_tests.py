"""Run the 4 required evaluation questions (+ follow-up memory test) and save logs."""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from agent.graph import AgentMode, MultiToolAgent
from config import load_settings

# (title, question, reset_memory_before)
TEST_CASES = [
    (
        "Q1 — Math Question (calculator)",
        "What is 18% GST on 2,450 rupees, and what is the total amount including GST?",
        True,
    ),
    (
        "Q2 — Current Events Question (web_search)",
        "What are the latest major AI model or developer platform announcements right now?",
        True,
    ),
    (
        "Q3 — Week 2 Documents Question (search_documents)",
        "According to our policy documents, how many annual leave days and sick leave days do employees receive, and what is the carry-forward limit?",
        True,
    ),
    (
        "Q4 — Two Tools Together (search_documents + calculator)",
        "Using our Employee Leave policy for the maximum carry-forward days and assuming an employee works 22 working days per month at a monthly salary of ₹55,000, what is the monetary value of those days?",
        True,
    ),
    (
        "Q5 — Follow-Up Memory Test (uses Q4 context + search_documents)",
        "And when do those carried-forward days expire according to that same policy?",
        False,
    ),
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the 4 required test questions and save logs.")
    parser.add_argument(
        "--mode",
        choices=["two_agent", "single_agent"],
        default="two_agent",
        help="Workflow mode to test (default: two_agent).",
    )
    parser.add_argument("--out-md", default="test_logs.md", help="Output Markdown file path.")
    parser.add_argument("--out-json", default="test_logs.json", help="Output JSON file path.")
    args = parser.parse_args()

    settings = load_settings()
    if not settings.gemini_api_key or settings.gemini_api_key.startswith("your_"):
        raise SystemExit(
            "GEMINI_API_KEY is missing in Part_C/.env. Add your keys before running live tests."
        )
    if not settings.tavily_api_key or settings.tavily_api_key.startswith("your_"):
        raise SystemExit(
            "TAVILY_API_KEY is missing in Part_C/.env. Add your keys before running live tests."
        )

    mode: AgentMode = args.mode
    agent = MultiToolAgent(settings=settings, mode=mode)

    md_sections = [
        f"# Live Test Run Logs ({mode})",
        "",
        f"_Generated on {datetime.now().isoformat(timespec='seconds')} | Model: `{settings.model}` | "
        f"Limits: max_steps={settings.max_steps}, max_tokens={settings.max_tokens_per_question:,}, "
        f"max_cost=${settings.max_cost_usd_per_question:.4f}_",
        "",
    ]
    json_records = []

    for idx, (title, question, reset_before) in enumerate(TEST_CASES):
        if idx > 0:
            # Pause briefly to stay under free-tier per-minute rate limits
            time.sleep(10)
        if reset_before:
            agent.reset_memory()
        print(f"\n=== {title} ===")
        print(f"Question: {question}")
        trace = agent.ask(question)
        print(trace.to_markdown())
        md_sections.extend([f"## {title}", "", trace.to_markdown(), ""])
        json_records.append({"title": title, **trace.to_dict()})

    out_md = Path(args.out_md)
    out_json = Path(args.out_json)
    out_md.write_text("\n".join(md_sections), encoding="utf-8")
    out_json.write_text(json.dumps(json_records, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved Markdown logs to: {out_md.resolve()}")
    print(f"Saved JSON logs to:     {out_json.resolve()}")


if __name__ == "__main__":
    main()
