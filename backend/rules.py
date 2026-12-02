"""Rule-based severity indicator.

This is a transparent threshold on ``failed_connections``. It is deliberately
independent of the Isolation Forest: the two signals are reported side by side
and are allowed to disagree. The thresholds are a heuristic carried over from
the original dashboard, they are not calibrated against labelled attacks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .config import SEVERITY_HIGH_FAILED, SEVERITY_MEDIUM_FAILED


@dataclass(frozen=True)
class RuleAssessment:
    level: Literal["High", "Medium", "Low"]
    reason: str


def assess_severity(failed_connections: int) -> RuleAssessment:
    """Classify a record by its number of failed connections."""
    level: Literal["High", "Medium", "Low"]
    if failed_connections >= SEVERITY_HIGH_FAILED:
        level = "High"
    elif failed_connections >= SEVERITY_MEDIUM_FAILED:
        level = "Medium"
    else:
        level = "Low"
    reason = (
        f"{failed_connections} failed connection(s); rule: High if >= {SEVERITY_HIGH_FAILED}, "
        f"Medium if >= {SEVERITY_MEDIUM_FAILED}, otherwise Low"
    )
    return RuleAssessment(level=level, reason=reason)
