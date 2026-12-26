"""Pydantic request/response schemas for the v0.1 HTTP API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HealthOut(ApiModel):
    status: Literal["ok"] = "ok"
    version: str
    protocolVersion: int
    instanceId: str


class StorageOut(ApiModel):
    storageDir: str
    pointerFile: str
    schemaVersion: int


class ProviderCreate(ApiModel):
    name: str = Field(min_length=1, max_length=128)
    base_url: str = Field(min_length=1, max_length=2048)
    api_key: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    extra_params: dict[str, Any] = Field(default_factory=dict)
    is_local: bool = False
    enabled: bool = True
    protocol: Literal["openai_compatible"] = "openai_compatible"

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        return value.rstrip("/")


class ProviderUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    base_url: str | None = Field(default=None, min_length=1, max_length=2048)
    api_key: str | None = None
    headers: dict[str, str] | None = None
    extra_params: dict[str, Any] | None = None
    is_local: bool | None = None
    enabled: bool | None = None

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith(("http://", "https://")):
            raise ValueError("base_url must start with http:// or https://")
        return value.rstrip("/")


class ProviderOut(ApiModel):
    id: str
    name: str
    protocol: str
    base_url: str
    headers: dict[str, str]
    extra_params: dict[str, Any]
    is_local: bool
    enabled: bool
    has_credential: bool
    last_test_status: str | None = None
    last_test_at: str | None = None
    created_at: str
    updated_at: str


class ProviderTestOut(ApiModel):
    ok: bool
    status_code: int | None = None
    latency_ms: int
    message: str


class ModelTestOut(ProviderTestOut):
    pass


class ModelCreate(ApiModel):
    provider_id: str = Field(min_length=1)
    model_id: str = Field(min_length=1, max_length=256)
    display_name: str = Field(min_length=1, max_length=256)
    context_length: int = Field(gt=0)
    max_output: int | None = Field(default=None, gt=0)
    capabilities: dict[str, Any] = Field(default_factory=dict)
    reasoning_efforts: list[str] = Field(default_factory=list)
    default_reasoning_effort: str | None = None
    settings: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class ModelUpdate(ApiModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=256)
    context_length: int | None = Field(default=None, gt=0)
    max_output: int | None = Field(default=None, gt=0)
    capabilities: dict[str, Any] | None = None
    reasoning_efforts: list[str] | None = None
    default_reasoning_effort: str | None = None
    settings: dict[str, Any] | None = None
    enabled: bool | None = None


class ModelOut(ApiModel):
    id: str
    provider_id: str
    model_id: str
    display_name: str
    context_length: int
    max_output: int | None
    capabilities: dict[str, Any]
    reasoning_efforts: list[str]
    default_reasoning_effort: str | None
    settings: dict[str, Any]
    enabled: bool
    created_at: str
    updated_at: str


class ReasoningEffortsOut(ApiModel):
    model_id: str
    reasoning_efforts: list[str]
    default_reasoning_effort: str | None
    preferred_effort: str = "medium"


class TemplateOut(ApiModel):
    id: str
    name: str
    version: str
    description: str
    config: dict[str, Any]


class AgentCreate(ApiModel):
    name: str = Field(min_length=1, max_length=128)
    template_id: str = "code"
    model_pk: str | None = None
    model_pks: list[str] = Field(default_factory=list)
    default_model_pk: str | None = None
    system_prompt: str | None = None


class AgentUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    model_pks: list[str] | None = None
    default_model_pk: str | None = None
    system_prompt: str | None = None


class AgentOut(ApiModel):
    id: str
    name: str
    type: str
    template_id: str | None
    template_version: str | None
    config_path: str
    enabled: bool
    created_at: str
    updated_at: str


class AgentDetailOut(AgentOut):
    model_pks: list[str]
    default_model_pk: str | None
    system_prompt: str
    template_system_prompt: str


class ToolCallOut(ApiModel):
    id: str
    run_id: str
    tool_name: str
    args: dict[str, Any]
    risk_level: str
    approval_mode: str
    status: str
    result: Any | None = None
    started_at: str | None = None
    finished_at: str | None = None


class ToolPermissionItem(ApiModel):
    name: str
    risk_level: Literal["read", "write", "high"]
    configurable: bool = True


class ToolPermissionsOut(ApiModel):
    agent_id: str
    mode: Literal["strict", "smart", "loose"]
    default_risk: Literal["read", "write", "high"]
    remember_choices: bool
    tools: list[ToolPermissionItem]


class ToolPermissionsUpdate(ApiModel):
    mode: Literal["strict", "smart", "loose"]
    default_risk: Literal["read", "write", "high"] = "high"
    remember_choices: bool = True
    risk_levels: dict[str, Literal["read", "write", "high"]] = Field(default_factory=dict)


class SessionCreate(ApiModel):
    title: str | None = Field(default=None, max_length=200)


class SessionUpdate(ApiModel):
    title: str = Field(min_length=1, max_length=200)


class SessionOut(ApiModel):
    id: str
    agent_id: str
    workspace_id: str | None
    title: str
    status: str
    parent_session_id: str | None
    created_at: str
    updated_at: str


class PromptIn(ApiModel):
    content: str = Field(min_length=1)
    delivery: Literal["queue", "steer"] = "queue"


class InteractionOut(ApiModel):
    id: str
    session_id: str
    run_id: str | None
    tool_call_id: str | None
    kind: str
    status: str
    request: dict[str, Any]
    response: dict[str, Any] | None = None
    created_at: str
    resolved_at: str | None = None


class InteractionReplyIn(ApiModel):
    version: int = 1
    id: str
    cancelled: bool = False
    answers: dict[str, Any] = Field(default_factory=dict)


class PromptOut(ApiModel):
    run_id: str
    assistant_message_id: str | None = None
    content: str = ""
    status: Literal["completed", "interrupted", "cancelled"]
    interaction: InteractionOut | None = None


class SessionInterruptOut(ApiModel):
    session_id: str
    cancelled: bool
    run_id: str | None = None
    message: str = ""


class MessageOut(ApiModel):
    id: str
    session_id: str
    run_id: str | None
    role: str
    content: dict[str, Any]
    status: str
    created_at: str
    seq: int
