"""Pydantic request/response schemas for the v0.1 HTTP API."""

from __future__ import annotations

import base64
import binascii
import re
from typing import Any, Literal
from urllib.parse import urlparse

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


class CleanupConfigOut(ApiModel):
    schemaVersion: int
    enabled: bool
    cacheMaxAgeDays: int
    tmpMaxAgeDays: int
    logMaxAgeDays: int
    logMaxBytes: int
    logBackupCount: int
    intervalHours: int


class CleanupConfigUpdateIn(ApiModel):
    enabled: bool | None = None
    cacheMaxAgeDays: int | None = Field(default=None, ge=1)
    tmpMaxAgeDays: int | None = Field(default=None, ge=1)
    logMaxAgeDays: int | None = Field(default=None, ge=1)
    logMaxBytes: int | None = Field(default=None, ge=1024)
    logBackupCount: int | None = Field(default=None, ge=1)
    intervalHours: int | None = Field(default=None, ge=1)


class CleanupRunIn(ApiModel):
    confirmed: bool = False


class CleanupRunOut(ApiModel):
    cacheDeleted: int
    tmpDeleted: int
    logsDeleted: int
    errors: int


class CleanupAuditLocationOut(ApiModel):
    file: str
    line: int


class CleanupAuditOut(ApiModel):
    filesScanned: int
    findings: int
    locations: list[CleanupAuditLocationOut]


class CredentialLocationOut(ApiModel):
    file: str
    line: int


class CredentialAuditOut(ApiModel):
    mode: str
    warning: str | None
    credentials: int
    legacyEncrypted: int
    plaintextHeaders: int
    plaintextFiles: int
    locations: list[CredentialLocationOut]


class BrowserPairingOut(ApiModel):
    sessionId: str
    browserInstanceId: str
    code: str
    bridgeUrl: str


class BrowserEnsureOut(ApiModel):
    sessionId: str
    browserInstanceId: str
    status: Literal["electron", "extension"]


class BrowserBridgeUpdate(ApiModel):
    url: str = Field(min_length=1, max_length=2048)
    token: str = Field(min_length=1, max_length=512)

    @field_validator("url")
    @classmethod
    def validate_bridge_url(cls, value: str) -> str:
        parsed = urlparse(value.strip())
        if (
            parsed.scheme != "http"
            or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.port is None
            or parsed.username
            or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "browser bridge url must be a loopback http://127.0.0.1:<port> endpoint"
            )
        return value.strip().rstrip("/")

    @field_validator("token")
    @classmethod
    def validate_bridge_token(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("browser bridge token must not be empty")
        return stripped


class BrowserBridgeOut(ApiModel):
    url: str
    status: Literal["ok"] = "ok"


class BrowserPairIn(ApiModel):
    code: str = Field(min_length=1, max_length=64)


class BrowserPollIn(ApiModel):
    clientId: str = Field(min_length=1, max_length=256)


class BrowserResultIn(ApiModel):
    id: str = Field(min_length=1, max_length=256)
    ok: bool
    result: Any = None
    error: str | None = None
    sessionId: str | None = None


class StorageMigrateIn(ApiModel):
    path: str = Field(min_length=1, max_length=4096)
    nonempty: Literal["reject", "unique_subdirectory"] = "reject"


class StorageMigrateOut(ApiModel):
    storageDir: str
    previousStorageDir: str
    restartRequired: bool
    autoRestart: bool = False
    warning: str | None = None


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


class AgentExportOut(ApiModel):
    filename: str
    package_base64: str
    manifest: dict[str, Any]


class AgentImportIn(ApiModel):
    package_base64: str = Field(min_length=1, max_length=140_000_000)


class AgentImportCheckOut(ApiModel):
    agentName: str
    conflictAgentId: str | None = None
    conflictAgentName: str | None = None


class AgentCloneIn(ApiModel):
    name: str = Field(min_length=1, max_length=128)


class SkillOut(ApiModel):
    name: str
    description: str
    path: str
    enabled: bool
    valid: bool = True
    error: str | None = None
    autoinvoke: bool = False
    disable_model_invocation: bool = False
    files: list[str] = Field(default_factory=list)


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
    autoinvoke: bool = False
    disable_model_invocation: bool = False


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
    instructions: list[str] = Field(default_factory=list)
    formatter_command: str | None = Field(default=None, max_length=1024)


class AgentUpdate(ApiModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    model_pks: list[str] | None = None
    default_model_pk: str | None = None
    fallback_model_pks: list[str] | None = None
    local_only: bool | None = None
    system_prompt: str | None = None
    instructions: list[str] | None = None
    formatter_command: str | None = Field(default=None, max_length=1024)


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


class AgentImportOut(ApiModel):
    agent: AgentOut
    id_mapping: dict[str, Any] = Field(default_factory=dict)


class AgentDetailOut(AgentOut):
    model_pks: list[str]
    default_model_pk: str | None
    fallback_model_pks: list[str] = Field(default_factory=list)
    local_only: bool = False
    system_prompt: str
    instructions: list[str] = Field(default_factory=list)
    formatter_command: str | None = None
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
    is_empty: bool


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
    preset: Literal["standard", "strict", "free"]
    rules: list[PermissionRuleOut]
    guardrails: list[PermissionRuleOut]


class ToolPermissionsUpdate(ApiModel):
    preset: Literal["standard", "strict", "free"]
    rules: list[PermissionRuleOut] = Field(default_factory=list, max_length=200)


class ScheduleCreate(ApiModel):
    agent_id: str = Field(min_length=1, max_length=128)
    session_id: str = Field(min_length=1, max_length=128)
    cron: str = Field(min_length=1, max_length=255)
    timezone: str | None = Field(default=None, max_length=128)
    prompt: str = Field(min_length=1, max_length=100_000)
    enabled: bool = True
    overlap_mode: Literal["skip", "queue"] = "skip"


class ScheduleUpdateIn(ApiModel):
    agent_id: str | None = Field(default=None, min_length=1, max_length=128)
    session_id: str | None = Field(default=None, min_length=1, max_length=128)
    cron: str | None = Field(default=None, min_length=1, max_length=255)
    timezone: str | None = Field(default=None, max_length=128)
    prompt: str | None = Field(default=None, min_length=1, max_length=100_000)
    enabled: bool | None = None
    overlap_mode: Literal["skip", "queue"] | None = None


class SchedulePreviewIn(ApiModel):
    cron: str = Field(min_length=1, max_length=255)
    timezone: str | None = Field(default=None, max_length=128)


class SchedulePreviewOut(ApiModel):
    next_run_at: str | None = None


class ScheduleOut(ApiModel):
    id: str
    agent_id: str
    session_id: str
    cron: str
    timezone: str
    prompt: str
    enabled: bool
    next_run_at: str | None = None
    last_run_at: str | None = None
    last_status: str | None = None
    running: bool = False
    missed: bool = False
    overlap_mode: Literal["skip", "queue"] = "skip"
    retry_count: int = 0
    consecutive_failures: int = 0
    last_error: str | None = None
    last_error_code: str | None = None
    last_run_id: str | None = None
    created_at: str
    updated_at: str


class ScheduleDeleteIn(ApiModel):
    confirmed: bool = False


class ScheduleMissedAction(ApiModel):
    action: Literal["rerun_once", "skip"]


class SyncModuleStatusOut(ApiModel):
    module: Literal["storage"]
    interval_hours: int
    enabled: bool
    last_status: str | None = None
    last_attempt_at: str | None = None
    last_error: str | None = None


class SyncConfigOut(ApiModel):
    schemaVersion: int
    enabled: bool
    backend: Literal["s3", "webdav"]
    endpoint: str
    bucket: str
    root_prefix: str
    region: str
    use_tls: bool
    storage_interval_hours: int
    max_retries: int
    max_backups: int
    modules: list[SyncModuleStatusOut]
    has_s3_access_key: bool
    has_s3_secret_key: bool
    has_webdav_username: bool
    has_webdav_password: bool


class SyncConfigUpdate(ApiModel):
    enabled: bool | None = None
    backend: Literal["s3", "webdav"] | None = None
    endpoint: str | None = Field(default=None, max_length=2048)
    bucket: str | None = Field(default=None, max_length=255)
    root_prefix: str | None = Field(default=None, max_length=512)
    region: str | None = Field(default=None, max_length=128)
    use_tls: bool | None = None
    storage_interval_hours: int | None = Field(default=None, ge=0)
    max_retries: int | None = Field(default=None, ge=0)
    max_backups: int | None = Field(default=None, ge=0)
    access_key_id: str | None = Field(default=None, max_length=4096)
    secret_access_key: str | None = Field(default=None, max_length=4096)
    webdav_username: str | None = Field(default=None, max_length=4096)
    webdav_password: str | None = Field(default=None, max_length=4096)


class SyncRunIn(ApiModel):
    module: Literal["storage"] = "storage"
    confirmed: bool = False


class SyncRunOut(ApiModel):
    ok: bool
    module: str
    status: str
    files: int
    error: str | None = None


class SyncTestOut(ApiModel):
    ok: bool
    status_code: int | None = None
    message: str


class SyncBackupVersionOut(ApiModel):
    name: str
    createdAt: str | None = None
    databaseSchemaVersion: int | None = None
    rootSchemaVersion: int | None = None
    deviceId: str = ""
    module: str = "storage"
    fileCount: int = 0


class SyncBackupDeleteIn(ApiModel):
    confirmed: bool = False


class SyncBackupDeleteOut(ApiModel):
    ok: bool
    name: str
    deleted: int


class SyncRestoreIn(ApiModel):
    name: str = Field(min_length=1, max_length=128)
    confirmed: bool = False


class SyncRestoreOut(ApiModel):
    ok: bool
    status: str
    backup: str
    imported: list[str]
    skipped: list[str]
    restartRequired: bool
    warning: str | None = None


class SessionCreate(ApiModel):
    title: str | None = Field(default=None, max_length=200)


class SessionUpdate(ApiModel):
    title: str = Field(min_length=1, max_length=200)


class EventCursorOut(ApiModel):
    cursor: int


class RuntimeEventOut(ApiModel):
    id: str
    seq: int
    sessionId: str
    runId: str | None = None
    type: str
    ts: str
    payload: dict[str, Any]
    protocolVersion: int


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


class WebSettingsOut(ApiModel):
    schemaVersion: int
    web_search_enabled: bool
    search_provider: str
    search_base_url: str
    search_timeout_seconds: float
    search_max_results: int
    search_rate_limit_per_minute: int
    fetch_timeout_seconds: float
    fetch_max_bytes: int
    fetch_max_chars: int
    has_search_api_key: bool


class WebSettingsUpdate(ApiModel):
    web_search_enabled: bool | None = None
    search_provider: str | None = None
    search_base_url: str | None = Field(default=None, max_length=2048)
    search_timeout_seconds: float | None = Field(default=None, ge=1, le=120)
    search_max_results: int | None = Field(default=None, ge=1, le=20)
    search_rate_limit_per_minute: int | None = Field(default=None, ge=1, le=300)
    fetch_timeout_seconds: float | None = Field(default=None, ge=1, le=120)
    fetch_max_bytes: int | None = Field(default=None, ge=1024, le=20 * 1024 * 1024)
    fetch_max_chars: int | None = Field(default=None, ge=1000, le=100_000)
    api_key: str | None = Field(default=None, max_length=4096)


class WorkspaceFileOut(ApiModel):
    path: str
    name: str


class WorkspaceCommandOut(ApiModel):
    name: str
    description: str
    path: str


class WorkspaceCommandExpandIn(ApiModel):
    name: str = Field(min_length=1, max_length=128)
    arguments: str = Field(default="", max_length=100_000)


class WorkspaceCommandExpansionOut(ApiModel):
    name: str
    description: str
    path: str
    prompt: str


class UserShellIn(ApiModel):
    command: str = Field(min_length=1, max_length=100_000)
    timeout: float = Field(default=120.0, gt=0, le=600)


class UserShellOut(ApiModel):
    session_id: str
    command: str
    output: str
    exit_code: int


class SideQuestionIn(ApiModel):
    content: str = Field(min_length=1, max_length=100_000)
    confirm_remote: bool = False


class SideQuestionOut(ApiModel):
    session_id: str
    answer: str
    ephemeral: bool = True


class SnapshotStatusOut(ApiModel):
    session_id: str
    active: int
    redo: int


class SnapshotActionOut(ApiModel):
    session_id: str
    ok: bool = True
    action: str
    message: str
    restored_files: int = 0
    skipped_files: int = 0
    from_step: int | None = None
    to_step: int | None = None
    step: int | None = None
    snapshot_id: str | None = None
    timestamp: str | None = None


class InstructionOut(ApiModel):
    path: str
    content: str


class InstructionUpdateIn(ApiModel):
    content: str = Field(max_length=200_000)


class WorktreeOut(ApiModel):
    id: str
    agent_id: str
    session_id: str | None = None
    name: str
    path: str
    branch: str
    base_path: str
    workspace_id: str
    created_at: str


class WorktreeCreateIn(ApiModel):
    name: str | None = Field(default=None, max_length=64)


class SessionWorktreeMigrateIn(ApiModel):
    worktree_id: str | None = None


class SessionWorktreeOut(ApiModel):
    session_id: str
    workspace_id: str
    workspace_path: str
    worktree_id: str | None = None


class WorktreeDeleteIn(ApiModel):
    confirmed: bool = False


class SubagentFileOut(ApiModel):
    name: str
    description: str
    system_prompt: str
    tools: list[str] = Field(default_factory=list)
    model_pk: str | None = None
    can_delegate: bool = False
    source_file: str | None = None


class SubagentImportIn(ApiModel):
    filename: str = Field(min_length=1, max_length=128)
    content: str = Field(min_length=1, max_length=200_000)


class SubagentsOut(ApiModel):
    agent_id: str
    subagents_dir: str
    subagents: list[SubagentFileOut] = Field(default_factory=list)
