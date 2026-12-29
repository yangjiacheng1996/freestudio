import type {
  AgentApiModel,
  RagKnowledgeBaseApiModel,
  RuntimeClient,
} from "@freestudio/core";
import { useEffect, useState, type ReactElement } from "react";

interface AgentKnowledgePanelProps {
  client: RuntimeClient;
  agent: AgentApiModel;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function AgentKnowledgePanel({
  client,
  agent,
}: AgentKnowledgePanelProps): ReactElement {
  const [knowledgeBases, setKnowledgeBases] = useState<RagKnowledgeBaseApiModel[]>([]);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setMessage(null);
    setError(null);
    void (async () => {
      try {
        const data = await client.getAgentKnowledgeBases(agent.id);
        if (cancelled) {
          return;
        }
        setKnowledgeBases(data.knowledge_bases);
        setSelectedIds(
          new Set(
            data.knowledge_bases
              .filter((kb) => kb.mounted || (kb.scope === "agent" && kb.owner_agent_id === agent.id))
              .map((kb) => kb.id),
          ),
        );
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
  }, [agent.id, client]);

  function toggleKb(kb: RagKnowledgeBaseApiModel, checked: boolean): void {
    setSelectedIds((current) => {
      const next = new Set(current);
      if (checked) {
        next.add(kb.id);
      } else {
        next.delete(kb.id);
      }
      return next;
    });
  }

  async function handleSave(): Promise<void> {
    setSaving(true);
    setMessage(null);
    setError(null);
    try {
      const data = await client.updateAgentKnowledgeBases(agent.id, [...selectedIds]);
      setKnowledgeBases(data.knowledge_bases);
      setSelectedIds(
        new Set(data.knowledge_bases.filter((kb) => kb.mounted).map((kb) => kb.id)),
      );
      setMessage(
        "知识库挂载已保存，下一次运行智能体时可通过 kb_keyword_search / kb_semantic_search 检索",
      );
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return <p className="hint">正在加载知识库挂载...</p>;
  }

  return (
    <div className="extension-section">
      <p className="hint">
        全局知识库必须在此显式挂载后，Agent 才能通过内置工具
        <code>kb_keyword_search</code> 与 <code>kb_semantic_search</code>
        检索；Agent 私有知识库仅所属 Agent 可用。知识库维护、文档上传与检索测试请前往左侧导航“知识库”。
      </p>
      {message ? <p className="settings-message">{message}</p> : null}
      {error ? <p className="error">{error}</p> : null}
      <div className="extension-list">
        {knowledgeBases.map((kb) => {
          const isPrivate = kb.scope === "agent";
          const checked = isPrivate || selectedIds.has(kb.id);
          return (
            <div className="extension-card" key={kb.id}>
              <div className="extension-card-head">
                <label className="checkbox-option">
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={isPrivate}
                    onChange={(event) => toggleKb(kb, event.target.checked)}
                  />
                  <strong>{kb.name}</strong>
                </label>
                <span className="extension-badge">{isPrivate ? "Agent 私有" : "全局"}</span>
                <span className="extension-badge">{kb.document_count} 文档</span>
                <span className="extension-badge">{kb.chunk_count} 分块</span>
              </div>
              <p className="hint">
                {kb.description || "暂无描述"} · 检索：{kb.retrieval_strategy} · 嵌入模型：
                {kb.embedding_model_name
                  ? `${kb.embedding_model_name}（${kb.embedding_provider_name ?? "未知"} · ${
                      kb.embedding_provider_is_local ? "本地" : "远程"
                    }）`
                  : "未配置"}
                {kb.reranker_model_name
                  ? ` · Reranker：${kb.reranker_model_name}（${
                      kb.reranker_provider_name ?? "未知"
                    } · ${kb.reranker_provider_is_local ? "本地" : "远程"}）`
                  : " · 未配置 Reranker"}
              </p>
            </div>
          );
        })}
        {knowledgeBases.length === 0 ? (
          <p className="hint">暂无可挂载的知识库，请先在“知识库”页面创建。</p>
        ) : null}
      </div>
      <div className="modal-actions">
        <button type="button" disabled={saving} onClick={() => void handleSave()}>
          {saving ? "保存中..." : "保存知识库挂载"}
        </button>
      </div>
    </div>
  );
}
