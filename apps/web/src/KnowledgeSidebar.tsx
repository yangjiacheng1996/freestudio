import type { RagKnowledgeBaseApiModel, RuntimeClient } from "@freestudio/core";
import { useState, type ReactElement } from "react";

import { DeleteKnowledgeBaseModal } from "./DeleteKnowledgeBaseModal";
import { KnowledgeBaseFormModal } from "./KnowledgeBaseFormModal";
import { useAppStore } from "./store";

interface KnowledgeSidebarProps {
  client: RuntimeClient;
}

function scopeLabel(kb: RagKnowledgeBaseApiModel, agentNames: Map<string, string>): string {
  if (kb.scope === "global") {
    return "全局";
  }
  return `私有 · ${agentNames.get(kb.owner_agent_id ?? "") ?? "未知 Agent"}`;
}

export function KnowledgeSidebar({ client }: KnowledgeSidebarProps): ReactElement {
  const knowledgeBases = useAppStore((state) => state.knowledgeBases);
  const selectedKnowledgeBaseId = useAppStore((state) => state.selectedKnowledgeBaseId);
  const agents = useAppStore((state) => state.agents);
  const refreshKnowledgeBases = useAppStore((state) => state.refreshKnowledgeBases);
  const selectKnowledgeBase = useAppStore((state) => state.selectKnowledgeBase);
  const [showCreate, setShowCreate] = useState(false);
  const [editingKb, setEditingKb] = useState<RagKnowledgeBaseApiModel | null>(null);
  const [deletingKb, setDeletingKb] = useState<RagKnowledgeBaseApiModel | null>(null);
  const agentNames = new Map(agents.map((agent) => [agent.id, agent.name]));

  async function handleSaved(kb: RagKnowledgeBaseApiModel): Promise<void> {
    await refreshKnowledgeBases();
    selectKnowledgeBase(kb.id);
  }

  return (
    <>
      <section className="sidebar-section">
        <h2>知识库管理</h2>
        <div className="agent-list knowledge-sidebar-list">
          {knowledgeBases.map((kb) => (
            <div className="agent-row knowledge-row" key={kb.id}>
              <button
                type="button"
                className={kb.id === selectedKnowledgeBaseId ? "list-item active" : "list-item"}
                onClick={() => selectKnowledgeBase(kb.id)}
              >
                <span>{kb.name}</span>
                <small>{scopeLabel(kb, agentNames)}</small>
              </button>
              <div className="agent-actions">
                <button
                  type="button"
                  className="icon-button"
                  title="编辑知识库"
                  onClick={() => setEditingKb(kb)}
                >
                  编辑
                </button>
                <button
                  type="button"
                  className="icon-button danger"
                  title="删除知识库"
                  onClick={() => setDeletingKb(kb)}
                >
                  删除
                </button>
              </div>
            </div>
          ))}
          {knowledgeBases.length === 0 ? <p className="hint">暂无知识库，请先创建。</p> : null}
        </div>
        <button type="button" onClick={() => setShowCreate(true)}>
          新建知识库
        </button>
      </section>

      {showCreate || editingKb ? (
        <KnowledgeBaseFormModal
          client={client}
          knowledgeBase={editingKb}
          onClose={() => {
            setShowCreate(false);
            setEditingKb(null);
          }}
          onSaved={handleSaved}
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
    </>
  );
}
