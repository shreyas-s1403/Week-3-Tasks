# Multi-Tool Research Agent (LangGraph)

## Week 3 — Part C

A multi-tool AI agent built with **LangGraph** and **Google GenAI** that answers questions using three schema-validated tools, maintains conversation memory for follow-up questions, enforces step/token/cost budgets, logs every step (with timings), and includes a **Streamlit UI** plus a **command-line chat**.

Includes the **Stretch** two-agent architecture (**Researcher → Writer**) with an explicit handoff step logged in the trace.

## Requirements Checklist

- [x] Three schema-validated tools (`calculator`, `web_search`, `search_documents`)
- [x] Safe AST-based `calculator` (no `eval()`/`exec()`)
  > **Note:** No Week 3 Task B3 calculator file was found in this workspace (`Internship/`), so a hardened AST-based safe calculator was implemented in [`tools/calculator.py`](tools/calculator.py).
- [x] `web_search` via Tavily API (`tavily-python`)
- [x] `search_documents` wrapping the **Week 2 DocuMind** ChromaDB RAG store (`all-MiniLM-L6-v2` + `Employee Leave.pdf` & `Document 2.pdf`)
- [x] Conversation memory (`agent/memory.py`) for multi-turn follow-ups (e.g., *"and what about last year?"*)
- [x] Strict Pydantic argument validation & error containment (`tools/__init__.py`)
- [x] Per-question step limit, token budget, and estimated USD cost budget (`agent/budget.py`)
- [x] Structured per-step logging: agent, tool chosen, arguments, shortened result, status, and latency in ms (`agent/logger.py`)
- [x] Streamlit UI (`app.py`) and Rich CLI chat (`cli.py`)
- [x] Stretch: two-agent LangGraph flow (**Researcher → Writer**) showing handoff in logs (`agent/graph.py`)
- [x] Live test logs for the 4 required questions (+ Q5 follow-up memory test) included below

## Architecture

### Two-Agent Mode (Stretch — default)

```mermaid
flowchart LR
    U[User Question + Memory] --> R[Researcher Agent]
    R -->|tool_calls| T[Validated Tool Node]
    T -->|calculator / web_search / search_documents| R
    R -->|research_brief| H["Handoff Log (Researcher -> Writer)"]
    H --> W[Writer Agent]
    W --> A[Final Answer + Step Log]
```

### Single-Agent Mode

```mermaid
flowchart LR
    U[User Question + Memory] --> G[Agent]
    G -->|tool_calls| T[Validated Tool Node]
    T --> G
    G --> A[Final Answer + Step Log]
```

## Folder Structure

```text
Week 3/Part_C/
├── .env.example          # API keys & budget configuration template
├── .gitignore
├── .streamlit/config.toml
├── requirements.txt
├── config.py             # Env loading (Week 3/Part_C/.env -> Week 2/Part_C/.env fallback) & pricing
├── tools/
│   ├── __init__.py       # ToolRegistry, Pydantic schemas, Gemini declarations, error containment
│   ├── calculator.py     # Safe AST-based calculator (no eval/exec)
│   ├── web_search.py     # Tavily live web search tool
│   └── documents.py      # Week 2 DocuMind ChromaDB RAG wrapper
├── agent/
│   ├── __init__.py
│   ├── budget.py         # max_steps, max_tokens, max_cost_usd guardrails
│   ├── logger.py         # StepLog & RunTrace formatting (Markdown/JSON)
│   ├── memory.py         # Bounded conversation memory
│   ├── llm.py            # google-genai wrapper (manual tool dispatch + token tracking)
│   └── graph.py          # LangGraph single-agent & two-agent (Researcher -> Writer) flows
├── app.py                # Streamlit UI
├── cli.py                # Rich CLI chat
├── run_tests.py          # Runs the 4 required questions (+ follow-up memory test) & saves logs
├── test_offline.py       # Offline unit & integration tests (no paid API calls)
└── README.md
```

## Setup

### 1. Install dependencies

```powershell
cd "c:\Users\Sredar\OneDrive\Desktop\Internship\Week 3\Part_C"
pip install -r requirements.txt
```

### 2. Configure API keys

Copy `.env.example` to `.env` and add your keys (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

Required variables:
- `GEMINI_API_KEY` — Google Gemini API key
- `TAVILY_API_KEY` — Tavily Search API key

Optional overrides:
- `GEMINI_MODEL` (default: `gemini-3.5-flash-lite`)
- `MAX_STEPS` (default: `10`)
- `MAX_TOKENS_PER_QUESTION` (default: `12000`)
- `MAX_COST_USD_PER_QUESTION` (default: `0.05`)
- `CHROMA_PATH` (default: `../../Week 2/Part_C/chroma_store`)

> **Note:** `config.py` loads `Week 3/Part_C/.env` first and falls back to `Week 2/Part_C/.env` if keys are placed there.

## Usage

### Streamlit UI

```powershell
streamlit run app.py
```

### Command-Line Chat

```powershell
# Default: Two-Agent (Researcher -> Writer)
python cli.py

# Single-Agent ReAct mode
python cli.py --mode single_agent
```

CLI commands: `/mode two_agent`, `/mode single_agent`, `/reset`, `/status`, `/exit`.

### Offline Verification (no API keys needed)

```powershell
python test_offline.py
```

### Run the 4 Required Live Tests & Save Logs

```powershell
python run_tests.py --mode two_agent
```

This generates `test_logs.md` and `test_logs.json` with full execution logs ready to embed below.

## Live Test Logs (4 Required Questions + Follow-Up Memory Test)

Generated by running `python run_tests.py --mode two_agent` (saved in [`test_logs.md`](test_logs.md) and [`test_logs.json`](test_logs.json)).

_Generated on 2026-12-24T15:28:36 | Model: `gemini-3.5-flash-lite` | Limits: max_steps=10, max_tokens=12,000, max_cost=$0.0500_

> **Note:** Q1–Q4 each start with fresh memory so Q4 explicitly demonstrates calling **both** `search_documents` and `calculator` together. Q5 intentionally reuses Q4's conversation memory to verify follow-up resolution (`"those carried-forward days"` / `"that same policy"`).

### Summary

| Test | Tool(s) Used | Handoff Logged | Steps | Tokens | Est. Cost | Time (ms) | Status |
|---|---|---|---:|---:|---:|---:|---|
| Q1 — Math | `calculator` (×2) | `Researcher -> Writer` | 5 | 2,825 | $0.000359 | 3,815.1 | ok |
| Q2 — Current Events | `web_search` (×2) | `Researcher -> Writer` | 6 | 7,173 | $0.000931 | 11,589.7 | ok |
| Q3 — Week 2 Docs | `search_documents` | `Researcher -> Writer` | 4 | 3,516 | $0.000469 | 13,034.7 | ok |
| Q4 — Two Tools Together | `search_documents` + `calculator` | `Researcher -> Writer` | 6 | 5,406 | $0.000668 | 5,407.3 | ok |
| Q5 — Follow-Up Memory | `search_documents` (from Q4 context) | `Researcher -> Writer` | 4 | 3,736 | $0.000441 | 3,875.9 | ok |

---

### Q1 — Math Question (`calculator`)

**Question:** What is 18% GST on 2,450 rupees, and what is the total amount including GST?

- **Mode:** `two_agent` | **Model:** `gemini-3.5-flash-lite`
- **Steps:** 5 | **Tokens:** 2,825 (in: 2,571, out: 254) | **Est. Cost:** $0.000359 | **Total Time:** 3815.1 ms

**Step Log:**

| # | Agent | Action / Tool | Arguments | Result (shortened) | Status | Time (ms) |
|---:|---|---|---|---|---|---:|
| 1 | Researcher | `plan_tools(calculator, calculator)` | `{"tool_calls": ["calculator", "calculator"]}` | Requested tool(s): calculator, calculator | ok | 1226.4 |
| 2 | Researcher | `calculator` | `{"expression": "2450 * 0.18"}` | {"expression": "2450 * 0.18", "normalized_expression": "2450 * 0.18", "result": 441, "formatted": "441"} | ok | 0.3 |
| 3 | Researcher | `calculator` | `{"expression": "2450 * (1 + 18/100)"}` | {"expression": "2450 * (1 + 18/100)", "normalized_expression": "2450 * (1 + 18/100)", "result": 2891, "formatted": "2,891"} | ok | 0.1 |
| 4 | Researcher | `research_brief` | `{}` | **RESEARCH BRIEF** 1. **Key Verified Facts:** - Base amount: 2,450 rupees - GST rate: 18% 2. **Exact Calculator Outputs:** - GST amount (18% of 2,450): `2450 * 0.18` = **441 rupees** - Total amount including GST: `2450 * (1 + 18/100)` = **2,891 rupees** 3. ... | ok | 1049.7 |
| 5 | Researcher -> Writer | `handoff_to_writer` | `{"tools_used": ["calculator"], "brief_chars": 353}` | **RESEARCH BRIEF** 1. **Key Verified Facts:** - Base amount: 2,450 rupees - GST rate: 18% 2. **Exact Calculator Outputs:** - GST amount (18% of 2,450): `2450 * 0.18` = **441 rupees** - Total amount including GST: `2450 * (1 + 18/100)` = **2,891 rupees** 3. ... | ok | 0.0 |
| 6 | Writer | `compose_final_answer` | `{"grounded_in_tools": ["calculator"]}` | Based on your request, here is the breakdown of the 18% GST on 2,450 rupees: * **GST Amount (18% of 2,450):** **441 rupees** * **Total Amount (including GST):** **2,891 rupees** | ok | 985.9 |

**Final Answer:**

Based on your request, here is the breakdown of the 18% GST on 2,450 rupees:

* **GST Amount (18% of 2,450):** **441 rupees**
* **Total Amount (including GST):** **2,891 rupees**

---

### Q2 — Current Events Question (`web_search`)

**Question:** What are the latest major AI model or developer platform announcements right now?

- **Mode:** `two_agent` | **Model:** `gemini-3.5-flash-lite`
- **Steps:** 6 | **Tokens:** 7,173 (in: 6,460, out: 713) | **Est. Cost:** $0.000931 | **Total Time:** 11589.7 ms

**Step Log:**

| # | Agent | Action / Tool | Arguments | Result (shortened) | Status | Time (ms) |
|---:|---|---|---|---|---|---:|
| 1 | Researcher | `plan_tools(web_search)` | `{"tool_calls": ["web_search"]}` | Requested tool(s): web_search | ok | 922.0 |
| 2 | Researcher | `web_search` | `{"query": "latest major AI model developer platform announcements December 2026", "max_results": 4, "search_depth": "...` | {"query": "latest major AI model developer platform announcements December 2026", "provider": "tavily", "answer_summary": "In December 2026, Anthropic released Claude Opus 5.6 and Sonnet 5.6 at the same prices as the 5.5 models ($4 / $20 and $2 / $10 per mi... | ok | 2189.0 |
| 3 | Researcher | `plan_tools(web_search)` | `{"tool_calls": ["web_search"]}` | Requested tool(s): web_search | ok | 1687.0 |
| 4 | Researcher | `web_search` | `{"query": "AI model releases December 2026 Anthropic OpenAI Google Gemini", "max_results": 4, "search_depth": "basic"}` | {"query": "AI model releases December 2026 Anthropic OpenAI Google Gemini", "provider": "tavily", "answer_summary": "The sources indicate that as of December 21, 2026, Anthropic released \"Claude Sonnet 5.6,\" and \"Claude Opus 5.6,\" while OpenAI launched ... | ok | 1917.8 |
| 5 | Researcher | `research_brief` | `{}` | **RESEARCH BRIEF** 1. **Key Verified Facts (Source: Web Search / AI Release Trackers, December 2026):** - **Anthropic (Dec 21, 2026):** Released **Claude Opus 5.6** and **Claude Sonnet 5.6**. Pricing maintained at previous generation tiers ($4 / $20 and $2 ... | ok | 1923.5 |
| 6 | Researcher -> Writer | `handoff_to_writer` | `{"tools_used": ["web_search"], "brief_chars": 1374}` | **RESEARCH BRIEF** 1. **Key Verified Facts (Source: Web Search / AI Release Trackers, December 2026):** - **Anthropic (Dec 21, 2026):** Released **Claude Opus 5.6** and **Claude Sonnet 5.6**. Pricing maintained at previous generation tiers ($4 / $20 and $2 ... | ok | 0.0 |
| 7 | Writer | `compose_final_answer` | `{"grounded_in_tools": ["web_search"]}` | Here are the latest major AI model and developer platform announcements: * **Anthropic (Dec 21, 2026):** Released **Claude Opus 5.6** and **Claude Sonnet 5.6**. Pricing is maintained at previous generation tiers ($4 / $20 and $2 / $10 per million tokens, re... | ok | 2935.9 |

**Final Answer:**

Here are the latest major AI model and developer platform announcements:

* **Anthropic (Dec 21, 2026):** Released **Claude Opus 5.6** and **Claude Sonnet 5.6**. Pricing is maintained at previous generation tiers ($4 / $20 and $2 / $10 per million tokens, respectively).
* **OpenAI (Dec 21, 2026):** Introduced **GPT-Ada**, an invitation-only preview model available to select partners via the new Voyager program. Other recent December ecosystem updates include GPT-6.2 Cyber and GPT-6.3 Astra.
* **Google (Dec 18, 2026):** Released **Gemini Helium**, which succeeds earlier Gemini 4 generation models (such as Gemini 4 Neon, Argon, and Hydrogen).
* **Meta & Mistral (Mid-December 2026):** Released **Muse Glimmer 1.5** (Meta, Dec 18) and **Mistral 5 Flash** (Mistral, Dec 17).
* **Hardware & Infrastructure Context:** NVIDIA's Rubin platform is driving industry discussions regarding a significant cut in inference token costs, alongside custom chip announcements from major hyperscalers.

*Note: Specific benchmark scores and public developer documentation for invitation-only models like GPT-Ada remain limited due to their restriction to partner preview programs.*

---

### Q3 — Week 2 Documents Question (`search_documents`)

**Question:** According to our policy documents, how many annual leave days and sick leave days do employees receive, and what is the carry-forward limit?

- **Mode:** `two_agent` | **Model:** `gemini-3.5-flash-lite`
- **Steps:** 4 | **Tokens:** 3,516 (in: 3,125, out: 391) | **Est. Cost:** $0.000469 | **Total Time:** 13034.7 ms

**Step Log:**

| # | Agent | Action / Tool | Arguments | Result (shortened) | Status | Time (ms) |
|---:|---|---|---|---|---|---:|
| 1 | Researcher | `plan_tools(search_documents)` | `{"tool_calls": ["search_documents"]}` | Requested tool(s): search_documents | ok | 1835.6 |
| 2 | Researcher | `search_documents` | `{"query": "annual leave sick leave days carry-forward limit", "top_k": 4, "source_filter": "Employee Leave.pdf"}` | {"query": "annual leave sick leave days carry-forward limit", "source_filter": "Employee Leave.pdf", "total_chunks_indexed": 10, "passage_count": 4, "passages": [{"source": "Employee Leave.pdf", "page": 1, "chunk": 0, "similarity": 0.626, "text": "Employee ... | ok | 7869.1 |
| 3 | Researcher | `research_brief` | `{}` | ## RESEARCH BRIEF 1. **Key Verified Facts**: - **Source Document**: `Employee Leave.pdf` (Northstar Services Employee Leave & Attendance Policy, Version 1.0, Effective January 1, 2026). - **Annual Leave**: Employees receive **18 working days** of paid annua... | ok | 1542.9 |
| 4 | Researcher -> Writer | `handoff_to_writer` | `{"tools_used": ["search_documents"], "brief_chars": 863}` | ## RESEARCH BRIEF 1. **Key Verified Facts**: - **Source Document**: `Employee Leave.pdf` (Northstar Services Employee Leave & Attendance Policy, Version 1.0, Effective January 1, 2026). - **Annual Leave**: Employees receive **18 working days** of paid annua... | ok | 0.0 |
| 5 | Writer | `compose_final_answer` | `{"grounded_in_tools": ["search_documents"]}` | According to the Northstar Services Employee Leave & Attendance Policy (`Employee Leave.pdf`, Version 1.0, effective January 1, 2026), employees receive the following leave allowances and carry-forward limits: * **Annual Leave:** **18 working days** per cal... | ok | 1772.0 |

**Final Answer:**

According to the Northstar Services Employee Leave & Attendance Policy (`Employee Leave.pdf`, Version 1.0, effective January 1, 2026), employees receive the following leave allowances and carry-forward limits:

* **Annual Leave:** **18 working days** per calendar year (credited monthly at 1.5 days).
  * *Carry-Forward Limit:* A maximum of **5 unused days** may be carried forward, which expire on March 31 of the following year.
* **Sick Leave:** **10 working days** per calendar year.
  * *Carry-Forward Limit:* Sick leave **cannot be carried forward** (0 days).

---

### Q4 — Two Tools Together (`search_documents` + `calculator`)

**Question:** Using our Employee Leave policy for the maximum carry-forward days and assuming an employee works 22 working days per month at a monthly salary of ₹55,000, what is the monetary value of those days?

- **Mode:** `two_agent` | **Model:** `gemini-3.5-flash-lite`
- **Steps:** 6 | **Tokens:** 5,406 (in: 4,980, out: 426) | **Est. Cost:** $0.000668 | **Total Time:** 5407.3 ms

**Step Log:**

| # | Agent | Action / Tool | Arguments | Result (shortened) | Status | Time (ms) |
|---:|---|---|---|---|---|---:|
| 1 | Researcher | `plan_tools(search_documents)` | `{"tool_calls": ["search_documents"]}` | Requested tool(s): search_documents | ok | 1520.1 |
| 2 | Researcher | `search_documents` | `{"query": "maximum carry forward days leave policy", "top_k": 4, "source_filter": "Employee Leave.pdf"}` | {"query": "maximum carry forward days leave policy", "source_filter": "Employee Leave.pdf", "total_chunks_indexed": 10, "passage_count": 4, "passages": [{"source": "Employee Leave.pdf", "page": 1, "chunk": 0, "similarity": 0.518, "text": "Employee Leave & A... | ok | 16.1 |
| 3 | Researcher | `plan_tools(calculator)` | `{"tool_calls": ["calculator"]}` | Requested tool(s): calculator | ok | 1092.9 |
| 4 | Researcher | `calculator` | `{"expression": "(55000 / 22) * 5"}` | {"expression": "(55000 / 22) * 5", "normalized_expression": "(55000 / 22) * 5", "result": 12500, "formatted": "12,500"} | ok | 0.8 |
| 5 | Researcher | `research_brief` | `{}` | **RESEARCH BRIEF** 1. **Key Verified Facts**: - **Source Document**: *Employee Leave.pdf* (Northstar Services Employee Leave & Attendance Policy, Version 1.0, Effective January 1, 2026). - **Annual Leave Carry-Forward Policy** (Section 2, Page 1): "A maximu... | ok | 1660.7 |
| 6 | Researcher -> Writer | `handoff_to_writer` | `{"tools_used": ["search_documents", "calculator"], "brief_chars": 770}` | **RESEARCH BRIEF** 1. **Key Verified Facts**: - **Source Document**: *Employee Leave.pdf* (Northstar Services Employee Leave & Attendance Policy, Version 1.0, Effective January 1, 2026). - **Annual Leave Carry-Forward Policy** (Section 2, Page 1): "A maximu... | ok | 0.0 |
| 7 | Writer | `compose_final_answer` | `{"grounded_in_tools": ["search_documents", "calculator"]}` | Based on the **Employee Leave** policy (Version 1.0, effective January 1, 2026), here is the calculation for the monetary value of the maximum carry-forward days: * **Maximum Carry-Forward Days:** 5 unused days (Section 2, Page 1) * **Daily Salary:** ₹2,500... | ok | 1097.2 |

**Final Answer:**

Based on the **Employee Leave** policy (Version 1.0, effective January 1, 2026), here is the calculation for the monetary value of the maximum carry-forward days:

* **Maximum Carry-Forward Days:** 5 unused days (Section 2, Page 1)
* **Daily Salary:** ₹2,500 (calculated as ₹55,000 monthly salary ÷ 22 working days per month)
* **Total Monetary Value:** **₹12,500** (5 days × ₹2,500 per day)

---

### Q5 — Follow-Up Memory Test (uses Q4 context + `search_documents`)

**Question:** And when do those carried-forward days expire according to that same policy?

- **Mode:** `two_agent` | **Model:** `gemini-3.5-flash-lite`
- **Steps:** 4 | **Tokens:** 3,736 (in: 3,512, out: 224) | **Est. Cost:** $0.000441 | **Total Time:** 3875.9 ms

**Step Log:**

| # | Agent | Action / Tool | Arguments | Result (shortened) | Status | Time (ms) |
|---:|---|---|---|---|---|---:|
| 1 | Researcher | `plan_tools(search_documents)` | `{"tool_calls": ["search_documents"]}` | Requested tool(s): search_documents | ok | 1465.5 |
| 2 | Researcher | `search_documents` | `{"query": "carry-forward days expire expiration Employee Leave policy", "top_k": 4, "source_filter": "Employee Leave....` | {"query": "carry-forward days expire expiration Employee Leave policy", "source_filter": "Employee Leave.pdf", "total_chunks_indexed": 10, "passage_count": 4, "passages": [{"source": "Employee Leave.pdf", "page": 1, "chunk": 0, "similarity": 0.548, "text": ... | ok | 20.2 |
| 3 | Researcher | `research_brief` | `{}` | ### RESEARCH BRIEF 1. **Key Verified Facts**: - **Source Document**: *Employee Leave.pdf* (Northstar Services, Version 1.0, effective January 1, 2026, Page 1, Section 2: Annual Leave). - **Expiration Rule**: Carried-forward leave expires on **March 31 of th... | ok | 1416.2 |
| 4 | Researcher -> Writer | `handoff_to_writer` | `{"tools_used": ["search_documents"], "brief_chars": 521}` | ### RESEARCH BRIEF 1. **Key Verified Facts**: - **Source Document**: *Employee Leave.pdf* (Northstar Services, Version 1.0, effective January 1, 2026, Page 1, Section 2: Annual Leave). - **Expiration Rule**: Carried-forward leave expires on **March 31 of th... | ok | 0.0 |
| 5 | Writer | `compose_final_answer` | `{"grounded_in_tools": ["search_documents"]}` | According to the **Employee Leave** policy (Version 1.0, effective January 1, 2026, Page 1, Section 2: Annual Leave), carried-forward leave expires on **March 31 of the following year**. | ok | 957.8 |

**Final Answer:**

According to the **Employee Leave** policy (Version 1.0, effective January 1, 2026, Page 1, Section 2: Annual Leave), carried-forward leave expires on **March 31 of the following year**.
