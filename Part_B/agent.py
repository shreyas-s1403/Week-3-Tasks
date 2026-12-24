import ast
import math
import os
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

MAX_STEPS = 5
SYSTEM_INSTRUCTION = (
    "You are a helpful tool-using assistant. Use get_weather to retrieve "
    "temperature in Celsius and calculator for arithmetic or conversions. "
    "Do not invent tool results. Give a clear final answer."
)


# -------------------------
# B3: Safe calculator
# -------------------------
def safe_calculate(expression: str) -> float:
    """Evaluate basic arithmetic without eval() or exec()."""
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise ValueError("Invalid arithmetic expression.") from exc

    def calculate(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return calculate(node.body)

        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            if isinstance(node.value, bool):
                raise ValueError("Boolean values are not allowed.")
            return node.value

        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = calculate(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value

        if isinstance(node, ast.BinOp):
            left = calculate(node.left)
            right = calculate(node.right)

            if isinstance(node.op, ast.Add):
                result = left + right
            elif isinstance(node.op, ast.Sub):
                result = left - right
            elif isinstance(node.op, ast.Mult):
                result = left * right
            elif isinstance(node.op, ast.Div):
                if right == 0:
                    raise ValueError("Division by zero.")
                result = left / right
            elif isinstance(node.op, ast.Pow):
                if abs(right) > 100 or abs(left) > 1e100:
                    raise ValueError("Power operation is too large.")
                result = left ** right
            else:
                raise ValueError("Only +, -, *, /, **, brackets, and negative numbers are supported.")

            if not isinstance(result, (int, float)) or not math.isfinite(result):
                raise ValueError("Calculation produced a non-finite result.")
            if abs(result) > 1e100:
                raise ValueError("Result is too large.")
            return result

        raise ValueError("Unsupported expression. Use arithmetic operators only.")

    return calculate(tree)


# -------------------------
# B2: Demo tool functions
# -------------------------
def get_weather(city: str) -> dict[str, Any]:
    """Fake weather data for the assessment demonstration."""
    weather_data = {
        "Chennai": {"temp_c": 32},
        "London": {"temp_c": 12},
        "Delhi": {"temp_c": 28},
    }
    if city not in weather_data:
        raise ValueError(f"No demo weather data available for {city}.")
    return weather_data[city]


def calculator(expression: str) -> float:
    return safe_calculate(expression)


# Tool definitions for the function-calling loop (weather + calculator).
agent_tools = [
    types.FunctionDeclaration(
        name="get_weather",
        description="Get demo temperature in Celsius for a city.",
        parameters={
            "type": "object",
            "properties": {
                "city": {"type": "string", "description": "City name"}
            },
            "required": ["city"],
        },
    ),
    types.FunctionDeclaration(
        name="calculator",
        description="Safely evaluate a basic arithmetic expression.",
        parameters={
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "Arithmetic expression, e.g. (32 * 9 / 5) + 32",
                }
            },
            "required": ["expression"],
        },
    ),
]

tool_functions = {
    "get_weather": get_weather,
    "calculator": calculator,
}


def _create_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it to .env or your environment."
        )
    return genai.Client(api_key=api_key)


def run_agent(question: str, *, api_client: genai.Client | None = None) -> str:
    owns_client = api_client is None
    active_client = api_client if api_client is not None else _create_client()
    contents: list[types.Content] = [
        types.Content(role="user", parts=[types.Part(text=question)])
    ]

    try:
        for _ in range(MAX_STEPS):
            response = active_client.models.generate_content(
                model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    tools=[types.Tool(function_declarations=agent_tools)],
                ),
            )
            candidates = response.candidates
            if not candidates or candidates[0].content is None:
                raise RuntimeError("Gemini returned no candidate content.")

            model_content = candidates[0].content
            function_calls = [
                part.function_call
                for part in model_content.parts or []
                if part.function_call is not None
            ]
            contents.append(model_content)

            if not function_calls:
                return response.text or "The model returned an empty answer."

            function_responses = []
            for function_call in function_calls:
                name = function_call.name
                try:
                    if not name or name not in tool_functions:
                        raise ValueError(f"Unknown tool: {name}")
                    result = tool_functions[name](**(function_call.args or {}))
                    tool_result = {"status": "success", "result": result}
                except Exception as exc:
                    # Send tool errors to the model so it can recover instead of crashing.
                    tool_result = {"status": "error", "error": str(exc)}

                function_responses.append(
                    types.Part.from_function_response(
                        name=name or "unknown",
                        response=tool_result,
                    )
                )

            contents.append(types.Content(role="user", parts=function_responses))

        return "I could not complete the request within the 5-step limit. Please try a simpler question."
    finally:
        if owns_client:
            active_client.close()


if __name__ == "__main__":
    question = input("Ask a question (e.g. What is the temperature in Chennai in Fahrenheit?): ")
    try:
        print("\nAgent:", run_agent(question))
    except Exception as exc:
        print(f"Agent error: {exc}")
