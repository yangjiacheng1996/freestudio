import type {
  AgentApiModel,
  ModelApiModel,
  ProviderApiModel,
  RagDocumentApiModel,
  RagDocumentDetailApiModel,
  RagKnowledgeBaseApiModel,
  RagReindexApiModel,
  RagSearchApiModel,
  RuntimeClient,
} from "@freestudio/core";
import { useEffect, useMemo, useState, type FormEvent, type ReactElement } from "react";

import { Modal } from "./Modal";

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

function scopeLabel(kb: RagKnowledgeBaseApiModel, agents: AgentApiModel[]): string {
  if (kb.scope === "global") {
    return "全局";
  }
  const owner = agents.find((agent) => agent.id === kb.owner_agent_id);
  return `Agent 私有 · ${owner?.name ?? kb.owner_agent_id ?? "未知 Agent"}`;
}

function modelLabel(kb: RagKnowledgeBaseApiModel): string {
  if (!kb.embedding_model_pk) {
    return "未配置嵌入模型（仅关键词检索）";
  }
  const parts = [kb.embedding_model_name ?? kb.embedding_model_pk];
  if (kb.embedding_provider_name) {
    parts.push(kb.embedding_provider_name);
  }
  parts.push(kb.embedding_provider_is_local ? "本地" : "远程");
  return parts.join(" · ");
}

export function KnowledgePage({ client }: KnowledgePageProps): ReactElement {
  const [knowledgeBases, setKnowledgeBases] = useState<RagKnowledgeBaseApiModel[]>([]);
  const [agents, setAgents] = useState<AgentApiModel[]>([]);
  const [providers, setProviders] = useState<ProviderApiModel[]>([]);
  const [models, setModels] = useState<ModelApiModel[]>([]);
  const [selectedKbId, setSelectedKbId] = useState<string | null>(null);
  const [documents, setDocuments] = useState<RagDocumentApiModel[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<RagDocumentDetailApiModel | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newScope, setNewScope] = useState<"global" | "agent">("global");
  const [newOwner, setNewOwner] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newModelPk, setNewModelPk] = useState("");
  const [newChunkSize, setNewChunkSize] = useState("800");
  const [newChunkOverlap, setNewChunkOverlap] = useState("120");
  const [newAllowRemote, setNewAllowRemote] = useState(false);

  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editModelPk, setEditModelPk] = useState("");
  const [editChunkSize, setEditChunkSize] = useState("800");
  const [editChunkOverlap, setEditChunkOverlap] = useState("120");
  const [editAllowRemote, setEditAllowRemote] = useState(false);

  const [uploadFilename, setUploadFilename] = useState("");
  const [uploadTitle, setUploadTitle] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);

  const [docTitle, setDocTitle] = useState("");
  const [docText, setDocText] = useState("");
  const [docMessage, setDocMessage] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState<"keyword" | "semantic">("keyword");
  const [searchIncludeNeighbors, setSearchIncludeNeighbors] = useState(false);
  const [searchTopK, setSearchTopK] = useState("5");
  const [searchResult, setSearchResult] = useState<RagSearchApiModel | null>(null);

  const [pendingDeleteKb, setPendingDeleteKb] = useState<RagKnowledgeBaseApiModel | null>(null);
  const [pendingDeleteDoc, setPendingDeleteDoc] = useState<RagDocumentApiModel | null>(null);
  const [exportJson, setExportJson] = useState<string | null>(null);

  const selectedKb = useMemo(
    () => knowledgeBases.find((item) => item.id === selectedKbId) ?? null,
    [knowledgeBases, selectedKbId],
  );
  const enabledProviders = useMemo(
    () => new Set(providers.filter((provider) => provider.enabled).map((provider) => provider.id)),
    [providers],
  );
  const embeddingModels = useMemo(
    () =>
      models.filter((model) => model.enabled && enabledProviders.has(model.provider_id)),
    [models, enabledProviders],
  );
  function modelIsRemote(modelPk: string): boolean {
    if (!modelPk) {
      return false;
    }
    const model = models.find((item) => item.id === modelPk);
    if (!model) {
      return false;
    }
    const provider = providers.find((item) => item.id === model.provider_id);
    return provider ? !provider.is_local : false;
  }

  async function refreshKnowledgeBases(preferId?: string | null): Promise<void> {
    const list = await client.listKnowledgeBases();
    setKnowledgeBases(list);
    const nextId = preferId ?? selectedKbId ?? list[0]?.id ?? null;
    setSelectedKbId(nextId);
  }

  async function refreshDocuments(kbId: string): Promise<void> {
    const list = await client.listRagDocuments(kbId);
    setDocuments(list);
  }

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    void (async () => {
      try {
        const [kbList, agentList, providerList, modelList] = await Promise.all([
          client.listKnowledgeBases(),
          client.listAgents(),
          client.listProviders(),
          client.listModels(),
        ]);
        if (cancelled) {
          return;
        }
        setKnowledgeBases(kbList);
        setAgents(agentList);
        setProviders(providerList);
        setModels(modelList);
        if (kbList.length > 0) {
          setSelectedKbId(kbList[0]?.id ?? null);
        }
      } catch (caught) {
        if (!cancelled) {
          setError(errorText(caught));
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [client]);

  useEffect(() => {
    if (!selectedKb) {
      setEditName("");
      setEditDescription("");
      setEditModelPk("");
      setEditChunkSize("800");
      setEditChunkOverlap("120");
      setEditAllowRemote(false);
      setDocuments([]);
      setSelectedDoc(null);
      return;
    }
    setEditName(selectedKb.name);
    setEditDescription(selectedKb.description);
    setEditModelPk(selectedKb.embedding_model_pk ?? "");
    setEditChunkSize(String(selectedKb.chunk_size));
    setEditChunkOverlap(String(selectedKb.chunk_overlap));
    setEditAllowRemote(selectedKb.allow_remote_embedding);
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

  async function handleCreateKb(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      if (newScope === "agent" && !newOwner) {
        throw new Error("请选择所属 Agent");
      }
      if (newModelPk && modelIsRemote(newModelPk) && !newAllowRemote) {
        throw new Error("所选嵌入模型位于远程供应商，请先勾选确认数据外发");
      }
      const created = await client.createKnowledgeBase({
        name: newName.trim(),
        scope: newScope,
        owner_agent_id: newScope === "agent" ? newOwner : null,
        description: newDescription.trim(),
        embedding_model_pk: newModelPk || null,
        chunk_size: Number(newChunkSize),
        chunk_overlap: Number(newChunkOverlap),
        allow_remote_embedding: newAllowRemote,
      });
      await refreshKnowledgeBases(created.id);
      setShowCreate(false);
      setNewName("");
      setNewDescription("");
      setNewOwner("");
      setNewModelPk("");
      setNewAllowRemote(false);
      setMessage(`已创建知识库 ${created.name}`);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveKb(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!selectedKb) {
      return;
    }
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      if (editModelPk && modelIsRemote(editModelPk) && !editAllowRemote) {
        throw new Error("所选嵌入模型位于远程供应商，请先勾选确认数据外发");
      }
      const updated = await client.updateKnowledgeBase(selectedKb.id, {
        name: editName.trim(),
        description: editDescription.trim(),
        embedding_model_pk: editModelPk || null,
        chunk_size: Number(editChunkSize),
        chunk_overlap: Number(editChunkOverlap),
        allow_remote_embedding: editAllowRemote,
      });
      await refreshKnowledgeBases(updated.id);
      setMessage("知识库设置已保存；如更换了嵌入模型或分块参数，请点击“重建索引”。");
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
      await refreshKnowledgeBases(selectedKb.id);
      await refreshDocuments(selectedKb.id);
      const warn = result.warnings.length > 0 ? `；警告：${result.warnings.join("；")}` : "";
      setMessage(
        `索引重建完成：处理 ${result.documents} 个文档、${result.chunks} 个分块、${result.embedded_chunks} 个向量${warn}`,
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
      const exported = await client.exportKnowledgeBase(selectedKb.id);
      setExportJson(JSON.stringify(exported, null, 2));
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteKb(): Promise<void> {
    if (!pendingDeleteKb) {
      return;
    }
    const target = pendingDeleteKb;
    setPendingDeleteKb(null);
    setBusy(true);
    setError(null);
    try {
      await client.deleteKnowledgeBase(target.id);
      await refreshKnowledgeBases(null);
      setMessage(`已删除知识库 ${target.name}`);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function handleUpload(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (!selectedKb) {
      return;
    }
    if (!uploadFile) {
      setError("请选择要上传的文档文件");
      return;
    }
    setBusy(true);
    setMessage(null);
    setError(null);
    try {
      const contentBase64 = await fileToBase64(uploadFile);
      const created = await client.createRagDocument(selectedKb.id, {
        title: uploadTitle.trim() || null,
        filename: uploadFilename || uploadFile.name,
        content_base64: contentBase64,
      });
      await refreshDocuments(selectedKb.id);
      await refreshKnowledgeBases(selectedKb.id);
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
      await refreshKnowledgeBases(selectedKb.id);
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
      await refreshKnowledgeBases(selectedKb.id);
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
      const detail = await client.getRagDocument(selectedKb.id, selectedDoc.id);
      setSelectedDoc(detail);
      await refreshDocuments(selectedKb.id);
      await refreshKnowledgeBases(selectedKb.id);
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
      await refreshKnowledgeBases(selectedKb.id);
      setMessage(`已删除文档 ${target.title}`);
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
      const result = await client.searchRag({
        query: searchQuery.trim(),
        mode: searchMode,
        kb_ids: [selectedKb.id],
        top_k: Number(searchTopK) || 5,
        include_neighbors: searchIncludeNeighbors,
      });
      setSearchResult(result);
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
    <div className="knowledge-layout">
      <aside className="knowledge-list-panel settings-panel">
        <div className="knowledge-panel-head">
          <h2>知识库</h2>
          <button type="button" className="secondary" onClick={() => setShowCreate((value) => !value)}>
            {showCreate ? "取消新建" : "新建知识库"}
          </button>
        </div>
        <p className="hint">
          知识库由人工维护；文档源文件与索引分别保存在存储目录的 <code>rag/</code> 与主数据库。
        </p>
        {showCreate ? (
          <form className="settings-form knowledge-create-form" onSubmit={(event) => void handleCreateKb(event)}>
            <label>
              名称
              <input
                required
                value={newName}
                onChange={(event) => setNewName(event.target.value)}
                placeholder="例如：产品文档"
              />
            </label>
            <label>
              作用域
              <select
                value={newScope}
                onChange={(event) => setNewScope(event.target.value as "global" | "agent")}
              >
                <option value="global">全局（需显式挂载到 Agent）</option>
                <option value="agent">Agent 私有（仅所属 Agent 可用）</option>
              </select>
            </label>
            {newScope === "agent" ? (
              <label>
                所属 Agent
                <select
                  required
                  value={newOwner}
                  onChange={(event) => setNewOwner(event.target.value)}
                >
                  <option value="">请选择 Agent</option>
                  {agents.map((agent) => (
                    <option key={agent.id} value={agent.id}>
                      {agent.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <label>
              描述
              <textarea
                rows={2}
                value={newDescription}
                onChange={(event) => setNewDescription(event.target.value)}
              />
            </label>
            <label>
              嵌入模型（复用模型管理中的 Provider 配置）
              <select
                value={newModelPk}
                onChange={(event) => {
                  setNewModelPk(event.target.value);
                  if (!modelIsRemote(event.target.value)) {
                    setNewAllowRemote(false);
                  }
                }}
              >
                <option value="">暂不配置（仅关键词检索）</option>
                {embeddingModels.map((model) => {
                  const provider = providers.find((item) => item.id === model.provider_id);
                  return (
                    <option key={model.id} value={model.id}>
                      {model.display_name} · {provider?.name ?? "未知供应商"} ·{" "}
                      {provider?.is_local ? "本地" : "远程"}
                    </option>
                  );
                })}
              </select>
            </label>
            {newModelPk && modelIsRemote(newModelPk) ? (
              <label className="remote-consent-warning">
                <input
                  type="checkbox"
                  checked={newAllowRemote}
                  onChange={(event) => setNewAllowRemote(event.target.checked)}
                />
                我确认文档内容与检索查询将发送到该远程嵌入供应商
              </label>
            ) : null}
            <div className="form-row">
              <label>
                分块大小（字符）
                <input
                  type="number"
                  min={100}
                  max={4000}
                  value={newChunkSize}
                  onChange={(event) => setNewChunkSize(event.target.value)}
                />
              </label>
              <label>
                分块重叠（字符）
                <input
                  type="number"
                  min={0}
                  max={3999}
                  value={newChunkOverlap}
                  onChange={(event) => setNewChunkOverlap(event.target.value)}
                />
              </label>
            </div>
            <div className="modal-actions">
              <button type="submit" disabled={busy}>
                创建知识库
              </button>
            </div>
          </form>
        ) : null}
        <div className="knowledge-kb-list">
          {knowledgeBases.map((kb) => (
            <button
              key={kb.id}
              type="button"
              className={kb.id === selectedKbId ? "list-item active knowledge-kb-item" : "list-item knowledge-kb-item"}
              onClick={() => {
                setSelectedKbId(kb.id);
                setMessage(null);
                setError(null);
              }}
            >
              <span>{kb.name}</span>
              <small>
                {scopeLabel(kb, agents)} · {kb.document_count} 文档 / {kb.chunk_count} 分块
              </small>
              <small>{modelLabel(kb)}</small>
            </button>
          ))}
          {knowledgeBases.length === 0 ? <p className="hint">暂无知识库，请先新建。</p> : null}
        </div>
      </aside>

      <section className="knowledge-detail">
        {message ? <p className="settings-message">{message}</p> : null}
        {error ? <p className="error">{error}</p> : null}
        {!selectedKb ? (
          <p className="hint">请选择或新建一个知识库。</p>
        ) : (
          <>
            <header className="knowledge-detail-head">
              <div>
                <h2>{selectedKb.name}</h2>
                <p className="hint">
                  {scopeLabel(selectedKb, agents)} · {modelLabel(selectedKb)}
                  {selectedKb.embedding_dimension ? ` · 向量维度 ${selectedKb.embedding_dimension}` : ""}
                  {selectedKb.mounted_agent_ids.length > 0
                    ? ` · 已挂载 Agent：${selectedKb.mounted_agent_ids
                        .map((id) => agents.find((agent) => agent.id === id)?.name ?? id)
                        .join("、")}`
                    : ""}
                </p>
              </div>
              <div className="settings-card-actions">
                <button type="button" className="secondary" disabled={busy} onClick={() => void handleReindexKb()}>
                  重建全部索引
                </button>
                <button type="button" className="secondary" disabled={busy} onClick={() => void handleExportKb()}>
                  导出
                </button>
                <button
                  type="button"
                  className="secondary danger"
                  disabled={busy}
                  onClick={() => setPendingDeleteKb(selectedKb)}
                >
                  删除知识库
                </button>
              </div>
            </header>

            <section className="settings-panel">
              <h3>知识库设置</h3>
              <form className="settings-form" onSubmit={(event) => void handleSaveKb(event)}>
                <div className="form-row">
                  <label>
                    名称
                    <input required value={editName} onChange={(event) => setEditName(event.target.value)} />
                  </label>
                  <label>
                    嵌入模型
                    <select
                      value={editModelPk}
                      onChange={(event) => {
                        setEditModelPk(event.target.value);
                        if (!modelIsRemote(event.target.value)) {
                          setEditAllowRemote(false);
                        }
                      }}
                    >
                      <option value="">不配置（仅关键词检索）</option>
                      {embeddingModels.map((model) => {
                        const provider = providers.find((item) => item.id === model.provider_id);
                        return (
                          <option key={model.id} value={model.id}>
                            {model.display_name} · {provider?.name ?? "未知供应商"} ·{" "}
                            {provider?.is_local ? "本地" : "远程"}
                          </option>
                        );
                      })}
                    </select>
                  </label>
                </div>
                <label>
                  描述
                  <textarea
                    rows={2}
                    value={editDescription}
                    onChange={(event) => setEditDescription(event.target.value)}
                  />
                </label>
                {editModelPk && modelIsRemote(editModelPk) ? (
                  <label className="remote-consent-warning">
                    <input
                      type="checkbox"
                      checked={editAllowRemote}
                      onChange={(event) => setEditAllowRemote(event.target.checked)}
                    />
                    我确认文档内容与检索查询将发送到该远程嵌入供应商
                  </label>
                ) : null}
                <div className="form-row">
                  <label>
                    分块大小（字符）
                    <input
                      type="number"
                      min={100}
                      max={4000}
                      value={editChunkSize}
                      onChange={(event) => setEditChunkSize(event.target.value)}
                    />
                  </label>
                  <label>
                    分块重叠（字符）
                    <input
                      type="number"
                      min={0}
                      max={3999}
                      value={editChunkOverlap}
                      onChange={(event) => setEditChunkOverlap(event.target.value)}
                    />
                  </label>
                </div>
                <div className="modal-actions">
                  <button type="submit" disabled={busy}>
                    保存设置
                  </button>
                </div>
              </form>
            </section>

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
                      <button
                        type="button"
                        className="secondary danger icon-button"
                        onClick={() => setPendingDeleteDoc(doc)}
                      >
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
                    <button
                      type="button"
                      className="secondary"
                      onClick={() => {
                        setSelectedDoc(null);
                        setDocMessage(null);
                      }}
                    >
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
                    正文（编辑后将按当前分块参数重新解析、分块并重建向量）
                    <textarea
                      rows={10}
                      value={docText}
                      onChange={(event) => setDocText(event.target.value)}
                    />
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
                    模式
                    <select
                      value={searchMode}
                      onChange={(event) => setSearchMode(event.target.value as "keyword" | "semantic")}
                    >
                      <option value="keyword">关键词（FTS5 BM25）</option>
                      <option value="semantic">语义（sqlite-vec）</option>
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
                    模式：{searchResult.mode === "keyword" ? "关键词" : "语义"} · 命中 {searchResult.total} 条
                  </p>
                  {searchResult.warnings.map((warning, index) => (
                    <p className="error" key={`${warning}-${index}`}>
                      {warning}
                    </p>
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
      </section>

      {pendingDeleteKb ? (
        <Modal title="删除知识库" onClose={() => setPendingDeleteKb(null)}>
          <p className="modal-message">
            确认删除知识库“{pendingDeleteKb.name}”吗？其文档源文件、分块、FTS 索引、向量数据与 Agent
            挂载关系将一并清理，该操作不可恢复。
          </p>
          <div className="modal-actions">
            <button type="button" className="danger" onClick={() => void handleDeleteKb()}>
              确认删除
            </button>
            <button type="button" className="secondary" onClick={() => setPendingDeleteKb(null)}>
              取消
            </button>
          </div>
        </Modal>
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
            导出包含知识库元数据、文档与分块，不包含嵌入向量索引、API Key 或其他凭据；
            导入后可重新建立索引。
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
