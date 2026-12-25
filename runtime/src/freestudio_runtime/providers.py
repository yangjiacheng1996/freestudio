"""Provider/model CRUD and connection testing."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx

from .credentials import CredentialCipher
from .db import Database
from .errors import ApiError
from .schemas import (
    ModelCreate,
    ModelOut,
    ModelUpdate,
    ProviderCreate,
    ProviderOut,
    ProviderTestOut,
    ProviderUpdate,
    ReasoningEffortsOut,
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _json_loads(raw: str, fallback: Any) -> Any:
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return fallback


class ProviderService:
    def __init__(self, db: Database, cipher: CredentialCipher) -> None:
        self.db = db
        self.cipher = cipher

    # -- providers ----------------------------------------------------------

    @staticmethod
    def _provider_out(row: Any) -> ProviderOut:
        return ProviderOut(
            id=row["id"],
            name=row["name"],
            protocol=row["protocol"],
            base_url=row["base_url"],
            headers=_json_loads(row["headers_json"], {}),
            extra_params=_json_loads(row["extra_params_json"], {}),
            is_local=bool(row["is_local"]),
            enabled=bool(row["enabled"]),
            has_credential=bool(row["credential_ref"]),
            last_test_status=row["last_test_status"],
            last_test_at=row["last_test_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def list_providers(self) -> list[ProviderOut]:
        with self.db.connection() as conn:
            rows = conn.execute("SELECT * FROM provider_configs ORDER BY created_at, id").fetchall()
        return [self._provider_out(row) for row in rows]

    def get_provider_row(self, provider_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM provider_configs WHERE id=?", (provider_id,)
            ).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="Provider 不存在", status_code=404)
        return row

    def get_provider(self, provider_id: str) -> ProviderOut:
        return self._provider_out(self.get_provider_row(provider_id))

    def _store_credential(
        self, conn: Any, scope: str, api_key: str, existing_ref: str | None
    ) -> str:
        ciphertext = self.cipher.encrypt(api_key)
        now = _now()
        if existing_ref:
            conn.execute(
                "UPDATE credentials SET ciphertext=?, updated_at=? WHERE id=?",
                (ciphertext, now, existing_ref),
            )
            return existing_ref
        credential_id = f"cred_{uuid.uuid4().hex}"
        conn.execute(
            "INSERT INTO credentials(id, scope, ciphertext, alg, created_at, updated_at) "
            "VALUES(?, ?, ?, 'fernet', ?, ?)",
            (credential_id, scope, ciphertext, now, now),
        )
        return credential_id

    def create_provider(self, payload: ProviderCreate) -> ProviderOut:
        provider_id = f"prov_{uuid.uuid4().hex}"
        now = _now()
        with self.db.connection() as conn:
            credential_ref: str | None = None
            if payload.api_key:
                credential_ref = self._store_credential(conn, provider_id, payload.api_key, None)
            conn.execute(
                "INSERT INTO provider_configs("
                "id, name, protocol, base_url, headers_json, extra_params_json, is_local, "
                "credential_ref, enabled, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    provider_id,
                    payload.name,
                    payload.protocol,
                    payload.base_url,
                    json.dumps(payload.headers, ensure_ascii=False),
                    json.dumps(payload.extra_params, ensure_ascii=False),
                    int(payload.is_local),
                    credential_ref,
                    int(payload.enabled),
                    now,
                    now,
                ),
            )
            conn.commit()
        return self.get_provider(provider_id)

    def update_provider(self, provider_id: str, payload: ProviderUpdate) -> ProviderOut:
        row = self.get_provider_row(provider_id)
        data = payload.model_dump(exclude_unset=True, exclude={"api_key"})
        assignments: list[str] = []
        values: list[Any] = []
        if "name" in data and data["name"] is not None:
            assignments.append("name=?")
            values.append(data["name"])
        if "base_url" in data and data["base_url"] is not None:
            assignments.append("base_url=?")
            values.append(data["base_url"])
        if "headers" in data and data["headers"] is not None:
            assignments.append("headers_json=?")
            values.append(json.dumps(data["headers"], ensure_ascii=False))
        if "extra_params" in data and data["extra_params"] is not None:
            assignments.append("extra_params_json=?")
            values.append(json.dumps(data["extra_params"], ensure_ascii=False))
        if "is_local" in data and data["is_local"] is not None:
            assignments.append("is_local=?")
            values.append(int(data["is_local"]))
        if "enabled" in data and data["enabled"] is not None:
            assignments.append("enabled=?")
            values.append(int(data["enabled"]))
        with self.db.connection() as conn:
            if payload.api_key is not None and payload.api_key != "":
                ref = self._store_credential(
                    conn, provider_id, payload.api_key, row["credential_ref"]
                )
                assignments.append("credential_ref=?")
                values.append(ref)
            if assignments:
                assignments.append("updated_at=?")
                values.append(_now())
                values.append(provider_id)
                conn.execute(
                    f"UPDATE provider_configs SET {', '.join(assignments)} WHERE id=?",
                    values,
                )
                conn.commit()
        return self.get_provider(provider_id)

    def delete_provider(self, provider_id: str) -> None:
        row = self.get_provider_row(provider_id)
        with self.db.connection() as conn:
            conn.execute("DELETE FROM provider_configs WHERE id=?", (provider_id,))
            if row["credential_ref"]:
                conn.execute("DELETE FROM credentials WHERE id=?", (row["credential_ref"],))
            conn.commit()

    def _decrypt_provider_key(self, row: Any) -> str | None:
        if not row["credential_ref"]:
            return None
        with self.db.connection() as conn:
            cred = conn.execute(
                "SELECT ciphertext FROM credentials WHERE id=?", (row["credential_ref"],)
            ).fetchone()
        if cred is None:
            return None
        return self.cipher.decrypt(bytes(cred["ciphertext"]))

    def test_provider(self, provider_id: str) -> ProviderTestOut:
        row = self.get_provider_row(provider_id)
        headers = _json_loads(row["headers_json"], {})
        api_key = self._decrypt_provider_key(row)
        if api_key:
            headers = {**headers, "Authorization": f"Bearer {api_key}"}
        url = f"{str(row['base_url']).rstrip('/')}/models"
        started = time.perf_counter()
        ok = False
        status_code: int | None = None
        message = "连接失败"
        try:
            with httpx.Client(timeout=5.0) as client:
                response = client.get(url, headers=headers)
            status_code = response.status_code
            ok = 200 <= response.status_code < 300
            message = "连接成功" if ok else f"HTTP {response.status_code}"
        except httpx.HTTPError as exc:
            message = f"无法连接 Provider: {type(exc).__name__}"
        latency_ms = int((time.perf_counter() - started) * 1000)
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE provider_configs SET last_test_status=?, last_test_at=?, updated_at=? "
                "WHERE id=?",
                ("ok" if ok else "failed", now, now, provider_id),
            )
            conn.commit()
        return ProviderTestOut(
            ok=ok, status_code=status_code, latency_ms=latency_ms, message=message
        )

    # -- models -------------------------------------------------------------

    @staticmethod
    def _model_out(row: Any) -> ModelOut:
        return ModelOut(
            id=row["id"],
            provider_id=row["provider_id"],
            model_id=row["model_id"],
            display_name=row["display_name"],
            context_length=int(row["context_length"]),
            max_output=row["max_output"],
            capabilities=_json_loads(row["capabilities_json"], {}),
            reasoning_efforts=_json_loads(row["reasoning_efforts_json"], []),
            default_reasoning_effort=row["default_reasoning_effort"],
            settings=_json_loads(row["settings_json"], {}),
            enabled=bool(row["enabled"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_model_row(self, model_pk: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM models WHERE id=?", (model_pk,)).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="模型不存在", status_code=404)
        return row

    def get_model(self, model_pk: str) -> ModelOut:
        return self._model_out(self.get_model_row(model_pk))

    def list_models(self, provider_id: str | None = None) -> list[ModelOut]:
        with self.db.connection() as conn:
            if provider_id:
                rows = conn.execute(
                    "SELECT * FROM models WHERE provider_id=? ORDER BY created_at, id",
                    (provider_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM models ORDER BY created_at, id").fetchall()
        return [self._model_out(row) for row in rows]

    def create_model(self, payload: ModelCreate) -> ModelOut:
        self.get_provider_row(payload.provider_id)
        model_pk = f"mdl_{uuid.uuid4().hex}"
        now = _now()
        try:
            with self.db.connection() as conn:
                conn.execute(
                    "INSERT INTO models("
                    "id, provider_id, model_id, display_name, context_length, max_output, "
                    "capabilities_json, reasoning_efforts_json, default_reasoning_effort, "
                    "settings_json, enabled, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        model_pk,
                        payload.provider_id,
                        payload.model_id,
                        payload.display_name,
                        payload.context_length,
                        payload.max_output,
                        json.dumps(payload.capabilities, ensure_ascii=False),
                        json.dumps(payload.reasoning_efforts, ensure_ascii=False),
                        payload.default_reasoning_effort,
                        json.dumps(payload.settings, ensure_ascii=False),
                        int(payload.enabled),
                        now,
                        now,
                    ),
                )
                conn.commit()
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                raise ApiError(
                    code="conflict",
                    message="该 Provider 下已存在相同 model_id 的模型",
                    status_code=409,
                ) from exc
            raise
        return self.get_model(model_pk)

    def update_model(self, model_pk: str, payload: ModelUpdate) -> ModelOut:
        self.get_model_row(model_pk)
        data = payload.model_dump(exclude_unset=True)
        assignments: list[str] = []
        values: list[Any] = []
        scalar_fields = ("display_name", "context_length", "max_output", "enabled")
        json_fields = {
            "capabilities": "capabilities_json",
            "reasoning_efforts": "reasoning_efforts_json",
            "settings": "settings_json",
        }
        for field in scalar_fields:
            if field in data:
                value = data[field]
                if value is not None:
                    assignments.append(f"{field}=?")
                    values.append(int(value) if field == "enabled" else value)
        for field, column in json_fields.items():
            if field in data and data[field] is not None:
                assignments.append(f"{column}=?")
                values.append(json.dumps(data[field], ensure_ascii=False))
        if "default_reasoning_effort" in data:
            assignments.append("default_reasoning_effort=?")
            values.append(data["default_reasoning_effort"])
        if assignments:
            assignments.append("updated_at=?")
            values.append(_now())
            values.append(model_pk)
            with self.db.connection() as conn:
                conn.execute(f"UPDATE models SET {', '.join(assignments)} WHERE id=?", values)
                conn.commit()
        return self.get_model(model_pk)

    def delete_model(self, model_pk: str) -> None:
        self.get_model_row(model_pk)
        with self.db.connection() as conn:
            conn.execute("DELETE FROM models WHERE id=?", (model_pk,))
            conn.commit()

    def reasoning_efforts(self, model_pk: str) -> ReasoningEffortsOut:
        model = self.get_model(model_pk)
        return ReasoningEffortsOut(
            model_id=model.model_id,
            reasoning_efforts=model.reasoning_efforts,
            default_reasoning_effort=model.default_reasoning_effort,
            preferred_effort="medium",
        )
