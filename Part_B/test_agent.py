import unittest
from types import SimpleNamespace

from google.genai import types

from agent import run_agent


class FakeModels:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return next(self.responses)


class GeminiFunctionCallingTests(unittest.TestCase):
    def test_runs_tool_call_and_returns_model_answer(self):
        tool_call_response = SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part(
                                function_call=types.FunctionCall(
                                    name="get_weather",
                                    args={"city": "Chennai"},
                                )
                            )
                        ],
                    )
                )
            ],
            text=None,
        )
        final_response = SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=types.Content(
                        role="model",
                        parts=[types.Part(text="It is 32°C in Chennai.")],
                    )
                )
            ],
            text="It is 32°C in Chennai.",
        )
        models = FakeModels([tool_call_response, final_response])
        client = SimpleNamespace(models=models)

        answer = run_agent("What is the temperature in Chennai?", api_client=client)

        self.assertEqual(answer, "It is 32°C in Chennai.")
        sent_contents = models.calls[1]["contents"]
        self.assertEqual(sent_contents[1].role, "model")
        function_response = sent_contents[2].parts[0].function_response
        self.assertEqual(function_response.name, "get_weather")
        self.assertEqual(
            function_response.response,
            {"status": "success", "result": {"temp_c": 32}},
        )

    def test_returns_answer_without_tool_calls(self):
        final_response = SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=types.Content(
                        role="model",
                        parts=[types.Part(text="Hello.")],
                    )
                )
            ],
            text="Hello.",
        )
        client = SimpleNamespace(models=FakeModels([final_response]))

        self.assertEqual(run_agent("Say hello.", api_client=client), "Hello.")

    def test_sends_tool_errors_back_to_model(self):
        tool_call_response = SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=types.Content(
                        role="model",
                        parts=[
                            types.Part(
                                function_call=types.FunctionCall(
                                    name="get_weather",
                                    args={"city": "Nowhere"},
                                )
                            )
                        ],
                    )
                )
            ],
            text=None,
        )
        final_response = SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    content=types.Content(
                        role="model",
                        parts=[types.Part(text="I could not find that city.")],
                    )
                )
            ],
            text="I could not find that city.",
        )
        models = FakeModels([tool_call_response, final_response])
        client = SimpleNamespace(models=models)

        answer = run_agent("What is the temperature in Nowhere?", api_client=client)

        self.assertEqual(answer, "I could not find that city.")
        function_response = models.calls[1]["contents"][2].parts[0].function_response
        self.assertEqual(function_response.response["status"], "error")


if __name__ == "__main__":
    unittest.main()
