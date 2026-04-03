"""Tests for composite scoring logic."""

import math

from hooks.lib.scoring import Signal, compute_composite, is_borderline


class TestComputeComposite:
    def test_all_zero_allows(self):
        s1 = Signal(score=0.0, reason="", source="default")
        s2 = Signal(score=0.0, reason="", source="default")
        s3 = Signal(score=0.0, reason="", source="default")
        result = compute_composite(s1, s2, s3)
        assert result.decision == "allow"
        assert result.composite == 0.0

    def test_sum_below_threshold_allows(self):
        s1 = Signal(score=0.3, reason="", source="agent")
        s2 = Signal(score=0.3, reason="", source="skill")
        s3 = Signal(score=0.3, reason="", source="llm")
        result = compute_composite(s1, s2, s3)
        assert result.decision == "allow"
        assert abs(result.composite - 0.9) < 1e-9

    def test_sum_at_threshold_asks(self):
        s1 = Signal(score=0.5, reason="", source="agent")
        s2 = Signal(score=0.3, reason="", source="skill")
        s3 = Signal(score=0.2, reason="", source="llm")
        result = compute_composite(s1, s2, s3)
        assert result.decision == "ask"
        assert abs(result.composite - 1.0) < 1e-9

    def test_sum_above_threshold_asks(self):
        s1 = Signal(score=0.7, reason="", source="agent")
        s2 = Signal(score=0.7, reason="", source="skill")
        s3 = Signal(score=0.0, reason="", source="default")
        result = compute_composite(s1, s2, s3)
        assert result.decision == "ask"
        assert abs(result.composite - 1.4) < 1e-9

    def test_any_deny_denies(self):
        s1 = Signal(score=0.0, reason="", source="default")
        s2 = Signal(score="deny", reason="blocked by skill", source="skill:trading")
        s3 = Signal(score=0.0, reason="", source="default")
        result = compute_composite(s1, s2, s3)
        assert result.decision == "deny"
        assert math.isinf(result.composite)
        assert "blocked by skill" in result.decision_reason

    def test_deny_wins_over_low_scores(self):
        s1 = Signal(score=0.1, reason="", source="agent")
        s2 = Signal(score=0.1, reason="", source="skill")
        s3 = Signal(score="deny", reason="user flagged", source="llm")
        result = compute_composite(s1, s2, s3)
        assert result.decision == "deny"

    def test_custom_threshold(self):
        s1 = Signal(score=0.2, reason="", source="agent")
        s2 = Signal(score=0.2, reason="", source="skill")
        s3 = Signal(score=0.1, reason="", source="llm")
        result = compute_composite(s1, s2, s3, ask_threshold=0.5)
        assert result.decision == "ask"
        assert abs(result.composite - 0.5) < 1e-9

    def test_single_signal_can_trigger_ask(self):
        s1 = Signal(score=0.0, reason="", source="default")
        s2 = Signal(score=1.0, reason="max sensitivity", source="skill:trading")
        s3 = Signal(score=0.0, reason="", source="default")
        result = compute_composite(s1, s2, s3)
        assert result.decision == "ask"


class TestSignal:
    def test_deny_signal(self):
        s = Signal(score="deny", reason="blocked", source="skill")
        assert s.is_deny is True
        assert math.isinf(s.numeric_score)

    def test_numeric_signal(self):
        s = Signal(score=0.7, reason="moderate", source="agent")
        assert s.is_deny is False
        assert s.numeric_score == 0.7


class TestIsBorderline:
    def test_below_range(self):
        assert is_borderline(0.5) is False

    def test_in_range(self):
        assert is_borderline(0.85) is True

    def test_at_low_bound(self):
        assert is_borderline(0.7) is True

    def test_at_high_bound(self):
        assert is_borderline(0.99) is True

    def test_above_range(self):
        assert is_borderline(1.0) is False
