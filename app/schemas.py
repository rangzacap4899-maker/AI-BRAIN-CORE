"""Pydantic request models."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class MemoryCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=20000)
    project_id: str | None = None
    layer: str = "semantic"
    kind: str | None = None
    summary: str = ""
    tags: list[str] = Field(default_factory=list)
    confidence: float = 0.7
    importance: int = 3
    source_type: str = "agent"
    source_ref: str = ""
    source_agent: str = ""
    author: str = ""
    pinned: bool = False


class MemoryPatch(BaseModel):
    title: str | None = None
    content: str | None = None
    project_id: str | None = None
    layer: str | None = None
    kind: str | None = None
    summary: str | None = None
    tags: list[str] | None = None
    confidence: float | None = None
    status: Literal["active", "superseded", "archived", "disputed"] | None = None
    importance: int | None = None
    source_type: str | None = None
    source_ref: str | None = None
    source_agent: str | None = None
    author: str | None = None
    pinned: bool | None = None
    change_note: str | None = None


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = ""
    status: str = "active"
    accent: str | None = None


class ProjectPatch(BaseModel):
    name: str | None = None
    description: str | None = None
    status: str | None = None
    accent: str | None = None


class ConnectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    provider: str = "custom"
    model: str = ""
    description: str = ""
    scopes: list[str] = Field(default_factory=lambda: ["read"])
    project_scope: list[str] | None = None


class ConflictResolve(BaseModel):
    resolution: Literal["keep_a", "keep_b", "merged", "dismissed"]
    note: str = ""


class LinkCreate(BaseModel):
    to_id: str
    relation: str = "related"


class ImportPayload(BaseModel):
    projects: list[dict] = Field(default_factory=list)
    memories: list[dict] = Field(default_factory=list)
