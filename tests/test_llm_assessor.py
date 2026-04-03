"""Tests for the retrieval-augmented LLM assessor (Signal 3) with mocked API."""

import sys
import os
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "hooks"))
from lib.llm_assessor import assess, _format_similar


class TestFormatSimilar:
    def test_empty_entries(self):
        assert _format_similar([]) == "No similar actions found in history."

    def test_formats_entries_with_feedback(self):
        entries = [
            {
                "timestamp": "2026-03-19T15:30:00Z",
                "tool_name": "Bash",
                "tool_input_summary": "curl -X POST api.example.com/orders",
                "signal_1_score": 0.5,
                "signal_2_score": 0.7,
                "signal_3_score": 0.3,
                "composite_score": 1.5,
                "decision": "ask",
                "user_feedback": "should_confirm",
                "user_reasoning": "should always confirm orders",
                "distance": 0.1234,
            }
        ]
        result = _format_similar(entries)
        assert "Bash" in result
        assert "curl" in result
        assert "should_confirm" in result
        assert "should always confirm" in result
        assert "0.1234" in result

    def test_formats_entries_without_feedback(self):
        entries = [
            {
                "timestamp": "2026-03-19T15:30:00Z",
                "tool_name": "Read",
                "tool_input_summary": "/src/main.py",
                "signal_1_score": 0.0,
                "signal_2_score": 0.0,
                "signal_3_score": 0.0,
                "composite_score": 0.0,
                "decision": "allow",
                "user_feedback": None,
                "user_reasoning": None,
                "distance": 0.05,
            }
        ]
        result = _format_similar(entries)
        assert "Read" in result
        assert "FEEDBACK" not in result


class TestAssess:
    def test_no_api_key_returns_zero(self):
        with patch.dict(os.environ, {}, clear=True):
            env = os.environ.copy()
            env.pop("ANTHROPIC_API_KEY", None)
            with patch.dict(os.environ, env, clear=True):
                score, reason = assess(
                    tool_name="Bash",
                    tool_input_summary="ls -la",
                    signal_1_score=0.0,
                    signal_1_reason="",
                    signal_2_score=0.0,
                    similar_entries=[],
                    config={},
                )
                assert score == 0.0
                assert "No API key" in reason

    @patch("lib.llm_assessor.Anthropic", create=True)
    def test_successful_assessment(self, mock_anthropic_cls):
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client

        tool_block = MagicMock()
        tool_block.type = "tool_use"
        tool_block.input = {"score": 0.7, "reason": "similar to flagged action"}
        mock_response = MagicMock()
        mock_response.content = [tool_block]
        mock_client.messages.create.return_value = mock_response

        score, reason = assess(
            tool_name="Bash",
            tool_input_summary="curl -X POST api.example.com/orders",
            signal_1_score=0.5,
            signal_1_reason="financial transaction",
            signal_2_score=0.7,
            similar_entries=[
                {
                    "tool_name": "Bash",
                    "tool_input_summary": "curl -X POST api.example.com/orders | place order",
                    "decision": "ask",
                    "user_feedback": "should_confirm",
                    "user_reasoning": "always confirm orders",
                }
            ],
            config={"api_key": "test-key", "model": "claude-haiku-4-5"},
        )
        assert score == 0.7
        assert "flagged" in reason
        # Verify the similar entries were included in the prompt
        call_args = mock_client.messages.create.call_args
        user_msg = call_args[1]["messages"][0]["content"]
        assert "should_confirm" in user_msg
        assert "always confirm orders" in user_msg

    @patch("lib.llm_assessor.Anthropic", create=True)
    def test_deny_response(self, mock_anthropic_cls):
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client

        tool_block = MagicMock()
        tool_block.type = "tool_use"
        tool_block.input = {"score": "deny", "reason": "user explicitly flagged"}
        mock_response = MagicMock()
        mock_response.content = [tool_block]
        mock_client.messages.create.return_value = mock_response

        score, reason = assess(
            tool_name="Bash",
            tool_input_summary="withdraw funds",
            signal_1_score=0.0,
            signal_1_reason="",
            signal_2_score=0.0,
            similar_entries=[],
            config={"api_key": "test-key"},
        )
        assert score == "deny"
        assert "flagged" in reason

    @patch("lib.llm_assessor.Anthropic", create=True)
    def test_api_error_returns_zero(self, mock_anthropic_cls):
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client
        mock_client.messages.create.side_effect = Exception("API timeout")

        score, reason = assess(
            tool_name="Bash",
            tool_input_summary="test",
            signal_1_score=0.0,
            signal_1_reason="",
            signal_2_score=0.0,
            similar_entries=[],
            config={"api_key": "test-key"},
        )
        assert score == 0.0
        assert "error" in reason.lower()

    @patch("lib.llm_assessor.Anthropic", create=True)
    def test_clamps_score_to_range(self, mock_anthropic_cls):
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client

        tool_block = MagicMock()
        tool_block.type = "tool_use"
        tool_block.input = {"score": 5.0, "reason": "very high"}
        mock_response = MagicMock()
        mock_response.content = [tool_block]
        mock_client.messages.create.return_value = mock_response

        score, _ = assess(
            tool_name="Bash",
            tool_input_summary="test",
            signal_1_score=0.0,
            signal_1_reason="",
            signal_2_score=0.0,
            similar_entries=[],
            config={"api_key": "test-key"},
        )
        assert score == 1.0

    @patch("lib.llm_assessor.Anthropic", create=True)
    def test_no_similar_history(self, mock_anthropic_cls):
        mock_client = MagicMock()
        mock_anthropic_cls.return_value = mock_client

        tool_block = MagicMock()
        tool_block.type = "tool_use"
        tool_block.input = {"score": 0.0, "reason": "no similar history"}
        mock_response = MagicMock()
        mock_response.content = [tool_block]
        mock_client.messages.create.return_value = mock_response

        score, reason = assess(
            tool_name="Bash",
            tool_input_summary="novel command",
            signal_1_score=0.0,
            signal_1_reason="",
            signal_2_score=0.0,
            similar_entries=[],
            config={"api_key": "test-key"},
        )
        assert score == 0.0
        # Verify "No similar actions" text was in the prompt
        call_args = mock_client.messages.create.call_args
        user_msg = call_args[1]["messages"][0]["content"]
        assert "No similar actions" in user_msg
