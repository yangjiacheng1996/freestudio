import type {
  ModelApiModel,
  ProviderApiModel,
  RagKnowledgeBaseApiModel,
  RuntimeClient,
} from "@freestudio/core";
import { useEffect, useMemo, useState, type FormEvent, type ReactElement } from "react";

import { Modal } from "./Modal";
import { useAppStore } from "./store";

interface KnowledgeBaseFormModalProps {
  client: RuntimeClient;
  knowledgeBase?: RagKnowledgeBaseApiModel | null;
  onClose: () => void;
  onSaved: (knowledgeBase: RagKnowledgeBaseApiModel) => Promise<void> | void;
}

type RetrievalStrategy = "keyword" | "semantic" | "hybrid";
type ParserStrategy = "auto" | "text" | "markdown" | "html" | "pdf" | "docx";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function KnowledgeBaseFormModal({
  client,
  knowledgeBase,
  onClose,
  onSaved,
}: KnowledgeBaseFormModalProps): ReactElement {
  const agents = useAppStore((state) => state.agents);
  const [providers, setProviders] = useState<ProviderApiModel[]>([]);
  const [models, setModels] = useState<ModelApiModel[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState(knowledgeBase?.name ?? "");
  const [scope, setScope] = useState<"global" | "agent">(knowledgeBase?.scope ?? "global");
  const [ownerAgentId, setOwnerAgentId] = useState(knowledgeBase?.owner_agent_id ?? "");
  const [description, setDescription] = useState(knowledgeBase?.description ?? "");
  const [retrievalStrategy, setRetrievalStrategy] = useState<RetrievalStrategy>(
    knowledgeBase?.retrieval_strategy ?? "hybrid",
  );
  const [parserStrategy, setParserStrategy] = useState<ParserStrategy>(
    knowledgeBase?.parser_strategy ?? "auto",
  );
  const [embeddingModelPk, setEmbeddingModelPk] = useState(
    knowledgeBase?.embedding_model_pk ?? "",
  );
  const [rerankerModelPk, setRerankerModelPk] = useState(
    knowledgeBase?.reranker_model_pk ?? "",
  );
  const [chunkSize, setChunkSize] = useState(String(knowledgeBase?.chunk_size ?? 800));
  const [chunkOverlap, setChunkOverlap] = useState(String(knowledgeBase?.chunk_overlap ?? 120));
  const [candidateK, setCandidateK] = useState(String(knowledgeBase?.candidate_k ?? 20));
  const [allowRemoteEmbedding, setAllowRemoteEmbedding] = useState(
    knowledgeBase?.allow_remote_embedding ?? false,
  );
  const [allowRemoteReranker, setAllowRemoteReranker] = useState(
    knowledgeBase?.allow_remote_reranker ?? false,
  );

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    void (async () => {
      try {
        const [providerList, modelList] = await Promise.all([
          client.listProviders(),
          client.listModels(),
        ]);
        if (!cancelled) {
          setProviders(providerList);
          setModels(modelList);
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

  const enabledModels = useMemo(() => {
    const enabledProviders = new Set(
      providers.filter((provider) => provider.enabled).map((provider) => provider.id),
    );
    return models.filter((model) => model.enabled && enabledProviders.has(model.provider_id));
  }, [models, providers]);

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

  function modelLabel(model: ModelApiModel): string {
    const provider = providers.find((item) => item.id === model.provider_id);
    return `${model.display_name} · ${provider?.name ?? "未知供应商"} · ${
      provider?.is_local ? "本地" : "远程"
    }`;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    setError(null);
    const trimmedName = name.trim();
    if (!trimmedName) {
      setError("请输入知识库名称");
      return;
    }
    if (scope === "agent" && !ownerAgentId) {
      setError("请选择所属 Agent");
      return;
    }
    if (Number(chunkOverlap) >= Number(chunkSize)) {
      setError("分块重叠必须小于分块大小");
      return;
    }
    if (retrievalStrategy !== "keyword" && !embeddingModelPk) {
      setError("语义或混合检索需要配置 Embedding 模型");
      return;
    }
    if (modelIsRemote(embeddingModelPk) && !allowRemoteEmbedding) {
      setError("所选 Embedding 模型位于远程供应商，请先确认数据外发");
      return;
    }
    if (modelIsRemote(rerankerModelPk) && !allowRemoteReranker) {
      setError("所选 Reranker 模型位于远程供应商，请先确认数据外发");
      return;
    }
    setSaving(true);
    try {
      const input = {
        name: trimmedName,
        scope,
        owner_agent_id: scope === "agent" ? ownerAgentId : null,
        description: description.trim(),
        retrieval_strategy: retrievalStrategy,
        parser_strategy: parserStrategy,
        embedding_model_pk: embeddingModelPk || null,
        reranker_model_pk: rerankerModelPk || null,
        chunk_size: Number(chunkSize),
        chunk_overlap: Number(chunkOverlap),
        candidate_k: Number(candidateK),
        allow_remote_embedding: allowRemoteEmbedding,
        allow_remote_reranker: allowRemoteReranker,
      };
      const saved = knowledgeBase
        ? await client.updateKnowledgeBase(knowledgeBase.id, input)
        : await client.createKnowledgeBase(input);
      await onSaved(saved);
      onClose();
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return (
      <Modal title={knowledgeBase ? "编辑知识库" : "新建知识库"} onClose={onClose}>
        <p className="hint">正在加载模型配置...</p>
      </Modal>
    );
  }

  return (
    <Modal
      title={knowledgeBase ? "编辑知识库" : "新建知识库"}
      onClose={onClose}
      wide
    >
      <form className="settings-form knowledge-base-form" onSubmit={(event) => void handleSubmit(event)}>
        <section className="settings-panel">
          <h3>基础配置</h3>
          <div className="form-row">
            <label>
              知识库名称
              <input
                required
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="例如：项目文档"
              />
            </label>
            <label>
              作用域
              <select
                value={scope}
                onChange={(event) => setScope(event.target.value as "global" | "agent")}
              >
                <option value="global">全局（需显式挂载到 Agent）</option>
                <option value="agent">Agent 私有</option>
              </select>
            </label>
          </div>
          {scope === "agent" ? (
            <label>
              所属 Agent
              <select
                required
                value={ownerAgentId}
                onChange={(event) => setOwnerAgentId(event.target.value)}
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
              value={description}
              onChange={(event) => setDescription(event.target.value)}
            />
          </label>
        </section>

        <section className="settings-panel">
          <h3>检索与解析策略</h3>
          <div className="form-row">
            <label>
              检索策略
              <select
                value={retrievalStrategy}
                onChange={(event) => setRetrievalStrategy(event.target.value as RetrievalStrategy)}
              >
                <option value="keyword">关键词（FTS5 BM25）</option>
                <option value="semantic">语义（Embedding 向量）</option>
                <option value="hybrid">混合（BM25 + 向量 / RRF）</option>
              </select>
            </label>
            <label>
              文档解析方式
              <select
                value={parserStrategy}
                onChange={(event) => setParserStrategy(event.target.value as ParserStrategy)}
              >
                <option value="auto">自动（按文件扩展名）</option>
                <option value="text">纯文本</option>
                <option value="markdown">Markdown</option>
                <option value="html">HTML</option>
                <option value="pdf">PDF</option>
                <option value="docx">DOCX</option>
              </select>
            </label>
          </div>
          <p className="hint">
            混合检索先合并 BM25 与向量候选，再由 Reranker 模型做最终相关性排序；
            未配置 Reranker 时仅使用融合排序。
          </p>
        </section>

        <section className="settings-panel">
          <h3>模型与检索参数</h3>
          <div className="form-row">
            <label>
              Embedding 模型
              <select
                value={embeddingModelPk}
                onChange={(event) => {
                  setEmbeddingModelPk(event.target.value);
                  if (!modelIsRemote(event.target.value)) {
                    setAllowRemoteEmbedding(false);
                  }
                }}
              >
                <option value="">不配置（仅关键词检索）</option>
                {enabledModels.map((model) => (
                  <option key={model.id} value={model.id}>
                    {modelLabel(model)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Reranker 模型
              <select
                value={rerankerModelPk}
                onChange={(event) => {
                  setRerankerModelPk(event.target.value);
                  if (!modelIsRemote(event.target.value)) {
                    setAllowRemoteReranker(false);
                  }
                }}
              >
                <option value="">不配置 Reranker</option>
                {enabledModels.map((model) => (
                  <option key={model.id} value={model.id}>
                    {modelLabel(model)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {embeddingModelPk && modelIsRemote(embeddingModelPk) ? (
            <label className="remote-consent-warning">
              <input
                type="checkbox"
                checked={allowRemoteEmbedding}
                onChange={(event) => setAllowRemoteEmbedding(event.target.checked)}
              />
              我确认文档内容与检索查询将发送到该远程 Embedding 供应商
            </label>
          ) : null}
          {rerankerModelPk && modelIsRemote(rerankerModelPk) ? (
            <label className="remote-consent-warning">
              <input
                type="checkbox"
                checked={allowRemoteReranker}
                onChange={(event) => setAllowRemoteReranker(event.target.checked)}
              />
              我确认检索查询与候选片段将发送到该远程 Reranker 供应商
            </label>
          ) : null}
          <div className="form-row form-row-three">
            <label>
              分块大小（字符）
              <input
                type="number"
                min={100}
                max={4000}
                value={chunkSize}
                onChange={(event) => setChunkSize(event.target.value)}
              />
            </label>
            <label>
              分块重叠（字符）
              <input
                type="number"
                min={0}
                max={3999}
                value={chunkOverlap}
                onChange={(event) => setChunkOverlap(event.target.value)}
              />
            </label>
            <label>
              Reranker 候选数
              <input
                type="number"
                min={5}
                max={100}
                value={candidateK}
                onChange={(event) => setCandidateK(event.target.value)}
              />
            </label>
          </div>
          <p className="hint">
            Reranker 候选数决定重排前保留多少个片段；最终仍按每次检索请求的 Top K 返回。
          </p>
        </section>

        {error ? <p className="error">{error}</p> : null}
        <div className="modal-actions">
          <button type="submit" disabled={saving}>
            {saving ? "保存中..." : knowledgeBase ? "保存知识库" : "创建知识库"}
          </button>
          <button type="button" className="secondary" onClick={onClose}>
            取消
          </button>
        </div>
      </form>
    </Modal>
  );
}
