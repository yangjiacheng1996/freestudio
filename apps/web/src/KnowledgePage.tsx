import type {
  RagDocumentApiModel,
  RagDocumentDetailApiModel,
  RagKnowledgeBaseApiModel,
  RagReindexApiModel,
  RagSearchApiModel,
  RuntimeClient,
} from "@freestudio/core";
import { useEffect, useMemo, useState, type FormEvent, type ReactElement } from "react";

import { DeleteKnowledgeBaseModal } from "./DeleteKnowledgeBaseModal";
import { KnowledgeBaseFormModal } from "./KnowledgeBaseFormModal";
import { Modal } from "./Modal";
import { useAppStore } from "./store";

interface KnowledgePageProps {
  client: RuntimeClient;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

async function fileToBase64(file: File): Promise<string> {
  const buffer = await file.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  const chunks: string[] = [];
  const chunkSize = 0x8000;
  for (let offset = 0; offset < bytes.length; offset += chunkSize) {
    const slice = bytes.subarray(offset, offset + chunkSize);
    let binary = "";
    for (let index = 0; index < slice.length; index += 1) {
      binary += String.fromCharCode(slice[index] ?? 0);
    }
    chunks.push(binary);
  }
  return btoa(chunks.join(""));
}

function scopeLabel(kb: RagKnowledgeBaseApiModel, agentNames: Map<string, string>): string {
  if (kb.scope === "global") {
    return "全局知识库";
  }
  return `Agent 私有 · ${agentNames.get(kb.owner_agent_id ?? "") ?? "未知 Agent"}`;
}

function strategyLabel(strategy: RagKnowledgeBaseApiModel["retrieval_strategy"]): string {
  if (strategy === "keyword") {
    return "关键词检索";
  }
  if (strategy === "semantic") {
    return "语义检索";
  }
  return "混合检索（BM25 + 向量 / RRF）";
}

function modelLabel(
  modelPk: string | null,
  modelName: string | null,
  providerName: string | null,
  isLocal: boolean,
): string {
  if (!modelPk) {
    return "未配置";
  }
  return `${modelName ?? modelPk} · ${providerName ?? "未知供应商"} · ${isLocal ? "本地" : "远程"}`;
}

export function KnowledgePage({ client }: KnowledgePageProps): ReactElement {
  const knowledgeBases = useAppStore((state) => state.knowledgeBases);
  const selectedKnowledgeBaseId = useAppStore((state) => state.selectedKnowledgeBaseId);
  const agents = useAppStore((state) => state.agents);
  const refreshKnowledgeBases = useAppStore((state) => state.refreshKnowledgeBases);
  const selectKnowledgeBase = useAppStore((state) => state.selectKnowledgeBase);
  const [documents, setDocuments] = useState<RagDocumentApiModel[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<RagDocumentDetailApiModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploadFilename, setUploadFilename] = useState("");
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [docTitle, setDocTitle] = useState("");
  const [docText, setDocText] = useState("");
  const [docMessage, setDocMessage] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState<"keyword" | "semantic" | "hybrid">("keyword");
  const [searchIncludeNeighbors, setSearchIncludeNeighbors] = useState(false);
  const [searchTopK, setSearchTopK] = useState("5");
  const [searchResult, setSearchResult] = useState<RagSearchApiModel | null>(null);
  const [pendingDeleteDoc, setPendingDeleteDoc] = useState<RagDocumentApiModel | null>(null);
  const [editingKb, setEditingKb] = useState<RagKnowledgeBaseApiModel | null>(null);
  const [deletingKb, setDeletingKb] = useState<RagKnowledgeBaseApiModel | null>(null);
  const [exportJson, setExportJson] = useState<string | null>(null);

  const selectedKb = useMemo(
    () => knowledgeBases.find((item) => item.id === selectedKnowledgeBaseId) ?? null,
    [knowledgeBases, selectedKnowledgeBaseId],
  );
  const agentNames = useMemo(
    () => new Map(agents.map((agent) => [agent.id, agent.name])),
    [agents],
  );

  useEffect(() => {
    setLoading(false);
  }, []);

  useEffect(() => {
    if (!selectedKb) {
      setDocuments([]);
      setSelectedDoc(null);
      setSearchResult(null);
      return;
    }
    setSearchMode(selectedKb.retrieval_strategy);
    setSelectedDoc(null);
    setSearchResult(null);
    setDocMessage(null);
    let cancelled = false;
    void (async () => {
      try {
        const list = await client.listRagDocuments(selectedKb.id);
        if (!cancelled) {
          setDocuments(list);
        }
      } catch (caught) {
        if (!cancelled) {
          setError(errorText(caught));
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [client, selectedKb]);

  async function refreshDocuments(kbId: string): Promise<void> {
    setDocuments(await client.listRagDocuments(kbId));
  }

  async function handleUpload(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!selectedKb || !uploadFile) {
      setError("请选择要上传的文档文件");
      return;
    }
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const created = await client.createRagDocument(selectedKb.id, {
        title: uploadTitle.trim() || null,
        filename: uploadFilename || uploadFile.name,
        content_base64: await fileToBase64(uploadFile),
      });
      await refreshDocuments(selectedKb.id);
      await refreshKnowledgeBases();
      setUploadFile(null);
      setUploadTitle("");
      setUploadFilename("");
      setMessage(
        `文档 ${created.title} 已摄取并索引（${created.chunk_count} 个分块）${
          created.error ? `；警告：${created.error}` : ""
        }`,
      );
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function openDocument(doc: RagDocumentApiModel): Promise<void> {
    if (!selectedKb) {
      return;
    }
    setDocMessage(null);
    setError(null);
    try {
      const detail = await client.getRagDocument(selectedKb.id, doc.id);
      setSelectedDoc(detail);
      setDocTitle(detail.title);
      setDocText(detail.chunks.map((chunk) => chunk.content).join("\n\n"));
    } catch (caught) {
      setError(errorText(caught));
    }
  }

  async function handleSaveDocTitle(): Promise<void> {
    if (!selectedKb || !selectedDoc) {
      return;
    }
    setBusy(true);
    setDocMessage(null);
    setError(null);
    try {
      const updated = await client.updateRagDocument(selectedKb.id, selectedDoc.id, {
        title: docTitle.trim(),
      });
      setSelectedDoc(updated);
      await refreshDocuments(selectedKb.id);
      await refreshKnowledgeBases();
      setDocMessage("文档标题已保存");
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveDocText(): Promise<void> {
    if (!selectedKb || !selectedDoc) {
      return;
    }
    setBusy(true);
    setDocMessage(null);
    setError(null);
    try {
      const updated = await client.updateRagDocument(selectedKb.id, selectedDoc.id, {
        title: docTitle.trim(),
        text_content: docText,
      });
      setSelectedDoc(updated);
      setDocTitle(updated.title);
      setDocText(updated.chunks.map((chunk) => chunk.content).join("\n\n"));
      await refreshDocuments(selectedKb.id);
      await refreshKnowledgeBases();
      setDocMessage("正文已保存并自动重新索引");
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleReindexDoc(): Promise<void> {
    if (!selectedKb || !selectedDoc) {
      return;
    }
    setBusy(true);
    setDocMessage(null);
    setError(null);
    try {
      const updated = await client.reindexRagDocument(selectedKb.id, selectedDoc.id);
      setSelectedDoc(await client.getRagDocument(selectedKb.id, selectedDoc.id));
      await refreshDocuments(selectedKb.id);
      await refreshKnowledgeBases();
      setDocMessage(
        `文档索引已从源文件重建（${updated.chunk_count} 个分块）${
          updated.error ? `；警告：${updated.error}` : ""
        }`,
      );
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteDoc(): Promise<void> {
    if (!selectedKb || !pendingDeleteDoc) {
      return;
    }
    const target = pendingDeleteDoc;
    setPendingDeleteDoc(null);
    setBusy(true);
    setError(null);
    try {
      await client.deleteRagDocument(selectedKb.id, target.id);
      if (selectedDoc?.id === target.id) {
        setSelectedDoc(null);
      }
      await refreshDocuments(selectedKb.id);
      await refreshKnowledgeBases();
      setMessage(`已删除文档 ${target.title}`);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleReindexKb(): Promise<void> {
    if (!selectedKb) {
      return;
    }
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const result: RagReindexApiModel = await client.reindexKnowledgeBase(selectedKb.id);
      await refreshKnowledgeBases();
      await refreshDocuments(selectedKb.id);
      const warning = result.warnings.length > 0 ? `；警告：${result.warnings.join("；")}` : "";
      setMessage(
        `索引重建完成：处理 ${result.documents} 个文档、${result.chunks} 个分块、${result.embedded_chunks} 个向量${warning}`,
      );
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleExportKb(): Promise<void> {
    if (!selectedKb) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setExportJson(JSON.stringify(await client.exportKnowledgeBase(selectedKb.id), null, 2));
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleSearch(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!selectedKb) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setSearchResult(
        await client.searchRag({
          query: searchQuery.trim(),
          mode: searchMode,
          kb_ids: [selectedKb.id],
          top_k: Number(searchTopK) || 5,
          include_neighbors: searchIncludeNeighbors,
        }),
      );
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return <p className="hint">正在加载知识库...</p>;
  }

  return (
    <div className="settings-page knowledge-page">
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      {!selectedKb ? (
        <section className="settings-panel">
          <h2>知识库</h2>
          <p className="hint">请在左侧“知识库管理”中选择一个知识库，或点击“新建知识库”。</p>
        </section>
      ) : (
        <>
          <header className="knowledge-detail-head">
            <div>
              <h2>{selectedKb.name}</h2>
              <p className="hint">
                {scopeLabel(selectedKb, agentNames)} · {strategyLabel(selectedKb.retrieval_strategy)}
                {selectedKb.parser_strategy !== "auto"
                  ? ` · 解析：${selectedKb.parser_strategy}`
                  : ""}
              </p>
              <p className="hint">
                Embedding：
                {modelLabel(
                  selectedKb.embedding_model_pk,
                  selectedKb.embedding_model_name,
                  selectedKb.embedding_provider_name,
                  selectedKb.embedding_provider_is_local,
                )}
                <br />
                Reranker：
                {modelLabel(
                  selectedKb.reranker_model_pk,
                  selectedKb.reranker_model_name,
                  selectedKb.reranker_provider_name,
                  selectedKb.reranker_provider_is_local,
                )}
                {" · "}候选数 {selectedKb.candidate_k}
              </p>
            </div>
            <div className="settings-card-actions">
              <button type="button" className="secondary" onClick={() => setEditingKb(selectedKb)}>
                编辑知识库
              </button>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => void handleReindexKb()}
              >
                重建全部索引
              </button>
              <button type="button" className="secondary" disabled={busy} onClick={() => void handleExportKb()}>
                导出
              </button>
              <button
                type="button"
                className="secondary danger"
                onClick={() => setDeletingKb(selectedKb)}
              >
                删除知识库
              </button>
            </div>
          </header>

          <section className="settings-panel">
            <h3>文档</h3>
            <form className="settings-form knowledge-upload-form" onSubmit={(event) => void handleUpload(event)}>
              <div className="form-row">
                <label>
                  选择文件（MD / TXT / PDF / DOCX / HTML，上限 20MB）
                  <input
                    type="file"
                    accept=".md,.markdown,.txt,.pdf,.docx,.html,.htm"
                    onChange={(event) => {
                      const file = event.target.files?.[0] ?? null;
                      setUploadFile(file);
                      setUploadFilename(file?.name ?? "");
                      if (file && !uploadTitle) {
                        setUploadTitle(file.name.replace(/\.[^.]+$/, ""));
                      }
                    }}
                  />
                </label>
                <label>
                  文档标题（可选）
                  <input
                    value={uploadTitle}
                    onChange={(event) => setUploadTitle(event.target.value)}
                    placeholder="默认使用文件名"
                  />
                </label>
              </div>
              <div className="modal-actions">
                <button type="submit" disabled={busy || !uploadFile}>
                  上传并索引
                </button>
              </div>
            </form>
            <div className="knowledge-doc-list">
              {documents.map((doc) => (
                <div
                  key={doc.id}
                  className={selectedDoc?.id === doc.id ? "extension-card knowledge-doc-card active" : "extension-card knowledge-doc-card"}
                >
                  <div className="extension-card-head">
                    <strong>{doc.title}</strong>
                    <span className="extension-badge">{doc.status}</span>
                    <span className="extension-badge">{doc.chunk_count} 分块</span>
                    <button type="button" className="secondary icon-button" onClick={() => void openDocument(doc)}>
                      查看 / 编辑
                    </button>
                    <button type="button" className="secondary danger icon-button" onClick={() => setPendingDeleteDoc(doc)}>
                      删除
                    </button>
                  </div>
                  <p className="hint">
                    {doc.filename} · {Math.max(1, Math.round(doc.size_bytes / 1024))} KB ·{" "}
                    {new Date(doc.updated_at).toLocaleString()}
                  </p>
                  {doc.error ? <p className="error">索引警告：{doc.error}</p> : null}
                </div>
              ))}
              {documents.length === 0 ? (
                <p className="hint">该知识库暂无文档，请上传 Markdown、TXT、PDF、DOCX 或 HTML。</p>
              ) : null}
            </div>
          </section>

          {selectedDoc ? (
            <section className="settings-panel">
              <div className="knowledge-panel-head">
                <h3>文档详情 · {selectedDoc.title}</h3>
                <div className="settings-card-actions">
                  <button type="button" className="secondary" disabled={busy} onClick={() => void handleReindexDoc()}>
                    从源文件重建索引
                  </button>
                  <button type="button" className="secondary" onClick={() => setSelectedDoc(null)}>
                    关闭详情
                  </button>
                </div>
              </div>
              <p className="hint">
                文件：{selectedDoc.filename} · 校验和：{selectedDoc.checksum.slice(0, 12)}… ·
                分块：{selectedDoc.chunk_count}
              </p>
              {docMessage ? <p className="settings-message">{docMessage}</p> : null}
              {selectedDoc.error ? <p className="error">索引警告：{selectedDoc.error}</p> : null}
              <div className="settings-form">
                <label>
                  标题
                  <input value={docTitle} onChange={(event) => setDocTitle(event.target.value)} />
                </label>
                <div className="modal-actions">
                  <button type="button" className="secondary" disabled={busy} onClick={() => void handleSaveDocTitle()}>
                    仅保存标题
                  </button>
                </div>
                <label>
                  正文（编辑后将按当前解析与分块参数重新索引）
                  <textarea rows={10} value={docText} onChange={(event) => setDocText(event.target.value)} />
                </label>
                <div className="modal-actions">
                  <button type="button" disabled={busy} onClick={() => void handleSaveDocText()}>
                    保存正文并重新索引
                  </button>
                </div>
                <details className="advanced-settings">
                  <summary>查看分块（{selectedDoc.chunks.length}）</summary>
                  <div className="knowledge-chunk-list">
                    {selectedDoc.chunks.map((chunk) => (
                      <article key={chunk.id} className="knowledge-chunk">
                        <header>
                          分块 #{chunk.chunk_index + 1} · 字符 {chunk.char_start}–{chunk.char_end}
                        </header>
                        <pre>{chunk.content}</pre>
                      </article>
                    ))}
                  </div>
                </details>
              </div>
            </section>
          ) : null}

          <section className="settings-panel">
            <h3>检索测试与引用预览</h3>
            <form className="settings-form" onSubmit={(event) => void handleSearch(event)}>
              <div className="form-row">
                <label>
                  查询
                  <input
                    required
                    value={searchQuery}
                    onChange={(event) => setSearchQuery(event.target.value)}
                    placeholder="输入关键词或自然语言问题"
                  />
                </label>
                <label>
                  检索模式
                  <select
                    value={searchMode}
                    onChange={(event) => setSearchMode(event.target.value as "keyword" | "semantic" | "hybrid")}
                  >
                    <option value="keyword">关键词（FTS5 BM25）</option>
                    <option value="semantic">语义（Embedding）</option>
                    <option value="hybrid">混合 + Reranker</option>
                  </select>
                </label>
                <label>
                  Top K
                  <input
                    type="number"
                    min={1}
                    max={50}
                    value={searchTopK}
                    onChange={(event) => setSearchTopK(event.target.value)}
                  />
                </label>
              </div>
              <label className="checkbox-option">
                <input
                  type="checkbox"
                  checked={searchIncludeNeighbors}
                  onChange={(event) => setSearchIncludeNeighbors(event.target.checked)}
                />
                展开命中片段的前后相邻分块
              </label>
              <div className="modal-actions">
                <button type="submit" disabled={busy}>
                  检索
                </button>
              </div>
            </form>
            {searchResult ? (
              <div className="knowledge-search-results">
                <p className="hint">
                  模式：{searchResult.mode === "keyword" ? "关键词" : searchResult.mode === "semantic" ? "语义" : "混合"} ·
                  命中 {searchResult.total} 条
                </p>
                {searchResult.warnings.map((warning, index) => (
                  <p className="error" key={`${warning}-${index}`}>{warning}</p>
                ))}
                {searchResult.results.map((result, index) => (
                  <article className="knowledge-search-result" key={result.chunk_id}>
                    <header>
                      <strong>[{index + 1}]</strong> {result.kb_name} · {result.document_title} · 分块 #
                      {result.chunk_index + 1} · 得分 {result.score.toFixed(3)}
                    </header>
                    <pre>{result.content}</pre>
                  </article>
                ))}
                {searchResult.total === 0 ? <p className="hint">未命中任何片段。</p> : null}
              </div>
            ) : null}
          </section>
        </>
      )}

      {editingKb ? (
        <KnowledgeBaseFormModal
          client={client}
          knowledgeBase={editingKb}
          onClose={() => setEditingKb(null)}
          onSaved={async (kb) => {
            await refreshKnowledgeBases();
            selectKnowledgeBase(kb.id);
          }}
        />
      ) : null}
      {deletingKb ? (
        <DeleteKnowledgeBaseModal
          client={client}
          knowledgeBase={deletingKb}
          onClose={() => setDeletingKb(null)}
          onDeleted={async () => {
            await refreshKnowledgeBases();
          }}
        />
      ) : null}
      {pendingDeleteDoc ? (
        <Modal title="删除文档" onClose={() => setPendingDeleteDoc(null)}>
          <p className="modal-message">
            确认删除文档“{pendingDeleteDoc.title}”吗？其源文件、分块与索引将同步清理，该操作不可恢复。
          </p>
          <div className="modal-actions">
            <button type="button" className="danger" onClick={() => void handleDeleteDoc()}>
              确认删除
            </button>
            <button type="button" className="secondary" onClick={() => setPendingDeleteDoc(null)}>
              取消
            </button>
          </div>
        </Modal>
      ) : null}
      {exportJson ? (
        <Modal title={`导出知识库 · ${selectedKb?.name ?? ""}`} onClose={() => setExportJson(null)}>
          <p className="hint">
            导出包含知识库元数据、文档与分块，不包含嵌入向量索引、API Key 或其他凭据；导入后可重新建立索引。
          </p>
          <textarea className="knowledge-export-json" rows={18} readOnly value={exportJson} />
          <div className="modal-actions">
            <button
              type="button"
              onClick={() => {
                const blob = new Blob([exportJson], { type: "application/json" });
                const url = URL.createObjectURL(blob);
                const link = document.createElement("a");
                link.href = url;
                link.download = `${selectedKb?.name ?? "knowledge-base"}.json`;
                link.click();
                URL.revokeObjectURL(url);
              }}
            >
              下载 JSON
            </button>
            <button type="button" className="secondary" onClick={() => setExportJson(null)}>
              关闭
            </button>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
