"""Opt-in restrictions for brand automation. Only reviewed copy may be selected."""

import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tone: Literal["standard", "formal"] = "standard"
    languages: tuple[Literal["en", "hinglish", "hi", "ta"], ...] = Field(
        default=("en", "hinglish", "hi", "ta"), min_length=1
    )
    actions: frozenset[Literal["reattempt", "address_update", "rto", "prepaid"]] = frozenset(
        {"reattempt", "address_update", "rto", "prepaid"}
    )

    def intro(self, reason):
        # Don't offer actions that the brand has disabled at the first turn.
        offered = {
            "CUSTOMER_REFUSED": {"rto", "reattempt"},
            "ADDRESS_ISSUE": {"address_update"},
            "COD_NOT_READY": {"prepaid", "reattempt"},
        }.get(reason, {"reattempt"})
        return reason if offered <= self.actions else "limited"


DEFAULT = Policy()


def configured():
    try:
        data = TypeAdapter(dict[str, Policy]).validate_json(os.getenv("BRAND_POLICIES") or "{}")
    except ValidationError:
        raise RuntimeError("Invalid BRAND_POLICIES. Check brand settings.") from None
    policies = {key.strip().casefold(): value for key, value in data.items()}
    if "" in policies or len(policies) != len(data):
        raise RuntimeError("Use unique nonempty brand names in BRAND_POLICIES.")
    return policies
