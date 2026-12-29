# 高精度知识库与管理界面更新

> 2026-12-29 · 人类明确要求：高精度 RAG 必须使用 Reranker，并要求知识库管理界面与 Agent 管理界面保持一致。

## 一、检索链路

当前知识库支持三种检索策略：

- `keyword`：SQLite FTS5 BM25；
- `semantic`：Embedding 模型 + sqlite-vec 向量检索；
- `hybrid`：BM25 + 向量候选，使用 RRF 合并排名。

当知识库配置了 `reranker_model_pk` 时，语义或混合检索会先取 `candidate_k` 个候选片段，再调用对应 Provider 的 `/rerank` 接口进行最终相关性排序，最后按请求的 Top K 返回。Reranker 是高精度检索的必选能力，不再将它视为可省略的可选增强。

远程 Embedding 和远程 Reranker 分别需要显式确认数据外发；未确认时服务端返回相应的 consent required 错误。

## 二、存储与接口

SQLite schemaVersion 升级到 7，`knowledge_bases` 新增：

- `retrieval_strategy`：keyword / semantic / hybrid；
- `parser_strategy`：auto / text / markdown / html / pdf / docx；
- `reranker_model_pk`：复用模型管理中的模型配置；
- `allow_remote_reranker`：远程 Reranker 数据外发确认；
- `candidate_k`：Reranker 前的候选片段数量。

`ProviderService.rerank_texts` 复用已有 Provider 的 Base URL、请求头、额外参数和加密凭据，调用 OpenAI-compatible 风格的 `/rerank` 接口，并将 `results[].index` 与 `relevance_score` 映射回知识库片段。

## 三、界面结构

知识库页面与 Agent 页面采用相同的左侧管理结构：

- 左侧“知识库管理”显示知识库列表、作用域、编辑和删除入口；
- “新建知识库”打开完整配置弹窗；
- 编辑知识库可配置检索策略、文档解析方式、Embedding 模型、Reranker 模型、分块大小、重叠和 Reranker 候选数；
- 删除知识库必须输入完全一致的知识库名称，名称不匹配时删除按钮禁用；
- 右侧内容区负责文档上传、查看/编辑/重建/删除、整库重建、导出和检索测试。

## 四、验证

- 后端新增 schemaVersion 7 迁移、Reranker Provider 适配、混合检索/RRF、远程 Reranker 同意校验及解析策略覆盖测试；
- 前端通过浏览器验证左侧知识库菜单、创建/编辑弹窗、名称确认删除流程；
- 门禁包括 ruff、pytest、pnpm lint/typecheck/test/build。
