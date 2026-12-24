"""Streamlit UI for the Week 3 Multi-Tool LangGraph Agent (Researcher + Writer)."""

from __future__ import annotations

import html
import json
from datetime import datetime
from typing import Any

import streamlit as st

from agent.graph import AgentMode, MultiToolAgent
from agent.logger import RunTrace
from agent.memory import ConversationMemory
from config import load_settings
from tools import ToolRegistry

st.set_page_config(
    page_title="Multi-Tool Research Agent",
    page_icon="◆",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');

:root {
    --bg-base: #f7f8fc;
    --bg-surface: #ffffff;
    --bg-elevated: #f1f4f9;
    --border-subtle: rgba(15, 23, 42, 0.09);
    --text-primary: #0f172a;
    --text-secondary: #475569;
    --text-muted: #64748b;
    --accent: #4f46e5;
    --accent-soft: rgba(79, 70, 229, 0.09);
    --success: #059669;
    --success-soft: rgba(16, 185, 129, 0.11);
    --warning: #d97706;
    --warning-soft: rgba(245, 158, 11, 0.13);
    --danger: #dc2626;
    --danger-soft: rgba(220, 38, 38, 0.1);
}
.stApp {
    background: radial-gradient(ellipse 80% 40% at 50% -10%, rgba(79, 70, 229, 0.08), transparent 65%), var(--bg-base);
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
}
[data-testid="stIconMaterial"], .material-symbols-rounded {
    font-family: 'Material Symbols Rounded' !important;
}
.pill-row { display: flex; flex-wrap: wrap; gap: 0.45rem; margin: 0.5rem 0 0.7rem 0; }
.pill {
    display: inline-flex; align-items: center; gap: 0.35rem;
    font-size: 0.73rem; font-weight: 500;
    padding: 0.22rem 0.6rem; border-radius: 999px;
    background: var(--bg-surface); border: 1px solid var(--border-subtle);
    color: var(--text-secondary);
    font-family: 'JetBrains Mono', monospace;
}
.pill.ok { background: var(--success-soft); color: #047857; border-color: rgba(5, 150, 105, 0.25); }
.pill.warn { background: var(--warning-soft); color: #b45309; border-color: rgba(217, 119, 6, 0.25); }
.pill.accent { background: var(--accent-soft); color: #4338ca; border-color: rgba(79, 70, 229, 0.25); }
.pill.danger { background: var(--danger-soft); color: #b91c1c; border-color: rgba(220, 38, 38, 0.25); }
.step-card {
    background: var(--bg-surface); border: 1px solid var(--border-subtle);
    border-left: 3px solid var(--accent); border-radius: 10px;
    padding: 0.65rem 0.8rem; margin: 0.42rem 0;
}
.step-card.handoff { border-left-color: #059669; background: #f0fdf4; }
.step-card.error { border-left-color: #dc2626; background: #fef2f2; }
.step-card.stopped { border-left-color: #d97706; background: #fffbeb; }
.step-head {
    display: flex; justify-content: space-between; align-items: center;
    gap: 0.5rem; margin-bottom: 0.35rem; flex-wrap: wrap;
}
.step-title { font-weight: 600; font-size: 0.81rem; color: var(--text-primary); }
.step-meta { font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; color: var(--text-muted); }
.step-body {
    font-family: 'JetBrains Mono', monospace; font-size: 0.74rem;
    color: var(--text-secondary); background: #f8fafc;
    border: 1px solid var(--border-subtle); border-radius: 6px;
    padding: 0.45rem 0.6rem; white-space: pre-wrap; word-break: break-word;
}
</style>
""",
    unsafe_allow_html=True,
)

STARTER_PROMPTS = [
    "What is 18% GST on 2,450 rupees, and what is the total?",
    "What are the latest major AI engineering announcements this week?",
    "How many annual leave days and sick leave days do employees get according to our policy?",
    "If an employee earns ₹60,000 per month and takes 5 extra unpaid days off beyond annual leave, use our leave policy rules and calculator to explain the deduction (assuming 22 working days/month).",
]


def _render_trace(trace: RunTrace) -> None:
    status_cls = "ok" if not trace.stopped_reason else "warn"
    status_txt = "completed" if not trace.stopped_reason else trace.stopped_reason
    st.markdown(
        f'<div class="pill-row">'
        f'<span class="pill accent">{html.escape(trace.mode)}</span>'
        f'<span class="pill">steps: {trace.total_steps}</span>'
        f'<span class="pill">tokens: {trace.total_tokens:,}</span>'
        f'<span class="pill">est. cost: ${trace.estimated_cost_usd:.6f}</span>'
        f'<span class="pill">time: {trace.total_duration_ms:.0f} ms</span>'
        f'<span class="pill {status_cls}">{html.escape(status_txt)}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    if not trace.steps:
        return

    with st.expander(f"Execution log ({len(trace.steps)} steps)", expanded=False):
        cards = []
        for s in trace.steps:
            cls = "step-card"
            if s.event_type == "handoff":
                cls += " handoff"
            elif s.status == "error":
                cls += " error"
            elif s.status == "stopped":
                cls += " stopped"

            args_json = html.escape(json.dumps(s.arguments, ensure_ascii=False))
            res_txt = html.escape(s.result_preview)
            tok_txt = f" · {s.tokens_in}+{s.tokens_out} tok" if (s.tokens_in or s.tokens_out) else ""
            cards.append(
                f'<div class="{cls}">'
                f'<div class="step-head">'
                f'<span class="step-title">Step {s.step} · [{html.escape(s.agent)}] {html.escape(s.tool)}</span>'
                f'<span class="step-meta">{html.escape(s.status)} · {s.duration_ms:.1f} ms{tok_txt}</span>'
                f'</div>'
                f'<div class="step-body">args: {args_json}\nresult: {res_txt}</div>'
                f'</div>'
            )
        st.markdown("".join(cards), unsafe_allow_html=True)


def _export_markdown(history: list[dict[str, Any]]) -> str:
    lines = [
        "# Multi-Tool Agent Conversation & Step Logs",
        f"_Exported on {datetime.now().strftime('%Y-%m-%d %H:%M')}_",
        "",
    ]
    for item in history:
        if item["role"] == "user":
            lines.extend(["---", "", f"## User", "", item["content"], ""])
        else:
            trace: RunTrace | None = item.get("trace")
            if trace is not None:
                lines.append(trace.to_markdown())
            else:
                lines.extend(["## Assistant", "", item["content"], ""])
    return "\n".join(lines)


# --------------------------- Session State ----------------------------------
if "messages" not in st.session_state:
    st.session_state["messages"] = []
if "memory" not in st.session_state:
    st.session_state["memory"] = ConversationMemory(max_turns=8)
if "pending_prompt" not in st.session_state:
    st.session_state["pending_prompt"] = None

defaults = load_settings()

# --------------------------- Sidebar ----------------------------------------
with st.sidebar:
    st.markdown("### ◆ Multi-Tool Agent")
    st.caption("LangGraph · Gemini · Tavily · DocuMind RAG")
    st.divider()

    st.markdown("**API Keys**")
    gemini_key = st.text_input(
        "Gemini API Key",
        value=defaults.gemini_api_key,
        type="password",
        placeholder="Set in Part_C/.env or paste here",
    )
    tavily_key = st.text_input(
        "Tavily API Key",
        value=defaults.tavily_api_key,
        type="password",
        placeholder="Set in Part_C/.env or paste here",
    )
    has_gemini = bool(gemini_key and not gemini_key.startswith("your_"))
    has_tavily = bool(tavily_key and not tavily_key.startswith("your_"))

    st.markdown(
        f'<div class="pill-row">'
        f'<span class="pill {"ok" if has_gemini else "warn"}">Gemini: {"Ready" if has_gemini else "Missing"}</span>'
        f'<span class="pill {"ok" if has_tavily else "warn"}">Tavily: {"Ready" if has_tavily else "Missing"}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )
    st.divider()

    st.markdown("**Agent Configuration**")
    mode_label = st.radio(
        "Workflow mode",
        ["Two-Agent (Researcher → Writer)", "Single-Agent (ReAct)"],
        index=0,
    )
    mode: AgentMode = "two_agent" if mode_label.startswith("Two-Agent") else "single_agent"

    model_name = st.selectbox(
        "Gemini model",
        ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-2.5-flash"],
        index=0,
    )

    max_steps = st.slider("Max steps per question", min_value=2, max_value=20, value=defaults.max_steps)
    max_tokens = st.number_input(
        "Token budget per question",
        min_value=500,
        max_value=100000,
        value=defaults.max_tokens_per_question,
        step=500,
    )
    max_cost = st.number_input(
        "Cost budget per question (USD)",
        min_value=0.001,
        max_value=2.0,
        value=float(defaults.max_cost_usd_per_question),
        step=0.005,
        format="%.4f",
    )

    st.divider()
    settings = load_settings(
        gemini_api_key=gemini_key,
        tavily_api_key=tavily_key,
        model=model_name,
        max_steps=max_steps,
        max_tokens_per_question=int(max_tokens),
        max_cost_usd_per_question=float(max_cost),
    )
    registry = ToolRegistry(settings)
    idx = registry.index_status()

    st.markdown("**Week 2 Knowledge Base**")
    if idx.get("ready"):
        st.success(f"{len(idx['documents'])} PDFs · {idx['total_chunks']} chunks ready")
        for doc in idx["documents"]:
            st.caption(f"• {doc['name']} ({doc['pages']}p, {doc['chunks']} chunks)")
    else:
        st.warning("ChromaDB store not ready.")
        if idx.get("error"):
            st.caption(idx["error"])

    st.divider()
    col1, col2 = st.columns(2)
    with col1:
        if st.button("Reset chat", use_container_width=True):
            st.session_state["messages"] = []
            st.session_state["memory"].clear()
            st.session_state["pending_prompt"] = None
            st.rerun()
    with col2:
        if st.session_state["messages"]:
            st.download_button(
                "Export logs",
                data=_export_markdown(st.session_state["messages"]),
                file_name=f"agent-logs-{datetime.now().strftime('%Y%m%d-%H%M')}.md",
                mime="text/markdown",
                use_container_width=True,
            )
        else:
            st.button("Export logs", disabled=True, use_container_width=True)

# --------------------------- Main Workspace ---------------------------------
st.title("Multi-Tool Research Agent")
st.caption(
    "LangGraph agent with `calculator`, `web_search` (Tavily), and `search_documents` "
    "(Week 2 ChromaDB RAG), conversation memory, argument validation, step/cost budgets, "
    "and optional **Researcher → Writer** handoff."
)

if not st.session_state["messages"] and not st.session_state.get("pending_prompt"):
    st.markdown("#### Quick Test Prompts")
    cols = st.columns(2)
    for i, prompt in enumerate(STARTER_PROMPTS):
        with cols[i % 2]:
            if st.button(prompt, key=f"starter_{i}", use_container_width=True):
                st.session_state["pending_prompt"] = prompt
                st.rerun()

for msg in st.session_state["messages"]:
    avatar = ":material/person:" if msg["role"] == "user" else ":material/auto_awesome:"
    with st.chat_message(msg["role"], avatar=avatar):
        st.markdown(msg["content"])
        if msg["role"] == "assistant" and msg.get("trace") is not None:
            _render_trace(msg["trace"])

typed = st.chat_input("Ask a question (math, live web, Week 2 docs, or combine tools)...")
question = typed or st.session_state.get("pending_prompt")

if question:
    st.session_state["pending_prompt"] = None
    st.session_state["messages"].append({"role": "user", "content": question})
    with st.chat_message("user", avatar=":material/person:"):
        st.markdown(question)

    with st.chat_message("assistant", avatar=":material/auto_awesome:"):
        with st.spinner("Running LangGraph agent..."):
            agent = MultiToolAgent(
                settings=settings,
                mode=mode,
                registry=registry,
                memory=st.session_state["memory"],
            )
            trace = agent.ask(question)

        st.markdown(trace.answer)
        _render_trace(trace)

    st.session_state["messages"].append(
        {"role": "assistant", "content": trace.answer, "trace": trace}
    )
