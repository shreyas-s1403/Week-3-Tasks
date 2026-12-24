# Week 3 Assessment — Part B: Function Calling & Tools

This folder contains solutions for Tasks B1, B2, and B3.

## Files

- `agent.py` — Safe calculator, demo weather tool, tool schemas, and a Gemini function-calling loop.
- `test_agent.py` — Offline tests for Gemini function-calling behavior.
- `tool_schemas.json` — JSON schemas for `get_weather`, `search_orders`, and `send_email` (Task B1).
- `.env.example` — Environment variable template.
- `requirements.txt` — Python dependencies.

## B1 — Tool schemas and human approval

The three schemas are in `tool_schemas.json`. They define descriptions, types, enums, ranges, and required arguments.

**Human approval should be required for `send_email`.** Sending an email is an external action that can disclose information or contact the wrong recipient. The agent should prepare the email and request confirmation before sending it. `get_weather` and `search_orders` are read-only lookup tools and generally do not require approval, assuming the user is authorized to access the order data.

## B2 — Function-calling loop

The loop in `agent.py`:
1. Sends the user question and tool definitions to the LLM.
2. Runs each requested tool call.
3. Appends each result to the conversation.
4. Calls the model again so it can use the observations.
5. Stops when the model returns a final answer or reaches the five-iteration limit.
6. Catches tool errors and returns the error to the model as a tool result rather than terminating the program.

The weather function uses fixed demo values, including Chennai at 32°C. It is not a live weather API.

## B3 — Safe calculator

`safe_calculate(expression)` parses the expression with Python's `ast` module and only permits numeric constants, unary plus/minus, and arithmetic operators `+`, `-`, `*`, `/`, and `**`. It supports brackets and negative numbers. It rejects function calls, names, strings, and other syntax; it also handles division by zero and limits unusually large powers/results.

**Why plain `eval()` is dangerous:** `eval()` can execute arbitrary Python expressions, not just arithmetic. An agent could be tricked into running code that reads files, accesses secrets, or performs unwanted system actions.

## Setup

1. Install Python 3.10 or newer.
2. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and add your API key.
4. Run:

   ```bash
   python agent.py
   ```

Example test question:

> What is the temperature in Chennai right now in Fahrenheit?

Expected tool sequence:
- `get_weather("Chennai")` → `{"temp_c": 32}`
- `calculator("(32 * 9 / 5) + 32")` → `89.6`
- Final response: 32°C is 89.6°F.

## Security

- Keep API keys in `.env`; do not commit `.env`.
- The agent uses Google's `google-genai` SDK and reads `GEMINI_API_KEY` from `.env` or the environment.
- Set `GEMINI_MODEL` to override the default `gemini-2.5-flash` model.
- The calculator does not use `eval()` or `exec()`.
- The email schema is provided for Task B1 only; no email-sending implementation is included.
- The model and API usage may incur provider charges.
