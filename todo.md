# PDF RAG 切片服务 — 工程实现任务清单

> **依据**: [docs/spec.md](docs/spec.md)（SDD v1.1，以该文档为唯一需求来源）  
> **目标**: 依本清单实现时，默认采用**低耦合、高鲁棒**的工程形态：**契约先行、管道单向、适配器隔离、纯函数优先、可观测与可测试**。  
> **执行顺序**: 自上而下；同一层级内可并行，但不得跳过「0 架构约束」与「1 数据契约」。

---

## 0. 架构与解耦约束（任何实现前必读）

- [ ] **0.1 分层边界**: 划分为 `adapters`（MinerU/LLM/VLM/文件 IO）、`domain`（块、合并、切分纯逻辑）、`pipeline`（编排步骤）、`api`（HTTP/队列）、`schemas`（JSON 契约与校验）; **禁止**在业务逻辑中直接耦合 MinerU 内部类名与深路径。
- [ ] **0.2 单向数据流**: 数据只沿 **MinerU 原始输出 → source_blocks →（可选增强）→ rag_units** 流动；`rag_units` **只从** `source_blocks` 派生，不反向修补结构层。
- [ ] **0.3 依赖注入**: Layout、MFR、表格、VLM、LLM、Tokenizer 均通过**接口/协议**注入，便于 mock、降级（如关闭 LLM 仍产出合法结果）。
- [ ] **0.4 配置外置**: `chunk_strategy`、`max_tokens`、`enable_vlm`、`enable_llm_summary` 等全部来自输入 `config` + 默认值；**禁止**魔法数散落在业务函数中（与 spec §3.2、§6 对齐）。
- [ ] **0.5 失败策略**: 定义分级：**致命**（无法读 PDF）、**可恢复**（单块解析失败降级为原文/占位）、**跳步**（LLM 超时则 `summary_text` 为空但输出完整）；每步有明确错误类型与日志字段。
- [ ] **0.6 幂等与追溯**: `doc_id`、`block_id`、`unit_id` 生成规则文档化；处理链携带 `task_id`，日志可关联到单文档。

---

## 1. 数据契约与校验（高鲁棒基础）

- [ ] **1.1 JSON Schema / Pydantic**: 为 **输入** `task_id + documents + config`（spec §3.2）与 **输出** 顶层结构（spec §4.1）建立可版本化的模型定义。
- [ ] **1.2 两层模型**: 分别定义 `SourceBlock*`（含 text / table / image / interline_equation 等变体）与 `RagUnit*`（spec §4.2–§4.3）；表格/图片/公式的扩展字段用 Union 或 discriminator，避免松散 `dict`。
- [ ] **1.3 必填字段校验**: 对齐 spec §4.4（如 `section_path`、`section_path_text`、`source_text`、`display_text`、`embedding_text`、`bbox_list` 等）。
- [ ] **1.4 中间格式适配层**: 单独模块解析 MinerU `middle_json` / `MagicModel` 输出 → 内部 DTO；**不**让后续步骤依赖 MinerU 字段命名细节。

---

## 2. 工具与基础设施

- [ ] **2.1 Token 计数**: 抽象 `TokenCounter`（可换实现），供动态切分与元数据 `token_count` 使用（spec §4.3、§6）。
- [ ] **2.2 哈希与稳定 ID**: 实现 `file_hash`、`page_hashes`（spec §8.1）、可选 `block_hashes`；实现 `generate_stable_chunk_id` 或与 `unit_id` 策略一致 documented（spec §8.2）。
- [ ] **2.3 日志与指标**: 结构化日志（文档级、页级、块级耗时）；预留吞吐量、内存、GPU 占用采集点（对齐 spec §10）。

---

## 3. 流水线编排（顺序与 spec §5 严格一致）

> **原则**: Layout → 阅读顺序与结构 → **跨页合并 →** 特殊对象增强 → 生成 `rag_units` → **动态切分** → 关系与输出。  
> **禁止**: 在合并前做面向 embedding 的最终切分作为主路径。

- [ ] **3.1 Pipeline 门面**: 单一入口函数，步骤清单与 spec §5.1 逐步对应，每步输入输出类型明确（便于单测）。
- [ ] **3.2 步骤 1 — Layout + 特殊对象识别**: 接入 `pp_doclayoutv2` 等（spec §7.1），输出带 bbox、label、index、类型。
- [ ] **3.3 步骤 2 — 按页生成 source_blocks**: 保留 `index`、type、lines/spans、子块关系；**行内公式仅作 span**（spec §5.2.1、§2.3）。
- [ ] **3.4 步骤 3 — 阅读顺序 + 标题层级**: 使用 `block.index` 与标题检测，构建 `section_path` / `section_titles` / `clause_no`（spec §5.2.3）；处理多栏/混排策略可插拔。
- [ ] **3.5 步骤 4 — 跨页合并（先于切分）**: 实现 `can_merge_with_previous`、表格跨页等（spec §5.2.2）；更新 `is_cross_page`、`page_span`、`cross_page_group_id`。
- [ ] **3.6 步骤 5 — 特殊对象内容**: display_formula → MFR；table → 识别 + Markdown；image → Caption + VLM（spec §5.1 Step 5）；**LLM/VLM 失败不破坏** `source_text` / 结构。
- [ ] **3.7 步骤 6 — rag_units 派生**: 自 `source_blocks` 生成多版本文本（spec §2.3、§4.3）；**summary/keywords 仅增强**。
- [ ] **3.8 步骤 7 — 动态切分**: 按类型 `max_tokens`、标题独立、条款按条等（spec §6）；`section_path` 上下文注入策略独立函数（spec §6.3）。
- [ ] **3.9 步骤 8 — 关系与输出**: `parent_unit_id` / `prev_id` / `next_id`、检索权重、discarded_blocks、tables/images/formulas 索引（spec §4.1、§4.3）。

---

## 4. 领域模块（纯逻辑，无 IO）

- [ ] **4.1 多版本文本生成器**: `source_text` / `display_text` / `embedding_text` 从 spans 聚合；行内公式 `display_form` / `embedding_form`（spec §5.2.1）。
- [ ] **4.2 section_path 构建器**: 标题栈与 clause 提取规则化、可单测（spec §5.2.3）。
- [ ] **4.3 跨页合并器**: 与 Layout 解耦，仅用 block 几何与类型字段判断（spec §5.2.2）。
- [ ] **4.4 rag_unit 派生器**: 映射 `source_block_ids`、聚合 `bbox_list`、`latex_spans`、`block_types` 标记等（spec §4.3）。
- [ ] **4.5 动态切片器**: 读取 `CHUNK_CONFIG` 式配置；`split_reason`、`created_from` 可追踪（spec §4.3、§6）。

---

## 5. MinerU 集成与适配（spec §7）

- [ ] **5.1 复用清单落地**: Layout、MFR、表格识别、`block.index`、`MagicModel` 结构通过**薄适配器**调用（spec §7.1、§7.2）。
- [ ] **5.2 明确不接入路径**: OCR、LLM 标题、磁盘 PDF I/O 按 spec §7.3 不进入主路径或已替代实现。
- [ ] **5.3 discarded_blocks**: 解析并原样进入输出，便于调试（spec §2.1、§7.2）。

---

## 6. 增量更新（可与 MVP 分阶段，但接口要预留）

- [ ] **6.1 变更检测**: `incremental_update` 输入输出结构（spec §8.3）；与 `page_hashes` / `block_hashes` 协同。
- [ ] **6.2 稳定键策略**: `unit_id` 与内容哈希变更时的行为（新增/更新/删除列表）有据可查。

---

## 7. API 与任务生命周期（spec §9）

- [ ] **7.1** `POST /api/v1/import`: 请求体验证、异步任务入队、返回 `accepted`。
- [ ] **7.2** `GET /api/v1/results/{task_id}`: 状态机（pending / running / completed / failed），`output_format` 支持 `full` vs `rag_units_only`。
- [ ] **7.3** 失败响应：可区分校验错误、处理错误、部分成功（若产品需要，先定义策略）。

---

## 8. 测试与质量门禁（对齐 spec §11）

- [ ] **8.1 结构保真**: 行内公式单 unit + `latex_spans`；跨页段落合并；表格 caption/footnote 子结构；多栏顺序（spec §11.1）。
- [ ] **8.2 切分策略**: 标题不切分、长段落拆分 token 上限、条款与 clause、大表格整表（spec §11.2）。
- [ ] **8.3 回归**: 核心纯函数单元测试 + 最小 golden JSONfixture（脱敏样本）。
- [ ] **8.4 契约测试**: 输入/输出样例与 Schema 双向校验。

---

## 9. 性能与非功能（spec §10）

- [ ] **9.1** 大 PDF 分块读、及时释放中间张量；单文档内存预算可配置告警。
- [ ] **9.2** LLM/VLM 批处理或异步，避免阻塞整条 pipeline（与 spec「按需/异步」一致）。

---

## 10. 分阶段交付（与 spec §12 对应，便于排期）

| 阶段 | 范围 |
|------|------|
| **MVP** | source_blocks（保结构）、rag_units 派生、行内公式 span、`section_path`、基础 API |
| **Phase 2** | 跨页合并、动态切分、增量更新、LLM/VLM 增强 |
| **Phase 3** | 多语言/OCR/混合检索等（超出当前 spec 约束时显式标注为后续） |

---

## 使用说明（给实现者/模型）

1. 实现任一功能前，在 `docs/spec.md` 中定位对应章节，**不得臆造字段或颠倒流水线顺序**。  
2. 优先完成「0 + 1 + 3.1」再写具体算法，避免返工。  
3. 若需修改规格，**先改 `docs/spec.md` 与本清单**，再改代码。  
