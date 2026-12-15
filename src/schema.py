"""The intake object. Validation happens here, in code, never by the model."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Category = Literal["coverage", "billing", "claim", "other"]
MissingField = Literal["policy_number", "claim_id", "member_name", "date_of_service", "amount"]
NextAction = Literal["ask", "draft"]


class Intake(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category
    missing_fields: list[MissingField]
    next_action: NextAction
    customer_message: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def ask_iff_missing(self) -> "Intake":
        if self.missing_fields and self.next_action != "ask":
            raise ValueError("next_action must be 'ask' when missing_fields is not empty")
        if not self.missing_fields and self.next_action != "draft":
            raise ValueError("next_action must be 'draft' when missing_fields is empty")
        if len(set(self.missing_fields)) != len(self.missing_fields):
            raise ValueError("missing_fields must not repeat a field")
        return self


def tool_input_schema() -> dict:
    """JSON schema sent to the model for the validate_intake tool."""
    return {
        "type": "object",
        "properties": {
            "category": {"type": "string", "enum": ["coverage", "billing", "claim", "other"]},
            "missing_fields": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": ["policy_number", "claim_id", "member_name", "date_of_service", "amount"],
                },
            },
            "next_action": {"type": "string", "enum": ["ask", "draft"]},
            "customer_message": {"type": "string"},
            "confidence": {"type": "number"},
        },
        "required": ["category", "missing_fields", "next_action", "customer_message", "confidence"],
        "additionalProperties": False,
    }
