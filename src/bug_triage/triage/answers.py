"""The shapes the model must answer in.

The field descriptions are sent to the model with the schema.
"""

from pydantic import BaseModel, Field

from bug_triage.triage.models import Cause, Supports
from bug_triage.triage.policy import Effect, Environment, Scope, Workaround


class QuotedEvidence(BaseModel):
    quote: str = Field(description="Copied character by character from the report.")
    supports: Supports


class ExtractedFacts(BaseModel):
    title: str = Field(description="One line that names the problem.")
    summary: str = Field(description="One or two plain sentences.")
    effect: Effect = Field(
        description="core_function_broken means something the product exists "
        "for, such as logging in or paying. minor means cosmetic or a small "
        "inconvenience. Use unknown if the report does not say."
    )
    scope: Scope = Field(description="How many people are affected.")
    environment: Environment
    workaround: Workaround
    evidence: list[QuotedEvidence] = Field(
        description="Up to 12 short quotes. Include one that supports the impact."
    )


class Assessment(BaseModel):
    team_id: str = Field(description="The id of one team from the list.")
    components: list[str] = Field(
        description="Services, classes or pages that the report points to."
    )
    causes: list[Cause] = Field(
        description="Likely causes, best first. Each one needs evidence ids."
    )
    actions: list[str] = Field(description="Practical next steps, first one first.")
    open_questions: list[str] = Field(
        description="What a person still has to find out."
    )
