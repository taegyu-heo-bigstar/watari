"""A maintenance bulletin has no execution target or authority."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReviewSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    review_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    checked_at: int = Field(ge=0)
    trigger: Literal["scheduled", "inventory", "manual"]
    source: Literal["CISA_KEV"]
    catalog_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    entries: int = Field(ge=1)
    added: int = Field(ge=0)
    updated: int = Field(ge=0)
    removed: int = Field(ge=0)
    baseline: bool
    inventory_changed: bool
    registered: int = Field(ge=0)
    unknown_versions: int = Field(ge=0)
    unhealthy: int = Field(ge=0)
    priority: Literal["routine", "review", "urgent"]
    focus: Literal["inventory", "advisories", "service_health", "none"]
    method: Literal["heuristic", "openai", "gemini", "ollama", "fallback"]
