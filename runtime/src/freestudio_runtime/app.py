"""FastAPI application for the freestudio local runtime."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from freechain.tools import ToolException

from . import LOCKED_FREECHAIN_VERSION, __version__
from .agent_io import AgentIOService
from .agents import AgentService
from .browser import (
    BrowserBridgeConfig,
    BrowserBridgeConnectionError,
    BrowserBridgeError,
    BrowserExtensionService,
)
from .cleanup import CleanupManager
from .clipboard import LocalClipboard
from .config import (
    StorageConfigError,
    StoragePaths,
    ensure_storage,
    pointer_path,
    update_runtime_endpoint,
)
from .credential_audit import audit_credentials
from .credentials import CredentialCipher
from .electron_host import ElectronBrowserHost
from .errors import ApiError
from .instance import InstanceIdentity, load_or_create_instance
from .instructions import global_instructions_path
from .providers import ProviderService, migrate_plaintext_headers
from .restore import RestoreManager
from .runner import AgentRunner
from .scheduler import ScheduleService
from .scheduler_runtime import ScheduleRunner
from .schemas import (
    AgentCloneIn,
    AgentCreate,
    AgentDetailOut,
    AgentExportOut,
    AgentImportCheckOut,
    AgentImportIn,
    AgentImportOut,
    AgentOut,
    AgentToolsOut,
    AgentUpdate,
    BrowserBridgeOut,
    BrowserBridgeUpdate,
    BrowserEnsureOut,
    BrowserPairIn,
    BrowserPairingOut,
    BrowserPollIn,
    BrowserResultIn,
    CleanupAuditOut,
    CleanupConfigOut,
    CleanupConfigUpdateIn,
    CleanupRunIn,
    CleanupRunOut,
    ClipboardWriteIn,
    ClipboardWriteOut,
    ContextCompactIn,
    ContextCompactOut,
    ContextUsageOut,
    CredentialAuditOut,
    CustomToolFileIn,
    CustomToolTrustIn,
    DirectoryListingOut,
    EventCursorOut,
    HealthOut,
    InstructionOut,
    InstructionUpdateIn,
    InteractionOut,
    InteractionReplyIn,
    McpConfigOut,
    McpConfigUpdateIn,
    McpServerStatusOut,
    McpServerToggleIn,
    McpTestOut,
    MessageOut,
    ModelCreate,
    ModelOut,
    ModelTestOut,
    ModelUpdate,
    PromptIn,
    PromptOut,
    ProviderCreate,
    ProviderOut,
    ProviderTestOut,
    ProviderUpdate,
    ReasoningEffortsOut,
    RuntimeEventOut,
    ScheduleCreate,
    ScheduleDeleteIn,
    ScheduleMissedAction,
    ScheduleOut,
    SchedulePreviewIn,
    SchedulePreviewOut,
    ScheduleUpdateIn,
    SessionCreate,
    SessionInterruptOut,
    SessionModelInfoOut,
    SessionModelUpdateIn,
    SessionOut,
    SessionRevertOut,
    SessionRevertStageIn,
    SessionUpdate,
    SessionWorktreeMigrateIn,
    SessionWorktreeOut,
    SideQuestionIn,
    SideQuestionOut,
    SkillsOut,
    SkillsUpdateIn,
    SkillUpsertIn,
    SnapshotActionOut,
    SnapshotStatusOut,
    StorageMigrateIn,
    StorageMigrateOut,
    StorageOut,
    SubagentImportIn,
    SubagentSessionOut,
    SubagentsOut,
    SyncBackupDeleteIn,
    SyncBackupDeleteOut,
    SyncBackupVersionOut,
    SyncConfigOut,
    SyncConfigUpdate,
    SyncRestoreIn,
    SyncRestoreOut,
    SyncRunIn,
    SyncRunOut,
    SyncTestOut,
    TemplateForkIn,
    TemplateOut,
    TemplateUpdateIn,
    ToolCallOut,
    ToolPermissionsOut,
    ToolPermissionsUpdate,
    UserShellIn,
    UserShellOut,
    WebSettingsOut,
    WebSettingsUpdate,
    WorkspaceCommandExpandIn,
    WorkspaceCommandExpansionOut,
    WorkspaceCommandOut,
    WorkspaceExternalIn,
    WorkspaceFileOut,
    WorkspaceOut,
    WorktreeCreateIn,
    WorktreeDeleteIn,
    WorktreeOut,
)
from .security import (
    INSTANCE_HEADER,
    AuthGuard,
    extract_cookie_token,
    is_allowed_origin,
    origin_rejected_error,
)
from .storage_lifecycle import StorageLifecycle
from .storage_migration import StorageMigrationService
from .sync import SyncManager
from .web_tools import WebSettingsService
from .worktrees import WorktreeService

PROTOCOL_VERSION = 1


def _is_loopback_host(host_header: str | None) -> bool:
    if not host_header:
        return True
    host = host_header.strip()
    if host.startswith("["):
        hostname = host[1:].split("]", 1)[0]
    elif ":" in host:
        hostname = host.rsplit(":", 1)[0]
    else:
        hostname = host
    return hostname in {"127.0.0.1", "localhost", "::1"}


def _bearer_token(request: Request) -> str:
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    return value.strip() if scheme.lower() == "bearer" and value else ""


def _bridge_error(exc: BrowserBridgeError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"ok": False, "error": str(exc)},
    )


def _require_auth(request: Request) -> None:
    guard: AuthGuard = request.app.state.auth_guard
    client_key = request.client.host if request.client else "unknown"
    guard.verify(
        client_key=client_key,
        instance_header=request.headers.get(INSTANCE_HEADER),
        authorization=request.headers.get("authorization"),
        cookie_token=extract_cookie_token(request.headers.get("cookie")),
    )


def _provider_service(request: Request) -> ProviderService:
    service: ProviderService = request.app.state.providers
    return service


def _agent_service(request: Request) -> AgentService:
    service: AgentService = request.app.state.agents
    return service


def _agent_runner(request: Request) -> AgentRunner:
    runner: AgentRunner = request.app.state.runner
    return runner


def _agent_io_service(request: Request) -> AgentIOService:
    service: AgentIOService = request.app.state.agent_io
    return service


ProviderServiceDep = Annotated[ProviderService, Depends(_provider_service)]
AgentServiceDep = Annotated[AgentService, Depends(_agent_service)]
AgentRunnerDep = Annotated[AgentRunner, Depends(_agent_runner)]
AgentIOServiceDep = Annotated[AgentIOService, Depends(_agent_io_service)]


def create_app(
    home: Path | None = None,
    storage_root: Path | None = None,
    runtime_host: str | None = None,
    runtime_port: int | None = None,
    browser_bridge_url: str | None = None,
    on_storage_migrated: Callable[[], None] | None = None,
) -> FastAPI:
    home_dir = (home or Path.home()).expanduser()
    paths: StoragePaths = ensure_storage(home_dir, override_root=storage_root)
    identity: InstanceIdentity = load_or_create_instance(home_dir)
    if runtime_port is not None:
        update_runtime_endpoint(home_dir, runtime_host or "127.0.0.1", runtime_port)
    lifecycle = StorageLifecycle(paths, instance_id=identity.instance_id)
    db = lifecycle.open_database()
    cipher = CredentialCipher(identity.token)
    migrate_plaintext_headers(db, cipher, backup=lifecycle.create_backup)
    providers = ProviderService(db, cipher)
    agents = AgentService(db, paths, cipher)
    agents.seed_builtin_templates()
    schedule_service = ScheduleService(db, agents)
    agent_io = AgentIOService(db, paths, agents)
    bridge_host = runtime_host or "127.0.0.1"
    if bridge_host in {"0.0.0.0", "::"}:
        bridge_host = "127.0.0.1"
    bridge_url = browser_bridge_url or f"http://{bridge_host}:{runtime_port or 20001}"
    browser_extensions = BrowserExtensionService(bridge_url)
    browser_bridge_config = BrowserBridgeConfig()
    electron_host = ElectronBrowserHost(paths.tmp, config_home=home_dir)
    web_settings = WebSettingsService(paths, cipher)
    worktrees = WorktreeService(paths, db, agents)
    cleanup = CleanupManager(paths, protected_paths=electron_host.protected_paths)
    runner = AgentRunner(
        db,
        paths,
        agents,
        providers,
        browser_extensions=browser_extensions,
        electron_host=electron_host,
        browser_bridge_config=browser_bridge_config,
        web_settings=web_settings,
        worktrees=worktrees,
    )

    schedule_runner = ScheduleRunner(db, agents, runner, schedule_service)

    def ensure_storage_idle() -> None:
        with db.connection() as conn:
            busy_session = conn.execute(
                "SELECT 1 FROM sessions WHERE status IN ('running', 'waiting_input', 'queued') "
                "LIMIT 1"
            ).fetchone()
            busy_run = conn.execute(
                "SELECT 1 FROM runs WHERE status IN ('queued', 'running') "
                "AND reverted_at IS NULL LIMIT 1"
            ).fetchone()
        if busy_session is not None or busy_run is not None:
            raise ApiError(
                code="storage.agent_busy",
                message="存在运行中或等待审批的会话，请等待任务空闲后再迁移存储目录",
                status_code=409,
            )

    storage_migration = StorageMigrationService(home_dir, paths.root, ensure_storage_idle)
    sync_manager = SyncManager(
        paths,
        cipher,
        lifecycle,
        ensure_storage_idle,
        agents=agents,
        agent_io=agent_io,
        device_id=identity.instance_id,
    )

    def close_storage_handles() -> None:
        runner.close_checkpoint_connection()
        db.close()

    def reopen_storage_handles() -> None:
        db.reopen()
        runner.reopen_checkpoint_connection()

    restore_manager = RestoreManager(
        sync_manager,
        paths,
        cipher,
        lifecycle,
        agents,
        agent_io,
        ensure_storage_idle,
        identity.instance_id,
        on_restart=on_storage_migrated,
        before_swap=close_storage_handles,
        after_swap=reopen_storage_handles,
    )
    auth_guard = AuthGuard(instance_id=identity.instance_id, token=identity.token)
    clipboard_service = LocalClipboard()
    pointer = pointer_path(home_dir)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            cleanup.run()
            cleanup.start()
            schedule_runner.start()
            sync_manager.start()
            yield
        finally:
            sync_manager.stop()
            schedule_runner.stop()
            cleanup.close()
            clipboard_service.close()
            browser_extensions.close()
            electron_host.close()
            runner.close()
            db.close()

    app = FastAPI(title="freestudio runtime", version=__version__, lifespan=lifespan)
    app.state.db = db
    app.state.identity = identity
    app.state.credential_cipher = cipher
    app.state.storage_paths = paths
    app.state.storage_lifecycle = lifecycle
    app.state.providers = providers
    app.state.agents = agents
    app.state.schedule_service = schedule_service
    app.state.schedule_runner = schedule_runner
    app.state.sync_manager = sync_manager
    app.state.restore_manager = restore_manager
    app.state.agent_io = agent_io
    app.state.runner = runner
    app.state.browser_extensions = browser_extensions
    app.state.browser_bridge_config = browser_bridge_config
    app.state.electron_host = electron_host
    app.state.web_settings = web_settings
    app.state.worktrees = worktrees
    app.state.cleanup = cleanup
    app.state.storage_migration = storage_migration
    app.state.clipboard = clipboard_service
    app.state.auth_guard = auth_guard

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.to_payload(),
            headers={INSTANCE_HEADER: identity.instance_id},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        error = ApiError(
            code="validation",
            message="请求参数校验失败",
            status_code=422,
            hint="请检查请求字段格式",
        )
        payload = error.to_payload()
        payload["error"]["details"] = [
            {
                "type": str(item.get("type", "")),
                "loc": [str(part) for part in item.get("loc", ())],
                "msg": str(item.get("msg", "")),
            }
            for item in exc.errors()
        ]
        return JSONResponse(
            status_code=error.status_code,
            content=payload,
            headers={INSTANCE_HEADER: identity.instance_id},
        )

    @app.middleware("http")
    async def auth_headers_and_origin(request: Request, call_next):  # type: ignore[no-untyped-def]
        origin = request.headers.get("origin")
        is_api = request.url.path.startswith("/api/")
        is_bridge = request.url.path.startswith("/browser-bridge/")
        if is_api and not is_allowed_origin(origin):
            error = origin_rejected_error()
            return JSONResponse(
                status_code=error.status_code,
                content=error.to_payload(),
                headers={INSTANCE_HEADER: identity.instance_id},
            )
        is_preflight = request.method == "OPTIONS" and (is_api or is_bridge)
        response: Response = Response(status_code=204) if is_preflight else await call_next(request)
        response.headers[INSTANCE_HEADER] = identity.instance_id
        if is_bridge:
            # The bridge is loopback-only and uses a per-session bearer token.
            # Extension origins are not runtime API origins and need separate CORS handling.
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type"
            response.headers["Access-Control-Max-Age"] = "600"
        elif origin is not None and is_allowed_origin(origin):
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Vary"] = "Origin"
            response.headers["Access-Control-Expose-Headers"] = INSTANCE_HEADER
            if is_preflight:
                response.headers["Access-Control-Allow-Methods"] = (
                    "GET, POST, PUT, PATCH, DELETE, OPTIONS"
                )
                requested_headers = request.headers.get("access-control-request-headers")
                response.headers["Access-Control-Allow-Headers"] = (
                    requested_headers or f"Authorization, Content-Type, {INSTANCE_HEADER}"
                )
                response.headers["Access-Control-Max-Age"] = "600"
        return response

    @app.get("/api/v1/ping")
    def ping() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/browser-bridge/pair")
    def browser_bridge_pair(request: Request, payload: BrowserPairIn) -> Response:
        if not _is_loopback_host(request.headers.get("host")):
            return JSONResponse(status_code=403, content={"ok": False, "error": "forbidden host"})
        service: BrowserExtensionService = request.app.state.browser_extensions
        try:
            result = service.pair(payload.code)
        except BrowserBridgeError as exc:
            return _bridge_error(exc)
        return JSONResponse(content={"ok": True, "result": result})

    @app.post("/browser-bridge/poll")
    def browser_bridge_poll(request: Request, payload: BrowserPollIn) -> Response:
        if not _is_loopback_host(request.headers.get("host")):
            return JSONResponse(status_code=403, content={"ok": False, "error": "forbidden host"})
        service: BrowserExtensionService = request.app.state.browser_extensions
        try:
            result = service.poll(_bearer_token(request), payload.clientId)
        except BrowserBridgeError as exc:
            return _bridge_error(exc)
        return JSONResponse(content={"ok": True, "result": result})

    @app.post("/browser-bridge/result")
    def browser_bridge_result(request: Request, payload: BrowserResultIn) -> Response:
        if not _is_loopback_host(request.headers.get("host")):
            return JSONResponse(status_code=403, content={"ok": False, "error": "forbidden host"})
        service: BrowserExtensionService = request.app.state.browser_extensions
        try:
            result = service.result(
                _bearer_token(request),
                payload.id,
                payload.ok,
                payload.result,
                payload.error,
                payload.sessionId,
            )
        except BrowserBridgeError as exc:
            return _bridge_error(exc)
        return JSONResponse(content={"ok": True, "result": result})

    @app.get("/api/v1/health", response_model=HealthOut, dependencies=[Depends(_require_auth)])
    def health() -> HealthOut:
        return HealthOut(
            version=f"{__version__} (freechain {LOCKED_FREECHAIN_VERSION})",
            protocolVersion=PROTOCOL_VERSION,
            instanceId=identity.instance_id,
        )

    @app.get("/api/v1/storage", response_model=StorageOut, dependencies=[Depends(_require_auth)])
    def storage() -> StorageOut:
        return StorageOut(
            storageDir=str(paths.root),
            pointerFile=str(pointer),
            schemaVersion=db.schema_version(),
        )

    @app.get(
        "/api/v1/credentials/status",
        response_model=CredentialAuditOut,
        dependencies=[Depends(_require_auth)],
    )
    def credential_status(request: Request) -> dict[str, Any]:
        return audit_credentials(
            request.app.state.db,
            request.app.state.storage_paths,
            request.app.state.credential_cipher,
        )

    @app.get(
        "/api/v1/storage/cleanup",
        response_model=CleanupConfigOut,
        dependencies=[Depends(_require_auth)],
    )
    def cleanup_config(request: Request) -> dict[str, Any]:
        return request.app.state.cleanup.config.to_mapping()

    @app.patch(
        "/api/v1/storage/cleanup",
        response_model=CleanupConfigOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_cleanup_config(request: Request, payload: CleanupConfigUpdateIn) -> dict[str, Any]:
        try:
            config = request.app.state.cleanup.update(payload.model_dump(exclude_unset=True))
        except StorageConfigError as exc:
            raise ApiError(
                code="storage.cleanup_config_invalid", message=str(exc), status_code=422
            ) from exc
        return config.to_mapping()

    @app.post(
        "/api/v1/storage/cleanup/run",
        response_model=CleanupRunOut,
        dependencies=[Depends(_require_auth)],
    )
    def run_cleanup(request: Request, payload: CleanupRunIn) -> dict[str, int]:
        if not payload.confirmed:
            raise ApiError(
                code="storage.cleanup_confirmation_required",
                message="手动清理会删除过期缓存、临时文件和轮转日志，需要显式确认",
                status_code=409,
                hint="请在界面确认后重试；自动启动清理不受此手动确认限制。",
            )
        return request.app.state.cleanup.run(force=True)

    @app.get(
        "/api/v1/storage/cleanup/audit",
        response_model=CleanupAuditOut,
        dependencies=[Depends(_require_auth)],
    )
    def audit_cleanup_logs(request: Request) -> dict[str, Any]:
        return request.app.state.cleanup.audit_logs()

    @app.post(
        "/api/v1/storage/migrate",
        response_model=StorageMigrateOut,
        dependencies=[Depends(_require_auth)],
    )
    def migrate_storage(request: Request, payload: StorageMigrateIn) -> dict[str, Any]:
        service: StorageMigrationService = request.app.state.storage_migration
        result = service.migrate(payload.path, payload.nonempty)
        result["autoRestart"] = on_storage_migrated is not None
        if on_storage_migrated is not None:
            try:
                on_storage_migrated()
            except Exception as exc:
                result["autoRestart"] = False
                error_type = type(exc).__name__
                result["warning"] = f"存储目录已迁移，但自动重启请求失败：{error_type}: {exc}"
        return result

    @app.get(
        "/api/v1/providers",
        response_model=list[ProviderOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_providers(provider_service: ProviderServiceDep) -> list[ProviderOut]:
        return provider_service.list_providers()

    @app.post(
        "/api/v1/providers",
        response_model=ProviderOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def create_provider(
        payload: ProviderCreate,
        provider_service: ProviderServiceDep,
    ) -> ProviderOut:
        return provider_service.create_provider(payload)

    @app.get(
        "/api/v1/providers/{provider_id}",
        response_model=ProviderOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_provider(
        provider_id: str,
        provider_service: ProviderServiceDep,
    ) -> ProviderOut:
        return provider_service.get_provider(provider_id)

    @app.patch(
        "/api/v1/providers/{provider_id}",
        response_model=ProviderOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_provider(
        provider_id: str,
        payload: ProviderUpdate,
        provider_service: ProviderServiceDep,
        agent_service: AgentServiceDep,
    ) -> ProviderOut:
        updated = provider_service.update_provider(provider_id, payload)
        if payload.enabled is False:
            for model in provider_service.list_models(provider_id):
                agent_service.clear_default_model(model.id)
        return updated

    @app.delete(
        "/api/v1/providers/{provider_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_require_auth)],
    )
    def delete_provider(
        provider_id: str,
        provider_service: ProviderServiceDep,
        agent_service: AgentServiceDep,
    ) -> Response:
        model_ids = [model.id for model in provider_service.list_models(provider_id)]
        provider_service.delete_provider(provider_id)
        for model_pk in model_ids:
            agent_service.clear_default_model(model_pk)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/api/v1/providers/{provider_id}/test",
        response_model=ProviderTestOut,
        dependencies=[Depends(_require_auth)],
    )
    def test_provider(
        provider_id: str,
        provider_service: ProviderServiceDep,
    ) -> ProviderTestOut:
        return provider_service.test_provider(provider_id)

    @app.post(
        "/api/v1/providers/{provider_id}/models/discover",
        response_model=list[ModelOut],
        dependencies=[Depends(_require_auth)],
    )
    def discover_models(
        provider_id: str,
        provider_service: ProviderServiceDep,
    ) -> list[ModelOut]:
        return provider_service.discover_models(provider_id)

    @app.get(
        "/api/v1/providers/{provider_id}/models",
        response_model=list[ModelOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_provider_models(
        provider_id: str,
        provider_service: ProviderServiceDep,
    ) -> list[ModelOut]:
        provider_service.get_provider_row(provider_id)
        return provider_service.list_models(provider_id)

    @app.post(
        "/api/v1/providers/{provider_id}/models",
        response_model=ModelOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def create_model(
        provider_id: str,
        payload: ModelCreate,
        provider_service: ProviderServiceDep,
    ) -> ModelOut:
        if payload.provider_id != provider_id:
            raise ApiError(
                code="validation",
                message="请求体 provider_id 与路径不一致",
                status_code=422,
            )
        return provider_service.create_model(payload)

    @app.get(
        "/api/v1/models",
        response_model=list[ModelOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_models(
        provider_service: ProviderServiceDep,
        provider_id: str | None = None,
    ) -> list[ModelOut]:
        return provider_service.list_models(provider_id)

    @app.get(
        "/api/v1/models/{model_pk}",
        response_model=ModelOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_model(
        model_pk: str,
        provider_service: ProviderServiceDep,
    ) -> ModelOut:
        return provider_service.get_model(model_pk)

    @app.patch(
        "/api/v1/models/{model_pk}",
        response_model=ModelOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_model(
        model_pk: str,
        payload: ModelUpdate,
        provider_service: ProviderServiceDep,
        agent_service: AgentServiceDep,
    ) -> ModelOut:
        updated = provider_service.update_model(model_pk, payload)
        if payload.enabled is False:
            agent_service.clear_default_model(model_pk)
        return updated

    @app.delete(
        "/api/v1/models/{model_pk}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_require_auth)],
    )
    def delete_model(
        model_pk: str,
        provider_service: ProviderServiceDep,
        agent_service: AgentServiceDep,
    ) -> Response:
        provider_service.delete_model(model_pk)
        agent_service.clear_default_model(model_pk)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/api/v1/models/{model_pk}/test",
        response_model=ModelTestOut,
        dependencies=[Depends(_require_auth)],
    )
    def test_model(
        model_pk: str,
        provider_service: ProviderServiceDep,
    ) -> ModelTestOut:
        return provider_service.test_model(model_pk)

    @app.get(
        "/api/v1/models/{model_pk}/reasoning-efforts",
        response_model=ReasoningEffortsOut,
        dependencies=[Depends(_require_auth)],
    )
    def reasoning_efforts(
        model_pk: str,
        provider_service: ProviderServiceDep,
    ) -> ReasoningEffortsOut:
        return provider_service.reasoning_efforts(model_pk)

    @app.get(
        "/api/v1/templates",
        response_model=list[TemplateOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_templates(agent_service: AgentServiceDep) -> list[TemplateOut]:
        return agent_service.list_templates()

    @app.post(
        "/api/v1/templates/{template_id}/fork",
        response_model=TemplateOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def fork_template(
        template_id: str,
        payload: TemplateForkIn,
        agent_service: AgentServiceDep,
    ) -> TemplateOut:
        return agent_service.fork_template(template_id, payload)

    @app.patch(
        "/api/v1/templates/{template_id}",
        response_model=TemplateOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_template(
        template_id: str,
        payload: TemplateUpdateIn,
        agent_service: AgentServiceDep,
    ) -> TemplateOut:
        return agent_service.update_template(template_id, payload)

    @app.delete(
        "/api/v1/templates/{template_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_require_auth)],
    )
    def delete_template(template_id: str, agent_service: AgentServiceDep) -> Response:
        agent_service.delete_template(template_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/api/v1/agents",
        response_model=AgentOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def create_agent(payload: AgentCreate, agent_service: AgentServiceDep) -> AgentOut:
        return agent_service.create_agent(payload)

    @app.get(
        "/api/v1/agents",
        response_model=list[AgentOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_agents(agent_service: AgentServiceDep) -> list[AgentOut]:
        return agent_service.list_agents()

    @app.get(
        "/api/v1/agents/{agent_id}",
        response_model=AgentOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_agent(agent_id: str, agent_service: AgentServiceDep) -> AgentOut:
        return agent_service.get_agent(agent_id)

    @app.post(
        "/api/v1/agents/{agent_id}/export",
        response_model=AgentExportOut,
        dependencies=[Depends(_require_auth)],
    )
    def export_agent(
        agent_id: str,
        agent_io: AgentIOServiceDep,
    ) -> AgentExportOut:
        return agent_io.export_agent(agent_id)

    @app.post(
        "/api/v1/agents/import/check",
        response_model=AgentImportCheckOut,
        dependencies=[Depends(_require_auth)],
    )
    def check_agent_import(
        payload: AgentImportIn,
        agent_io: AgentIOServiceDep,
    ) -> AgentImportCheckOut:
        return agent_io.check_agent_package(payload)

    @app.post(
        "/api/v1/agents/import",
        response_model=AgentImportOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def import_agent(
        payload: AgentImportIn,
        agent_io: AgentIOServiceDep,
    ) -> AgentImportOut:
        return agent_io.import_agent(payload)

    @app.post(
        "/api/v1/agents/{agent_id}/clone",
        response_model=AgentOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def clone_agent(
        agent_id: str,
        payload: AgentCloneIn,
        agent_service: AgentServiceDep,
    ) -> AgentOut:
        return agent_service.clone_agent(agent_id, payload)

    @app.get(
        "/api/v1/agents/{agent_id}/config",
        response_model=AgentDetailOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_agent_detail(agent_id: str, agent_service: AgentServiceDep) -> AgentDetailOut:
        return agent_service.get_agent_detail(agent_id)

    @app.patch(
        "/api/v1/agents/{agent_id}",
        response_model=AgentDetailOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_agent(
        agent_id: str,
        payload: AgentUpdate,
        agent_service: AgentServiceDep,
    ) -> AgentDetailOut:
        return agent_service.update_agent(agent_id, payload)

    @app.post(
        "/api/v1/agents/{agent_id}/reset-template",
        response_model=AgentDetailOut,
        dependencies=[Depends(_require_auth)],
    )
    def reset_agent_template(agent_id: str, agent_service: AgentServiceDep) -> AgentDetailOut:
        return agent_service.reset_agent_template(agent_id)

    @app.get(
        "/api/v1/agents/{agent_id}/skills",
        response_model=SkillsOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_agent_skills(agent_id: str, agent_service: AgentServiceDep) -> SkillsOut:
        return agent_service.get_agent_skills(agent_id)

    @app.put(
        "/api/v1/agents/{agent_id}/skills",
        response_model=SkillsOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_agent_skills(
        agent_id: str,
        payload: SkillsUpdateIn,
        agent_service: AgentServiceDep,
    ) -> SkillsOut:
        return agent_service.update_agent_skills(agent_id, payload)

    @app.post(
        "/api/v1/agents/{agent_id}/skills",
        response_model=SkillsOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def upsert_agent_skill(
        agent_id: str,
        payload: SkillUpsertIn,
        agent_service: AgentServiceDep,
    ) -> SkillsOut:
        return agent_service.upsert_agent_skill(agent_id, payload)

    @app.delete(
        "/api/v1/agents/{agent_id}/skills/{skill_name}",
        response_model=SkillsOut,
        dependencies=[Depends(_require_auth)],
    )
    def delete_agent_skill(
        agent_id: str,
        skill_name: str,
        agent_service: AgentServiceDep,
    ) -> SkillsOut:
        return agent_service.delete_agent_skill(agent_id, skill_name)

    @app.get(
        "/api/v1/agents/{agent_id}/tools",
        response_model=AgentToolsOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_agent_tools(agent_id: str, agent_service: AgentServiceDep) -> AgentToolsOut:
        return agent_service.get_agent_tools(agent_id)

    @app.post(
        "/api/v1/agents/{agent_id}/tools/files",
        response_model=AgentToolsOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def upsert_agent_tool_file(
        agent_id: str,
        payload: CustomToolFileIn,
        agent_service: AgentServiceDep,
    ) -> AgentToolsOut:
        return agent_service.upsert_agent_tool_file(agent_id, payload)

    @app.delete(
        "/api/v1/agents/{agent_id}/tools/files/{file_name}",
        response_model=AgentToolsOut,
        dependencies=[Depends(_require_auth)],
    )
    def delete_agent_tool_file(
        agent_id: str,
        file_name: str,
        agent_service: AgentServiceDep,
    ) -> AgentToolsOut:
        return agent_service.delete_agent_tool_file(agent_id, file_name)

    @app.put(
        "/api/v1/agents/{agent_id}/tools/trust",
        response_model=AgentToolsOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_agent_tool_trust(
        agent_id: str,
        payload: CustomToolTrustIn,
        agent_service: AgentServiceDep,
    ) -> AgentToolsOut:
        return agent_service.update_agent_tool_trust(agent_id, payload)

    @app.get(
        "/api/v1/agents/{agent_id}/mcp",
        response_model=McpConfigOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_agent_mcp(agent_id: str, agent_service: AgentServiceDep) -> McpConfigOut:
        return agent_service.get_agent_mcp(agent_id)

    @app.put(
        "/api/v1/agents/{agent_id}/mcp",
        response_model=McpConfigOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_agent_mcp(
        agent_id: str,
        payload: McpConfigUpdateIn,
        agent_service: AgentServiceDep,
    ) -> McpConfigOut:
        return agent_service.update_agent_mcp(agent_id, payload)

    @app.get(
        "/api/v1/agents/{agent_id}/mcp/status",
        response_model=list[McpServerStatusOut],
        dependencies=[Depends(_require_auth)],
    )
    def get_agent_mcp_statuses(
        agent_id: str, agent_service: AgentServiceDep
    ) -> list[McpServerStatusOut]:
        return agent_service.get_agent_mcp_statuses(agent_id)

    @app.patch(
        "/api/v1/agents/{agent_id}/mcp/{server_name}",
        response_model=McpConfigOut,
        dependencies=[Depends(_require_auth)],
    )
    def set_agent_mcp_enabled(
        agent_id: str,
        server_name: str,
        payload: McpServerToggleIn,
        agent_service: AgentServiceDep,
    ) -> McpConfigOut:
        return agent_service.set_agent_mcp_enabled(agent_id, server_name, payload)

    @app.post(
        "/api/v1/agents/{agent_id}/mcp/{server_name}/test",
        response_model=McpTestOut,
        dependencies=[Depends(_require_auth)],
    )
    def test_agent_mcp(
        agent_id: str,
        server_name: str,
        agent_service: AgentServiceDep,
    ) -> McpTestOut:
        return agent_service.test_agent_mcp(agent_id, server_name)

    @app.get(
        "/api/v1/agents/{agent_id}/workspace",
        response_model=WorkspaceOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_agent_workspace(agent_id: str, agent_service: AgentServiceDep) -> WorkspaceOut:
        return agent_service.get_workspace(agent_id)

    @app.post(
        "/api/v1/agents/{agent_id}/workspace/external",
        response_model=WorkspaceOut,
        dependencies=[Depends(_require_auth)],
    )
    def set_agent_external_workspace(
        agent_id: str,
        payload: WorkspaceExternalIn,
        agent_service: AgentServiceDep,
    ) -> WorkspaceOut:
        return agent_service.set_external_workspace(agent_id, payload.path)

    @app.post(
        "/api/v1/agents/{agent_id}/workspace/reset",
        response_model=WorkspaceOut,
        dependencies=[Depends(_require_auth)],
    )
    def reset_agent_workspace(agent_id: str, agent_service: AgentServiceDep) -> WorkspaceOut:
        return agent_service.reset_workspace(agent_id)

    @app.post(
        "/api/v1/clipboard",
        response_model=ClipboardWriteOut,
        dependencies=[Depends(_require_auth)],
    )
    def write_local_clipboard(payload: ClipboardWriteIn, request: Request) -> ClipboardWriteOut:
        client_host = request.client.host if request.client else ""
        if client_host not in {"127.0.0.1", "::1", "localhost"}:
            raise ApiError(
                code="forbidden",
                message="仅允许本机回环连接写入系统剪贴板",
                status_code=403,
            )
        clipboard: LocalClipboard = request.app.state.clipboard
        if not clipboard.write_text(payload.text):
            raise ApiError(
                code="clipboard.unavailable",
                message="当前环境无法写入系统剪贴板",
                status_code=503,
            )
        return ClipboardWriteOut()

    @app.get(
        "/api/v1/fs/directories",
        response_model=DirectoryListingOut,
        dependencies=[Depends(_require_auth)],
    )
    def list_directories(
        agent_service: AgentServiceDep,
        path: Annotated[str | None, Query()] = None,
    ) -> DirectoryListingOut:
        return agent_service.list_directories(path)

    @app.get(
        "/api/v1/agents/{agent_id}/tool-permissions",
        response_model=ToolPermissionsOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_tool_permissions(agent_id: str, agent_service: AgentServiceDep) -> ToolPermissionsOut:
        return agent_service.get_tool_permissions(agent_id)

    @app.put(
        "/api/v1/agents/{agent_id}/tool-permissions",
        response_model=ToolPermissionsOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_tool_permissions(
        agent_id: str,
        payload: ToolPermissionsUpdate,
        agent_service: AgentServiceDep,
    ) -> ToolPermissionsOut:
        return agent_service.update_tool_permissions(agent_id, payload)

    @app.delete(
        "/api/v1/agents/{agent_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_require_auth)],
    )
    def delete_agent(agent_id: str, agent_service: AgentServiceDep) -> Response:
        agent_service.delete_agent(agent_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get(
        "/api/v1/schedules",
        response_model=list[ScheduleOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_schedules(
        request: Request, agent_id: Annotated[str | None, Query()] = None
    ) -> list[ScheduleOut]:
        return request.app.state.schedule_service.list(agent_id)

    @app.post(
        "/api/v1/schedules",
        response_model=ScheduleOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def create_schedule(request: Request, payload: ScheduleCreate) -> ScheduleOut:
        return request.app.state.schedule_service.create(payload)

    @app.post(
        "/api/v1/schedules/preview",
        response_model=SchedulePreviewOut,
        dependencies=[Depends(_require_auth)],
    )
    def preview_schedule(request: Request, payload: SchedulePreviewIn) -> SchedulePreviewOut:
        return SchedulePreviewOut(
            next_run_at=request.app.state.schedule_service.preview(payload.cron, payload.timezone)
        )

    @app.get(
        "/api/v1/schedules/{schedule_id}",
        response_model=ScheduleOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_schedule(request: Request, schedule_id: str) -> ScheduleOut:
        return request.app.state.schedule_service.get(schedule_id)

    @app.patch(
        "/api/v1/schedules/{schedule_id}",
        response_model=ScheduleOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_schedule(
        request: Request, schedule_id: str, payload: ScheduleUpdateIn
    ) -> ScheduleOut:
        return request.app.state.schedule_service.update(schedule_id, payload)

    @app.delete(
        "/api/v1/schedules/{schedule_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_require_auth)],
    )
    def delete_schedule(request: Request, schedule_id: str, payload: ScheduleDeleteIn) -> Response:
        request.app.state.schedule_service.delete(schedule_id, payload)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.post(
        "/api/v1/schedules/{schedule_id}/missed",
        response_model=ScheduleOut,
        dependencies=[Depends(_require_auth)],
    )
    def resolve_schedule_missed(
        request: Request, schedule_id: str, payload: ScheduleMissedAction
    ) -> ScheduleOut:
        return request.app.state.schedule_runner.resolve_missed(schedule_id, payload.action)

    @app.get(
        "/api/v1/sync",
        response_model=SyncConfigOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_sync(request: Request) -> dict[str, Any]:
        return request.app.state.sync_manager.public()

    @app.put(
        "/api/v1/sync",
        response_model=SyncConfigOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_sync(request: Request, payload: SyncConfigUpdate) -> dict[str, Any]:
        return request.app.state.sync_manager.update(payload.model_dump(exclude_unset=True))

    @app.post(
        "/api/v1/sync/test",
        response_model=SyncTestOut,
        dependencies=[Depends(_require_auth)],
    )
    def test_sync(request: Request) -> dict[str, Any]:
        return request.app.state.sync_manager.test_connection()

    @app.get(
        "/api/v1/sync/backups",
        response_model=list[SyncBackupVersionOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_sync_backups(request: Request) -> list[dict[str, Any]]:
        return request.app.state.restore_manager.list_backups()

    @app.delete(
        "/api/v1/sync/backups/{name}",
        response_model=SyncBackupDeleteOut,
        dependencies=[Depends(_require_auth)],
    )
    def delete_sync_backup(
        request: Request, name: str, payload: SyncBackupDeleteIn
    ) -> dict[str, Any]:
        return request.app.state.sync_manager.delete_backup(name, payload.confirmed)

    @app.post(
        "/api/v1/sync/restore",
        response_model=SyncRestoreOut,
        dependencies=[Depends(_require_auth)],
    )
    def restore_sync(request: Request, payload: SyncRestoreIn) -> dict[str, Any]:
        return request.app.state.restore_manager.restore(payload.name, payload.confirmed)

    @app.post(
        "/api/v1/sync/clear-errors",
        response_model=SyncConfigOut,
        dependencies=[Depends(_require_auth)],
    )
    def clear_sync_errors(request: Request) -> dict[str, Any]:
        return request.app.state.sync_manager.clear_errors()

    @app.post(
        "/api/v1/sync/run",
        response_model=SyncRunOut,
        dependencies=[Depends(_require_auth)],
    )
    def run_sync(request: Request, payload: SyncRunIn) -> dict[str, Any]:
        return request.app.state.sync_manager.run_module(
            payload.module, confirmed=payload.confirmed
        )

    @app.get(
        "/api/v1/agents/{agent_id}/sessions",
        response_model=list[SessionOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_sessions(agent_id: str, agent_service: AgentServiceDep) -> list[SessionOut]:
        return agent_service.list_sessions(agent_id)

    @app.post(
        "/api/v1/agents/{agent_id}/sessions",
        response_model=SessionOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(_require_auth)],
    )
    def create_session(
        agent_id: str, payload: SessionCreate, agent_service: AgentServiceDep
    ) -> SessionOut:
        return agent_service.create_session(agent_id, payload)

    @app.get(
        "/api/v1/sessions/{session_id}",
        response_model=SessionOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_session(session_id: str, agent_service: AgentServiceDep) -> SessionOut:
        return agent_service.get_session(session_id)

    @app.put(
        "/api/v1/browser/bridge",
        response_model=BrowserBridgeOut,
        dependencies=[Depends(_require_auth)],
    )
    def register_browser_bridge(
        payload: BrowserBridgeUpdate,
        request: Request,
    ) -> dict[str, str]:
        config: BrowserBridgeConfig = request.app.state.browser_bridge_config
        config.update(payload.url, payload.token)
        logger = logging.getLogger("freestudio.runtime.app")
        logger.info("desktop browser bridge registered on %s", payload.url)
        return {"url": payload.url, "status": "ok"}

    @app.post(
        "/api/v1/sessions/{session_id}/browser/ensure",
        response_model=BrowserEnsureOut,
        dependencies=[Depends(_require_auth)],
    )
    def ensure_browser(
        session_id: str,
        agent_service: AgentServiceDep,
        request: Request,
    ) -> dict[str, str]:
        agent_service.get_session_row(session_id)
        extensions: BrowserExtensionService = request.app.state.browser_extensions
        paired = extensions.is_paired(session_id)
        if not paired:
            host: ElectronBrowserHost = request.app.state.electron_host
            bridge: BrowserBridgeConfig = request.app.state.browser_bridge_config
            try:
                if bridge.configured():
                    try:
                        bridge.call("ensure", {}, session_id=session_id)
                    except BrowserBridgeConnectionError as bridge_exc:
                        try:
                            host.ensure_started()
                            host.call("ensure", {}, session_id=session_id)
                        except ToolException as host_exc:
                            raise ToolException(
                                f"浏览器桥接不可用（{bridge_exc}），"
                                f"且 Electron 浏览器宿主启动失败：{host_exc}"
                            ) from host_exc
                else:
                    host.ensure_started()
                    host.call("ensure", {}, session_id=session_id)
            except ToolException as exc:
                raise ApiError(
                    code="browser.host_unavailable",
                    message=str(exc),
                    status_code=503,
                ) from exc
        return {
            "sessionId": session_id,
            "browserInstanceId": extensions.browser_instance_id(session_id),
            "status": "extension" if paired else "electron",
        }

    @app.get(
        "/api/v1/sessions/{session_id}/browser/pairing",
        response_model=BrowserPairingOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_browser_pairing(
        session_id: str,
        request: Request,
        agent_service: AgentServiceDep,
    ) -> dict[str, str]:
        agent_service.get_session_row(session_id)
        service: BrowserExtensionService = request.app.state.browser_extensions
        return service.pairing_info(session_id)

    @app.get(
        "/api/v1/sessions/{session_id}/children",
        response_model=list[SubagentSessionOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_child_sessions(
        session_id: str, agent_service: AgentServiceDep
    ) -> list[SubagentSessionOut]:
        return agent_service.list_child_sessions(session_id)

    @app.get(
        "/api/v1/sessions/{session_id}/event-cursor",
        response_model=EventCursorOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_session_event_cursor(session_id: str, agent_service: AgentServiceDep) -> EventCursorOut:
        agent_service.get_session_row(session_id)
        with db.connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(rowid), 0) AS cursor FROM events WHERE session_id=?",
                (session_id,),
            ).fetchone()
        return EventCursorOut(cursor=int(row["cursor"]) if row is not None else 0)

    @app.get(
        "/api/v1/sessions/{session_id}/events",
        response_model=list[RuntimeEventOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_session_events(
        session_id: str, agent_service: AgentServiceDep
    ) -> list[dict[str, Any]]:
        agent_service.get_session_row(session_id)
        with db.connection() as conn:
            rows = conn.execute(
                "SELECT rowid, * FROM events WHERE session_id=? ORDER BY rowid DESC LIMIT 200",
                (session_id,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "seq": int(row["seq"] or 0),
                "sessionId": row["session_id"],
                "runId": row["run_id"],
                "type": row["type"],
                "ts": row["created_at"],
                "payload": json.loads(row["payload_json"]),
                "protocolVersion": PROTOCOL_VERSION,
            }
            for row in reversed(rows)
        ]

    @app.patch(
        "/api/v1/sessions/{session_id}",
        response_model=SessionOut,
        dependencies=[Depends(_require_auth)],
    )
    def rename_session(
        session_id: str, payload: SessionUpdate, agent_service: AgentServiceDep
    ) -> SessionOut:
        return agent_service.rename_session(session_id, payload.title)

    @app.delete(
        "/api/v1/sessions/{session_id}",
        status_code=status.HTTP_204_NO_CONTENT,
        dependencies=[Depends(_require_auth)],
    )
    def delete_session(session_id: str, agent_service: AgentServiceDep) -> Response:
        agent_service.delete_session(session_id)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get(
        "/api/v1/sessions/{session_id}/model",
        response_model=SessionModelInfoOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_session_model(session_id: str, agent_service: AgentServiceDep) -> SessionModelInfoOut:
        return agent_service.get_session_model_info(session_id)

    @app.patch(
        "/api/v1/sessions/{session_id}/model",
        response_model=SessionOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_session_model(
        session_id: str,
        payload: SessionModelUpdateIn,
        agent_service: AgentServiceDep,
    ) -> SessionOut:
        return agent_service.set_session_model(session_id, payload.model_pk)

    @app.get(
        "/api/v1/sessions/{session_id}/messages",
        response_model=list[MessageOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_messages(session_id: str, agent_service: AgentServiceDep) -> list[MessageOut]:
        agent_service.get_session_row(session_id)
        with db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE session_id=? AND reverted_at IS NULL ORDER BY seq",
                (session_id,),
            ).fetchall()
        return [
            MessageOut(
                id=row["id"],
                session_id=row["session_id"],
                run_id=row["run_id"],
                role=row["role"],
                content=json.loads(row["content_json"]),
                status=row["status"],
                created_at=row["created_at"],
                seq=int(row["seq"]),
            )
            for row in rows
        ]

    @app.get(
        "/api/v1/sessions/{session_id}/tool-calls",
        response_model=list[ToolCallOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_tool_calls(
        session_id: str,
        runner: AgentRunnerDep,
    ) -> list[ToolCallOut]:
        return runner.list_tool_calls(session_id)

    @app.post(
        "/api/v1/sessions/{session_id}/prompt",
        response_model=PromptOut,
        dependencies=[Depends(_require_auth)],
    )
    def prompt(session_id: str, payload: PromptIn, runner: AgentRunnerDep) -> PromptOut:
        return runner.run_prompt(
            session_id,
            payload.content,
            payload.images,
            delivery=payload.delivery,
            confirm_remote=payload.confirm_remote,
        )

    @app.post(
        "/api/v1/sessions/{session_id}/interrupt",
        response_model=SessionInterruptOut,
        dependencies=[Depends(_require_auth)],
    )
    def interrupt_session(session_id: str, runner: AgentRunnerDep) -> SessionInterruptOut:
        return runner.request_cancel(session_id)

    @app.get(
        "/api/v1/sessions/{session_id}/context",
        response_model=ContextUsageOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_session_context(session_id: str, runner: AgentRunnerDep) -> ContextUsageOut:
        return runner.get_context_usage(session_id)

    @app.post(
        "/api/v1/sessions/{session_id}/compact",
        response_model=ContextCompactOut,
        dependencies=[Depends(_require_auth)],
    )
    def compact_session(
        session_id: str,
        payload: ContextCompactIn,
        runner: AgentRunnerDep,
    ) -> ContextCompactOut:
        return runner.compact_session(session_id, confirm=payload.confirm)

    @app.get(
        "/api/v1/sessions/{session_id}/revert",
        response_model=SessionRevertOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_session_revert(session_id: str, runner: AgentRunnerDep) -> SessionRevertOut:
        return runner.get_session_revert(session_id)

    @app.post(
        "/api/v1/sessions/{session_id}/revert/stage",
        response_model=SessionRevertOut,
        dependencies=[Depends(_require_auth)],
    )
    def stage_session_revert(
        session_id: str,
        payload: SessionRevertStageIn,
        runner: AgentRunnerDep,
    ) -> SessionRevertOut:
        return runner.stage_revert(session_id, payload.message_id)

    @app.post(
        "/api/v1/sessions/{session_id}/revert/clear",
        response_model=SessionRevertOut,
        dependencies=[Depends(_require_auth)],
    )
    def clear_session_revert(session_id: str, runner: AgentRunnerDep) -> SessionRevertOut:
        return runner.clear_staged_revert(session_id)

    @app.post(
        "/api/v1/sessions/{session_id}/revert/commit",
        response_model=SessionRevertOut,
        dependencies=[Depends(_require_auth)],
    )
    def commit_session_revert(session_id: str, runner: AgentRunnerDep) -> SessionRevertOut:
        return runner.commit_staged_revert(session_id)

    @app.get(
        "/api/v1/sessions/{session_id}/interactions",
        response_model=list[InteractionOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_interactions(
        session_id: str,
        runner_service: AgentRunnerDep,
        status_filter: Annotated[str | None, Query(alias="status")] = None,
    ) -> list[InteractionOut]:
        return runner_service.list_interactions(session_id, status=status_filter)

    @app.post(
        "/api/v1/interactions/{interaction_id}/reply",
        response_model=PromptOut,
        dependencies=[Depends(_require_auth)],
    )
    def reply_interaction(
        interaction_id: str,
        payload: InteractionReplyIn,
        runner_service: AgentRunnerDep,
    ) -> PromptOut:
        return runner_service.resume_interaction(interaction_id, payload)

    @app.get(
        "/api/v1/events/cursor",
        response_model=EventCursorOut,
        dependencies=[Depends(_require_auth)],
    )
    def global_event_cursor() -> dict[str, int]:
        with db.connection() as conn:
            row = conn.execute("SELECT COALESCE(MAX(rowid), 0) AS cursor FROM events").fetchone()
        return {"cursor": int(row["cursor"]) if row is not None else 0}

    @app.get("/api/v1/events", dependencies=[Depends(_require_auth)])
    async def events(
        request: Request,
        session_id: str | None = None,
        after: int = 0,
    ) -> StreamingResponse:
        last_event_id = request.headers.get("last-event-id")
        cursor = after
        if last_event_id and last_event_id.isdigit():
            cursor = int(last_event_id)

        async def stream() -> AsyncIterator[str]:
            nonlocal cursor
            last_keepalive = time.monotonic()
            while True:
                if await request.is_disconnected():
                    break
                with db.connection() as conn:
                    if session_id:
                        rows = conn.execute(
                            "SELECT rowid, * FROM events WHERE session_id=? AND rowid>? "
                            "ORDER BY rowid LIMIT 100",
                            (session_id, cursor),
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            "SELECT rowid, * FROM events WHERE rowid>? ORDER BY rowid LIMIT 100",
                            (cursor,),
                        ).fetchall()
                if rows:
                    last_keepalive = time.monotonic()
                    for row in rows:
                        cursor = int(row["rowid"])
                        event = {
                            "id": row["id"],
                            "seq": int(row["seq"]),
                            "sessionId": row["session_id"],
                            "runId": row["run_id"],
                            "type": row["type"],
                            "ts": row["created_at"],
                            "payload": json.loads(row["payload_json"]),
                            "protocolVersion": PROTOCOL_VERSION,
                        }
                        yield (
                            f"id: {cursor}\n"
                            f"event: {row['type']}\n"
                            f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                        )
                elif time.monotonic() - last_keepalive >= 10:
                    last_keepalive = time.monotonic()
                    yield ": ping\n\n"
                await asyncio.sleep(0.1)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )

    # -- P1 web search / instructions / input helpers / snapshots / worktrees --

    @app.get(
        "/api/v1/web",
        response_model=WebSettingsOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_web_settings(request: Request) -> dict[str, Any]:
        return request.app.state.web_settings.public()

    @app.put(
        "/api/v1/web",
        response_model=WebSettingsOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_web_settings(request: Request, payload: WebSettingsUpdate) -> dict[str, Any]:
        try:
            return request.app.state.web_settings.update(payload.model_dump(exclude_unset=True))
        except ValueError as exc:
            raise ApiError(code="validation", message=str(exc), status_code=422) from exc

    @app.get(
        "/api/v1/instructions/global",
        response_model=InstructionOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_global_instructions(request: Request) -> InstructionOut:
        path = global_instructions_path(request.app.state.storage_paths)
        try:
            content = path.read_text(encoding="utf-8") if path.is_file() else ""
        except OSError:
            content = ""
        return InstructionOut(path=str(path), content=content)

    @app.put(
        "/api/v1/instructions/global",
        response_model=InstructionOut,
        dependencies=[Depends(_require_auth)],
    )
    def update_global_instructions(
        request: Request, payload: InstructionUpdateIn
    ) -> InstructionOut:
        path = global_instructions_path(request.app.state.storage_paths)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload.content, encoding="utf-8")
        return InstructionOut(path=str(path), content=payload.content)

    @app.get(
        "/api/v1/sessions/{session_id}/files",
        response_model=list[WorkspaceFileOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_session_files(
        session_id: str,
        runner_service: AgentRunnerDep,
        query: Annotated[str, Query(max_length=256)] = "",
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> list[dict[str, str]]:
        return runner_service.list_workspace_files(session_id, query=query, limit=limit)

    @app.get(
        "/api/v1/sessions/{session_id}/commands",
        response_model=list[WorkspaceCommandOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_session_commands(
        session_id: str,
        runner_service: AgentRunnerDep,
    ) -> list[dict[str, str]]:
        return runner_service.list_workspace_commands(session_id)

    @app.post(
        "/api/v1/sessions/{session_id}/commands/expand",
        response_model=WorkspaceCommandExpansionOut,
        dependencies=[Depends(_require_auth)],
    )
    def expand_session_command(
        session_id: str,
        payload: WorkspaceCommandExpandIn,
        runner_service: AgentRunnerDep,
    ) -> dict[str, str]:
        return runner_service.expand_workspace_command(session_id, payload.name, payload.arguments)

    @app.post(
        "/api/v1/sessions/{session_id}/shell",
        response_model=UserShellOut,
        dependencies=[Depends(_require_auth)],
    )
    def run_session_shell(
        session_id: str,
        payload: UserShellIn,
        runner_service: AgentRunnerDep,
    ) -> dict[str, Any]:
        return runner_service.run_user_shell(session_id, payload.command, payload.timeout)

    @app.post(
        "/api/v1/sessions/{session_id}/btw",
        response_model=SideQuestionOut,
        dependencies=[Depends(_require_auth)],
    )
    def session_side_question(
        session_id: str,
        payload: SideQuestionIn,
        runner_service: AgentRunnerDep,
    ) -> dict[str, Any]:
        return runner_service.ask_side_question(
            session_id, payload.content, confirm_remote=payload.confirm_remote
        )

    @app.get(
        "/api/v1/sessions/{session_id}/snapshots",
        response_model=SnapshotStatusOut,
        dependencies=[Depends(_require_auth)],
    )
    def get_session_snapshots(session_id: str, runner_service: AgentRunnerDep) -> dict[str, Any]:
        return runner_service.snapshot_status(session_id)

    @app.post(
        "/api/v1/sessions/{session_id}/undo",
        response_model=SnapshotActionOut,
        dependencies=[Depends(_require_auth)],
    )
    def undo_session(session_id: str, runner_service: AgentRunnerDep) -> dict[str, Any]:
        return runner_service.undo_session(session_id)

    @app.post(
        "/api/v1/sessions/{session_id}/redo",
        response_model=SnapshotActionOut,
        dependencies=[Depends(_require_auth)],
    )
    def redo_session(session_id: str, runner_service: AgentRunnerDep) -> dict[str, Any]:
        return runner_service.redo_session(session_id)

    @app.get(
        "/api/v1/agents/{agent_id}/worktrees",
        response_model=list[WorktreeOut],
        dependencies=[Depends(_require_auth)],
    )
    def list_worktrees(request: Request, agent_id: str) -> list[dict[str, Any]]:
        return request.app.state.worktrees.list(agent_id)

    @app.post(
        "/api/v1/sessions/{session_id}/worktrees",
        response_model=WorktreeOut,
        dependencies=[Depends(_require_auth)],
    )
    def create_worktree(
        session_id: str,
        payload: WorktreeCreateIn,
        request: Request,
        agent_service: AgentServiceDep,
    ) -> dict[str, Any]:
        session = agent_service.get_session_row(session_id)
        try:
            return request.app.state.worktrees.create(
                str(session["agent_id"]), session_id, payload.name
            )
        except ApiError:
            raise

    @app.post(
        "/api/v1/sessions/{session_id}/worktree",
        response_model=SessionWorktreeOut,
        dependencies=[Depends(_require_auth)],
    )
    def migrate_session_worktree(
        session_id: str,
        payload: SessionWorktreeMigrateIn,
        request: Request,
        runner_service: AgentRunnerDep,
    ) -> dict[str, Any]:
        result = request.app.state.worktrees.migrate_session(session_id, payload.worktree_id)
        runner_service._append_event(session_id, "session.worktree_migrated", result, None)
        return result

    @app.delete(
        "/api/v1/worktrees/{worktree_id}",
        response_model=dict,
        dependencies=[Depends(_require_auth)],
    )
    def delete_worktree(
        worktree_id: str,
        payload: WorktreeDeleteIn,
        request: Request,
    ) -> dict[str, Any]:
        return request.app.state.worktrees.remove(worktree_id, confirmed=payload.confirmed)

    @app.get(
        "/api/v1/agents/{agent_id}/subagents",
        response_model=SubagentsOut,
        dependencies=[Depends(_require_auth)],
    )
    def list_agent_subagents(agent_id: str, agent_service: AgentServiceDep) -> SubagentsOut:
        return agent_service.get_agent_subagents(agent_id)

    @app.post(
        "/api/v1/agents/{agent_id}/subagents",
        response_model=SubagentsOut,
        dependencies=[Depends(_require_auth)],
    )
    def import_agent_subagent(
        agent_id: str,
        payload: SubagentImportIn,
        agent_service: AgentServiceDep,
    ) -> SubagentsOut:
        return agent_service.import_agent_subagent(agent_id, payload.filename, payload.content)

    @app.delete(
        "/api/v1/agents/{agent_id}/subagents/{subagent_name}",
        response_model=SubagentsOut,
        dependencies=[Depends(_require_auth)],
    )
    def delete_agent_subagent(
        agent_id: str,
        subagent_name: str,
        agent_service: AgentServiceDep,
    ) -> SubagentsOut:
        return agent_service.delete_agent_subagent(agent_id, subagent_name)

    return app
