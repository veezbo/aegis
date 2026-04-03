"""Core scoring logic for the sensitivity gate.

Aegis uses three signals (see pre_tool_use.py module docstring):
  Signal 1 (agent)  — Claude's own risk assessment of its action.
  Signal 2 (skill)  — Sensitivity declared in SKILL.md frontmatter.
  Signal 3 (LLM)    — Retrieval-augmented Haiku assessment using similar
                       past actions from the embedding index.
All three are computed in the command hook and combined here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass
class Signal:
    score: float
    reason: str
    source: str

    @property
    def numeric_score(self) -> float:
        return float(self.score)


@dataclass
class CompositeResult:
    signal_1: Signal
    signal_2: Signal
    signal_3: Signal
    composite: float
    decision: Literal["allow", "ask"]
    decision_reason: str


def compute_composite(
    signal_1: Signal,
    signal_2: Signal,
    signal_3: Signal,
    ask_threshold: float = 1.0,
) -> CompositeResult:
    """
    Compute composite score from all three signals.

    Rules:
    - If sum of numeric scores >= ask_threshold, decision is "ask"
    - Otherwise, decision is "allow"
    """
    signals = [signal_1, signal_2, signal_3]
    composite = sum(sig.numeric_score for sig in signals)

    if composite >= ask_threshold:
        decision = "ask"
        reason = f"Composite {composite:.2f} >= threshold {ask_threshold}"
    else:
        decision = "allow"
        reason = f"Composite {composite:.2f} < threshold {ask_threshold}"

    return CompositeResult(
        signal_1=signal_1,
        signal_2=signal_2,
        signal_3=signal_3,
        composite=composite,
        decision=decision,
        decision_reason=reason,
    )


def is_borderline(composite: float, low: float = 0.7, high: float = 0.99) -> bool:
    """Check if a score falls in the borderline range."""
    return low <= composite <= high
