from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

from apps.common import ai

SCHEMA = {
    "type": "object",
    "properties": {"value": {"type": "integer"}},
    "required": ["value"],
    "additionalProperties": False,
}


def _response(payload):
    usage = SimpleNamespace(input_tokens=100, output_tokens=20, cache_read_input_tokens=1000, cache_creation_input_tokens=0)
    return SimpleNamespace(usage=usage, content=[SimpleNamespace(type="tool_use", input=payload)])


class CostDetailsTests(SimpleTestCase):
    def test_regional_profile_costs_ten_percent_more(self):
        tokens = {"input": 1_000_000, "output": 0, "cache_read": 0, "cache_write": 0}
        self.assertAlmostEqual(ai._cost_details("global.anthropic.claude-opus-5", tokens)["total"], 5.0)
        self.assertAlmostEqual(ai._cost_details("eu.anthropic.claude-opus-5", tokens)["total"], 5.5)

    def test_longest_model_key_wins(self):
        tokens = {"input": 0, "output": 1_000_000, "cache_read": 0, "cache_write": 0}
        self.assertAlmostEqual(ai._cost_details("global.anthropic.claude-opus-5-5", tokens)["total"], 20.0)

    def test_unknown_model_has_no_cost(self):
        self.assertIsNone(ai._cost_details("eu.anthropic.claude-unknown", {"input": 1, "output": 1, "cache_read": 0, "cache_write": 0}))


@patch("apps.common.ai.AnthropicBedrock")
class LangfuseTracingTests(SimpleTestCase):
    def test_disabled_in_tests_and_still_returns_result(self, bedrock):
        bedrock.return_value.messages.create.return_value = _response({"value": 1})
        with patch("apps.common.ai._langfuse_client") as client:
            result = ai.call_claude_structured("eu.anthropic.claude-haiku-5-5", "s", "u", SCHEMA, 100)
        self.assertEqual(result, {"value": 1})
        client.assert_not_called()

    @override_settings(LANGFUSE_ENABLED=True)
    def test_one_generation_per_attempt_with_usage_and_cost(self, bedrock):
        bedrock.return_value.messages.create.side_effect = [_response({"wrong": 1}), _response({"value": 2})]
        client = MagicMock()
        with patch("apps.common.ai._langfuse_client", return_value=client), patch("apps.common.ai.propagate_attributes") as propagate:
            result = ai.call_claude_structured(
                "eu.anthropic.claude-haiku-5-5", "s", "u", SCHEMA, 100, name="scoring", user_id=7
            )
        self.assertEqual(result, {"value": 2})
        propagate.assert_called_once_with(user_id="7", trace_name="scoring")
        kinds = [c.kwargs["as_type"] for c in client.start_as_current_observation.call_args_list]
        self.assertEqual(kinds, ["span", "generation", "generation"])
        generation = client.start_as_current_observation.return_value.__enter__.return_value
        failed, ok = [c.kwargs for c in generation.update.call_args_list[:2]]
        self.assertEqual(failed["level"], "WARNING")
        self.assertEqual(ok["level"], "DEFAULT")
        self.assertEqual(ok["usage_details"]["cache_read_input_tokens"], 1000)
        self.assertGreater(ok["cost_details"]["total"], 0)

    @override_settings(LANGFUSE_ENABLED=True)
    def test_bedrock_error_marks_observations_and_propagates(self, bedrock):
        bedrock.return_value.messages.create.side_effect = RuntimeError("bedrock down")
        client = MagicMock()
        with patch("apps.common.ai._langfuse_client", return_value=client), patch("apps.common.ai.propagate_attributes"):
            with self.assertRaises(RuntimeError):
                ai.call_claude_structured("eu.anthropic.claude-opus-5", "s", "u", SCHEMA, 100, name="cv_generation")
        observation = client.start_as_current_observation.return_value.__enter__.return_value
        levels = [c.kwargs.get("level") for c in observation.update.call_args_list]
        self.assertEqual(levels, ["ERROR", "ERROR"])
