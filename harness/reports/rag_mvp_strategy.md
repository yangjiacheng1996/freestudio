# 首版 RAG 知识库设计与 22 种检索策略取舍

> 依据：`AGENTS.md` 条款 58–64、`harness/reports/three_level_memory.md` 与 MEM-01 ~ MEM-04 验收要求。
> 结论：首版只做“可靠、可维护、可重建的工具化 RAG”，不追求 22 种高级策略全量堆叠。
>
> **2026-12-29 更新**：人类明确要求高精度知识库必须使用 Reranker，并要求知识库管理界面与 Agent 管理界面一致。该要求已通过 `rag_reranker_ui_update.md` 记录，后续实现以该更新为准；原报告中的“Reranker 暂缓”仅适用于之前的首版范围。

## 一、存储布局与数据模型

### 1. 固定 `rag/` 目录

存储目录根下强制创建固定目录 `rag/`，用于保存知识库原始文档文件，便于从源文件重建索引与整库清理：

```
<storage>/
  rag/
    kbs/
      <kb_id>/
        documents/
          <doc_id>/
            source.<ext>
  data/freestudio.db   # 单一主库：KB 元数据、分块、FTS5 与向量数据
```

- `rag/` 与 `data/freestudio.db` 职责分离：原始文件在 `rag/`，结构化元数据与索引在单一主库；
- 删除文档/知识库时同步清理 `rag/` 对应目录、`rag_chunks`、`rag_chunks_fts` 与 `rag_embeddings`；
- 不使用外部向量数据库或 JVM 搜索服务。

### 2. schemaVersion 6 表

- `knowledge_bases`：名称（NFKC + casefold 唯一）、作用域 `global | agent`、所属 Agent、嵌入模型、远程外发确认、分块参数；
- `rag_documents`：来源文件名、类型、存储路径、校验和、分块数、状态与索引警告；
- `rag_chunks`：分块文本、顺序、字符起止位置；
- `rag_chunks_fts`：FTS5 `trigram` 虚拟表（中文可用；短于 3 字符的查询自动回退到转义 `LIKE` 子串匹配）；
- `rag_embeddings`：分块向量 BLOB + 模型主键 + 维度；检索时通过 `sqlite-vec` 的 `vec_distance_cosine` SQL 函数计算余弦距离（无扩展环境回退纯 Python 余弦）；
- `rag_agent_mounts`：全局知识库与 Agent 的显式挂载关系。

### 3. 可替换抽象

在 `runtime/src/freestudio_runtime/rag.py` 定义：

- `KeywordSearch`：`index_chunks` / `delete_chunks` / `search`，首版实现 `SqliteFts5KeywordSearch`；
- `VectorStore`：`upsert` / `delete_chunks` / `search`，首版实现 `SqliteVecVectorStore`；
- `EmbeddingProvider`：`embed(texts)`，首版实现 `ProviderEmbeddingProvider`，复用模型管理中的 OpenAI-compatible `/embeddings` 配置，支持注入替换实现用于测试与未来升级。

迁移前自动备份数据库，任一迁移失败会回滚到迁移前状态（含 `schemaVersion` 与表结构）。

## 二、文档摄取与向量化

- 支持格式：Markdown、TXT、PDF（`pypdf`）、DOCX（标准库 zip/XML 解析，拒绝超大解压体积）、HTML（标准库 HTMLParser，去脚本/样式）；
- 分块：按 `chunk_size` / `chunk_overlap` 字符切分，优先在段落/句末边界断开，记录字符起止位置；
- 每次上传/更新/重建均重新解析源文件并重建该文档 FTS5 与向量索引；嵌入失败不阻塞关键字检索，但将警告写入文档 `error` 与重建结果；
- 远程嵌入供应商必须显式确认“文档内容与检索查询将发送到该 Provider”，未确认时服务端返回 `rag.remote_embedding_consent_required`；
- 导出 JSON 仅包含知识库元数据、文档与分块、挂载关系，不包含向量索引、API Key 或其他凭据。

## 三、22 种 RAG 策略取舍

| # | 策略 | 首版结论 | 说明 |
|---|------|----------|------|
| 1 | 简单 RAG（检索 + 注入） | **已实现** | 分块 → FTS5/向量检索 → 带引用片段返回 |
| 2 | 语义分块 | 暂缓 | 首版用可配置字符分块 + 自然边界，避免额外 LLM 调用 |
| 3 | 分块大小选择器 | **已实现（配置化）** | 知识库级 `chunk_size` / `chunk_overlap` 可配，不做自动 LLM 选择 |
| 4 | 上下文增强 RAG | **部分实现** | 检索支持 `include_neighbors` 展开前后相邻分块 |
| 5 | 上下文分块标题 | 暂缓 | 可作为后续可选增强，首版不改变分块文本 |
| 6 | 文档增强（生成问题） | 暂缓 | 需要额外模型调用与索引膨胀，首版人工维护 |
| 7 | 查询转换/子查询 | 暂缓 | 后续可在统一检索接口上增加 |
| 8 | 重排器 Reranker | 暂缓 | `three_level_memory.md` 明确不纳入首版 |
| 9 | 相关片段提取（RSE） | 暂缓 | 相邻分块展开已覆盖基础上下文需求 |
| 10 | 上下文压缩 | 暂缓 | 交由会话上下文预算与摘要中间件处理 |
| 11 | 反馈回路 RAG | 暂缓 | 首版不做自动记忆/反馈写入 |
| 12 | 自适应 RAG | 暂缓 | 首版由工具调用显式选择关键词或语义模式 |
| 13 | Self-RAG | 暂缓 | 需要额外自省/重试模型调用，后续评估 |
| 14 | 命题分块 | 暂缓 | 额外 LLM 抽取成本高，首版保持原文可追溯 |
| 15 | 多模态 RAG | 暂缓 | 首版仅文本格式，图片/扫描 PDF OCR 后续 |
| 16 | 融合 RAG（BM25 + 向量 / RRF） | 暂缓 | `three_level_memory.md` 明确混合检索不纳入首版；两种检索已分别可用 |
| 17 | Graph RAG | 暂缓 | 知识图谱不作为首版基础设施 |
| 18 | 分层 RAG | 暂缓 | 当前单一分块层级 + 相邻展开足够 |
| 19 | HyDE | 暂缓 | 额外模型调用成本与不确定性高 |
| 20 | 纠正型 RAG（CRAG） | 暂缓 | 后续可在工具层做结果不足提示与回退 |
| 21 | RAG with RL | 暂缓 | 不引入训练/强化学习链路 |
| 22 | 大数据知识图谱 RAG | 暂缓 | 与条款 58 首版范围不符 |

**首版明确承诺**：简单 RAG、可配置分块、FTS5 BM25 中文关键词检索、sqlite-vec 语义检索、相邻分块上下文增强、带来源引用的检索工具与引用展示。

## 四、检索工具与 UI

- 内置工具（不可被用户关闭）：`kb_keyword_search(query, top_k, include_neighbors)`、`kb_semantic_search(query, top_k, include_neighbors)`；
- 工具只检索当前 Agent **已挂载的全局知识库**与**所属 Agent 私有知识库**，返回 JSON 片段与 `[n]` 引用，前端工具结果以 `rag` 渲染类型展示引用卡片；
- 新增“知识库”管理页：创建全局/私有库、编辑分块与嵌入模型、远程外发确认、上传/查看/编辑/重建/删除文档、整库重建/导出/删除、检索测试与引用预览；
- Agent 编辑弹窗新增“知识库”页签，显式勾选挂载全局知识库；Agent 私有知识库仅所属 Agent 可见可用，禁止挂载其他 Agent 的私有库。
- 权限引擎为两种检索工具注册 analyzer，默认预设允许（只读、已显式挂载范围）；用户规则仍可收紧或拒绝。
