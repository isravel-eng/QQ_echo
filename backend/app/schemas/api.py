"""Pydantic request schemas matching docs/contracts/shared-contracts.md."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _Req(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(_Req):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class ConnectorDocumentPayload(_Req):
    external_id: str | None = Field(default=None, max_length=255)
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)
    mime_type: str = Field(default="text/plain", max_length=120)
    source_url: str | None = Field(default=None, max_length=1000)
    author: str | None = Field(default=None, max_length=320)
    event_date: datetime | None = None
    project_id: UUID | None = None
    storage_uri: str | None = None


class ConnectorAccessPayload(_Req):
    visibility: Literal["organization", "restricted"] = "organization"
    allowed_user_ids: list[UUID] = Field(default_factory=list)


class IngestionEventRequest(_Req):
    event_id: str | None = Field(default=None, max_length=255)
    organization_id: UUID | None = None  # optional for webhook; defaults to seeded org if omitted
    source_id: UUID | None = None
    source_type: Literal["gmail", "outlook", "teams", "drive", "onedrive", "sharepoint", "upload", "manual", "webhook"] = "webhook"
    document: ConnectorDocumentPayload
    access: ConnectorAccessPayload = Field(default_factory=ConnectorAccessPayload)


class SearchFiltersRequest(_Req):
    project_ids: list[UUID] = Field(default_factory=list)
    source_types: list[str] = Field(default_factory=list)
    knowledge_types: list[str] = Field(default_factory=list)
    date_from: datetime | None = None
    date_to: datetime | None = None


class SearchRequest(_Req):
    query: str = Field(min_length=1, max_length=2000)
    filters: SearchFiltersRequest = Field(default_factory=SearchFiltersRequest)
    limit: int = Field(default=10, ge=1, le=100)
    cursor: str | None = None


class AskFiltersRequest(_Req):
    project_ids: list[UUID] = Field(default_factory=list)
    source_types: list[str] = Field(default_factory=list)
    date_from: datetime | None = None
    date_to: datetime | None = None


class AskRequest(_Req):
    conversation_id: UUID | None = None
    question: str = Field(min_length=1, max_length=2000)
    filters: AskFiltersRequest = Field(default_factory=AskFiltersRequest)


class DiscoveryFeedbackRequest(_Req):
    status: Literal["surfaced", "confirmed_useful", "dismissed", "resolved"]
    feedback: str | None = Field(default=None, max_length=2000)
