"""Remote backup configuration and S3/WebDAV upload for SYNC-01."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib import error as urllib_error
from urllib import parse as urllib_parse
from urllib import request as urllib_request

from .config import StoragePaths
from .credentials import CredentialCipher
from .errors import ApiError
from .storage_lifecycle import StorageLifecycle

logger = logging.getLogger(__name__)
SYNC_CONFIG_FILENAME = "sync.json"
SYNC_SCHEMA_VERSION = 1
_BACKUP_NAME_RE = re.compile(r"^[A-Za-z0-9_.+-]+$")
_BACKOFF_SECONDS = (1.0, 2.0, 4.0)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}-", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        os.chmod(tmp_path, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_path, path)
        os.chmod(path, 0o600)
    except BaseException:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


class RemoteBackendError(RuntimeError):
    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        response_headers: dict[str, str] | None = None,
    ) -> None:
        self.status_code = status_code
        self.message = message
        self.response_headers = response_headers or {}
        super().__init__(message)


def _request(
    url: str,
    method: str,
    *,
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    req = urllib_request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib_request.urlopen(req, timeout=20) as response:
            return response.status, response.read()
    except urllib_error.HTTPError as exc:
        # Do not return response bodies: they can contain provider-specific details.
        message = (
            "请求体过大（HTTP 413），请检查远端代理的 client_max_body_size"
            if exc.code == 413
            else f"远端请求失败：HTTP {exc.code}"
        )
        raise RemoteBackendError(
            message,
            status_code=exc.code,
            response_headers=dict(exc.headers.items()) if exc.headers else {},
        ) from exc
    except urllib_error.URLError as exc:
        raise RemoteBackendError(f"网络错误：{exc.reason}") from exc


class S3Backend:
    """Small path-style S3 client using SigV4; no external SDK required."""

    def __init__(
        self,
        endpoint: str,
        bucket: str,
        region: str,
        access_key_id: str,
        secret_access_key: str,
    ) -> None:
        self.endpoint = endpoint.rstrip("/")
        self.bucket = bucket
        self.region = region
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key

    def _url(self, key: str, query: str = "") -> str:
        path = f"/{self.bucket}/{key}" if key else f"/{self.bucket}"
        return (
            self.endpoint + urllib_parse.quote(path, safe="/-_.~") + ("?" + query if query else "")
        )

    @staticmethod
    def _hmac(key: bytes, value: str) -> bytes:
        return hmac.new(key, value.encode("utf-8"), hashlib.sha256).digest()

    def _signed_request(
        self,
        method: str,
        key: str,
        body: bytes = b"",
        query: str = "",
        now: datetime | None = None,
    ) -> tuple[str, dict[str, str]]:
        url = self._url(key, query)
        parsed = urllib_parse.urlparse(url)
        now = now or datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(body).hexdigest()
        headers = {
            "host": parsed.netloc,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if method == "PUT":
            headers["content-type"] = "application/octet-stream"
        canonical_headers = "".join(f"{name}:{headers[name]}\n" for name in sorted(headers))
        signed_headers = ";".join(sorted(headers))
        canonical_request = "\n".join(
            [
                method,
                parsed.path or "/",
                parsed.query,
                canonical_headers,
                signed_headers,
                payload_hash,
            ]
        )
        scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        date_key = self._hmac(("AWS4" + self.secret_access_key).encode("utf-8"), date_stamp)
        region_key = self._hmac(date_key, self.region)
        service_key = self._hmac(region_key, "s3")
        signing_key = self._hmac(service_key, "aws4_request")
        signature = hmac.new(
            signing_key, string_to_sign.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        headers["Authorization"] = (
            "AWS4-HMAC-SHA256 "
            f"Credential={self.access_key_id}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return url, headers

    def _request_signed(
        self,
        method: str,
        key: str,
        body: bytes = b"",
        query: str = "",
        now: datetime | None = None,
    ) -> tuple[int, bytes]:
        try:
            url, headers = self._signed_request(method, key, body, query, now=now)
            return _request(url, method, body=body, headers=headers)
        except RemoteBackendError as exc:
            date_value = exc.response_headers.get("Date")
            if exc.status_code != 403 or now is not None or not date_value:
                raise
            server_time = parsedate_to_datetime(date_value)
            url, headers = self._signed_request(method, key, body, query, now=server_time)
            return _request(url, method, body=body, headers=headers)

    def put_file(self, key: str, data: bytes) -> None:
        status, _ = self._request_signed("PUT", key, data)
        if status not in {200, 201, 204}:
            raise RemoteBackendError(f"S3 上传失败：HTTP {status}", status)

    def test(self, now: datetime | None = None) -> dict[str, Any]:
        status, _ = self._request_signed("GET", "", query="list-type=2&max-keys=1", now=now)
        if status != 200:
            raise RemoteBackendError(f"S3 连接测试失败：HTTP {status}", status)
        return {"ok": True, "status_code": status, "message": "S3 连接成功"}

    def list_objects(self, prefix: str) -> list[dict[str, Any]]:
        query = urllib_parse.urlencode({"list-type": "2", "prefix": prefix})
        status, body = self._request_signed("GET", "", query=query)
        if status != 200:
            raise RemoteBackendError(f"S3 列表失败：HTTP {status}", status)
        try:
            root = ET.fromstring(body)
        except ET.ParseError as exc:
            raise RemoteBackendError("S3 列表响应不是合法 XML") from exc
        result: list[dict[str, Any]] = []
        for item in root.findall(".//{*}Contents"):
            key = item.findtext("{*}Key")
            if not key:
                continue
            result.append(
                {
                    "key": key,
                    "size": int(item.findtext("{*}Size") or 0),
                    "last_modified": item.findtext("{*}LastModified"),
                }
            )
        return result

    def download_file(self, key: str) -> bytes:
        status, body = self._request_signed("GET", key)
        if status != 200:
            raise RemoteBackendError(f"S3 下载失败：HTTP {status}", status)
        return body

    def delete_file(self, key: str) -> None:
        status, _ = self._request_signed("DELETE", key)
        if status not in {200, 204}:
            raise RemoteBackendError(f"S3 删除失败：HTTP {status}", status)


class WebDAVBackend:
    def __init__(self, endpoint: str, username: str = "", password: str = "") -> None:
        self.endpoint = endpoint.rstrip("/")
        self.username = username
        self.password = password

    def _url(self, key: str) -> str:
        return self.endpoint + "/" + urllib_parse.quote(key, safe="/-_.~")

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.username or self.password:
            token = base64.b64encode(f"{self.username}:{self.password}".encode()).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        return headers

    def put_file(self, key: str, data: bytes) -> None:
        headers = self._headers()
        headers["Content-Type"] = "application/octet-stream"
        status, _ = _request(self._url(key), "PUT", body=data, headers=headers)
        if status not in {200, 201, 204}:
            raise RemoteBackendError(f"WebDAV 上传失败：HTTP {status}", status)

    def test(self) -> dict[str, Any]:
        headers = self._headers()
        headers["Depth"] = "0"
        status, _ = _request(self.endpoint, "PROPFIND", headers=headers)
        if status not in {200, 207}:
            raise RemoteBackendError(f"WebDAV 连接测试失败：HTTP {status}", status)
        return {"ok": True, "status_code": status, "message": "WebDAV 连接成功"}

    def _key_from_href(self, href: str) -> str:
        path = urllib_parse.unquote(urllib_parse.urlparse(href).path)
        endpoint_path = urllib_parse.urlparse(self.endpoint).path.rstrip("/")
        if endpoint_path and path.startswith(endpoint_path):
            path = path[len(endpoint_path) :]
        return path.strip("/")

    def list_objects(self, prefix: str) -> list[dict[str, Any]]:
        pending = [prefix.strip("/")]
        visited: set[str] = set()
        result: list[dict[str, Any]] = []
        while pending:
            current = pending.pop()
            if current in visited:
                continue
            visited.add(current)
            url = self._url(current) if current else self.endpoint
            headers = self._headers()
            headers["Depth"] = "1"
            status, body = _request(url, "PROPFIND", headers=headers)
            if status not in {200, 207}:
                raise RemoteBackendError(f"WebDAV 列表失败：HTTP {status}", status)
            try:
                root = ET.fromstring(body)
            except ET.ParseError as exc:
                raise RemoteBackendError("WebDAV 列表响应不是合法 XML") from exc
            for response in root.findall(".//{*}response"):
                href = response.findtext("{*}href") or ""
                if not href:
                    continue
                key = self._key_from_href(href)
                if response.find(".//{*}collection") is not None:
                    if key and key != current:
                        pending.append(key)
                    continue
                if not key or key == current:
                    continue
                result.append(
                    {
                        "key": key,
                        "size": int(response.findtext(".//{*}getcontentlength") or 0),
                        "last_modified": response.findtext(".//{*}getlastmodified"),
                    }
                )
        return result

    def download_file(self, key: str) -> bytes:
        status, body = _request(self._url(key), "GET", headers=self._headers())
        if status != 200:
            raise RemoteBackendError(f"WebDAV 下载失败：HTTP {status}", status)
        return body

    def delete_file(self, key: str) -> None:
        status, _ = _request(self._url(key), "DELETE", headers=self._headers())
        if status not in {200, 204}:
            raise RemoteBackendError(f"WebDAV 删除失败：HTTP {status}", status)


@dataclass(frozen=True)
class SyncConfig:
    schema_version: int = SYNC_SCHEMA_VERSION
    enabled: bool = False
    backend: str = "s3"
    endpoint: str = ""
    bucket: str = ""
    root_prefix: str = ""
    region: str = "us-east-1"
    use_tls: bool = True
    storage_interval_hours: int = 6
    max_retries: int = 3
    max_backups: int = 10
    s3_access_key_id_enc: str = ""
    s3_secret_access_key_enc: str = ""
    webdav_username_enc: str = ""
    webdav_password_enc: str = ""
    module_status: dict[str, dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, raw: dict[str, Any]) -> SyncConfig:
        if raw.get("schemaVersion") != SYNC_SCHEMA_VERSION:
            raise ApiError(
                code="sync.schema_unsupported",
                message="sync.json schemaVersion 不受支持",
                status_code=422,
            )
        enabled = raw.get("enabled", False)
        use_tls = raw.get("use_tls", True)
        if not isinstance(enabled, bool) or not isinstance(use_tls, bool):
            raise ApiError(
                code="sync.invalid_config",
                message="enabled/use_tls 必须是布尔值",
                status_code=422,
            )
        if not use_tls:
            raise ApiError(
                code="sync.tls_required",
                message="远端备份必须启用 TLS，禁止使用 HTTP",
                status_code=422,
            )
        backend = raw.get("backend", "s3")
        if backend not in {"s3", "webdav"}:
            raise ApiError(
                code="sync.invalid_backend",
                message="备份后端必须是 s3 或 webdav",
                status_code=422,
            )
        endpoint = str(raw.get("endpoint", "")).strip()
        if endpoint and urllib_parse.urlparse(endpoint).scheme != "https":
            raise ApiError(
                code="sync.tls_required",
                message="远端 endpoint 必须使用 https",
                status_code=422,
            )
        if enabled and not endpoint:
            raise ApiError(
                code="sync.endpoint_required",
                message="启用远端备份前必须填写 endpoint",
                status_code=422,
            )
        bucket = str(raw.get("bucket", "")).strip()
        if enabled and backend == "s3" and not bucket:
            raise ApiError(
                code="sync.bucket_required",
                message="S3 备份必须填写 Bucket",
                status_code=422,
            )
        root_prefix = str(raw.get("root_prefix", "")).strip().strip("/")
        if ".." in root_prefix.split("/"):
            raise ApiError(
                code="sync.invalid_prefix",
                message="root_prefix 不能包含 ..",
                status_code=422,
            )
        intervals: dict[str, int] = {}
        for key in (
            "storage_interval_hours",
            "max_retries",
            "max_backups",
        ):
            value = raw.get(key, 10 if key == "max_backups" else None)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ApiError(
                    code="sync.invalid_interval",
                    message=f"{key} 必须是非负整数",
                    status_code=422,
                )
            intervals[key] = value
        module_status = raw.get("module_status", {})
        if not isinstance(module_status, dict):
            raise ApiError(
                code="sync.invalid_status",
                message="module_status 必须是对象",
                status_code=422,
            )
        return cls(
            enabled=enabled,
            backend=backend,
            endpoint=endpoint,
            bucket=bucket,
            root_prefix=root_prefix,
            region=str(raw.get("region", "us-east-1")),
            use_tls=True,
            storage_interval_hours=intervals["storage_interval_hours"],
            max_retries=intervals["max_retries"],
            max_backups=intervals["max_backups"],
            s3_access_key_id_enc=str(raw.get("s3_access_key_id_enc", "")),
            s3_secret_access_key_enc=str(raw.get("s3_secret_access_key_enc", "")),
            webdav_username_enc=str(raw.get("webdav_username_enc", "")),
            webdav_password_enc=str(raw.get("webdav_password_enc", "")),
            module_status=module_status,
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schemaVersion": SYNC_SCHEMA_VERSION,
            "enabled": self.enabled,
            "backend": self.backend,
            "endpoint": self.endpoint,
            "bucket": self.bucket,
            "root_prefix": self.root_prefix,
            "region": self.region,
            "use_tls": self.use_tls,
            "storage_interval_hours": self.storage_interval_hours,
            "max_retries": self.max_retries,
            "max_backups": self.max_backups,
            "s3_access_key_id_enc": self.s3_access_key_id_enc,
            "s3_secret_access_key_enc": self.s3_secret_access_key_enc,
            "webdav_username_enc": self.webdav_username_enc,
            "webdav_password_enc": self.webdav_password_enc,
            "module_status": self.module_status,
        }

    def public(self) -> dict[str, Any]:
        modules = []
        for module, interval in (("storage", self.storage_interval_hours),):
            status = self.module_status.get(module, {})
            modules.append(
                {
                    "module": module,
                    "interval_hours": interval,
                    "enabled": interval > 0,
                    "last_status": status.get("last_status"),
                    "last_attempt_at": status.get("last_attempt_at"),
                    "last_error": status.get("last_error"),
                }
            )
        return {
            "schemaVersion": SYNC_SCHEMA_VERSION,
            "enabled": self.enabled,
            "backend": self.backend,
            "endpoint": self.endpoint,
            "bucket": self.bucket,
            "root_prefix": self.root_prefix,
            "region": self.region,
            "use_tls": self.use_tls,
            "storage_interval_hours": self.storage_interval_hours,
            "max_retries": self.max_retries,
            "max_backups": self.max_backups,
            "modules": modules,
            "has_s3_access_key": bool(self.s3_access_key_id_enc),
            "has_s3_secret_key": bool(self.s3_secret_access_key_enc),
            "has_webdav_username": bool(self.webdav_username_enc),
            "has_webdav_password": bool(self.webdav_password_enc),
        }


class SyncManager:
    def __init__(
        self,
        paths: StoragePaths,
        cipher: CredentialCipher,
        lifecycle: StorageLifecycle,
        ensure_idle: Any,
        agents: Any = None,
        agent_io: Any = None,
        device_id: str = "",
    ) -> None:
        self.paths = paths
        self.cipher = cipher
        self.lifecycle = lifecycle
        self.ensure_idle = ensure_idle
        self.agents = agents
        self.agent_io = agent_io
        self.device_id = device_id
        self.config_path = paths.config / SYNC_CONFIG_FILENAME
        self._lock = threading.RLock()
        self._run_lock = threading.Lock()
        self._running_modules: set[str] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._config = self._load_config()

    def _load_config(self) -> SyncConfig:
        if not self.config_path.exists():
            config = SyncConfig()
            self._write_config(config)
            return config
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ApiError(
                code="sync.config_invalid",
                message=f"无法读取 {self.config_path}: {exc}",
                status_code=500,
            ) from exc
        if not isinstance(raw, dict):
            raise ApiError(
                code="sync.config_invalid",
                message="sync.json 必须是 JSON 对象",
                status_code=500,
            )
        return SyncConfig.from_mapping(raw)

    def _write_config(self, config: SyncConfig) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.config_path.parent), prefix=".sync-", suffix=".tmp"
        )
        tmp_path = Path(tmp_name)
        try:
            os.chmod(tmp_path, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(config.to_mapping(), handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            os.replace(tmp_path, self.config_path)
            os.chmod(self.config_path, 0o600)
        except BaseException:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise

    def public(self) -> dict[str, Any]:
        with self._lock:
            return self._config.public()

    def clear_errors(self) -> dict[str, Any]:
        with self._lock:
            raw = self._config.to_mapping()
            statuses = raw.get("module_status", {})
            for status in statuses.values():
                if isinstance(status, dict) and status.get("last_error"):
                    status["last_status"] = None
                    status["last_error"] = None
            raw["module_status"] = statuses
            config = SyncConfig.from_mapping(raw)
            self._write_config(config)
            self._config = config
            return config.public()

    def update(self, values: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            raw = self._config.to_mapping()
            for key, value in values.items():
                if value is not None:
                    raw[key] = value
            for key, encrypted_key in (
                ("access_key_id", "s3_access_key_id_enc"),
                ("secret_access_key", "s3_secret_access_key_enc"),
                ("webdav_username", "webdav_username_enc"),
                ("webdav_password", "webdav_password_enc"),
            ):
                if key not in values:
                    continue
                value = values[key]
                if value is None:
                    continue
                if value == "":
                    raw[encrypted_key] = ""
                else:
                    raw[encrypted_key] = base64.b64encode(self.cipher.encrypt(value)).decode(
                        "ascii"
                    )
            config = SyncConfig.from_mapping(raw)
            self._write_config(config)
            self._config = config
            return config.public()

    def _decrypt(self, value: str) -> str:
        if not value:
            return ""
        return self.cipher.decrypt(base64.b64decode(value))

    def _backend(self) -> S3Backend | WebDAVBackend:
        config = self._config
        if config.backend == "s3":
            access_key = self._decrypt(config.s3_access_key_id_enc)
            secret_key = self._decrypt(config.s3_secret_access_key_enc)
            if not access_key or not secret_key:
                raise ApiError(
                    code="sync.credentials_missing",
                    message="请先配置 S3 Access Key ID 和 Secret Access Key",
                    status_code=409,
                )
            return S3Backend(config.endpoint, config.bucket, config.region, access_key, secret_key)
        username = self._decrypt(config.webdav_username_enc)
        password = self._decrypt(config.webdav_password_enc)
        if not username or not password:
            raise ApiError(
                code="sync.credentials_missing",
                message="请先配置 WebDAV 用户名和密码",
                status_code=409,
            )
        return WebDAVBackend(config.endpoint, username, password)

    def test_connection(self) -> dict[str, Any]:
        try:
            return self._backend().test()
        except RemoteBackendError as exc:
            return {"ok": False, "status_code": exc.status_code, "message": exc.message}

    def list_backups(self) -> list[dict[str, Any]]:
        backend = self._backend()
        prefix = self._key("backups")
        prefix = f"{prefix}/" if prefix else "backups/"
        objects = backend.list_objects(prefix)
        names: set[str] = set()
        for item in objects:
            key = str(item["key"])
            if not key.endswith("/backup.json"):
                continue
            name = key.split("/")[-2]
            if _BACKUP_NAME_RE.fullmatch(name) and name not in {"..", "."}:
                names.add(name)
        result: list[dict[str, Any]] = []
        for name in sorted(names):
            key = self._key("backups", name, "backup.json")
            try:
                metadata = json.loads(backend.download_file(key))
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ApiError(
                    code="sync.backup_invalid",
                    message=f"备份 {name} 的 backup.json 不合法",
                    status_code=422,
                ) from exc
            if not isinstance(metadata, dict):
                raise ApiError(
                    code="sync.backup_invalid",
                    message=f"备份 {name} 的 backup.json 必须是对象",
                    status_code=422,
                )
            files = metadata.get("files", {})
            result.append(
                {
                    "name": name,
                    "createdAt": metadata.get("createdAt"),
                    "databaseSchemaVersion": metadata.get("databaseSchemaVersion"),
                    "rootSchemaVersion": metadata.get("rootSchemaVersion"),
                    "deviceId": metadata.get("deviceId", ""),
                    "module": metadata.get("module", "storage"),
                    "fileCount": len(files) if isinstance(files, dict) else 0,
                }
            )
        return result

    def begin_operation(self, operation: str) -> None:
        """Serialize backup, restore and deletion within one runtime."""
        with self._run_lock:
            if self._running_modules:
                raise ApiError(
                    code="sync.backup_in_progress",
                    message="备份、恢复或删除操作正在进行，请勿重复触发",
                    status_code=409,
                )
            self._running_modules.add(operation)

    def end_operation(self, operation: str) -> None:
        with self._run_lock:
            self._running_modules.discard(operation)

    def delete_backup(self, name: str, confirmed: bool) -> dict[str, Any]:
        if not confirmed:
            raise ApiError(
                code="sync.confirmation_required",
                message="删除远端备份需要显式确认",
                status_code=409,
            )
        if not _BACKUP_NAME_RE.fullmatch(name) or name in {"..", "."}:
            raise ApiError(code="sync.invalid_backup", message="非法的备份名称", status_code=422)
        self.begin_operation("delete")
        try:
            backend = self._backend()
            prefix = self._key("backups", name) + "/"
            objects = backend.list_objects(prefix)
            if not objects:
                raise ApiError(
                    code="sync.backup_not_found", message="远端备份不存在", status_code=404
                )
            # Keep backup.json until the last so a failed deletion remains visible.
            objects.sort(key=lambda item: str(item["key"]).endswith("/backup.json"))
            for item in objects:
                backend.delete_file(str(item["key"]))
            return {"ok": True, "name": name, "deleted": len(objects)}
        finally:
            self.end_operation("delete")

    def _key(self, *parts: str) -> str:
        return "/".join(part for part in (self._config.root_prefix, *parts) if part)

    def _prepare(self) -> tuple[list[Path], list[str]]:
        backup_dir = self.lifecycle.create_backup()
        files = [backup_dir / "data" / "freestudio.db", backup_dir / "backup.json"]
        manifest = backup_dir / "manifest.json"
        if manifest.exists():
            files.append(manifest)
        agent_files: list[Path] = []
        if self.agent_io is not None and self.agents is not None:
            for agent in self.agents.list_agents():
                package = self.agent_io.export_agent(agent.id)
                data = base64.b64decode(package.package_base64)
                target = backup_dir / "agents" / f"{agent.id}.zip"
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                os.chmod(target, 0o600)
                agent_files.append(target)
        metadata_path = backup_dir / "backup.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata["deviceId"] = self.device_id
        metadata["module"] = "storage"
        metadata_files = metadata.setdefault("files", {})
        for path in agent_files:
            metadata_files[path.relative_to(backup_dir).as_posix()] = _sha256(path)
        _write_json_atomic(metadata_path, metadata)
        files.extend(agent_files)
        keys = [
            self._key("backups", backup_dir.name, path.relative_to(backup_dir).as_posix())
            for path in files
        ]
        return files, keys

    def _record_status(self, module: str, status: str, error: str | None, files: int) -> None:
        with self._lock:
            raw = self._config.to_mapping()
            module_status = dict(raw.get("module_status", {}).get(module, {}))
            module_status.update(
                {
                    "last_status": status,
                    "last_attempt_at": datetime.now(UTC).isoformat(),
                    "last_error": error,
                    "files": files,
                }
            )
            raw["module_status"] = {**raw.get("module_status", {}), module: module_status}
            config = SyncConfig.from_mapping(raw)
            self._write_config(config)
            self._config = config

    def _retention_exceeded(self, module: str, backend: Any) -> bool:
        limit = self._config.max_backups
        if limit <= 0:
            return False
        if module == "storage":
            prefix = self._key("backups")
            prefix = f"{prefix}/" if prefix else "backups/"
            names: set[str] = set()
            for item in backend.list_objects(prefix):
                key = str(item["key"])
                if not key.endswith("/backup.json"):
                    continue
                name = key.split("/")[-2]
                if _BACKUP_NAME_RE.fullmatch(name):
                    names.add(name)
            return len(names) >= limit
        return False

    def run_module(self, module: str, *, confirmed: bool = True) -> dict[str, Any]:
        if not confirmed:
            raise ApiError(
                code="sync.confirmation_required",
                message="立即备份需要显式确认",
                status_code=409,
            )
        self.begin_operation(module)
        try:
            return self._run_module_unlocked(module)
        finally:
            self.end_operation(module)

    def _run_module_unlocked(self, module: str) -> dict[str, Any]:
        if module != "storage":
            raise ApiError(
                code="sync.invalid_module",
                message="当前只支持 storage 备份",
                status_code=422,
            )
        if not self._config.enabled:
            raise ApiError(code="sync.disabled", message="远端备份尚未启用", status_code=409)
        backend = self._backend()
        if self._retention_exceeded(module, backend):
            raise ApiError(
                code="sync.retention_limit",
                message=f"已达到最多保留 {self._config.max_backups} 个备份，请先手动清理旧备份",
                status_code=409,
            )
        if module == "storage":
            try:
                self.ensure_idle()
            except ApiError as exc:
                self._record_status(module, "skipped_busy", exc.message, 0)
                return {
                    "ok": False,
                    "module": module,
                    "status": "skipped_busy",
                    "files": 0,
                    "error": exc.message,
                }
        try:
            files, keys = self._prepare()
        except ApiError:
            raise
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"[:500]
            self._record_status(module, "failed", message, 0)
            return {"ok": False, "module": module, "status": "failed", "files": 0, "error": message}

        last_error: str | None = None
        for attempt in range(self._config.max_retries + 1):
            try:
                for path, key in zip(files, keys, strict=True):
                    backend.put_file(key, path.read_bytes())
                self._record_status(module, "completed", None, len(files))
                return {
                    "ok": True,
                    "module": module,
                    "status": "completed",
                    "files": len(files),
                    "error": None,
                }
            except Exception as exc:
                last_error = f"{type(exc).__name__}: {exc}"[:500]
                if attempt + 1 < self._config.max_retries + 1:
                    time.sleep(_BACKOFF_SECONDS[min(attempt, len(_BACKOFF_SECONDS) - 1)])
        self._record_status(module, "failed", last_error, len(files))
        return {
            "ok": False,
            "module": module,
            "status": "failed",
            "files": len(files),
            "error": last_error,
        }

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="freestudio-sync-loop")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._run_due()
            except Exception:
                logger.exception("sync scheduler failed")
            self._stop.wait(60)

    def _run_due(self) -> None:
        if not self._config.enabled:
            return
        now = datetime.now(UTC)
        for module, interval in (("storage", self._config.storage_interval_hours),):
            if interval <= 0:
                continue
            status = self._config.module_status.get(module, {})
            last_attempt = status.get("last_attempt_at")
            due = last_attempt is None
            if last_attempt:
                try:
                    due = datetime.fromisoformat(last_attempt) <= now - timedelta(hours=interval)
                except (TypeError, ValueError):
                    due = True
            if due:
                self.run_module(module)
