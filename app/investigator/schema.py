"""The investigator's answer, validated (spec E4). Anything that doesn't fit is "no answer".

There is no field for a confidence percentage, and unknown fields are refused, so one can't be slipped in.
"""

from __future__ import annotations

from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.scenarios import catalog

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=200)]
ABSTAIN = "insufficient_evidence"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Fact(_Strict):
    """Something observed. Its citations are evidence IDs a tool returned in this run; the verifier checks."""

    statement: Text
    citations: tuple[Identifier, ...] = Field(default=(), max_length=20)


class TimelineEntry(_Strict):
    at: Identifier
    statement: Text
    citations: tuple[Identifier, ...] = Field(default=(), max_length=20)


class Hypothesis(_Strict):
    """A candidate root cause, from the closed list. Ranked by position, not by a number."""

    code: Identifier
    because: Text

    @field_validator("code")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in catalog.ROOT_CAUSES:
            raise ValueError(f"not a root-cause code: {value!r}")
        return value


class Recovery(_Strict):
    code: Identifier = "none"
    replay_event_ids: tuple[Identifier, ...] = Field(default=(), max_length=200)
    preconditions: tuple[Text, ...] = Field(default=(), max_length=10)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.code not in catalog.RECOVERIES:
            raise ValueError(f"not a recovery code: {self.code!r}")
        if (self.code == "dlq_replay") != bool(self.replay_event_ids):
            raise ValueError("a dlq_replay names its messages, and nothing else names any")
        if len(set(self.replay_event_ids)) != len(self.replay_event_ids):
            raise ValueError("a message is named once")
        return self


class Answer(_Strict):
    summary: Text
    timeline: tuple[TimelineEntry, ...] = Field(default=(), max_length=30)
    facts: tuple[Fact, ...] = Field(default=(), max_length=30)
    hypotheses: tuple[Hypothesis, ...] = Field(min_length=1, max_length=4)  # ranked; the first is the answer
    missing_evidence: tuple[Text, ...] = Field(default=(), max_length=10)
    affected_members: tuple[Identifier, ...] = Field(default=(), max_length=500)
    recovery: Recovery = Recovery()
    draft_report: Annotated[str, StringConstraints(max_length=4000)] = ""

    @model_validator(mode="after")
    def _coherent(self) -> Self:
        codes = [hypothesis.code for hypothesis in self.hypotheses]
        if len(set(codes)) != len(codes):
            raise ValueError("a root cause is ranked once")
        if codes[0] == ABSTAIN and not self.missing_evidence:
            raise ValueError("insufficient_evidence must name the evidence that is missing")
        return self

    @property
    def root_causes(self) -> tuple[str, ...]:
        return tuple(hypothesis.code for hypothesis in self.hypotheses)


def parse(raw: Any) -> Answer:
    """Validate a provider's raw answer. Raises `pydantic.ValidationError` if it doesn't fit."""
    return Answer.model_validate(raw)
