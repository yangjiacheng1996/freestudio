"""RAG knowledge base ingestion, indexing, retrieval and management (clauses 58-64).

The module keeps swap-friendly abstractions for keyword search, vector storage and
embeddings.  The first-release implementations use SQLite FTS5 (BM25), sqlite-vec
vector distance functions over BLOBs in the single main database, and the existing
Provider configuration for OpenAI-compatible embeddings.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import math
import re
import shutil
import struct
import uuid
import zipfile
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from freechain.tools import Tool, ToolException

from .config import StoragePaths
from .db import Database
from .errors import ApiError
from .providers import ProviderService
from .schemas import (
    AgentKnowledgeBasesOut,
    RagChunkOut,
    RagDocumentCreateIn,
    RagDocumentDetailOut,
    RagDocumentOut,
    RagDocumentUpdateIn,
    RagExportOut,
    RagKnowledgeBaseCreateIn,
    RagKnowledgeBaseOut,
    RagKnowledgeBaseUpdateIn,
    RagReindexOut,
    RagSearchIn,
    RagSearchOut,
    RagSearchResultOut,
)

SUPPORTED_EXTENSIONS: tuple[str, ...] = (
    ".md",
    ".markdown",
    ".txt",
    ".pdf",
    ".docx",
    ".html",
    ".htm",
)
MAX_DOCUMENT_BYTES = 20 * 1024 * 1024
EMBED_BATCH_SIZE = 32
EMBED_MODEL_DIMENSION_UNSET = 0
_SEARCH_TERM_RE = re.compile(r"[A-Za-z0-9_]+|[\u3400-\u4dbf\u4e00-\u9fff]+")
_CHUNK_BOUNDARY_RE = re.compile(r"\n|[。！？.!?;；]\s*")
_DOCX_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _name_key(name: str) -> str:
    import unicodedata

    return unicodedata.normalize("NFKC", name).casefold()


def _decode_base64(value: str) -> bytes:
    raw = value.strip()
    if raw.startswith("data:") and "," in raw:
        raw = raw.split(",", 1)[1]
    try:
        return base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ApiError(
            code="validation",
            message="上传内容不是合法的 base64 数据",
            status_code=422,
        ) from exc


def _safe_filename(filename: str) -> str:
    value = filename.replace("\\", "/").split("/")[-1].strip()
    value = "".join(ch for ch in value if ch >= " " and ch != "\x7f")
    if not value or value in (".", ".."):
        raise ApiError(code="validation", message="文件名无效", status_code=422)
    if len(value) > 255:
        raise ApiError(code="validation", message="文件名过长", status_code=422)
    suffix = Path(value).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ApiError(
            code="validation",
            message=(
                "不支持的文档格式；首版支持 Markdown、TXT、PDF、DOCX 与 HTML"
                f"（收到 {suffix or '无扩展名'}）"
            ),
            status_code=422,
        )
    return value


def _guess_mime(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    return {
        ".md": "text/markdown",
        ".markdown": "text/markdown",
        ".txt": "text/plain",
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".html": "text/html",
        ".htm": "text/html",
    }.get(suffix, "application/octet-stream")


class _HtmlTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        lowered = tag.lower()
        if lowered in ("script", "style", "noscript"):
            self._skip_depth += 1
        elif lowered in ("p", "div", "li", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lowered = tag.lower()
        if lowered in ("script", "style", "noscript") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif lowered in ("p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"):
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self.parts.append(data)

    def text(self) -> str:
        raw = "".join(self.parts)
        lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in raw.split("\n")]
        cleaned: list[str] = []
        for line in lines:
            if line:
                cleaned.append(line)
            elif cleaned and cleaned[-1] != "":
                cleaned.append("")
        return "\n".join(cleaned).strip()


def parse_document(filename: str, raw: bytes, parser_strategy: str = "auto") -> str:
    """Extract plain text from a supported document format."""
    parser_suffixes = {
        "text": ".txt",
        "markdown": ".md",
        "html": ".html",
        "pdf": ".pdf",
        "docx": ".docx",
    }
    suffix = (
        parser_suffixes.get(parser_strategy, Path(filename).suffix.lower())
        if parser_strategy != "auto"
        else Path(filename).suffix.lower()
    )
    if parser_strategy != "auto" and parser_strategy not in parser_suffixes:
        raise ApiError(
            code="validation", message=f"未知的解析策略: {parser_strategy}", status_code=422
        )
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ApiError(code="validation", message=f"不支持的文档格式: {suffix}", status_code=422)
    if len(raw) > MAX_DOCUMENT_BYTES:
        raise ApiError(
            code="validation",
            message=f"文档过大（上限 {MAX_DOCUMENT_BYTES // (1024 * 1024)}MB）",
            status_code=422,
        )
    if suffix in (".txt", ".md", ".markdown"):
        text = raw.decode("utf-8-sig", errors="replace")
    elif suffix in (".html", ".htm"):
        parser = _HtmlTextExtractor()
        parser.feed(raw.decode("utf-8-sig", errors="replace"))
        parser.close()
        text = parser.text()
    elif suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except Exception as exc:  # pragma: no cover - dependency is locked
            raise ApiError(
                code="rag.parser_unavailable",
                message=f"PDF 解析组件不可用: {type(exc).__name__}",
                status_code=500,
            ) from exc
        try:
            reader = PdfReader(io.BytesIO(raw))
            pages = [page.extract_text() or "" for page in reader.pages]
        except Exception as exc:
            raise ApiError(
                code="rag.parse_failed",
                message=f"PDF 解析失败: {type(exc).__name__}: {exc}",
                status_code=422,
            ) from exc
        text = "\n\n".join(pages)
    elif suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                info = archive.getinfo("word/document.xml")
                if info.file_size > MAX_DOCUMENT_BYTES * 4:
                    raise ApiError(
                        code="validation",
                        message="DOCX 文档解压体积过大，已拒绝解析",
                        status_code=422,
                    )
                xml_bytes = archive.read("word/document.xml")
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(
                code="rag.parse_failed",
                message=f"DOCX 解析失败: {type(exc).__name__}",
                status_code=422,
            ) from exc
        try:
            root = ElementTree.fromstring(xml_bytes)
        except ElementTree.ParseError as exc:
            raise ApiError(
                code="rag.parse_failed",
                message=f"DOCX 文档结构损坏: {exc}",
                status_code=422,
            ) from exc
        paragraphs: list[str] = []
        for paragraph in root.iter(f"{{{_DOCX_NS}}}p"):
            parts = [node.text or "" for node in paragraph.iter(f"{{{_DOCX_NS}}}t")]
            line = "".join(parts).strip()
            if line:
                paragraphs.append(line)
        text = "\n".join(paragraphs)
    else:  # pragma: no cover - guarded above
        raise ApiError(code="validation", message=f"不支持的文档格式: {suffix}", status_code=422)
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ApiError(code="validation", message="文档解析结果为空", status_code=422)
    return text


@dataclass(frozen=True)
class ChunkDraft:
    chunk_index: int
    content: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class ChunkRecord:
    chunk_id: str
    kb_id: str
    document_id: str
    chunk_index: int
    content: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class VectorRecord:
    chunk_id: str
    kb_id: str
    vector: list[float]


@dataclass(frozen=True)
class SearchHit:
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


def chunk_text(text: str, chunk_size: int, overlap: int) -> list[ChunkDraft]:
    """Split text into overlapping character chunks preferring natural boundaries."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be >= 0 and < chunk_size")
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    length = len(normalized)
    drafts: list[ChunkDraft] = []
    raw_start = 0
    index = 0
    min_boundary_span = max(1, chunk_size // 2)
    while raw_start < length:
        hard_end = min(raw_start + chunk_size, length)
        end = hard_end
        if hard_end < length:
            best_end = -1
            floor = raw_start + min_boundary_span
            for match in _CHUNK_BOUNDARY_RE.finditer(normalized, raw_start, hard_end):
                if match.end() >= floor:
                    best_end = match.end()
            if best_end > raw_start:
                end = best_end
        start = raw_start
        while start < end and normalized[start].isspace():
            start += 1
        trimmed_end = end
        while trimmed_end > start and normalized[trimmed_end - 1].isspace():
            trimmed_end -= 1
        if trimmed_end > start:
            drafts.append(
                ChunkDraft(
                    chunk_index=index,
                    content=normalized[start:trimmed_end],
                    char_start=start,
                    char_end=trimmed_end,
                )
            )
            index += 1
        if end >= length:
            break
        next_start = end - overlap
        if next_start <= raw_start:
            next_start = raw_start + 1
        raw_start = next_start
    return drafts


def _serialize_vector(vector: Sequence[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *[float(value) for value in vector])


def _deserialize_vector(blob: bytes) -> list[float]:
    if not blob:
        return []
    count = len(blob) // 4
    return list(struct.unpack(f"<{count}f", blob[: count * 4]))


def _cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return -1.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if norm_left == 0 or norm_right == 0:
        return 0.0
    return dot / (norm_left * norm_right)


# -- abstract storage / embedding interfaces --------------------------------


class KeywordSearch(ABC):
    """Full-text keyword index abstraction (SQLite FTS5 in the first release)."""

    @abstractmethod
    def index_chunks(self, chunks: Sequence[ChunkRecord]) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete_chunks(self, chunk_ids: Iterable[str]) -> None:
        raise NotImplementedError

    @abstractmethod
    def search(self, query: str, kb_ids: Sequence[str], top_k: int) -> list[SearchHit]:
        raise NotImplementedError


class VectorStore(ABC):
    """Semantic vector store abstraction (SQLite + sqlite-vec in the first release)."""

    @abstractmethod
    def upsert(self, model_pk: str, records: Sequence[VectorRecord]) -> None:
        raise NotImplementedError

    @abstractmethod
    def delete_chunks(self, chunk_ids: Iterable[str]) -> None:
        raise NotImplementedError

    @abstractmethod
    def search(
        self,
        query_vector: Sequence[float],
        kb_ids: Sequence[str],
        model_pk: str,
        top_k: int,
    ) -> list[SearchHit]:
        raise NotImplementedError


class EmbeddingProvider(ABC):
    """Embedding generation abstraction bound to one configured model."""

    model_pk: str

    @abstractmethod
    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise NotImplementedError


class ProviderEmbeddingProvider(EmbeddingProvider):
    """OpenAI-compatible embedding provider backed by ProviderService."""

    def __init__(self, providers: ProviderService, model_pk: str) -> None:
        self.providers = providers
        self.model_pk = model_pk

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return self.providers.embed_texts(self.model_pk, list(texts))


class RerankerProvider(ABC):
    """Query/document relevance ranking abstraction."""

    model_pk: str

    @abstractmethod
    def rerank(self, query: str, documents: Sequence[str], top_n: int) -> list[tuple[int, float]]:
        raise NotImplementedError


class ProviderRerankerProvider(RerankerProvider):
    """OpenAI-compatible rerank provider backed by ProviderService."""

    def __init__(self, providers: ProviderService, model_pk: str) -> None:
        self.providers = providers
        self.model_pk = model_pk

    def rerank(self, query: str, documents: Sequence[str], top_n: int) -> list[tuple[int, float]]:
        return self.providers.rerank_texts(self.model_pk, query, list(documents), top_n)


# -- SQLite FTS5 implementation ---------------------------------------------


def _fts_terms(query: str) -> list[str]:
    return [match.group(0) for match in _SEARCH_TERM_RE.finditer(query)]


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class SqliteFts5KeywordSearch(KeywordSearch):
    """SQLite FTS5 trigram keyword index with BM25 ranking.

    Trigram tokenization handles CJK text for terms of three or more characters;
    shorter queries fall back to escaped substring matching over the chunk table.
    """

    def __init__(self, db: Database) -> None:
        self.db = db

    def index_chunks(self, chunks: Sequence[ChunkRecord]) -> None:
        if not chunks:
            return
        with self.db.connection() as conn:
            conn.executemany(
                "INSERT INTO rag_chunks_fts(chunk_id, content) VALUES(?, ?)",
                [(chunk.chunk_id, chunk.content) for chunk in chunks],
            )
            conn.commit()

    def delete_chunks(self, chunk_ids: Iterable[str]) -> None:
        ids = [str(item) for item in chunk_ids if item]
        if not ids:
            return
        with self.db.connection() as conn:
            for offset in range(0, len(ids), 500):
                batch = ids[offset : offset + 500]
                placeholders = ",".join("?" for _ in batch)
                conn.execute(
                    f"DELETE FROM rag_chunks_fts WHERE chunk_id IN ({placeholders})",
                    tuple(batch),
                )
            conn.commit()

    def _hit_from_row(self, row: Any, score: float) -> SearchHit:
        return SearchHit(
            kb_id=str(row["kb_id"]),
            kb_name=str(row["kb_name"]),
            document_id=str(row["document_id"]),
            document_title=str(row["document_title"]),
            chunk_id=str(row["chunk_id"]),
            chunk_index=int(row["chunk_index"]),
            content=str(row["content"]),
            score=float(score),
            char_start=int(row["char_start"]),
            char_end=int(row["char_end"]),
        )

    def search(self, query: str, kb_ids: Sequence[str], top_k: int) -> list[SearchHit]:
        cleaned = query.strip()
        if not cleaned or not kb_ids or top_k <= 0:
            return []
        terms = _fts_terms(cleaned)
        if not terms:
            terms = [cleaned]
        placeholders = ",".join("?" for _ in kb_ids)
        use_fts = all(len(term) >= 3 for term in terms)
        with self.db.connection() as conn:
            if use_fts:
                match_query = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)
                try:
                    rows = conn.execute(
                        "SELECT c.id AS chunk_id, c.kb_id, c.document_id, c.chunk_index, "
                        "c.content, c.char_start, c.char_end, d.title AS document_title, "
                        "kb.name AS kb_name, bm25(rag_chunks_fts) AS rank "
                        "FROM rag_chunks_fts "
                        "JOIN rag_chunks c ON c.id = rag_chunks_fts.chunk_id "
                        "JOIN rag_documents d ON d.id = c.document_id "
                        "JOIN knowledge_bases kb ON kb.id = c.kb_id "
                        f"WHERE rag_chunks_fts MATCH ? AND c.kb_id IN ({placeholders}) "
                        "ORDER BY rank LIMIT ?",
                        (match_query, *kb_ids, top_k),
                    ).fetchall()
                except Exception:
                    rows = []
                if rows:
                    return [
                        self._hit_from_row(row, max(0.0, -float(row["rank"] or 0.0)))
                        for row in rows
                    ]
            conditions = []
            params: list[Any] = []
            for term in terms:
                conditions.append("LOWER(c.content) LIKE ? ESCAPE '\\'")
                params.append(f"%{_like_escape(term.casefold())}%")
            like_sql = (
                "SELECT c.id AS chunk_id, c.kb_id, c.document_id, c.chunk_index, "
                "c.content, c.char_start, c.char_end, d.title AS document_title, "
                "kb.name AS kb_name "
                "FROM rag_chunks c "
                "JOIN rag_documents d ON d.id = c.document_id "
                "JOIN knowledge_bases kb ON kb.id = c.kb_id "
                f"WHERE c.kb_id IN ({placeholders}) AND " + " AND ".join(conditions) + " LIMIT ?"
            )
            rows = conn.execute(like_sql, (*kb_ids, *params, max(top_k * 8, 50))).fetchall()
        lowered_terms = [term.casefold() for term in terms]
        scored: list[tuple[float, SearchHit]] = []
        for row in rows:
            content_lower = str(row["content"]).casefold()
            occurrences = sum(content_lower.count(term) for term in lowered_terms)
            score = float(occurrences) + 1.0 / (1.0 + float(row["chunk_index"]))
            scored.append((score, self._hit_from_row(row, score)))
        scored.sort(key=lambda item: (-item[0], item[1].document_id, item[1].chunk_index))
        return [hit for _score, hit in scored[:top_k]]


# -- SQLite + sqlite-vec implementation -------------------------------------


class SqliteVecVectorStore(VectorStore):
    """Vector storage in SQLite using sqlite-vec cosine distance functions."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def upsert(self, model_pk: str, records: Sequence[VectorRecord]) -> None:
        if not records:
            return
        now = _now()
        with self.db.connection() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO rag_embeddings("
                "chunk_id, kb_id, model_pk, dimension, vector, created_at) "
                "VALUES(?, ?, ?, ?, ?, ?)",
                [
                    (
                        record.chunk_id,
                        record.kb_id,
                        model_pk,
                        len(record.vector),
                        _serialize_vector(record.vector),
                        now,
                    )
                    for record in records
                ],
            )
            conn.commit()

    def delete_chunks(self, chunk_ids: Iterable[str]) -> None:
        ids = [str(item) for item in chunk_ids if item]
        if not ids:
            return
        with self.db.connection() as conn:
            for offset in range(0, len(ids), 500):
                batch = ids[offset : offset + 500]
                placeholders = ",".join("?" for _ in batch)
                conn.execute(
                    f"DELETE FROM rag_embeddings WHERE chunk_id IN ({placeholders})",
                    tuple(batch),
                )
            conn.commit()

    def clear_knowledge_base(self, kb_id: str) -> None:
        with self.db.connection() as conn:
            conn.execute("DELETE FROM rag_embeddings WHERE kb_id=?", (kb_id,))
            conn.commit()

    def search(
        self,
        query_vector: Sequence[float],
        kb_ids: Sequence[str],
        model_pk: str,
        top_k: int,
    ) -> list[SearchHit]:
        if not query_vector or not kb_ids or top_k <= 0:
            return []
        placeholders = ",".join("?" for _ in kb_ids)
        dimension = len(query_vector)
        base_select = (
            "SELECT e.chunk_id, e.kb_id, e.dimension, e.vector, "
            "c.document_id, c.chunk_index, c.content, c.char_start, c.char_end, "
            "d.title AS document_title, kb.name AS kb_name "
            "FROM rag_embeddings e "
            "JOIN rag_chunks c ON c.id = e.chunk_id "
            "JOIN rag_documents d ON d.id = c.document_id "
            "JOIN knowledge_bases kb ON kb.id = c.kb_id "
            f"WHERE e.model_pk = ? AND e.dimension = ? AND e.kb_id IN ({placeholders})"
        )
        with self.db.connection() as conn:
            if self.db.vector_enabled:
                try:
                    rows = conn.execute(
                        base_select + " ORDER BY vec_distance_cosine(e.vector, ?) ASC LIMIT ?",
                        (model_pk, dimension, *kb_ids, _serialize_vector(query_vector), top_k),
                    ).fetchall()
                    results: list[SearchHit] = []
                    for row in rows:
                        blob = row["vector"]
                        vector = _deserialize_vector(bytes(blob)) if blob is not None else []
                        score = _cosine_similarity(query_vector, vector)
                        results.append(self._row_to_hit(row, score))
                    return results
                except Exception:
                    pass
            rows = conn.execute(
                base_select + " LIMIT ?",
                (model_pk, dimension, *kb_ids, max(top_k * 20, 200)),
            ).fetchall()
        scored: list[tuple[float, SearchHit]] = []
        for row in rows:
            vector = _deserialize_vector(bytes(row["vector"]))
            score = _cosine_similarity(query_vector, vector)
            scored.append((score, self._row_to_hit(row, score)))
        scored.sort(key=lambda item: -item[0])
        return [hit for _score, hit in scored[:top_k]]

    @staticmethod
    def _row_to_hit(row: Any, score: float) -> SearchHit:
        return SearchHit(
            kb_id=str(row["kb_id"]),
            kb_name=str(row["kb_name"]),
            document_id=str(row["document_id"]),
            document_title=str(row["document_title"]),
            chunk_id=str(row["chunk_id"]),
            chunk_index=int(row["chunk_index"]),
            content=str(row["content"]),
            score=float(score),
            char_start=int(row["char_start"]),
            char_end=int(row["char_end"]),
        )


class RagService:
    """Knowledge base management, ingestion, indexing and retrieval service."""

    def __init__(
        self,
        db: Database,
        paths: StoragePaths,
        providers: ProviderService,
        *,
        keyword_search: KeywordSearch | None = None,
        vector_store: VectorStore | None = None,
        embedding_provider_factory: Callable[[str], EmbeddingProvider] | None = None,
        reranker_provider_factory: Callable[[str], RerankerProvider] | None = None,
    ) -> None:
        self.db = db
        self.paths = paths
        self.providers = providers
        self.keyword_search = keyword_search or SqliteFts5KeywordSearch(db)
        self.vector_store = vector_store or SqliteVecVectorStore(db)
        self.embedding_provider_factory = embedding_provider_factory or (
            lambda model_pk: ProviderEmbeddingProvider(self.providers, model_pk)
        )
        self.reranker_provider_factory = reranker_provider_factory or (
            lambda model_pk: ProviderRerankerProvider(self.providers, model_pk)
        )

    # -- model / remote egress validation ------------------------------------

    def _model_info_row(self, model_pk: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT m.id, m.model_id, m.display_name, m.enabled AS model_enabled, "
                "m.provider_id, p.name AS provider_name, p.is_local AS provider_is_local, "
                "p.enabled AS provider_enabled "
                "FROM models m JOIN provider_configs p ON p.id = m.provider_id "
                "WHERE m.id = ?",
                (model_pk,),
            ).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="模型不存在", status_code=404)
        return row

    def _validate_embedding_model(self, model_pk: str | None, allow_remote: bool) -> Any | None:
        if not model_pk:
            return None
        row = self._model_info_row(model_pk)
        if not bool(row["model_enabled"]) or not bool(row["provider_enabled"]):
            raise ApiError(
                code="validation",
                message="嵌入模型或其所属供应商未启用",
                status_code=422,
            )
        if not bool(row["provider_is_local"]) and not allow_remote:
            raise ApiError(
                code="rag.remote_embedding_consent_required",
                message="所选嵌入模型属于远程供应商，需要明确确认数据外发",
                hint="请勾选确认：文档内容与检索查询将发送到对应远程嵌入供应商。",
                status_code=422,
            )
        return row

    def _check_remote_consent(self, kb_row: Any) -> None:
        model_pk = kb_row["embedding_model_pk"]
        if not model_pk:
            return
        row = self._model_info_row(str(model_pk))
        if not bool(row["provider_is_local"]) and not bool(kb_row["allow_remote_embedding"]):
            raise ApiError(
                code="rag.remote_embedding_consent_required",
                message="该知识库使用远程嵌入模型但尚未确认数据外发",
                hint="请在知识库设置中确认允许将文档内容与检索查询发送到远程嵌入供应商。",
                status_code=422,
            )

    def _validate_reranker_model(self, model_pk: str | None, allow_remote: bool) -> Any | None:
        if not model_pk:
            return None
        row = self._model_info_row(model_pk)
        if not bool(row["model_enabled"]) or not bool(row["provider_enabled"]):
            raise ApiError(
                code="validation", message="Reranker 模型或其所属供应商未启用", status_code=422
            )
        if not bool(row["provider_is_local"]) and not allow_remote:
            raise ApiError(
                code="rag.remote_reranker_consent_required",
                message="所选 Reranker 模型属于远程供应商，需要明确确认数据外发",
                hint="请勾选确认：检索查询与候选片段将发送到对应远程 Reranker 供应商。",
                status_code=422,
            )
        return row

    def _check_remote_reranker_consent(self, kb_row: Any) -> None:
        model_pk = kb_row["reranker_model_pk"]
        if not model_pk:
            return
        row = self._model_info_row(str(model_pk))
        if not bool(row["provider_is_local"]) and not bool(kb_row["allow_remote_reranker"]):
            raise ApiError(
                code="rag.remote_reranker_consent_required",
                message="该知识库使用远程 Reranker 模型但尚未确认数据外发",
                hint="请在知识库设置中确认允许将查询与候选片段发送到远程 Reranker 供应商。",
                status_code=422,
            )

    # -- rows -----------------------------------------------------------------

    def _kb_row(self, kb_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM knowledge_bases WHERE id=?", (kb_id,)).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="知识库不存在", status_code=404)
        return row

    def _doc_row(self, kb_id: str, doc_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM rag_documents WHERE id=? AND kb_id=?", (doc_id, kb_id)
            ).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="知识库文档不存在", status_code=404)
        return row

    def _kb_out(self, row: Any, agent_id: str | None = None) -> RagKnowledgeBaseOut:
        kb_id = str(row["id"])
        with self.db.connection() as conn:
            document_count = int(
                conn.execute(
                    "SELECT COUNT(*) AS count FROM rag_documents WHERE kb_id=?", (kb_id,)
                ).fetchone()["count"]
            )
            chunk_count = int(
                conn.execute(
                    "SELECT COUNT(*) AS count FROM rag_chunks WHERE kb_id=?", (kb_id,)
                ).fetchone()["count"]
            )
            mount_rows = conn.execute(
                "SELECT agent_id FROM rag_agent_mounts WHERE kb_id=? ORDER BY agent_id", (kb_id,)
            ).fetchall()
        mounted_agent_ids = [str(item["agent_id"]) for item in mount_rows]
        model_info: Any | None = None
        if row["embedding_model_pk"]:
            try:
                model_info = self._model_info_row(str(row["embedding_model_pk"]))
            except ApiError:
                model_info = None
        reranker_info: Any | None = None
        if row["reranker_model_pk"]:
            try:
                reranker_info = self._model_info_row(str(row["reranker_model_pk"]))
            except ApiError:
                reranker_info = None
        accessible = True
        mounted = True
        if agent_id:
            if row["scope"] == "agent":
                owned = str(row["owner_agent_id"] or "") == agent_id
                accessible = owned
                mounted = owned
            else:
                accessible = True
                mounted = agent_id in mounted_agent_ids
        return RagKnowledgeBaseOut(
            id=kb_id,
            name=str(row["name"]),
            scope=row["scope"],
            owner_agent_id=row["owner_agent_id"],
            description=str(row["description"] or ""),
            retrieval_strategy=row["retrieval_strategy"],
            parser_strategy=row["parser_strategy"],
            embedding_model_pk=row["embedding_model_pk"],
            embedding_model_id=str(model_info["model_id"]) if model_info is not None else None,
            embedding_model_name=(
                str(model_info["display_name"]) if model_info is not None else None
            ),
            embedding_provider_id=(
                str(model_info["provider_id"]) if model_info is not None else None
            ),
            embedding_provider_name=(
                str(model_info["provider_name"]) if model_info is not None else None
            ),
            embedding_provider_is_local=(
                bool(model_info["provider_is_local"]) if model_info is not None else True
            ),
            embedding_dimension=row["embedding_dimension"],
            reranker_model_pk=row["reranker_model_pk"],
            reranker_model_id=(
                str(reranker_info["model_id"]) if reranker_info is not None else None
            ),
            reranker_model_name=(
                str(reranker_info["display_name"]) if reranker_info is not None else None
            ),
            reranker_provider_id=(
                str(reranker_info["provider_id"]) if reranker_info is not None else None
            ),
            reranker_provider_name=(
                str(reranker_info["provider_name"]) if reranker_info is not None else None
            ),
            reranker_provider_is_local=(
                bool(reranker_info["provider_is_local"]) if reranker_info is not None else True
            ),
            allow_remote_embedding=bool(row["allow_remote_embedding"]),
            allow_remote_reranker=bool(row["allow_remote_reranker"]),
            chunk_size=int(row["chunk_size"]),
            chunk_overlap=int(row["chunk_overlap"]),
            candidate_k=int(row["candidate_k"]),
            document_count=document_count,
            chunk_count=chunk_count,
            mounted_agent_ids=mounted_agent_ids,
            accessible=accessible,
            mounted=mounted,
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    @staticmethod
    def _doc_out(row: Any) -> RagDocumentOut:
        return RagDocumentOut(
            id=str(row["id"]),
            kb_id=str(row["kb_id"]),
            title=str(row["title"]),
            filename=str(row["filename"]),
            mime_type=str(row["mime_type"] or ""),
            source_type=str(row["source_type"] or "upload"),
            source_note_id=row["source_note_id"],
            size_bytes=int(row["size_bytes"]),
            checksum=str(row["checksum"] or ""),
            status=str(row["status"]),
            error=row["error"],
            chunk_count=int(row["chunk_count"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    # -- knowledge base CRUD --------------------------------------------------

    def list_knowledge_bases(self, agent_id: str | None = None) -> list[RagKnowledgeBaseOut]:
        with self.db.connection() as conn:
            rows = conn.execute("SELECT * FROM knowledge_bases ORDER BY created_at, id").fetchall()
        return [self._kb_out(row, agent_id) for row in rows]

    def get_knowledge_base(self, kb_id: str, agent_id: str | None = None) -> RagKnowledgeBaseOut:
        return self._kb_out(self._kb_row(kb_id), agent_id)

    def create_knowledge_base(self, payload: RagKnowledgeBaseCreateIn) -> RagKnowledgeBaseOut:
        name = payload.name.strip()
        if not name:
            raise ApiError(code="validation", message="知识库名称不能为空", status_code=422)
        key = _name_key(name)
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT id FROM knowledge_bases WHERE name_key=?", (key,)
            ).fetchone()
            if existing is not None:
                raise ApiError(
                    code="conflict",
                    message="已存在同名知识库（大小写不敏感）",
                    status_code=409,
                )
            if payload.scope == "agent":
                owner = payload.owner_agent_id
                if not owner:
                    raise ApiError(
                        code="validation",
                        message="Agent 私有知识库必须指定所属 Agent",
                        status_code=422,
                    )
                agent = conn.execute("SELECT id FROM agents WHERE id=?", (owner,)).fetchone()
                if agent is None:
                    raise ApiError(code="not_found", message="所属 Agent 不存在", status_code=404)
        self._validate_embedding_model(payload.embedding_model_pk, payload.allow_remote_embedding)
        self._validate_reranker_model(payload.reranker_model_pk, payload.allow_remote_reranker)
        kb_id = f"kb_{uuid.uuid4().hex[:16]}"
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "INSERT INTO knowledge_bases("
                "id, name, name_key, scope, owner_agent_id, description, retrieval_strategy, "
                "parser_strategy, embedding_model_pk, reranker_model_pk, embedding_dimension, "
                "allow_remote_embedding, allow_remote_reranker, chunk_size, chunk_overlap, "
                "candidate_k, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)",
                (
                    kb_id,
                    name,
                    key,
                    payload.scope,
                    payload.owner_agent_id if payload.scope == "agent" else None,
                    payload.description.strip(),
                    payload.retrieval_strategy,
                    payload.parser_strategy,
                    payload.embedding_model_pk,
                    payload.reranker_model_pk,
                    1 if payload.allow_remote_embedding else 0,
                    1 if payload.allow_remote_reranker else 0,
                    payload.chunk_size,
                    payload.chunk_overlap,
                    payload.candidate_k,
                    now,
                    now,
                ),
            )
            conn.commit()
        self._kb_dir(kb_id).mkdir(parents=True, exist_ok=True)
        return self._kb_out(self._kb_row(kb_id))

    def update_knowledge_base(
        self, kb_id: str, payload: RagKnowledgeBaseUpdateIn
    ) -> RagKnowledgeBaseOut:
        row = self._kb_row(kb_id)
        fields = payload.model_fields_set
        name = str(row["name"])
        if "name" in fields and payload.name is not None:
            name = payload.name.strip()
            if not name:
                raise ApiError(code="validation", message="知识库名称不能为空", status_code=422)
            key = _name_key(name)
            with self.db.connection() as conn:
                existing = conn.execute(
                    "SELECT id FROM knowledge_bases WHERE name_key=? AND id<>?", (key, kb_id)
                ).fetchone()
                if existing is not None:
                    raise ApiError(
                        code="conflict",
                        message="已存在同名知识库（大小写不敏感）",
                        status_code=409,
                    )
        else:
            key = str(row["name_key"])
        description = (
            payload.description.strip()
            if "description" in fields and payload.description is not None
            else str(row["description"] or "")
        )
        retrieval_strategy = (
            payload.retrieval_strategy
            if "retrieval_strategy" in fields and payload.retrieval_strategy is not None
            else row["retrieval_strategy"]
        )
        parser_strategy = (
            payload.parser_strategy
            if "parser_strategy" in fields and payload.parser_strategy is not None
            else row["parser_strategy"]
        )
        embedding_model_pk = (
            payload.embedding_model_pk
            if "embedding_model_pk" in fields
            else row["embedding_model_pk"]
        )
        reranker_model_pk = (
            payload.reranker_model_pk if "reranker_model_pk" in fields else row["reranker_model_pk"]
        )
        allow_remote = (
            bool(payload.allow_remote_embedding)
            if "allow_remote_embedding" in fields and payload.allow_remote_embedding is not None
            else bool(row["allow_remote_embedding"])
        )
        allow_remote_reranker = (
            bool(payload.allow_remote_reranker)
            if "allow_remote_reranker" in fields and payload.allow_remote_reranker is not None
            else bool(row["allow_remote_reranker"])
        )
        chunk_size = (
            int(payload.chunk_size) if payload.chunk_size is not None else int(row["chunk_size"])
        )
        chunk_overlap = (
            int(payload.chunk_overlap)
            if payload.chunk_overlap is not None
            else int(row["chunk_overlap"])
        )
        candidate_k = (
            int(payload.candidate_k) if payload.candidate_k is not None else int(row["candidate_k"])
        )
        if chunk_overlap >= chunk_size:
            raise ApiError(
                code="validation",
                message="chunk_overlap 必须小于 chunk_size",
                status_code=422,
            )
        self._validate_embedding_model(embedding_model_pk, allow_remote)
        self._validate_reranker_model(reranker_model_pk, allow_remote_reranker)
        now = _now()
        with self.db.connection() as conn:
            conn.execute(
                "UPDATE knowledge_bases SET name=?, name_key=?, description=?, "
                "retrieval_strategy=?, parser_strategy=?, embedding_model_pk=?, "
                "reranker_model_pk=?, allow_remote_embedding=?, allow_remote_reranker=?, "
                "chunk_size=?, chunk_overlap=?, candidate_k=?, updated_at=? WHERE id=?",
                (
                    name,
                    key,
                    description,
                    retrieval_strategy,
                    parser_strategy,
                    embedding_model_pk,
                    reranker_model_pk,
                    1 if allow_remote else 0,
                    1 if allow_remote_reranker else 0,
                    chunk_size,
                    chunk_overlap,
                    candidate_k,
                    now,
                    kb_id,
                ),
            )
            conn.commit()
        return self._kb_out(self._kb_row(kb_id))

    def delete_knowledge_base(self, kb_id: str) -> None:
        self._kb_row(kb_id)
        with self.db.connection() as conn:
            chunk_rows = conn.execute(
                "SELECT id FROM rag_chunks WHERE kb_id=?", (kb_id,)
            ).fetchall()
        chunk_ids = [str(item["id"]) for item in chunk_rows]
        self.keyword_search.delete_chunks(chunk_ids)
        self.vector_store.delete_chunks(chunk_ids)
        with self.db.connection() as conn:
            conn.execute("DELETE FROM knowledge_bases WHERE id=?", (kb_id,))
            conn.commit()
        shutil.rmtree(self._kb_dir(kb_id), ignore_errors=True)

    # -- agent mounts ---------------------------------------------------------

    def _agent_row(self, agent_id: str) -> Any:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
        if row is None:
            raise ApiError(code="not_found", message="Agent 不存在", status_code=404)
        return row

    def get_agent_knowledge_bases(self, agent_id: str) -> AgentKnowledgeBasesOut:
        self._agent_row(agent_id)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM knowledge_bases "
                "WHERE scope='global' OR (scope='agent' AND owner_agent_id=?) "
                "ORDER BY created_at, id",
                (agent_id,),
            ).fetchall()
            mount_rows = conn.execute(
                "SELECT kb_id FROM rag_agent_mounts WHERE agent_id=?", (agent_id,)
            ).fetchall()
        mounted_ids = {str(item["kb_id"]) for item in mount_rows}
        items: list[RagKnowledgeBaseOut] = []
        for row in rows:
            out = self._kb_out(row, agent_id)
            if row["scope"] == "agent" and str(row["owner_agent_id"] or "") == agent_id:
                out.mounted = True
            else:
                out.mounted = str(row["id"]) in mounted_ids
            out.accessible = True
            items.append(out)
        return AgentKnowledgeBasesOut(agent_id=agent_id, knowledge_bases=items)

    def update_agent_knowledge_bases(
        self, agent_id: str, kb_ids: Sequence[str]
    ) -> AgentKnowledgeBasesOut:
        self._agent_row(agent_id)
        unique_ids: list[str] = []
        for item in kb_ids:
            if item not in unique_ids:
                unique_ids.append(item)
        for kb_id in unique_ids:
            row = self._kb_row(kb_id)
            if row["scope"] == "agent" and str(row["owner_agent_id"] or "") != agent_id:
                raise ApiError(
                    code="validation",
                    message="不能挂载其他 Agent 的私有知识库",
                    status_code=422,
                )
        now = _now()
        with self.db.connection() as conn:
            conn.execute("DELETE FROM rag_agent_mounts WHERE agent_id=?", (agent_id,))
            conn.executemany(
                "INSERT INTO rag_agent_mounts(agent_id, kb_id, created_at) VALUES(?, ?, ?)",
                [(agent_id, kb_id, now) for kb_id in unique_ids],
            )
            conn.commit()
        return self.get_agent_knowledge_bases(agent_id)

    def accessible_kb_ids_for_agent(self, agent_id: str) -> list[str]:
        self._agent_row(agent_id)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT kb.id FROM knowledge_bases kb "
                "WHERE (kb.scope='agent' AND kb.owner_agent_id=?) OR "
                "(kb.scope='global' AND EXISTS ("
                "SELECT 1 FROM rag_agent_mounts m WHERE m.agent_id=? AND m.kb_id=kb.id)) "
                "ORDER BY kb.created_at, kb.id",
                (agent_id, agent_id),
            ).fetchall()
        return [str(row["id"]) for row in rows]

    # -- document storage helpers --------------------------------------------

    def _kb_dir(self, kb_id: str) -> Path:
        return self.paths.rag / "kbs" / kb_id

    def _document_dir(self, kb_id: str, doc_id: str) -> Path:
        return self._kb_dir(kb_id) / "documents" / doc_id

    def _source_path(self, kb_id: str, doc_id: str, filename: str) -> Path:
        suffix = Path(filename).suffix.lower()
        return self._document_dir(kb_id, doc_id) / f"source{suffix}"

    def _write_source(self, kb_id: str, doc_id: str, filename: str, raw: bytes) -> tuple[str, str]:
        target = self._source_path(kb_id, doc_id, filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
        return target.relative_to(self.paths.root).as_posix(), target.as_posix()

    def _stored_source_file(self, stored_path: str) -> Path:
        relative = Path(stored_path)
        target = (self.paths.root / relative).resolve()
        try:
            target.relative_to(self.paths.rag.resolve())
        except ValueError as exc:
            raise ApiError(
                code="storage.invalid_source",
                message="文档源文件路径越界",
                status_code=500,
            ) from exc
        return target

    def _prepare_chunks(
        self, kb_row: Any, filename: str, raw: bytes
    ) -> tuple[str, list[ChunkDraft]]:
        text = parse_document(filename, raw, str(kb_row["parser_strategy"]))
        drafts = chunk_text(text, int(kb_row["chunk_size"]), int(kb_row["chunk_overlap"]))
        if not drafts:
            raise ApiError(code="validation", message="文档分块结果为空", status_code=422)
        return text, drafts

    def _insert_chunks(
        self,
        conn: Any,
        kb_id: str,
        doc_id: str,
        drafts: Sequence[ChunkDraft],
        now: str,
    ) -> list[ChunkRecord]:
        records: list[ChunkRecord] = []
        for draft in drafts:
            chunk_id = f"chk_{uuid.uuid4().hex[:16]}"
            conn.execute(
                "INSERT INTO rag_chunks("
                "id, kb_id, document_id, chunk_index, content, char_start, char_end, "
                "created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    chunk_id,
                    kb_id,
                    doc_id,
                    draft.chunk_index,
                    draft.content,
                    draft.char_start,
                    draft.char_end,
                    now,
                ),
            )
            records.append(
                ChunkRecord(
                    chunk_id=chunk_id,
                    kb_id=kb_id,
                    document_id=doc_id,
                    chunk_index=draft.chunk_index,
                    content=draft.content,
                    char_start=draft.char_start,
                    char_end=draft.char_end,
                )
            )
        return records

    def _clear_document_chunks(self, doc_id: str) -> None:
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT id FROM rag_chunks WHERE document_id=?", (doc_id,)
            ).fetchall()
        chunk_ids = [str(item["id"]) for item in rows]
        self.keyword_search.delete_chunks(chunk_ids)
        self.vector_store.delete_chunks(chunk_ids)
        with self.db.connection() as conn:
            conn.execute("DELETE FROM rag_chunks WHERE document_id=?", (doc_id,))
            conn.commit()

    def _embed_chunks(self, kb_row: Any, records: Sequence[ChunkRecord]) -> tuple[int, str | None]:
        model_pk = kb_row["embedding_model_pk"]
        if not model_pk or not records:
            return 0, None
        try:
            self._check_remote_consent(kb_row)
            provider = self.embedding_provider_factory(str(model_pk))
            vectors: list[list[float]] = []
            texts = [record.content for record in records]
            for offset in range(0, len(texts), EMBED_BATCH_SIZE):
                batch = texts[offset : offset + EMBED_BATCH_SIZE]
                batch_vectors = provider.embed(batch)
                if len(batch_vectors) != len(batch):
                    raise ValueError(
                        f"嵌入返回数量不匹配：期望 {len(batch)}，实际 {len(batch_vectors)}"
                    )
                vectors.extend(batch_vectors)
            if len(vectors) != len(records):
                raise ValueError(f"嵌入返回数量不匹配：期望 {len(records)}，实际 {len(vectors)}")
            dimensions = {len(vector) for vector in vectors}
            if len(dimensions) != 1 or 0 in dimensions:
                raise ValueError("嵌入向量维度不一致或为空")
            dimension = next(iter(dimensions))
            vector_records = [
                VectorRecord(chunk_id=record.chunk_id, kb_id=record.kb_id, vector=vector)
                for record, vector in zip(records, vectors, strict=True)
            ]
            self.vector_store.upsert(str(model_pk), vector_records)
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE knowledge_bases SET embedding_dimension=?, updated_at=? WHERE id=?",
                    (dimension, _now(), str(kb_row["id"])),
                )
                conn.commit()
            return len(vector_records), None
        except ApiError as exc:
            return 0, f"嵌入索引失败: {exc.message}"
        except Exception as exc:  # noqa: BLE001
            return 0, f"嵌入索引失败: {type(exc).__name__}: {exc}"

    # -- documents ------------------------------------------------------------

    def list_documents(self, kb_id: str) -> list[RagDocumentOut]:
        self._kb_row(kb_id)
        with self.db.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM rag_documents WHERE kb_id=? ORDER BY created_at, id",
                (kb_id,),
            ).fetchall()
        return [self._doc_out(row) for row in rows]

    def get_document(self, kb_id: str, doc_id: str) -> RagDocumentDetailOut:
        row = self._doc_row(kb_id, doc_id)
        with self.db.connection() as conn:
            chunk_rows = conn.execute(
                "SELECT * FROM rag_chunks WHERE document_id=? ORDER BY chunk_index",
                (doc_id,),
            ).fetchall()
        base = self._doc_out(row)
        return RagDocumentDetailOut(
            **base.model_dump(),
            chunks=[
                RagChunkOut(
                    id=str(chunk["id"]),
                    chunk_index=int(chunk["chunk_index"]),
                    content=str(chunk["content"]),
                    char_start=int(chunk["char_start"]),
                    char_end=int(chunk["char_end"]),
                )
                for chunk in chunk_rows
            ],
        )

    def create_document(self, kb_id: str, payload: RagDocumentCreateIn) -> RagDocumentOut:
        kb = self._kb_row(kb_id)
        filename = _safe_filename(payload.filename)
        raw = _decode_base64(payload.content_base64)
        if len(raw) > MAX_DOCUMENT_BYTES:
            raise ApiError(
                code="validation",
                message=f"文档过大（上限 {MAX_DOCUMENT_BYTES // (1024 * 1024)}MB）",
                status_code=422,
            )
        _text, drafts = self._prepare_chunks(kb, filename, raw)
        doc_id = f"doc_{uuid.uuid4().hex[:16]}"
        title = (payload.title or "").strip() or Path(filename).stem
        if len(title) > 256:
            raise ApiError(code="validation", message="文档标题过长", status_code=422)
        mime_type = (payload.mime_type or "").strip() or _guess_mime(filename)
        checksum = hashlib.sha256(raw).hexdigest()
        stored_path, _abs_path = self._write_source(kb_id, doc_id, filename, raw)
        now = _now()
        try:
            with self.db.connection() as conn:
                conn.execute(
                    "INSERT INTO rag_documents("
                    "id, kb_id, title, filename, mime_type, source_type, source_note_id, "
                    "stored_path, size_bytes, checksum, status, error, chunk_count, "
                    "metadata_json, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, ?, 'upload', NULL, ?, ?, ?, 'ready', NULL, ?, '{}', ?, ?)",
                    (
                        doc_id,
                        kb_id,
                        title,
                        filename,
                        mime_type,
                        stored_path,
                        len(raw),
                        checksum,
                        len(drafts),
                        now,
                        now,
                    ),
                )
                records = self._insert_chunks(conn, kb_id, doc_id, drafts, now)
                conn.commit()
            self.keyword_search.index_chunks(records)
        except Exception:
            shutil.rmtree(self._document_dir(kb_id, doc_id), ignore_errors=True)
            raise
        _embedded, warning = self._embed_chunks(kb, records)
        if warning:
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE rag_documents SET error=?, updated_at=? WHERE id=?",
                    (warning, _now(), doc_id),
                )
                conn.commit()
        return self._doc_out(self._doc_row(kb_id, doc_id))

    def update_document(
        self, kb_id: str, doc_id: str, payload: RagDocumentUpdateIn
    ) -> RagDocumentDetailOut:
        kb = self._kb_row(kb_id)
        row = self._doc_row(kb_id, doc_id)
        fields = payload.model_fields_set
        title = str(row["title"])
        if "title" in fields and payload.title is not None:
            title = payload.title.strip()
            if not title:
                raise ApiError(code="validation", message="文档标题不能为空", status_code=422)
        content_changed = False
        if "content_base64" in fields and payload.content_base64 is not None:
            filename = str(row["filename"])
            raw = _decode_base64(payload.content_base64)
            _text, drafts = self._prepare_chunks(kb, filename, raw)
            mime_type = _guess_mime(filename)
            content_changed = True
        elif "text_content" in fields and payload.text_content is not None:
            stem = Path(str(row["filename"])).stem or "document"
            filename = f"{stem}.txt"
            raw = payload.text_content.encode("utf-8")
            _text, drafts = self._prepare_chunks(kb, filename, raw)
            mime_type = "text/plain"
            content_changed = True
        else:
            raw = b""
            drafts = []
            filename = str(row["filename"])
            mime_type = str(row["mime_type"] or "")
        if not content_changed:
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE rag_documents SET title=?, updated_at=? WHERE id=?",
                    (title, _now(), doc_id),
                )
                conn.commit()
            return self.get_document(kb_id, doc_id)
        if len(raw) > MAX_DOCUMENT_BYTES:
            raise ApiError(
                code="validation",
                message=f"文档过大（上限 {MAX_DOCUMENT_BYTES // (1024 * 1024)}MB）",
                status_code=422,
            )
        checksum = hashlib.sha256(raw).hexdigest()
        old_source = self._stored_source_file(str(row["stored_path"]))
        stored_path, abs_path = self._write_source(kb_id, doc_id, filename, raw)
        if old_source != Path(abs_path) and old_source.is_file():
            old_source.unlink(missing_ok=True)
        self._clear_document_chunks(doc_id)
        now = _now()
        with self.db.connection() as conn:
            records = self._insert_chunks(conn, kb_id, doc_id, drafts, now)
            conn.execute(
                "UPDATE rag_documents SET title=?, filename=?, mime_type=?, stored_path=?, "
                "size_bytes=?, checksum=?, status='ready', error=NULL, chunk_count=?, "
                "updated_at=? WHERE id=?",
                (
                    title,
                    filename,
                    mime_type,
                    stored_path,
                    len(raw),
                    checksum,
                    len(drafts),
                    now,
                    doc_id,
                ),
            )
            conn.commit()
        self.keyword_search.index_chunks(records)
        _embedded, warning = self._embed_chunks(kb, records)
        if warning:
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE rag_documents SET error=?, updated_at=? WHERE id=?",
                    (warning, _now(), doc_id),
                )
                conn.commit()
        return self.get_document(kb_id, doc_id)

    def delete_document(self, kb_id: str, doc_id: str) -> None:
        self._doc_row(kb_id, doc_id)
        self._clear_document_chunks(doc_id)
        with self.db.connection() as conn:
            conn.execute("DELETE FROM rag_documents WHERE id=? AND kb_id=?", (doc_id, kb_id))
            conn.commit()
        shutil.rmtree(self._document_dir(kb_id, doc_id), ignore_errors=True)

    def reindex_document(self, kb_id: str, doc_id: str) -> RagDocumentOut:
        kb = self._kb_row(kb_id)
        row = self._doc_row(kb_id, doc_id)
        filename = str(row["filename"])
        try:
            source = self._stored_source_file(str(row["stored_path"]))
            if not source.is_file():
                raise ApiError(
                    code="storage.source_missing",
                    message="文档源文件不存在，无法重建索引",
                    status_code=404,
                )
            raw = source.read_bytes()
            _text, drafts = self._prepare_chunks(kb, filename, raw)
        except ApiError as exc:
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE rag_documents SET status='error', error=?, updated_at=? WHERE id=?",
                    (exc.message, _now(), doc_id),
                )
                conn.commit()
            raise
        self._clear_document_chunks(doc_id)
        checksum = hashlib.sha256(raw).hexdigest()
        now = _now()
        with self.db.connection() as conn:
            records = self._insert_chunks(conn, kb_id, doc_id, drafts, now)
            conn.execute(
                "UPDATE rag_documents SET size_bytes=?, checksum=?, status='ready', "
                "error=NULL, chunk_count=?, updated_at=? WHERE id=?",
                (len(raw), checksum, len(drafts), now, doc_id),
            )
            conn.commit()
        self.keyword_search.index_chunks(records)
        _embedded, warning = self._embed_chunks(kb, records)
        if warning:
            with self.db.connection() as conn:
                conn.execute(
                    "UPDATE rag_documents SET error=?, updated_at=? WHERE id=?",
                    (warning, _now(), doc_id),
                )
                conn.commit()
        return self._doc_out(self._doc_row(kb_id, doc_id))

    def reindex_knowledge_base(self, kb_id: str) -> RagReindexOut:
        kb = self._kb_row(kb_id)
        documents = self.list_documents(kb_id)
        processed = 0
        chunks = 0
        embedded_chunks = 0
        warnings: list[str] = []
        if kb["embedding_model_pk"]:
            self.vector_store.delete_chunks(
                [str(item["chunk_id"]) for item in self._embedding_chunk_ids(kb_id)]
            )
        try:
            self._check_remote_consent(kb)
        except ApiError as exc:
            warnings.append(exc.message)
        for document in documents:
            try:
                updated = self.reindex_document(kb_id, document.id)
            except ApiError as exc:
                warnings.append(f"{document.title}: {exc.message}")
                continue
            processed += 1
            chunks += updated.chunk_count
            with self.db.connection() as conn:
                count_row = conn.execute(
                    "SELECT COUNT(*) AS count FROM rag_embeddings WHERE kb_id=? AND model_pk=?",
                    (kb_id, kb["embedding_model_pk"]) if kb["embedding_model_pk"] else (kb_id, ""),
                ).fetchone()
            embedded_chunks = int(count_row["count"]) if kb["embedding_model_pk"] else 0
            if updated.error:
                warnings.append(f"{updated.title}: {updated.error}")
        return RagReindexOut(
            kb_id=kb_id,
            documents=processed,
            chunks=chunks,
            embedded_chunks=embedded_chunks,
            embedding_model_pk=kb["embedding_model_pk"],
            warnings=warnings,
        )

    def _embedding_chunk_ids(self, kb_id: str) -> list[Any]:
        with self.db.connection() as conn:
            return conn.execute(
                "SELECT DISTINCT chunk_id FROM rag_embeddings WHERE kb_id=?", (kb_id,)
            ).fetchall()

    # -- search ---------------------------------------------------------------

    def _resolve_search_kb_ids(
        self, payload_kb_ids: Sequence[str], agent_id: str | None
    ) -> tuple[list[str], list[str]]:
        warnings: list[str] = []
        requested: list[str] = []
        for item in payload_kb_ids:
            if item not in requested:
                requested.append(item)
        if agent_id:
            accessible = self.accessible_kb_ids_for_agent(agent_id)
            if requested:
                denied = [kb_id for kb_id in requested if kb_id not in accessible]
                if denied:
                    warnings.append("部分知识库未挂载或无权访问，已忽略: " + ", ".join(denied))
                return [kb_id for kb_id in requested if kb_id in accessible], warnings
            return accessible, warnings
        if requested:
            for kb_id in requested:
                self._kb_row(kb_id)
            return requested, warnings
        with self.db.connection() as conn:
            rows = conn.execute("SELECT id FROM knowledge_bases ORDER BY created_at, id").fetchall()
        return [str(row["id"]) for row in rows], warnings

    def _expand_neighbors(self, hits: Sequence[SearchHit]) -> list[SearchHit]:
        if not hits:
            return []
        expanded: list[SearchHit] = []
        with self.db.connection() as conn:
            for hit in hits:
                neighbor_rows = conn.execute(
                    "SELECT chunk_index, content FROM rag_chunks "
                    "WHERE document_id=? AND chunk_index IN (?, ?) ORDER BY chunk_index",
                    (hit.document_id, hit.chunk_index - 1, hit.chunk_index + 1),
                ).fetchall()
                neighbors = {int(row["chunk_index"]): str(row["content"]) for row in neighbor_rows}
                parts: list[str] = []
                if hit.chunk_index - 1 in neighbors:
                    parts.append(
                        f"[前文 · 分块 {hit.chunk_index}]\n{neighbors[hit.chunk_index - 1]}"
                    )
                parts.append(f"[命中片段 · 分块 {hit.chunk_index + 1}]\n{hit.content}")
                if hit.chunk_index + 1 in neighbors:
                    parts.append(
                        f"[后文 · 分块 {hit.chunk_index + 2}]\n{neighbors[hit.chunk_index + 1]}"
                    )
                expanded.append(
                    SearchHit(
                        kb_id=hit.kb_id,
                        kb_name=hit.kb_name,
                        document_id=hit.document_id,
                        document_title=hit.document_title,
                        chunk_id=hit.chunk_id,
                        chunk_index=hit.chunk_index,
                        content="\n\n".join(parts),
                        score=hit.score,
                        char_start=hit.char_start,
                        char_end=hit.char_end,
                    )
                )
        return expanded

    def _semantic_hits(
        self, query: str, kb_ids: Sequence[str], top_k: int, warnings: list[str]
    ) -> list[SearchHit]:
        if not kb_ids:
            return []
        groups: dict[str, list[str]] = {}
        with self.db.connection() as conn:
            for kb_id in kb_ids:
                row = conn.execute("SELECT * FROM knowledge_bases WHERE id=?", (kb_id,)).fetchone()
                if row is None:
                    continue
                model_pk = row["embedding_model_pk"]
                if not model_pk:
                    warnings.append(f"知识库 {row['name']} 未配置嵌入模型，已跳过语义检索")
                    continue
                try:
                    self._check_remote_consent(row)
                except ApiError as exc:
                    warnings.append(f"知识库 {row['name']}: {exc.message}")
                    continue
                groups.setdefault(str(model_pk), []).append(kb_id)
        hits: list[SearchHit] = []
        for model_pk, group_kb_ids in groups.items():
            try:
                provider = self.embedding_provider_factory(model_pk)
                vectors = provider.embed([query])
                if len(vectors) != 1:
                    raise ValueError("查询嵌入返回数量不是 1")
                hits.extend(self.vector_store.search(vectors[0], group_kb_ids, model_pk, top_k))
            except Exception as exc:  # noqa: BLE001
                message = exc.message if isinstance(exc, ApiError) else str(exc)
                warnings.append(f"语义检索失败（模型 {model_pk}）: {message}")
        hits.sort(key=lambda hit: -hit.score)
        return hits

    @staticmethod
    def _fuse_hits(
        keyword_hits: Sequence[SearchHit], semantic_hits: Sequence[SearchHit]
    ) -> list[SearchHit]:
        """Fuse two ranked lists with reciprocal rank fusion (RRF)."""
        fused: dict[str, tuple[SearchHit, float]] = {}
        for hits in (keyword_hits, semantic_hits):
            for rank, hit in enumerate(hits, start=1):
                score = 1.0 / (60.0 + rank)
                if hit.chunk_id in fused:
                    original, previous_score = fused[hit.chunk_id]
                    fused[hit.chunk_id] = (original, previous_score + score)
                else:
                    fused[hit.chunk_id] = (hit, score)
        result = [replace(hit, score=score) for hit, score in fused.values()]
        result.sort(key=lambda hit: -hit.score)
        return result

    def _apply_reranker(
        self, query: str, hits: Sequence[SearchHit], warnings: list[str]
    ) -> list[SearchHit]:
        if not hits:
            return []
        grouped: dict[str, list[SearchHit]] = {}
        for hit in hits:
            grouped.setdefault(hit.kb_id, []).append(hit)
        result: list[SearchHit] = []
        reranked_kb_ids: set[str] = set()
        for kb_id, group in grouped.items():
            row = self._kb_row(kb_id)
            model_pk = row["reranker_model_pk"]
            if not model_pk:
                result.extend(group)
                continue
            try:
                self._check_remote_reranker_consent(row)
                provider = self.reranker_provider_factory(str(model_pk))
                ranked = provider.rerank(query, [hit.content for hit in group], len(group))
                if len(ranked) != len(group):
                    raise ValueError("Reranker 返回数量与候选数量不一致")
                scores = {index: score for index, score in ranked}
                if set(scores) != set(range(len(group))):
                    raise ValueError("Reranker 返回的文档索引无效")
                reranked = [replace(hit, score=scores[index]) for index, hit in enumerate(group)]
                reranked.sort(key=lambda hit: -hit.score)
                result.extend(reranked)
                reranked_kb_ids.add(kb_id)
            except Exception as exc:  # noqa: BLE001
                message = exc.message if isinstance(exc, ApiError) else str(exc)
                warnings.append(f"知识库 {row['name']} Reranker 失败: {message}")
                result.extend(group)
        result.sort(key=lambda hit: (hit.kb_id not in reranked_kb_ids, -hit.score))
        return result

    def search(self, payload: RagSearchIn) -> RagSearchOut:
        query = payload.query.strip()
        if not query:
            raise ApiError(code="validation", message="检索关键词不能为空", status_code=422)
        kb_ids, warnings = self._resolve_search_kb_ids(payload.kb_ids, payload.agent_id)
        candidate_limit = payload.top_k
        reranker_required = False
        with self.db.connection() as conn:
            for kb_id in kb_ids:
                row = conn.execute("SELECT * FROM knowledge_bases WHERE id=?", (kb_id,)).fetchone()
                if row is not None and row["reranker_model_pk"]:
                    reranker_required = True
                    candidate_limit = max(candidate_limit, int(row["candidate_k"]))
        hits: list[SearchHit] = []
        if payload.mode == "keyword":
            hits = self.keyword_search.search(query, kb_ids, payload.top_k)
        elif payload.mode == "semantic":
            hits = self._semantic_hits(query, kb_ids, candidate_limit, warnings)
        else:
            keyword_hits = self.keyword_search.search(query, kb_ids, candidate_limit)
            semantic_hits = self._semantic_hits(query, kb_ids, candidate_limit, warnings)
            hits = self._fuse_hits(keyword_hits, semantic_hits)
        if payload.mode in ("semantic", "hybrid") and reranker_required:
            hits = self._apply_reranker(query, hits, warnings)
        hits = hits[: payload.top_k]
        if payload.include_neighbors:
            hits = self._expand_neighbors(hits)
        results = [
            RagSearchResultOut(
                kb_id=hit.kb_id,
                kb_name=hit.kb_name,
                document_id=hit.document_id,
                document_title=hit.document_title,
                chunk_id=hit.chunk_id,
                chunk_index=hit.chunk_index,
                content=hit.content,
                score=hit.score,
                char_start=hit.char_start,
                char_end=hit.char_end,
            )
            for hit in hits
        ]
        return RagSearchOut(
            query=query,
            mode=payload.mode,
            results=results,
            total=len(results),
            warnings=warnings,
        )

    # -- export -----------------------------------------------------------------

    def export_knowledge_base(self, kb_id: str) -> RagExportOut:
        row = self._kb_row(kb_id)
        base = self._kb_out(row)
        documents: list[dict[str, Any]] = []
        for document in self.list_documents(kb_id):
            detail = self.get_document(kb_id, document.id)
            document_payload = document.model_dump()
            document_payload["chunks"] = [chunk.model_dump() for chunk in detail.chunks]
            documents.append(document_payload)
        return RagExportOut(
            schema_version=self.db.schema_version(),
            exported_at=_now(),
            knowledge_base={
                "id": base.id,
                "name": base.name,
                "scope": base.scope,
                "owner_agent_id": base.owner_agent_id,
                "description": base.description,
                "retrieval_strategy": base.retrieval_strategy,
                "parser_strategy": base.parser_strategy,
                "embedding_model_pk": base.embedding_model_pk,
                "embedding_model_id": base.embedding_model_id,
                "embedding_provider_name": base.embedding_provider_name,
                "embedding_provider_is_local": base.embedding_provider_is_local,
                "embedding_dimension": base.embedding_dimension,
                "reranker_model_pk": base.reranker_model_pk,
                "reranker_model_id": base.reranker_model_id,
                "reranker_provider_name": base.reranker_provider_name,
                "reranker_provider_is_local": base.reranker_provider_is_local,
                "allow_remote_embedding": base.allow_remote_embedding,
                "allow_remote_reranker": base.allow_remote_reranker,
                "chunk_size": base.chunk_size,
                "chunk_overlap": base.chunk_overlap,
                "candidate_k": base.candidate_k,
                "created_at": base.created_at,
                "updated_at": base.updated_at,
            },
            documents=documents,
            mounts=base.mounted_agent_ids,
            embeddings_included=False,
        )


# -- built-in tools for agents ----------------------------------------------


def make_rag_tools(service: RagService, agent_id: str) -> list[Tool]:
    """Return built-in knowledge-base retrieval tools scoped to one Agent."""

    def _format_results(query: str, mode: str, payload: RagSearchIn) -> str:
        result = service.search(payload)
        items = []
        for index, hit in enumerate(result.results, start=1):
            items.append(
                {
                    "citation": f"[{index}]",
                    "kb": hit.kb_name,
                    "kb_id": hit.kb_id,
                    "document": hit.document_title,
                    "document_id": hit.document_id,
                    "chunk": hit.chunk_index + 1,
                    "chunk_id": hit.chunk_id,
                    "score": round(hit.score, 6),
                    "content": hit.content,
                }
            )
        return json.dumps(
            {
                "query": query,
                "mode": mode,
                "total": len(items),
                "results": items,
                "warnings": result.warnings,
            },
            ensure_ascii=False,
        )

    def _clamp_top_k(top_k: int) -> int:
        try:
            value = int(top_k)
        except (TypeError, ValueError):
            value = 5
        return max(1, min(value, 20))

    def kb_keyword_search(query: str, top_k: int = 5, include_neighbors: bool = False) -> str:
        """Search mounted knowledge bases by keyword (SQLite FTS5 BM25).

        Returns JSON snippets with source citations [n] including knowledge base name,
        document title and chunk index. Use the citation labels in your answer.
        """
        if not query or not query.strip():
            raise ToolException("query 不能为空")
        payload = RagSearchIn(
            query=query,
            mode="keyword",
            kb_ids=[],
            agent_id=agent_id,
            top_k=_clamp_top_k(top_k),
            include_neighbors=bool(include_neighbors),
        )
        return _format_results(query, "keyword", payload)

    def kb_semantic_search(query: str, top_k: int = 5, include_neighbors: bool = False) -> str:
        """Search mounted knowledge bases by semantic similarity (sqlite-vec embeddings).

        Returns JSON snippets with source citations [n] including knowledge base name,
        document title and chunk index. Use the citation labels in your answer.
        """
        if not query or not query.strip():
            raise ToolException("query 不能为空")
        payload = RagSearchIn(
            query=query,
            mode="semantic",
            kb_ids=[],
            agent_id=agent_id,
            top_k=_clamp_top_k(top_k),
            include_neighbors=bool(include_neighbors),
        )
        return _format_results(query, "semantic", payload)

    return [
        Tool(
            kb_keyword_search,
            name="kb_keyword_search",
            description=kb_keyword_search.__doc__ or "",
        ),
        Tool(
            kb_semantic_search,
            name="kb_semantic_search",
            description=kb_semantic_search.__doc__ or "",
        ),
    ]
