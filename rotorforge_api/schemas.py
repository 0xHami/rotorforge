"""Request wrappers. Responses are the engine's own Pydantic models (Build, Refusal, Feasibility, Policy...), serialised as they are."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ReevaluateIn(BaseModel):
    run_id: str
    swaps: dict[str, str] = Field(..., description="role -> component id; roles as in the build's parts")


class ProfileIn(BaseModel):
    name: str
    requirement: dict[str, Any]
    owner: str | None = None


class PolicyPut(BaseModel):
    policy: dict[str, Any] = Field(..., description="Policy values to set (a full dump or a subset); version and changelog are managed by the server")
    change: str = Field("", description="One line saying what changed and why; goes into the changelog")
    who: str = "admin"
    expected_version: int | None = Field(None, description="Optimistic concurrency: the version the editor started from; 409 when it moved")


class MarginPresetIn(BaseModel):
    name: str
    profile: str = "conservative"
    overrides: dict[str, float | str] = Field(default_factory=dict)
    owner: str | None = None


class WorkshopIn(BaseModel):
    run_id: str
    quantity: int = 1
    technicians: int = 1
    throughput_per_week: int | None = None
