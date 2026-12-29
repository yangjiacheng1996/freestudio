from __future__ import annotations

import base64
import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from freechain.chat_models import FakeChatModel
from freechain.messages import AIMessage

from freestudio_runtime.app import create_app
from freestudio_runtime.instance import load_or_create_instance
from freestudio_runtime.rag import (
    EmbeddingProvider,
    KeywordSearch,
    ProviderEmbeddingProvider,
    RerankerProvider,
    SqliteFts5KeywordSearch,
    SqliteVecVectorStore,
    VectorStore,
    chunk_text,
    parse_document,
)


def _setup_runtime(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    app = create_app(home=home)
    identity = load_or_create_instance(home)
    headers = {
        "Authorization": f"Bearer {identity.token}",
        "X-Freestudio-Instance": identity.instance_id,
    }
    return app, headers, home


def _create_provider_model(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str = "Local",
    base_url: str = "http://127.0.0.1:9999/v1",
    model_id: str = "embed-model",
    is_local: bool = True,
) -> tuple[dict, dict]:
    provider = client.post(
        "/api/v1/providers",
        headers=headers,
        json={"name": name, "base_url": base_url, "is_local": is_local},
    ).json()
    model = client.post(
        f"/api/v1/providers/{provider['id']}/models",
        headers=headers,
        json={
            "provider_id": provider["id"],
            "model_id": model_id,
            "display_name": f"{name} Model",
            "context_length": 32768,
        },
    ).json()
    return provider, model


def _create_agent(
    client: TestClient,
    headers: dict[str, str],
    model_pk: str,
    name: str = "RAG Agent",
) -> tuple[dict, dict]:
    agent = client.post(
        "/api/v1/agents",
        headers=headers,
        json={"name": name, "template_id": "code", "model_pk": model_pk},
    ).json()
    session = client.post(
        f"/api/v1/agents/{agent['id']}/sessions",
        headers=headers,
        json={"title": f"{name} session"},
    ).json()
    return agent, session


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _make_docx(text: str) -> bytes:
    body = f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", rels)
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


class _FakeEmbedding(EmbeddingProvider):
    def __init__(self, model_pk: str) -> None:
        self.model_pk = model_pk
        self.calls = 0

    def embed(self, texts):
        self.calls += 1
        vectors: list[list[float]] = []
        for text in texts:
            if "苹果" in text or "apple" in text.lower():
                vectors.append([1.0, 0.0, 0.0, 0.0])
            elif "香蕉" in text or "banana" in text.lower():
                vectors.append([0.0, 1.0, 0.0, 0.0])
            else:
                vectors.append([0.0, 0.0, 1.0, 0.0])
        return vectors


class _FakeReranker(RerankerProvider):
    def __init__(self, model_pk: str) -> None:
        self.model_pk = model_pk

    def rerank(self, query, documents, top_n):
        del query
        ranked = [
            (index, 1.0 if "苹果" in document or "apple" in document.lower() else 0.0)
            for index, document in enumerate(documents)
        ]
        ranked.sort(key=lambda item: item[1], reverse=True)
        return ranked[:top_n]


def _upload(
    client: TestClient,
    headers: dict[str, str],
    kb_id: str,
    filename: str,
    content: bytes,
    title=None,
):
    return client.post(
        f"/api/v1/rag/knowledge-bases/{kb_id}/documents",
        headers=headers,
        json={
            "title": title,
            "filename": filename,
            "content_base64": _b64(content),
        },
    )


def test_rag_abstract_interfaces_and_chunking(tmp_path: Path) -> None:
    app, _headers, _home = _setup_runtime(tmp_path)
    assert app.state.db.vector_enabled is True
    assert isinstance(app.state.rag.keyword_search, KeywordSearch)
    assert isinstance(app.state.rag.keyword_search, SqliteFts5KeywordSearch)
    assert isinstance(app.state.rag.vector_store, VectorStore)
    assert isinstance(app.state.rag.vector_store, SqliteVecVectorStore)
    assert issubclass(ProviderEmbeddingProvider, EmbeddingProvider)
    assert (
        parse_document(
            "note.html", "<html><body><p>你好</p><script>x()</script></body></html>".encode()
        ).strip()
        == "你好"
    )
    assert parse_document("note.docx", _make_docx("DOCX 内容")).strip() == "DOCX 内容"
    from pypdf import PdfWriter

    from freestudio_runtime.errors import ApiError

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=100)
    pdf_buffer = io.BytesIO()
    writer.write(pdf_buffer)
    try:
        parse_document("blank.pdf", pdf_buffer.getvalue())
    except ApiError as exc:
        assert exc.code == "validation"
    else:  # pragma: no cover - blank PDF has no extractable text
        raise AssertionError("blank PDF should fail validation")
    text = "第一段落内容。" * 40
    drafts = chunk_text(text, 80, 15)
    assert len(drafts) >= 2
    assert drafts[0].chunk_index == 0
    assert drafts[0].char_start == 0
    assert drafts[1].char_start < drafts[0].char_end
    assert all(draft.char_end > draft.char_start for draft in drafts)


def test_kb_document_ingestion_search_update_reindex_export_and_delete(tmp_path: Path) -> None:
    app, headers, home = _setup_runtime(tmp_path)
    storage = home / ".freestudio"
    assert (storage / "rag").is_dir()
    with TestClient(app) as client:
        _provider, embed_model = _create_provider_model(client, headers)
        _chat_provider, chat_model = _create_provider_model(
            client, headers, name="Chat", model_id="chat-model"
        )
        fake_embedding = _FakeEmbedding("embed-model")
        app.state.rag.embedding_provider_factory = lambda model_pk: fake_embedding

        created_kb = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={
                "name": "研发知识库",
                "description": "RAG 测试",
                "embedding_model_pk": embed_model["id"],
                "chunk_size": 100,
                "chunk_overlap": 20,
            },
        )
        assert created_kb.status_code == 201, created_kb.text
        kb = created_kb.json()
        assert kb["scope"] == "global"
        assert kb["embedding_model_name"] == "Local Model"
        assert kb["embedding_provider_is_local"] is True
        duplicate = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={"name": "研发知识库"},
        )
        assert duplicate.status_code == 409

        apple_text = "苹果项目配置说明。" * 30
        uploaded = _upload(
            client, headers, kb["id"], "apple.md", apple_text.encode("utf-8"), "苹果文档"
        )
        assert uploaded.status_code == 201, uploaded.text
        doc = uploaded.json()
        assert doc["chunk_count"] >= 2
        assert doc["error"] is None
        source_files = list(
            (storage / "rag" / "kbs" / kb["id"] / "documents" / doc["id"]).iterdir()
        )
        assert source_files and source_files[0].name.startswith("source")

        html_doc = _upload(
            client,
            headers,
            kb["id"],
            "banana.html",
            "<html><body><h1>香蕉指南</h1><p>香蕉项目说明</p></body></html>".encode(),
        )
        assert html_doc.status_code == 201, html_doc.text
        docx_doc = _upload(client, headers, kb["id"], "docx.docx", _make_docx("DOCX 苹果补充内容"))
        assert docx_doc.status_code == 201, docx_doc.text

        documents = client.get(
            f"/api/v1/rag/knowledge-bases/{kb['id']}/documents", headers=headers
        ).json()
        assert len(documents) == 3
        detail = client.get(
            f"/api/v1/rag/knowledge-bases/{kb['id']}/documents/{doc['id']}", headers=headers
        )
        assert detail.status_code == 200
        detail_data = detail.json()
        assert len(detail_data["chunks"]) == doc["chunk_count"]
        assert all(
            chunk["chunk_index"] == index for index, chunk in enumerate(detail_data["chunks"])
        )

        keyword = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={"query": "苹果", "mode": "keyword", "kb_ids": [kb["id"]], "top_k": 3},
        )
        assert keyword.status_code == 200, keyword.text
        keyword_data = keyword.json()
        assert keyword_data["total"] >= 1
        assert keyword_data["results"][0]["document_title"] == "苹果文档"
        assert keyword_data["results"][0]["kb_name"] == "研发知识库"
        fts_long = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={"query": "苹果项目配置", "mode": "keyword", "kb_ids": [kb["id"]], "top_k": 3},
        )
        assert fts_long.status_code == 200
        assert fts_long.json()["total"] >= 1

        semantic = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={
                "query": "apple",
                "mode": "semantic",
                "kb_ids": [kb["id"]],
                "top_k": 3,
                "include_neighbors": True,
            },
        )
        assert semantic.status_code == 200, semantic.text
        semantic_data = semantic.json()
        assert semantic_data["total"] >= 1
        assert semantic_data["results"][0]["document_title"] == "苹果文档"
        assert "[命中片段" in semantic_data["results"][0]["content"]

        banana_semantic = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={"query": "banana", "mode": "semantic", "kb_ids": [kb["id"]], "top_k": 1},
        )
        assert banana_semantic.json()["results"][0]["document_title"] == "banana"

        updated = client.patch(
            f"/api/v1/rag/knowledge-bases/{kb['id']}/documents/{doc['id']}",
            headers=headers,
            json={"title": "更新后的文档", "text_content": "香蕉更新内容。" * 30},
        )
        assert updated.status_code == 200, updated.text
        updated_data = updated.json()
        assert updated_data["title"] == "更新后的文档"
        assert updated_data["filename"].endswith(".txt")
        old_search = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={"query": "苹果", "mode": "keyword", "kb_ids": [kb["id"]], "top_k": 5},
        ).json()
        assert all(
            item["document_id"] != doc["id"] or "苹果" in item["content"]
            for item in old_search["results"]
        )
        new_search = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={"query": "香蕉更新", "mode": "keyword", "kb_ids": [kb["id"]], "top_k": 5},
        ).json()
        assert any(item["document_id"] == doc["id"] for item in new_search["results"])

        reindexed = client.post(f"/api/v1/rag/knowledge-bases/{kb['id']}/reindex", headers=headers)
        assert reindexed.status_code == 200, reindexed.text
        reindex_data = reindexed.json()
        assert reindex_data["documents"] == 3
        assert reindex_data["chunks"] >= 3
        assert reindex_data["embedded_chunks"] >= 3
        assert reindex_data["warnings"] == []

        exported = client.get(f"/api/v1/rag/knowledge-bases/{kb['id']}/export", headers=headers)
        assert exported.status_code == 200, exported.text
        export_data = exported.json()
        assert export_data["embeddings_included"] is False
        assert len(export_data["documents"]) == 3
        assert export_data["documents"][0]["chunks"]
        assert "api_key" not in json.dumps(export_data).lower()

        deleted_doc = client.delete(
            f"/api/v1/rag/knowledge-bases/{kb['id']}/documents/{doc['id']}", headers=headers
        )
        assert deleted_doc.status_code == 204
        assert not (storage / "rag" / "kbs" / kb["id"] / "documents" / doc["id"]).exists()
        after_delete = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={"query": "香蕉更新", "mode": "keyword", "kb_ids": [kb["id"]], "top_k": 5},
        ).json()
        assert after_delete["total"] == 0

        deleted_kb = client.delete(f"/api/v1/rag/knowledge-bases/{kb['id']}", headers=headers)
        assert deleted_kb.status_code == 204
        assert not (storage / "rag" / "kbs" / kb["id"]).exists()

        # Keep a valid chat agent model in the provider table for later tests.
        assert chat_model["enabled"] is True


def test_remote_embedding_consent_validation_and_private_scope_mounts(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        remote_provider, remote_model = _create_provider_model(
            client,
            headers,
            name="Remote",
            base_url="http://remote.invalid/v1",
            model_id="remote-embed",
            is_local=False,
        )
        _local_provider, local_model = _create_provider_model(client, headers)
        rejected = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={
                "name": "远程库",
                "embedding_model_pk": remote_model["id"],
                "allow_remote_embedding": False,
            },
        )
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["error"]["code"] == "rag.remote_embedding_consent_required"
        accepted = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={
                "name": "远程库",
                "embedding_model_pk": remote_model["id"],
                "allow_remote_embedding": True,
            },
        )
        assert accepted.status_code == 201, accepted.text
        remote_kb = accepted.json()
        assert remote_kb["embedding_provider_is_local"] is False
        assert remote_kb["allow_remote_embedding"] is True

        agent_a, _session_a = _create_agent(client, headers, local_model["id"], "Agent A")
        agent_b, _session_b = _create_agent(client, headers, local_model["id"], "Agent B")
        private = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={
                "name": "A 私有库",
                "scope": "agent",
                "owner_agent_id": agent_a["id"],
                "embedding_model_pk": local_model["id"],
            },
        )
        assert private.status_code == 201, private.text
        private_kb = private.json()
        assert private_kb["scope"] == "agent"
        global_kb = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={"name": "全局库"},
        ).json()
        assert (
            _upload(
                client, headers, global_kb["id"], "note.txt", "全局知识内容 苹果".encode()
            ).status_code
            == 201
        )
        assert (
            _upload(
                client, headers, private_kb["id"], "note.txt", "私密苹果内容".encode()
            ).status_code
            == 201
        )

        visible_a = client.get(
            f"/api/v1/agents/{agent_a['id']}/knowledge-bases", headers=headers
        ).json()["knowledge_bases"]
        ids_a = {item["id"] for item in visible_a}
        assert global_kb["id"] in ids_a and private_kb["id"] in ids_a
        visible_b = client.get(
            f"/api/v1/agents/{agent_b['id']}/knowledge-bases", headers=headers
        ).json()["knowledge_bases"]
        ids_b = {item["id"] for item in visible_b}
        assert private_kb["id"] not in ids_b

        forbidden_mount = client.put(
            f"/api/v1/agents/{agent_a['id']}/knowledge-bases",
            headers=headers,
            json={"kb_ids": [global_kb["id"], private_kb["id"]]},
        )
        assert forbidden_mount.status_code == 200, forbidden_mount.text
        foreign = client.put(
            f"/api/v1/agents/{agent_b['id']}/knowledge-bases",
            headers=headers,
            json={"kb_ids": [private_kb["id"]]},
        )
        assert foreign.status_code == 422

        # Global KB requires explicit mounting; Agent A's private KB is always accessible to A.
        unmounted_search = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={"query": "苹果", "mode": "keyword", "agent_id": agent_b["id"]},
        ).json()
        assert unmounted_search["total"] == 0
        mounted_b = client.put(
            f"/api/v1/agents/{agent_b['id']}/knowledge-bases",
            headers=headers,
            json={"kb_ids": [global_kb["id"]]},
        )
        assert mounted_b.status_code == 200
        mounted_search = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={"query": "苹果", "mode": "keyword", "agent_id": agent_b["id"]},
        ).json()
        assert mounted_search["total"] >= 1
        assert {item["kb_id"] for item in mounted_search["results"]} == {global_kb["id"]}
        private_forbidden = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={
                "query": "苹果",
                "mode": "keyword",
                "agent_id": agent_b["id"],
                "kb_ids": [private_kb["id"]],
            },
        ).json()
        assert private_forbidden["total"] == 0
        assert private_forbidden["warnings"]
        assert remote_provider["enabled"] is True


def test_rag_builtin_tool_citations_permission_and_agent_scoping(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        _provider, model = _create_provider_model(client, headers, model_id="chat-model")
        app.state.rag.embedding_provider_factory = lambda model_pk: _FakeEmbedding(model_pk)
        agent, session = _create_agent(client, headers, model["id"])
        kb = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={"name": "工具知识库", "embedding_model_pk": model["id"]},
        ).json()
        uploaded = _upload(
            client, headers, kb["id"], "guide.md", "苹果项目配置指南，必须遵循。".encode()
        )
        assert uploaded.status_code == 201, uploaded.text
        mounted = client.put(
            f"/api/v1/agents/{agent['id']}/knowledge-bases",
            headers=headers,
            json={"kb_ids": [kb["id"]]},
        )
        assert mounted.status_code == 200, mounted.text

        fake_model = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_kb",
                            "name": "kb_keyword_search",
                            "args": {"query": "苹果项目配置", "top_k": 2},
                        }
                    ],
                ),
                AIMessage(content="依据 [1] 苹果项目配置指南完成。"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model
        response = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "查一下苹果项目配置"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "completed"
        calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers).json()
        kb_call = next(call for call in calls if call["tool_name"] == "kb_keyword_search")
        assert kb_call["status"] == "completed"
        assert kb_call["permission_action"] == "kb_keyword_search"
        assert kb_call["permission_effect"] == "allow"
        render = kb_call["result"]["render"]
        assert render["type"] == "rag"
        assert render["payload"]["mode"] == "keyword"
        payload = json.loads(kb_call["result"]["content"])
        assert payload["total"] >= 1
        first = payload["results"][0]
        assert first["citation"] == "[1]"
        assert first["kb"] == "工具知识库"
        assert first["document"] == "guide"
        assert "苹果项目配置指南" in first["content"]

        # Unmounting prevents the tool from returning KB data to this agent.
        client.put(
            f"/api/v1/agents/{agent['id']}/knowledge-bases",
            headers=headers,
            json={"kb_ids": []},
        )
        fake_model_2 = FakeChatModel(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_kb_2",
                            "name": "kb_keyword_search",
                            "args": {"query": "苹果项目配置"},
                        }
                    ],
                ),
                AIMessage(content="没有挂载知识库。"),
            ]
        )
        app.state.runner.model_factory = lambda _config, _provider, _model: fake_model_2
        second = client.post(
            f"/api/v1/sessions/{session['id']}/prompt",
            headers=headers,
            json={"content": "再查一次"},
        )
        assert second.status_code == 200
        calls = client.get(f"/api/v1/sessions/{session['id']}/tool-calls", headers=headers).json()
        call_2 = next(
            call
            for call in calls
            if call["tool_name"] == "kb_keyword_search" and call["id"] == "call_kb_2"
        )
        assert json.loads(call_2["result"]["content"])["total"] == 0


def test_migration_failure_rolls_back_to_previous_schema(tmp_path: Path, monkeypatch) -> None:
    from freestudio_runtime import db as db_module
    from freestudio_runtime.db import Database

    path = tmp_path / "rollback.db"
    db = Database(path)
    db.migrate()
    db.close()
    # Rewind to schemaVersion 5 without RAG tables to simulate upgrading a v5 database.
    import sqlite3

    conn = sqlite3.connect(path)
    conn.executescript(
        """
        DROP TABLE IF EXISTS rag_agent_mounts;
        DROP TABLE IF EXISTS rag_embeddings;
        DROP TABLE IF EXISTS rag_chunks_fts;
        DROP TABLE IF EXISTS rag_chunks;
        DROP TABLE IF EXISTS rag_documents;
        DROP TABLE IF EXISTS knowledge_bases;
        UPDATE schema_meta SET value='5' WHERE key='schemaVersion';
        """
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(db_module, "MIGRATION_V6", "CREATE TABLE broken (;")
    broken = Database(path)
    try:
        try:
            broken.migrate()
        except sqlite3.OperationalError:
            pass
        else:  # pragma: no cover - the invalid script must fail
            raise AssertionError("expected migration failure")
        assert broken.schema_version() == 5
        with broken.connection() as reopened:
            row = reopened.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='knowledge_bases'"
            ).fetchone()
        assert row is None
    finally:
        broken.close()


def test_hybrid_retrieval_reranker_and_remote_consent(tmp_path: Path) -> None:
    app, headers, _home = _setup_runtime(tmp_path)
    with TestClient(app) as client:
        _provider, embedding_model = _create_provider_model(client, headers)
        _reranker_provider, reranker_model = _create_provider_model(
            client, headers, name="Reranker", model_id="rerank-model"
        )
        app.state.rag.embedding_provider_factory = lambda model_pk: _FakeEmbedding(model_pk)
        app.state.rag.reranker_provider_factory = lambda model_pk: _FakeReranker(model_pk)
        created = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={
                "name": "高精度知识库",
                "retrieval_strategy": "hybrid",
                "parser_strategy": "auto",
                "embedding_model_pk": embedding_model["id"],
                "reranker_model_pk": reranker_model["id"],
                "candidate_k": 20,
            },
        )
        assert created.status_code == 201, created.text
        kb = created.json()
        assert kb["retrieval_strategy"] == "hybrid"
        assert kb["reranker_model_id"] == "rerank-model"
        assert kb["candidate_k"] == 20
        assert (
            _upload(client, headers, kb["id"], "apple.md", "苹果项目配置。".encode()).status_code
            == 201
        )
        assert (
            _upload(client, headers, kb["id"], "banana.md", "香蕉项目说明。".encode()).status_code
            == 201
        )
        response = client.post(
            "/api/v1/rag/search",
            headers=headers,
            json={"query": "apple", "mode": "hybrid", "kb_ids": [kb["id"]], "top_k": 2},
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["mode"] == "hybrid"
        assert data["total"] >= 1
        assert data["results"][0]["document_title"] == "apple"
        assert data["results"][0]["score"] == 1.0

        updated = client.patch(
            f"/api/v1/rag/knowledge-bases/{kb['id']}",
            headers=headers,
            json={"retrieval_strategy": "semantic", "candidate_k": 30},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["retrieval_strategy"] == "semantic"
        assert updated.json()["candidate_k"] == 30

        _remote_provider, remote_reranker = _create_provider_model(
            client,
            headers,
            name="Remote Reranker",
            base_url="http://remote.invalid/v1",
            model_id="remote-rerank",
            is_local=False,
        )
        rejected = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={
                "name": "远程重排库",
                "embedding_model_pk": embedding_model["id"],
                "reranker_model_pk": remote_reranker["id"],
                "allow_remote_reranker": False,
            },
        )
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["error"]["code"] == "rag.remote_reranker_consent_required"
        accepted = client.post(
            "/api/v1/rag/knowledge-bases",
            headers=headers,
            json={
                "name": "远程重排库",
                "embedding_model_pk": embedding_model["id"],
                "reranker_model_pk": remote_reranker["id"],
                "allow_remote_reranker": True,
            },
        )
        assert accepted.status_code == 201, accepted.text
        assert accepted.json()["allow_remote_reranker"] is True
        assert _remote_provider["enabled"] is True


def test_parser_strategy_override(tmp_path: Path) -> None:
    raw = "<html><body><p>你好</p></body></html>".encode()
    assert parse_document("note.html", raw, "text") == raw.decode()
    assert parse_document("note.html", raw, "html").strip() == "你好"
