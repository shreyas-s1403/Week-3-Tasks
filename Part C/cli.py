"""Clean command-line chat interface for the Week 3 Multi-Tool LangGraph Agent."""

from __future__ import annotations

import argparse
import json
import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from agent.graph import AgentMode, MultiToolAgent
from agent.logger import RunTrace
from config import load_settings

console = Console()


def print_trace(trace: RunTrace) -> None:
    table = Table(title=f"Execution Log ({trace.mode})", show_lines=False, header_style="bold cyan")
    table.add_column("#", justify="right", width=3)
    table.add_column("Agent", width=20)
    table.add_column("Tool / Action", width=24)
    table.add_column("Arguments", overflow="fold")
    table.add_column("Result (short)", overflow="fold")
    table.add_column("Status", width=8)
    table.add_column("ms", justify="right", width=8)

    for s in trace.steps:
        status_style = "green" if s.status == "ok" else ("yellow" if s.status == "stopped" else "red")
        table.add_row(
            str(s.step),
            s.agent,
            s.tool,
            json.dumps(s.arguments, ensure_ascii=False),
            s.result_preview,
            f"[{status_style}]{s.status}[/{status_style}]",
            f"{s.duration_ms:.1f}",
        )

    console.print(table)
    console.print(
        f"[dim]Steps: {trace.total_steps} | Tokens: {trace.total_tokens:,} "
        f"(in {trace.total_input_tokens:,} / out {trace.total_output_tokens:,}) | "
        f"Est. cost: ${trace.estimated_cost_usd:.6f} | Time: {trace.total_duration_ms:.1f} ms"
        + (f" | Stopped: {trace.stopped_reason}" if trace.stopped_reason else "")
        + "[/dim]"
    )
    console.print(Panel(trace.answer, title="Answer", border_style="green"))


def main() -> int:
    parser = argparse.ArgumentParser(description="CLI chat for the Week 3 Multi-Tool Agent.")
    parser.add_argument(
        "--mode",
        choices=["two_agent", "single_agent"],
        default="two_agent",
        help="Agent workflow mode (default: two_agent Researcher -> Writer).",
    )
    parser.add_argument("--model", default=None, help="Override GEMINI_MODEL.")
    parser.add_argument("--max-steps", type=int, default=None, help="Override MAX_STEPS.")
    args = parser.parse_args()

    settings = load_settings(model=args.model, max_steps=args.max_steps)
    mode: AgentMode = args.mode
    agent = MultiToolAgent(settings=settings, mode=mode)
    idx = agent.registry.index_status()

    console.print(
        Panel(
            f"[bold]Multi-Tool LangGraph Agent[/bold]\n"
            f"Mode: [cyan]{mode}[/cyan] | Model: [cyan]{settings.model}[/cyan]\n"
            f"Budgets: max_steps={settings.max_steps}, "
            f"max_tokens={settings.max_tokens_per_question:,}, "
            f"max_cost=${settings.max_cost_usd_per_question:.4f}\n"
            f"Week 2 KB: {idx.get('total_chunks', 0)} chunks indexed "
            f"({', '.join(d['name'] for d in idx.get('documents', [])) or 'none'})\n"
            f"Commands: /mode <single_agent|two_agent>, /reset, /status, /exit",
            border_style="indigo",
        )
    )

    while True:
        try:
            user_input = console.input("\n[bold blue]You >[/bold blue] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\nBye!")
            return 0

        if not user_input:
            continue
        if user_input.lower() in {"/exit", "/quit", "exit", "quit"}:
            console.print("Bye!")
            return 0
        if user_input.lower() == "/reset":
            agent.reset_memory()
            console.print("[green]Conversation memory cleared.[/green]")
            continue
        if user_input.lower() == "/status":
            console.print(
                f"Mode: {agent.mode} | Memory turns: {len(agent.memory.turns)//2} | "
                f"Gemini key set: {bool(settings.gemini_api_key and not settings.gemini_api_key.startswith('your_'))} | "
                f"Tavily key set: {bool(settings.tavily_api_key and not settings.tavily_api_key.startswith('your_'))}"
            )
            continue
        if user_input.lower().startswith("/mode"):
            parts = user_input.split()
            if len(parts) == 2 and parts[1] in {"two_agent", "single_agent"}:
                agent.mode = parts[1]  # type: ignore[assignment]
                console.print(f"[green]Switched mode to {agent.mode}.[/green]")
            else:
                console.print("[yellow]Usage: /mode two_agent | /mode single_agent[/yellow]")
            continue

        with console.status("[bold]Thinking & calling tools...[/bold]"):
            trace = agent.ask(user_input)
        print_trace(trace)


if __name__ == "__main__":
    sys.exit(main())
