"""Provider/model CRUD and connection testing."""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import httpx

from .credentials import CredentialCipher
from .db import Database
from .errors import ApiError
from .schemas import (
    ModelCreate,
    ModelOut,
    ModelTestOut,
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


_VISION_MODEL_HINTS = (
    "gpt-4o",
    "gpt-4.1",
    "gpt-4.5",
    "gpt-5",
    "gpt-4-turbo",
    "gpt-4-vision",
    "claude-3",
    "claude-4",
    "claude-sonnet",
    "claude-opus",
    "claude-haiku",
    "gemini",
    "qwen-vl",
    "qwen2-vl",
    "qwen2.5-vl",
    "qwen3-vl",
    "qwen-omni",
    "glm-4v",
    "glm-4.1v",
    "glm-4.5v",
    "kimi-vl",
    "moonshot-v1-vision",
    "llava",
    "pixtral",
    "internvl",
    "minicpm-v",
    "doubao-vision",
    "doubao-seed",
    "step-1v",
    "step-1.5v",
    "grok-2-vision",
    "grok-4",
    "deepseek-vl",
)


def _looks_like_vision_model(model_id: str) -> bool:
    """Best-effort vision capability inference when /models has no modality metadata."""
    lowered = model_id.strip().lower()
    if "minimax" in lowered:
        match = re.search(r"minimax[\s\-_/]*m(\d+)(?:\.(\d+))?", lowered)
        if match:
            major = int(match.group(1))
            minor = int(match.group(2) or 0)
            if (major, minor) >= (3, 0):
                return True
    return any(hint in lowered for hint in _VISION_MODEL_HINTS)


def _provider_vision_hint(item: dict[str, Any]) -> bool | None:
    """Read explicit modality metadata when the provider exposes it."""
    raw_caps = item.get("capabilities")
    if isinstance(raw_caps, dict) and "vision" in raw_caps:
        return bool(raw_caps["vision"])
    for key in ("vision", "supports_vision"):
        if isinstance(item.get(key), bool):
            return bool(item[key])
    for key in ("modalities", "input_modalities", "supported_modalities"):
        value = item.get(key)
        if isinstance(value, dict):
            value = value.get("input") or value.get("inputs")
        if isinstance(value, list) and any(
            "image" in str(entry).lower() or "vision" in str(entry).lower() for entry in value
        ):
            return True
    architecture = item.get("architecture")
    if isinstance(architecture, dict):
        modality = architecture.get("modality") or architecture.get("input_modalities")
        if isinstance(modality, str) and (
            "image" in modality.lower() or "vision" in modality.lower()
        ):
            return True
        if isinstance(modality, list) and any(
            "image" in str(entry).lower() or "vision" in str(entry).lower() for entry in modality
        ):
            return True
    return None


DEFAULT_CONTEXT_LENGTH = 32768
_CONTEXT_FIELD_NAMES = (
    "context_length",
    "context_window",
    "max_context_length",
    "max_model_len",
    "max_input_tokens",
    "input_token_limit",
    "max_context_tokens",
    "contextLimit",
    "context_length_tokens",
    "contextLength",
    "context_limit",
    "context",
    "n_ctx",
    "ctx_size",
)
_OUTPUT_FIELD_NAMES = (
    "max_output",
    "max_output_tokens",
    "max_completion_tokens",
    "output_token_limit",
    "max_tokens",
    "maxOutputTokens",
)
_CONTEXT_CONTAINERS = ("limit", "limits", "top_provider", "architecture", "meta", "model_info")
_PROVIDER_CONTEXT_FALLBACKS = {
    "minimax": 1_000_000,
    "deepseek": 1_000_000,
}


def _parse_token_count(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, float) and value > 0:
        return int(value)
    if isinstance(value, str):
        text = value.strip().lower().replace(",", "").replace("_", "")
        if not text:
            return None
        match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([km])?", text)
        if match is None:
            return None
        number = float(match.group(1))
        suffix = match.group(2)
        if suffix == "m":
            number *= 1_000_000
        elif suffix == "k":
            number *= 1_000
        parsed = int(number)
        return parsed if parsed > 0 else None
    return None


def _first_token_count(values: Iterable[Any]) -> int | None:
    for value in values:
        parsed = _parse_token_count(value)
        if parsed is not None:
            return parsed
    return None


def _provider_context_hint(item: dict[str, Any]) -> int | None:
    value = _first_token_count(item.get(key) for key in _CONTEXT_FIELD_NAMES)
    if value is not None:
        return value
    for container_name in _CONTEXT_CONTAINERS:
        container = item.get(container_name)
        if not isinstance(container, dict):
            continue
        value = _first_token_count(container.get(key) for key in _CONTEXT_FIELD_NAMES)
        if value is not None:
            return value
        nested = container.get("context")
        if isinstance(nested, dict):
            value = _first_token_count(nested.get(key) for key in _CONTEXT_FIELD_NAMES)
            if value is not None:
                return value
    return None


def _provider_output_hint(item: dict[str, Any]) -> int | None:
    value = _first_token_count(item.get(key) for key in _OUTPUT_FIELD_NAMES)
    if value is not None:
        return value
    for container_name in _CONTEXT_CONTAINERS:
        container = item.get(container_name)
        if not isinstance(container, dict):
            continue
        value = _first_token_count(container.get(key) for key in _OUTPUT_FIELD_NAMES)
        if value is not None:
            return value
        nested = container.get("output")
        if isinstance(nested, dict):
            value = _first_token_count(nested.get(key) for key in _OUTPUT_FIELD_NAMES)
            if value is not None:
                return value
    return None


def _known_model_context(model_id: str) -> tuple[int | None, int | None]:
    """Known context window / max output for mainstream model families."""
    lowered = model_id.strip().lower().replace("_", "-")
    minimax_match = re.search(r"minimax[\s\-_/]*m(\d+)(?:\.(\d+))?", lowered)
    if minimax_match is not None:
        major = int(minimax_match.group(1))
        minor = int(minimax_match.group(2) or 0)
        if major >= 3:
            return 1_000_000, None
        if major == 2:
            if minor == 7:
                return 204_800, 131_072
            if minor == 5:
                return 196_608, 131_072
            return 204_800, 131_072
    if "deepseek-flash" in lowered or re.search(r"deepseek[\s\-_/]*v?4(?:\.\d+)?", lowered):
        return 1_000_000, 384_000
    if "deepseek" in lowered and any(
        marker in lowered for marker in ("chat", "reasoner", "v3", "v2", "r1")
    ):
        return 131_072, None
    if "gpt-4.1" in lowered:
        return 1_047_576, None
    if "gpt-4o" in lowered or "gpt-4-turbo" in lowered:
        return 128_000, None
    if re.search(r"(?:^|[/\-_])o[134](?:$|[\-_])", lowered):
        return 200_000, None
    if "claude" in lowered:
        return (1_000_000 if "1m" in lowered else 200_000), None
    if "gemini-1.5-pro" in lowered:
        return 2_000_000, None
    if "gemini" in lowered:
        return 1_000_000, None
    if "qwen-long" in lowered:
        return 10_000_000, None
    return None, None


def _provider_context_fallback(provider_row: Any, model_id: str) -> int | None:
    name = str(provider_row["name"] or "").lower()
    base_url = str(provider_row["base_url"] or "").lower()
    for key, context_window in _PROVIDER_CONTEXT_FALLBACKS.items():
        if key in name or key in base_url:
            return context_window
    return None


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
            raise ApiError(code="not_found", message="供应商不存在", status_code=404)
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
        reset_test_status = False
        if "name" in data and data["name"] is not None:
            assignments.append("name=?")
            values.append(data["name"])
        if "base_url" in data and data["base_url"] is not None:
            if data["base_url"] != row["base_url"]:
                reset_test_status = True
            assignments.append("base_url=?")
            values.append(data["base_url"])
        if "headers" in data and data["headers"] is not None:
            headers_json = json.dumps(data["headers"], ensure_ascii=False)
            if headers_json != row["headers_json"]:
                reset_test_status = True
            assignments.append("headers_json=?")
            values.append(headers_json)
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
                reset_test_status = True
            if assignments:
                if reset_test_status:
                    assignments.append("last_test_status=NULL")
                    assignments.append("last_test_at=NULL")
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

    def embed_texts(self, model_pk: str, texts: list[str]) -> list[list[float]]:
        """Create embeddings via an OpenAI-compatible /embeddings endpoint."""
        if not texts:
            return []
        model = self.get_model_row(model_pk)
        if not bool(model["enabled"]):
            raise ApiError(code="validation", message="嵌入模型未启用", status_code=422)
        provider = self.get_provider_row(model["provider_id"])
        if not bool(provider["enabled"]):
            raise ApiError(code="validation", message="嵌入模型所属供应商未启用", status_code=422)
        headers = _json_loads(provider["headers_json"], {})
        api_key = self._decrypt_provider_key(provider)
        if api_key:
            headers = {**headers, "Authorization": f"Bearer {api_key}"}
        headers = {**headers, "Content-Type": "application/json"}
        body: dict[str, Any] = {"model": str(model["model_id"]), "input": list(texts)}
        extra = _json_loads(provider["extra_params_json"], {})
        if isinstance(extra, dict):
            for key, value in extra.items():
                body.setdefault(key, value)
        url = f"{str(provider['base_url']).rstrip('/')}/embeddings"
        try:
            with httpx.Client(timeout=90.0) as client:
                response = client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise ApiError(
                code="embedding.request_failed",
                message=f"嵌入服务请求失败: {type(exc).__name__}",
                status_code=502,
                retryable=True,
            ) from exc
        if response.status_code < 200 or response.status_code >= 300:
            detail = response.text[:300]
            raise ApiError(
                code="embedding.request_failed",
                message=f"嵌入服务返回 HTTP {response.status_code}: {detail}",
                status_code=502,
                retryable=response.status_code >= 500 or response.status_code == 429,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ApiError(
                code="embedding.invalid_response",
                message="嵌入服务返回了非 JSON 响应",
                status_code=502,
            ) from exc
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list):
            raise ApiError(
                code="embedding.invalid_response",
                message="嵌入服务响应缺少 data 数组",
                status_code=502,
            )
        ordered: list[tuple[int, list[float]]] = []
        for index, item in enumerate(data):
            if not isinstance(item, dict):
                continue
            position = item.get("index", index)
            embedding = item.get("embedding")
            if not isinstance(position, int) or not isinstance(embedding, list):
                continue
            try:
                vector = [float(value) for value in embedding]
            except (TypeError, ValueError):
                continue
            if vector:
                ordered.append((position, vector))
        ordered.sort(key=lambda pair: pair[0])
        vectors = [vector for _position, vector in ordered]
        if len(vectors) != len(texts):
            raise ApiError(
                code="embedding.invalid_response",
                message=f"嵌入服务返回数量不匹配：期望 {len(texts)}，实际 {len(vectors)}",
                status_code=502,
            )
        dimensions = {len(vector) for vector in vectors}
        if len(dimensions) != 1:
            raise ApiError(
                code="embedding.invalid_response",
                message="嵌入服务返回的向量维度不一致",
                status_code=502,
            )
        return vectors

    def rerank_texts(
        self, model_pk: str, query: str, documents: list[str], top_n: int
    ) -> list[tuple[int, float]]:
        """Rank query/document pairs through an OpenAI-compatible /rerank endpoint."""
        if not documents or top_n <= 0:
            return []
        model = self.get_model_row(model_pk)
        if not bool(model["enabled"]):
            raise ApiError(code="validation", message="Reranker 模型未启用", status_code=422)
        provider = self.get_provider_row(model["provider_id"])
        if not bool(provider["enabled"]):
            raise ApiError(
                code="validation", message="Reranker 模型所属供应商未启用", status_code=422
            )
        headers = _json_loads(provider["headers_json"], {})
        api_key = self._decrypt_provider_key(provider)
        if api_key:
            headers = {**headers, "Authorization": f"Bearer {api_key}"}
        headers = {**headers, "Content-Type": "application/json"}
        body: dict[str, Any] = {
            "model": str(model["model_id"]),
            "query": query,
            "documents": list(documents),
            "top_n": min(top_n, len(documents)),
            "return_documents": False,
        }
        extra = _json_loads(provider["extra_params_json"], {})
        if isinstance(extra, dict):
            for key, value in extra.items():
                body.setdefault(key, value)
        url = f"{str(provider['base_url']).rstrip('/')}/rerank"
        try:
            with httpx.Client(timeout=120.0) as client:
                response = client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise ApiError(
                code="rerank.request_failed",
                message=f"Reranker 服务请求失败: {type(exc).__name__}",
                status_code=502,
                retryable=True,
            ) from exc
        if response.status_code < 200 or response.status_code >= 300:
            raise ApiError(
                code="rerank.request_failed",
                message=f"Reranker 服务返回 HTTP {response.status_code}",
                status_code=502,
                retryable=response.status_code >= 500 or response.status_code == 429,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise ApiError(
                code="rerank.invalid_response",
                message="Reranker 返回了非 JSON 响应",
                status_code=502,
            ) from exc
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            raise ApiError(
                code="rerank.invalid_response",
                message="Reranker 响应缺少 results 数组",
                status_code=502,
            )
        ranked: list[tuple[int, float]] = []
        seen: set[int] = set()
        for item in results:
            if not isinstance(item, dict):
                continue
            index = item.get("index")
            score = item.get("relevance_score")
            if not isinstance(index, int) or not 0 <= index < len(documents) or index in seen:
                continue
            try:
                relevance = float(score)
            except (TypeError, ValueError):
                continue
            seen.add(index)
            ranked.append((index, relevance))
        if len(ranked) != len(documents):
            raise ApiError(
                code="rerank.invalid_response",
                message=f"Reranker 返回数量不匹配：期望 {len(documents)}，实际 {len(ranked)}",
                status_code=502,
            )
        ranked.sort(key=lambda item: item[1], reverse=True)
        return ranked[:top_n]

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
            message = f"无法连接供应商: {type(exc).__name__}"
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

    def discover_models(self, provider_id: str) -> list[ModelOut]:
        """Fetch available models from the provisioner's OpenAI-compatible /models."""
        row = self.get_provider_row(provider_id)
        headers = _json_loads(row["headers_json"], {})
        api_key = self._decrypt_provider_key(row)
        if api_key:
            headers = {**headers, "Authorization": f"Bearer {api_key}"}
        url = f"{str(row['base_url']).rstrip('/')}/models"
        try:
            with httpx.Client(timeout=20.0) as client:
                response = client.get(url, headers=headers)
            if response.status_code >= 400:
                raise ApiError(
                    code="provider.discovery_failed",
                    message=f"获取模型列表失败: HTTP {response.status_code}",
                    status_code=502,
                )
            payload = response.json()
        except ApiError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise ApiError(
                code="provider.discovery_failed",
                message=f"获取模型列表失败: {type(exc).__name__}",
                status_code=502,
            ) from exc

        if isinstance(payload, dict):
            raw_models = payload.get("data", payload.get("models", []))
        else:
            raw_models = payload
        if not isinstance(raw_models, list):
            raw_models = []

        now = _now()
        with self.db.connection() as conn:
            for item in raw_models:
                if not isinstance(item, dict):
                    continue
                model_id = item.get("id") or item.get("model") or item.get("name")
                if not isinstance(model_id, str) or not model_id.strip():
                    continue
                model_id = model_id.strip()
                vision_hint = _provider_vision_hint(item)
                inferred_vision = (
                    vision_hint if vision_hint is not None else _looks_like_vision_model(model_id)
                )
                explicit_context = _provider_context_hint(item)
                explicit_output = _provider_output_hint(item)
                known_context, known_output = _known_model_context(model_id)
                inferred_context = (
                    known_context
                    or _provider_context_fallback(row, model_id)
                    or DEFAULT_CONTEXT_LENGTH
                )
                context_length = explicit_context or inferred_context
                max_output = explicit_output or known_output
                existing = conn.execute(
                    "SELECT id, context_length, max_output, capabilities_json FROM models "
                    "WHERE provider_id=? AND model_id=?",
                    (provider_id, model_id),
                ).fetchone()
                if existing is not None:
                    existing_caps = _json_loads(existing["capabilities_json"], {})
                    if not isinstance(existing_caps, dict):
                        existing_caps = {}
                    updates: list[str] = []
                    values: list[Any] = []
                    existing_context = existing["context_length"]
                    if explicit_context is not None:
                        if existing_context is None or int(existing_context) != explicit_context:
                            updates.append("context_length=?")
                            values.append(explicit_context)
                    elif (
                        existing_context is not None
                        and int(existing_context) == DEFAULT_CONTEXT_LENGTH
                        and inferred_context != DEFAULT_CONTEXT_LENGTH
                    ):
                        # Upgrade legacy 32K defaults when we can infer the real window.
                        updates.append("context_length=?")
                        values.append(inferred_context)
                    if max_output is not None:
                        existing_output = existing["max_output"]
                        if existing_output is None or (
                            explicit_output is not None and int(existing_output) != explicit_output
                        ):
                            updates.append("max_output=?")
                            values.append(max_output)
                    caps_changed = False
                    if existing_caps.get("vision") is not True and inferred_vision:
                        existing_caps["vision"] = True
                        caps_changed = True
                    if caps_changed:
                        updates.append("capabilities_json=?")
                        values.append(json.dumps(existing_caps, ensure_ascii=False))
                    if updates:
                        updates.append("updated_at=?")
                        values.append(now)
                        values.append(existing["id"])
                        conn.execute(
                            f"UPDATE models SET {', '.join(updates)} WHERE id=?",
                            values,
                        )
                    continue
                display_name = item.get("display_name") or item.get("name") or model_id
                raw_caps = item.get("capabilities")
                capabilities = dict(raw_caps) if isinstance(raw_caps, dict) else {}
                default_reasoning = bool(
                    capabilities.get("reasoning")
                    or "reason" in model_id.lower()
                    or model_id.lower().startswith(("o1", "o3", "o4"))
                )
                capabilities.setdefault("tool_calling", True)
                capabilities.setdefault("streaming", True)
                capabilities["vision"] = (
                    bool(capabilities["vision"])
                    if "vision" in capabilities
                    else bool(inferred_vision)
                )
                capabilities.setdefault("reasoning", default_reasoning)
                raw_efforts = item.get("reasoning_efforts") or item.get(
                    "supported_reasoning_efforts"
                )
                if isinstance(raw_efforts, list):
                    reasoning_efforts = [str(effort) for effort in raw_efforts if effort]
                elif default_reasoning:
                    reasoning_efforts = ["low", "medium", "high"]
                else:
                    reasoning_efforts = []
                default_effort = item.get("default_reasoning_effort")
                if not isinstance(default_effort, str) or not default_effort:
                    default_effort = (
                        "medium"
                        if "medium" in reasoning_efforts
                        else (reasoning_efforts[0] if reasoning_efforts else None)
                    )
                settings = item.get("settings")
                settings = dict(settings) if isinstance(settings, dict) else {}
                conn.execute(
                    "INSERT INTO models("
                    "id, provider_id, model_id, display_name, context_length, max_output, "
                    "capabilities_json, reasoning_efforts_json, default_reasoning_effort, "
                    "settings_json, enabled, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
                    (
                        f"mdl_{uuid.uuid4().hex}",
                        provider_id,
                        model_id,
                        str(display_name),
                        context_length,
                        max_output,
                        json.dumps(capabilities, ensure_ascii=False),
                        json.dumps(reasoning_efforts, ensure_ascii=False),
                        default_effort,
                        json.dumps(settings, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
            conn.commit()
        return self.list_models(provider_id)

    @staticmethod
    def _first_positive_int(*values: Any, default: int | None) -> int | None:
        for value in values:
            if isinstance(value, bool):
                continue
            if isinstance(value, int) and value > 0:
                return value
            if isinstance(value, float) and value > 0:
                return int(value)
            if isinstance(value, str) and value.strip().isdigit() and int(value) > 0:
                return int(value)
        return default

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
                    "SELECT * FROM models WHERE provider_id=? ORDER BY rowid",
                    (provider_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM models ORDER BY rowid").fetchall()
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
                    message="该供应商下已存在相同 model_id 的模型",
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

    def test_model(self, model_pk: str) -> ModelTestOut:
        """Test connectivity and availability of one specific model via chat completions."""
        model = self.get_model_row(model_pk)
        provider = self.get_provider_row(model["provider_id"])
        headers = _json_loads(provider["headers_json"], {})
        api_key = self._decrypt_provider_key(provider)
        if api_key:
            headers = {**headers, "Authorization": f"Bearer {api_key}"}
        headers = {**headers, "Content-Type": "application/json"}
        url = f"{str(provider['base_url']).rstrip('/')}/chat/completions"
        body = {
            "model": model["model_id"],
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 8,
            "stream": False,
        }
        started = time.perf_counter()
        ok = False
        status_code: int | None = None
        message = "模型连接失败"
        try:
            with httpx.Client(timeout=20.0) as client:
                response = client.post(url, headers=headers, json=body)
            status_code = response.status_code
            if 200 <= status_code < 300:
                ok = True
                message = "模型连接成功"
            else:
                detail = ""
                try:
                    payload = response.json()
                    if isinstance(payload, dict):
                        error = payload.get("error")
                        if isinstance(error, dict):
                            detail = str(error.get("message") or error.get("code") or "")
                        elif isinstance(error, str):
                            detail = error
                        else:
                            detail = str(payload.get("message") or "")
                except ValueError:
                    detail = ""
                message = f"HTTP {status_code}" + (f": {detail[:200]}" if detail else "")
        except httpx.HTTPError as exc:
            message = f"无法连接模型服务: {type(exc).__name__}"
        latency_ms = int((time.perf_counter() - started) * 1000)
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE provider_configs SET last_test_status=?, last_test_at=?, updated_at=? "
                "WHERE id=?",
                ("ok" if ok else "failed", now, now, provider["id"]),
            )
            conn.commit()
        return ModelTestOut(ok=ok, status_code=status_code, latency_ms=latency_ms, message=message)

    def reasoning_efforts(self, model_pk: str) -> ReasoningEffortsOut:
        model = self.get_model(model_pk)
        return ReasoningEffortsOut(
            model_id=model.model_id,
            reasoning_efforts=model.reasoning_efforts,
            default_reasoning_effort=model.default_reasoning_effort,
            preferred_effort="medium",
        )
