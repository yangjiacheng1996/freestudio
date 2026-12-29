"""Pydantic request/response schemas for the v0.1 HTTP API."""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

_IMAGE_DATA_URL_RE = re.compile(
    r"^data:(image/(?:png|jpeg|jpg|webp|gif));base64,([A-Za-z0-9+/=\s]+)$",
    re.IGNORECASE,
)
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PROMPT_IMAGES = 4


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PromptImage(ApiModel):
    data_url: str = Field(min_length=1, max_length=10_000_000)
    filename: str | None = Field(default=None, max_length=256)

    @field_validator("data_url")
    @classmethod
    def validate_data_url(cls, value: str) -> str:
        match = _IMAGE_DATA_URL_RE.match(value)
        if match is None:
            raise ValueError("图片必须是 PNG/JPEG/WebP/GIF 的 base64 data URL")
        try:
            decoded = base64.b64decode(re.sub(r"\s+", "", match.group(2)), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("图片 data URL 不是合法的 base64 数据") from exc
        if not decoded:
            raise ValueError("图片内容不能为空")
        if len(decoded) > MAX_IMAGE_BYTES:
            raise ValueError("单张图片不能超过 5MB")
        return value

    @property
    def mime_type(self) -> str:
        match = _IMAGE_DATA_URL_RE.match(self.data_url)
        return match.group(1).lower() if match is not None else "image/png"

    @property
    def base64_data(self) -> str:
        match = _IMAGE_DATA_URL_RE.match(self.data_url)
        return re.sub(r"\s+", "", match.group(2)) if match is not None else ""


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
    kind: str = "builtin"
    source_template_id: str | None = None


class TemplateForkIn(ApiModel):
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1024)


class TemplateUpdateIn(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=1024)
    config: dict[str, Any] | None = None


class AgentCloneIn(ApiModel):
    name: str = Field(min_length=1, max_length=128)


class SkillOut(ApiModel):
    name: str
    description: str
    path: str
    enabled: bool
    valid: bool = True
    error: str | None = None


class SkillsOut(ApiModel):
    agent_id: str
    skills_dir: str
    enabled: list[str]
    skills: list[SkillOut]


class SkillsUpdateIn(ApiModel):
    enabled: list[str] = Field(default_factory=list, max_length=200)


class SkillUpsertIn(ApiModel):
    name: str = Field(min_length=1, max_length=64)
    description: str = Field(min_length=1, max_length=512)
    body: str = Field(min_length=1, max_length=100_000)
    enabled: bool = True


class McpConfigOut(ApiModel):
    agent_id: str
    config_path: str
    content: str


class McpConfigUpdateIn(ApiModel):
    content: str = Field(max_length=200_000)


class McpServerToggleIn(ApiModel):
    enabled: bool


class McpServerStatusOut(ApiModel):
    name: str
    description: str = ""
    transport: str = ""
    enabled: bool
    status: Literal["connected", "disabled", "error"]
    tools: list[str] = Field(default_factory=list)
    error: str | None = None
    latency_ms: int = 0


class CustomToolFileOut(ApiModel):
    path: str
    content: str
    valid: bool = True
    error: str | None = None
    tool_names: list[str] = Field(default_factory=list)


class CustomToolDefinitionOut(ApiModel):
    name: str
    description: str
    file: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    trusted: bool = False


class AgentToolsOut(ApiModel):
    agent_id: str
    tools_dir: str
    trusted_tools: list[str] = Field(default_factory=list)
    valid: bool = True
    errors: list[str] = Field(default_factory=list)
    files: list[CustomToolFileOut] = Field(default_factory=list)
    tools: list[CustomToolDefinitionOut] = Field(default_factory=list)


class CustomToolFileIn(ApiModel):
    path: str = Field(min_length=1, max_length=128)
    content: str = Field(max_length=200_000)


class CustomToolTrustIn(ApiModel):
    trusted: list[str] = Field(default_factory=list, max_length=100)


class McpTestOut(ApiModel):
    ok: bool
    server: str
    tools: list[str] = Field(default_factory=list)
    message: str = ""
    latency_ms: int = 0


class SystemPromptVersionOut(ApiModel):
    content: str
    saved_at: str


class AgentCreate(ApiModel):
    name: str = Field(min_length=1, max_length=128)
    template_id: str = "code"
    model_pk: str | None = None
    model_pks: list[str] = Field(default_factory=list)
    default_model_pk: str | None = None
    fallback_model_pks: list[str] = Field(default_factory=list)
    local_only: bool = False
    system_prompt: str | None = None
    workspace_path: str | None = Field(default=None, max_length=4096)


class AgentUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    model_pks: list[str] | None = None
    default_model_pk: str | None = None
    fallback_model_pks: list[str] | None = None
    local_only: bool | None = None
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
    fallback_model_pks: list[str] = Field(default_factory=list)
    local_only: bool = False
    system_prompt: str
    template_system_prompt: str
    template_latest_version: str | None = None
    template_update_available: bool = False
    system_prompt_history: list[SystemPromptVersionOut] = Field(default_factory=list)
    workspace_kind: Literal["default", "external"] = "default"
    workspace_path: str = ""
    default_workspace_path: str = ""
    workspace_shared_with: list[str] = Field(default_factory=list)


class WorkspaceOut(ApiModel):
    agent_id: str
    workspace_id: str
    kind: Literal["default", "external"]
    path: str
    default_path: str
    shared_with: list[str] = Field(default_factory=list)


class WorkspaceExternalIn(ApiModel):
    path: str = Field(min_length=1, max_length=4096)


class DirectoryEntryOut(ApiModel):
    name: str
    path: str


class DirectoryListingOut(ApiModel):
    path: str
    parent: str | None
    home: str
    entries: list[DirectoryEntryOut]


class ClipboardWriteIn(ApiModel):
    text: str = Field(max_length=1_000_000)


class ClipboardWriteOut(ApiModel):
    ok: bool = True


class ToolCallOut(ApiModel):
    id: str
    run_id: str
    tool_name: str
    args: dict[str, Any]
    permission_action: str | None = None
    permission_resources: list[str] = Field(default_factory=list)
    permission_effect: str | None = None
    permission_source: str | None = None
    permission_reason: str | None = None
    status: str
    result: Any | None = None
    started_at: str | None = None
    finished_at: str | None = None


class PermissionRuleOut(ApiModel):
    action: str = Field(min_length=1, max_length=256)
    resource: str = Field(min_length=1, max_length=1024)
    effect: Literal["allow", "ask", "deny"]


class ToolPermissionsOut(ApiModel):
    agent_id: str
    preset: Literal["standard", "strict"]
    rules: list[PermissionRuleOut]
    guardrails: list[PermissionRuleOut]


class ToolPermissionsUpdate(ApiModel):
    preset: Literal["standard", "strict"]
    rules: list[PermissionRuleOut] = Field(default_factory=list, max_length=200)


class SessionCreate(ApiModel):
    title: str | None = Field(default=None, max_length=200)


class SessionUpdate(ApiModel):
    title: str = Field(min_length=1, max_length=200)


class EventCursorOut(ApiModel):
    cursor: int


class SessionModelOptionOut(ApiModel):
    id: str
    model_id: str
    display_name: str
    provider_id: str
    provider_name: str
    is_local: bool
    context_length: int
    capabilities: dict[str, Any] = Field(default_factory=dict)


class SessionModelInfoOut(ApiModel):
    session_id: str
    model_pk: str | None = None
    model_id: str | None = None
    display_name: str | None = None
    provider_id: str | None = None
    provider_name: str | None = None
    is_local: bool = True
    local_only: bool = False
    fallback_model_pks: list[str] = Field(default_factory=list)
    options: list[SessionModelOptionOut] = Field(default_factory=list)


class SessionModelUpdateIn(ApiModel):
    model_pk: str | None = None


class SessionOut(ApiModel):
    id: str
    agent_id: str
    workspace_id: str | None
    title: str
    status: str
    parent_session_id: str | None
    subagent_type: str | None = None
    parent_tool_call_id: str | None = None
    model_pk: str | None = None
    created_at: str
    updated_at: str


class SubagentSessionOut(SessionOut):
    summary: str = ""
    last_run_status: str | None = None
    last_run_error: str | None = None


class PromptIn(ApiModel):
    content: str = Field(default="", max_length=200_000)
    images: list[PromptImage] = Field(default_factory=list, max_length=MAX_PROMPT_IMAGES)
    delivery: Literal["queue", "steer"] = "queue"
    confirm_remote: bool = False

    @model_validator(mode="after")
    def validate_non_empty(self) -> PromptIn:
        if not self.content.strip() and not self.images:
            raise ValueError("消息内容或图片不能为空")
        return self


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
    origin_session_id: str | None = None
    origin_subagent_type: str | None = None
    origin_subagent_title: str | None = None


class InteractionReplyIn(ApiModel):
    version: int = 1
    id: str
    cancelled: bool = False
    answers: dict[str, Any] = Field(default_factory=dict)


class PromptOut(ApiModel):
    run_id: str
    assistant_message_id: str | None = None
    content: str = ""
    status: Literal["completed", "interrupted", "cancelled", "queued"]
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


class ContextUsageOut(ApiModel):
    session_id: str
    model_pk: str | None = None
    model_id: str | None = None
    context_length: int
    usable_tokens: int
    used_tokens: int
    remaining_tokens: int
    percent: float
    estimated: bool
    source: Literal["provider", "estimate"]
    warning_ratio: float
    compact_ratio: float
    warning_tokens: int
    compact_tokens: int
    level: Literal["ok", "warning", "critical"]
    compactions: int = 0
    breakdown: dict[str, int] = Field(default_factory=dict)
    updated_at: str | None = None


class ContextCompactIn(ApiModel):
    confirm: bool = False


class ContextCompactOut(ApiModel):
    compacted: bool
    message: str
    context: ContextUsageOut


class SessionRevertStageIn(ApiModel):
    message_id: str = Field(min_length=1)


class SessionRevertOut(ApiModel):
    session_id: str
    staged: bool = False
    target_message_id: str | None = None
    target_seq: int | None = None
    target_run_id: str | None = None
    prompt_text: str | None = None
    created_at: str | None = None


# -- RAG / Knowledge base ---------------------------------------------------


class RagKnowledgeBaseCreateIn(ApiModel):
    name: str = Field(min_length=1, max_length=128)
    scope: Literal["global", "agent"] = "global"
    owner_agent_id: str | None = None
    description: str = Field(default="", max_length=2048)
    retrieval_strategy: Literal["keyword", "semantic", "hybrid"] = "hybrid"
    parser_strategy: Literal["auto", "text", "markdown", "html", "pdf", "docx"] = "auto"
    embedding_model_pk: str | None = None
    reranker_model_pk: str | None = None
    chunk_size: int = Field(default=800, ge=100, le=4000)
    chunk_overlap: int = Field(default=120, ge=0, le=3999)
    candidate_k: int = Field(default=20, ge=5, le=100)
    allow_remote_embedding: bool = False
    allow_remote_reranker: bool = False

    @model_validator(mode="after")
    def validate_chunks(self) -> RagKnowledgeBaseCreateIn:
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap 必须小于 chunk_size")
        if self.scope == "agent" and not self.owner_agent_id:
            raise ValueError("Agent 私有知识库必须指定 owner_agent_id")
        return self


class RagKnowledgeBaseUpdateIn(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=2048)
    retrieval_strategy: Literal["keyword", "semantic", "hybrid"] | None = None
    parser_strategy: Literal["auto", "text", "markdown", "html", "pdf", "docx"] | None = None
    embedding_model_pk: str | None = None
    reranker_model_pk: str | None = None
    chunk_size: int | None = Field(default=None, ge=100, le=4000)
    chunk_overlap: int | None = Field(default=None, ge=0, le=3999)
    candidate_k: int | None = Field(default=None, ge=5, le=100)
    allow_remote_embedding: bool | None = None
    allow_remote_reranker: bool | None = None


class RagKnowledgeBaseOut(ApiModel):
    id: str
    name: str
    scope: Literal["global", "agent"]
    owner_agent_id: str | None = None
    description: str = ""
    retrieval_strategy: Literal["keyword", "semantic", "hybrid"] = "hybrid"
    parser_strategy: Literal["auto", "text", "markdown", "html", "pdf", "docx"] = "auto"
    embedding_model_pk: str | None = None
    embedding_model_id: str | None = None
    embedding_model_name: str | None = None
    embedding_provider_id: str | None = None
    embedding_provider_name: str | None = None
    embedding_provider_is_local: bool = True
    embedding_dimension: int | None = None
    reranker_model_pk: str | None = None
    reranker_model_id: str | None = None
    reranker_model_name: str | None = None
    reranker_provider_id: str | None = None
    reranker_provider_name: str | None = None
    reranker_provider_is_local: bool = True
    allow_remote_embedding: bool = False
    allow_remote_reranker: bool = False
    chunk_size: int
    chunk_overlap: int
    candidate_k: int = 20
    document_count: int = 0
    chunk_count: int = 0
    mounted_agent_ids: list[str] = Field(default_factory=list)
    accessible: bool = True
    mounted: bool = True
    created_at: str
    updated_at: str


class RagDocumentCreateIn(ApiModel):
    title: str | None = Field(default=None, max_length=256)
    filename: str = Field(min_length=1, max_length=256)
    mime_type: str | None = Field(default=None, max_length=256)
    content_base64: str = Field(min_length=1, max_length=40_000_000)


class RagDocumentUpdateIn(ApiModel):
    title: str | None = Field(default=None, min_length=1, max_length=256)
    content_base64: str | None = Field(default=None, max_length=40_000_000)
    text_content: str | None = Field(default=None, max_length=20_000_000)


class RagChunkOut(ApiModel):
    id: str
    chunk_index: int
    content: str
    char_start: int
    char_end: int


class RagDocumentOut(ApiModel):
    id: str
    kb_id: str
    title: str
    filename: str
    mime_type: str
    source_type: str
    source_note_id: str | None = None
    size_bytes: int
    checksum: str
    status: str
    error: str | None = None
    chunk_count: int
    created_at: str
    updated_at: str


class RagDocumentDetailOut(RagDocumentOut):
    chunks: list[RagChunkOut] = Field(default_factory=list)


class RagReindexOut(ApiModel):
    kb_id: str
    documents: int = 0
    chunks: int = 0
    embedded_chunks: int = 0
    embedding_model_pk: str | None = None
    warnings: list[str] = Field(default_factory=list)


class RagSearchIn(ApiModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: Literal["keyword", "semantic", "hybrid"] = "keyword"
    kb_ids: list[str] = Field(default_factory=list, max_length=100)
    agent_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=50)
    include_neighbors: bool = False


class RagSearchResultOut(ApiModel):
    kb_id: str
    kb_name: str
    document_id: str
    document_title: str
    chunk_id: str
    chunk_index: int
    content: str
    score: float
    char_start: int = 0
    char_end: int = 0


class RagSearchOut(ApiModel):
    query: str
    mode: Literal["keyword", "semantic", "hybrid"]
    results: list[RagSearchResultOut] = Field(default_factory=list)
    total: int = 0
    warnings: list[str] = Field(default_factory=list)


class AgentKnowledgeBasesOut(ApiModel):
    agent_id: str
    knowledge_bases: list[RagKnowledgeBaseOut] = Field(default_factory=list)


class AgentKnowledgeBasesUpdateIn(ApiModel):
    kb_ids: list[str] = Field(default_factory=list, max_length=100)


class RagExportOut(ApiModel):
    schema_version: int
    exported_at: str
    knowledge_base: dict[str, Any]
    documents: list[dict[str, Any]] = Field(default_factory=list)
    mounts: list[str] = Field(default_factory=list)
    embeddings_included: bool = False
