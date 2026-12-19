from enum import Enum
from typing import Any
from pydantic import BaseModel


class Verdict(str, Enum):
    PRIVACY_MASKED = "PRIVACY_MASKED"
    MATH_MISMATCH = "MATH_MISMATCH"
    BLOCKED_CUTOFF = "BLOCKED_CUTOFF"
    NO_SHORTAGE = "NO_SHORTAGE"
    NOT_ECONOMICAL = "NOT_ECONOMICAL"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    FEASIBLE_WITH_DEADSTOCK = "FEASIBLE_WITH_DEADSTOCK"
    SUPPORTED_APPROVED = "SUPPORTED_APPROVED"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"


class Directive(str, Enum):
    STOP = "STOP"
    HUMAN_FIX_REQUIRED = "HUMAN_FIX_REQUIRED"
    ESCALATE_REVIEW = "ESCALATE_REVIEW"
    PROCEED_WITH_REALLOCATION = "PROCEED_WITH_REALLOCATION"
    PROCEED_AND_CITE = "PROCEED_AND_CITE"
    ASK_USER = "ASK_USER"


CANONICAL_VERDICT_DIRECTIVE_MAP: dict[Verdict, Directive] = {
    Verdict.PRIVACY_MASKED: Directive.STOP,
    Verdict.MATH_MISMATCH: Directive.HUMAN_FIX_REQUIRED,
    Verdict.BLOCKED_CUTOFF: Directive.STOP,
    Verdict.NO_SHORTAGE: Directive.STOP,
    Verdict.NOT_ECONOMICAL: Directive.ESCALATE_REVIEW,
    Verdict.INSUFFICIENT_HISTORY: Directive.ESCALATE_REVIEW,
    Verdict.FEASIBLE_WITH_DEADSTOCK: Directive.PROCEED_WITH_REALLOCATION,
    Verdict.SUPPORTED_APPROVED: Directive.PROCEED_AND_CITE,
    Verdict.OUT_OF_SCOPE: Directive.ASK_USER,
}


class GuardianEnvelope(BaseModel):
    verdict: Verdict
    directive: Directive
    message: str
    data: dict[str, Any] = {}


def make_envelope(verdict: Verdict, message: str, data: dict[str, Any] | None = None) -> GuardianEnvelope:
    return GuardianEnvelope(
        verdict=verdict,
        directive=CANONICAL_VERDICT_DIRECTIVE_MAP[verdict],
        message=message,
        data=data or {},
    )
