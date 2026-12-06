# GraphRAG Agent / KGAdapter 开发规范（轻档 + 重档）

> 交付对象：需要把**新业务领域**接入 DataAI Portal GraphRAG 问答能力的开发者
> 参考实现：`kg_regulation`（银行会计核算规程）—— 唯一已上线领域
> 适用代码：`graphrag-mcp/`（8 个 `.py` 模块 + `switch/` + `tests/`）
> 关联文档：[部署清单](../../graphrag-mcp/DEPLOY.md)（上机步骤，`graphrag-mcp` 仓库）、[架构一页纸](./graphrag-architecture-one-pager.md)

---

## 0. 一句话说明

**KGAdapter = 一域一个 MCP server**，把「某个业务领域的知识图谱」封装成「可被 Harness 调用的问答/检索工具」。

接入一个新领域，本质是**复制 `kg_regulation` 模板 → 改 8 处可变点 → 注册 → 三件套验证**，而不是重新写一套。本规范把这 8 处可变点和轻/重两档各自的契约、红线、验证标准固定下来。

**轻档是重档的子集**（`light_tier.py` 头注释：「轻档两个向量检索工具（重档子集，SPEC §4.1）」）：
- 轻档 = 两个向量检索工具，**只吐检索材料 + 置信，不跑 LLM**（纯向量检索，复用重档已建好的索引与查询）。
- 重档 = 一个成品问答工具 `graphrag_ask`，内部跑 LLM 工作流（拆子问题 + 多跳 + Text2Cypher）。

> 推荐顺序：**先轻档、后重档**。轻档只依赖「图 + 向量索引 + 检索查询」三样，是重档的原材料；轻档跑通再上重档工作流。

---

## 1. 概念与模块职责

### 1.1 KGAdapter 是什么

- 它是 DataAI Portal 的**第五种能力**（前四种是 jupyter-mcp 的 SQL/Cypher/Python/R 四 kernel），与 jupyter-mcp **peer 平级**、不是第五个 kernel、也不嵌套在任何 kernel 里。
- 它是个**有界自治的子 agent**：领域内自由编排，领域外不越界（靠 tool description 的「正空间/负空间」声明）。
- **无状态**：对话上下文归 Harness，不归 adapter（见 §6 红线）。
- **审计边界**：KGAdapter 内部 Text2Cypher 的 Cypher 执行落观测（`retrieval_state.cypher` / `call_trace`），**不进 Portal 的 `audit_logs` 治理表**——刻意为之，避免给无状态 adapter 加审计推送的复杂度。GraphRAG 结果的可审计性由**外层 Harness 独立验证**承担：Harness 复核时亲自执行那些 Cypher，经 `run_code` 自然落 `audit_logs`。

### 1.2 八模块职责（开发新领域时逐模块对照）

| 模块 | 职责 | 新领域要改吗 |
|---|---|---|
| `config.py` | 域三常量（KG_NAME/KG_SCHEMA/KG_NOTES）+ 连接参数加载 + 向量索引名/检索查询 + 阈值/模型 | ✅ **主要可变点** |
| `core.py` | 运行时单例：llm/embeddings/graph + 三个向量检索器/tool + graph_tool + Text2Cypher 提示词 | ✅ tool description + cypher_prompt 层级 |
| `schema.py` | 从 schema.json 渲染文本 schema + 结构化 schema | ❌ 纯函数，不改 |
| `cost.py` | cost 观测块纯函数 | ❌ 纯函数，不改 |
| `light_tier.py` | 轻档两工具（材料 + 置信） | ✅ 工具名/入参语义（结构复用） |
| `heavy_tier.py` | 重档 V3 workflow + V1 fast + 入口 `graphrag_ask` + 契约六件 | ✅ 提示词（层级/溯源格式） |
| `graphrag_agent.py` | facade，重导出（保持既有调用面） | ❌ 只加导出，不改逻辑 |
| `graphrag_mcp_server.py` | MCP server 入口，`--mode` 互斥暴露两档 | ✅ tool description（正负空间） |

### 1.3 轻档 vs 重档 契约对照

| | 轻档（light） | 重档（heavy） |
|---|---|---|
| 暴露工具 | `graphrag_search_clause_item` + `graphrag_search_scenario` | `graphrag_ask` |
| 入参 | `question` | `question` + `mode`（deep/fast） |
| 返回 | `{in_domain, confidence, materials, cost}` | 契约六件（见 §4.4） |
| 跑 LLM？ | 否（纯向量检索） | 是（LangGraph 工作流） |
| `--mode` 注册 | `--mode light` | `--mode heavy` |

---

### 1.4 `switch/` 与 `tests/` 子目录（新领域照抄改，别从零写）

除 8 个顶层 `.py` 模块外，还有两个子目录支撑「档位切换」与「测试套件」——新领域**复用结构，只改领域相关断言**。

**`switch/` —— 档位切换（轻 ↔ 重）**

- `switch_graphrag_mode.py`：一次切 **5 处、缺一不可**，用法 `python3 switch_graphrag_mode.py light|heavy|--status`（系统 python3 即可，无需 graphrag env）：
  1. `~/.openclaw/openclaw.json` 的 `mcp.servers.graphrag-mcp.args --mode`
  2. `~/.dsh/profiles/headless/cordis.patch.yml` 的 `mcp-graphrag-mcp.args --mode`
  3. `~/.openclaw/workspace/MEMORY.md` 文件尾 `## GraphRAG` 段
  4. `~/.dsh/AGENTS.md` 文件尾 `## GraphRAG` 段
  5. `kg_regulation_notes.md` 的 §1（`## 1. GraphRAG` → `## 2.`）
- `switch/prompts/<name>.<mode>.md`：6 个提示词 block（`memory`/`agents`/`notes` × `light`/`heavy`）；改提示词时同步改对应 block，再切档生效。新领域的 5 处路径与 §2.3 可变点 #8 一致。

**`tests/` —— 测试套件（三层：纯逻辑单测 → 集成 → Harness E2E）**

| 文件 | 层 | 依赖 | 新领域要改 |
|---|---|---|---|
| `conftest.py` | pytest 配置（注册 `integration` marker） | 无 | ❌ 不改 |
| `_mode_guard.py` | 读当前注册档位（light/heavy），供两套 harness e2e 互斥 skip | 读 `cordis.patch.yml` | ❌ 不改 |
| `test_derive_contract.py` | 纯逻辑单测：契约反推（fast/deep 从 messages 反推 `tools_used`/`graph_tool`），**无 LLM** | 无 | ✅ 溯源/契约字段名 |
| `test_light_tier.py` | 轻档：`test_light_domain_conf` 纯逻辑 + 真实向量检索 | Neo4j + Ollama bge-m3 | ✅ 索引名/阈值/域内外锚词 |
| `test_mcp_server.py` | MCP server：`test_graph_tool_schema` 纯本地 tool 定义 + 起真实 stdio server end_to_end | Neo4j（起 server 时） | ✅ tool 名/正负空间 |
| `test_graphrag_agent.py` | `graphrag_agent` 集成（真实 deepseek-v4-flash） | Neo4j + Ollama + DeepSeek | ✅ 域内/域外锚词 |
| `test_harness_e2e_light.py` | Harness E2E（轻档，经 DSH headless） | 全远程 + DSH | ✅ 路由/降级/统计走 Cypher 断言 |
| `test_harness_e2e.py` | Harness E2E（重档，经 DSH headless，约 7~8 分钟） | 全远程 + DSH | ✅ 路由/降级/护栏逮错断言 |

跑法见各文件头注释（graphrag conda 环境：`/usr/lib64/anaconda3/envs/graphrag/bin/python -m pytest ...`）。两套 harness e2e 按当前注册档位由 `_mode_guard` 自动互斥——注册轻档只跑 `test_harness_e2e_light`、跳重档，反之亦然（同域两档互斥激活，SPEC §4.1）。

新领域**改的是「锚词 + 契约字段名 + 索引名/阈值」，不是测试结构**：六份 test 文件、`conftest.py`、`_mode_guard.py` 全复用。

---

## 2. 领域模型：从「银行会计」到「新领域」的映射（核心）

银行会计参考实现的核心是**一条七层层级链**，它决定了后续所有可变点的形态。新领域接入的第一件事，是把自己的领域抽象成同样的一条层级链。

### 2.1 参考实现的层级链（→ schema.json 的节点与关系）

```
业务规程(REGULATION) → 章(CHAPTER) → 节(SECTION) → 条(CLAUSE) → 款(ITEM) → 会计分录(SCENARIO) → 会计科目(SUBJECT)
```
- 关系统一为 `BELONGSTO`，方向 = 下层 → 上层。
- 向量索引按「可被自然语言检索的文本层」建了 **3 个**：条（clause）、款（item）、会计分录（scenario）。章/节/科目不做向量索引（要么太少、要么走图查询）。
- `regulation_id` 用于在**多子图共库**时锁子图（notes.md §0，最高频坑）。

### 2.2 映射到新领域时，你要回答的三个问题

1. **层级链是什么？**（几层、每层什么标签、关系方向）
2. **哪几层值得建向量索引？**（有独立可检索文本的层；纯计数/列举层交给图查询）
3. **溯源格式长什么样？**（答案末尾 DataReference 引用哪些字段——对应参考实现的 clause_num/item_num/business_sort 等）

### 2.3 八个可变点总表（新领域照此逐项改）

| # | 可变点 | 位置 | 参考实现 | 改什么 |
|---|---|---|---|---|
| 1 | 域三常量 | `config.py` | KG_NAME/KG_SCHEMA/KG_NOTES | 数据源名(= `.datasources.json` 里同名 `name`,连接参数从治理框架读) + 两个资源文件绝对路径 |
| 2 | 向量索引 + 检索查询 | `config.py` | clause/item/scenarios 三组 | 索引名 + `retrieval_query`（含标签/属性/归属 MATCH） |
| 3 | 阈值/模型 | `config.py` | `LIGHT_IN_DOMAIN_THRESHOLD`/`DEEPSEEK_MODEL`/`EMBED_MODEL`/`OLLAMA_URL` | 轻档 in_domain 阈值(默认 0.8)、LLM(默认 `deepseek-v4-flash`)、embedding(默认 Ollama `bge-m3`) |
| 4 | 向量 tool description | `core.py` | clause_tool/item_tool/scenario_tool | 「检索 X 业务规程中…」→ 新领域措辞 |
| 5 | Text2Cypher 提示词 | `core.py` | `cypher_prompt` | 层级结构说明 + 关系方向正反例 + `corrector_schema` 的 `"REGULATION"` 过滤 |
| 6 | 重档提示词 + 溯源格式 | `heavy_tier.py` | decompose/router/grade/generate/system + `DataReference_Example` | 层级措辞 + 溯源字段名 |
| 7 | MCP tool description | `graphrag_mcp_server.py` | GRAPH_TOOL / LIGHT_*_TOOL | 正空间/负空间 + 返回契约说明 |
| 8 | 两档提示词 block + 注册 | `switch/prompts/*.md` + 注册文件 | memory/agents/notes × light/heavy | MEMORY.md/AGENTS.md 段 + openclaw.json/cordis.patch.yml |

> 每一处的改法详见 §3（轻档）和 §4（重档），端到端流程见 §5。

---

## 3. 轻档开发规范

### 3.1 目标与契约

轻档提供**两个原子向量检索工具**，让 Harness 拿到「材料 + 置信」后自行综合答案。**不产成品答案、不跑 LLM**。

契约（`light_tier.py`）：

```python
# graphrag_search_clause_item(question) → 条+款成对检索
{"in_domain": bool, "confidence": float, "materials": {"clauses": [...], "items": [...]}, "cost": {...}}
# graphrag_search_scenario(question)  → 会计分录检索
{"in_domain": bool, "confidence": float, "materials": {"scenarios": [...]}, "cost": {...}}
```

### 3.2 判定规则（先写死、后参数化）

- `confidence` = **首条（最高）相似度 score**（不是 top-k 均值 —— 见 `_light_domain_conf` 里 Jean 11-08 的裁决注释：均值会压低估有强命中的序列）。
- `in_domain` = 首条 score ≥ `LIGHT_IN_DOMAIN_THRESHOLD`（默认 `0.8`）。
- 无命中 → `(False, 0.0)`；字段含 None 的 score 过滤后取 max。

### 3.3 开发步骤

1. **建向量索引**（Neo4j，每个可检索文本层一个；参考实现的索引名在 `config.py` 里定义）。
2. **写检索查询** `retrieval_query`：包法固定 —— `CALL db.index.vector.queryNodes($index,$k,$embedding) YIELD node,score … ` + 既有 COLLECT 聚合 + 归属 MATCH，返回 `{层名:[...]}`。
3. **写工具函数**：复用 `_vector_search_materials` + `_light_domain_conf`，只改「检索哪几个索引 + materials 归位」。
4. **cost 如实上报**：轻档无 LLM，`llm_calls=0`；条+款两次检索 `tool_calls=2`、分录一次 `tool_calls=1`；token=0。
5. **MCP tool description**：写清正空间（可检索什么）/负空间（统计列举别用它、域外别调）/返回结构。

### 3.4 轻档验收

- 三件套遵从（验证 → 跨域路由 → 如实降级）9/9；
- 数量统计/对象列举类问题**不调**向量工具（改走 Cypher 引擎），靠 description 的负空间拦住；
- `in_domain`/`confidence` 与实际相关性一致（阈值得当，别把低分材料放进来）。

---

## 4. 重档开发规范

### 4.1 目标

一个成品问答工具 `graphrag_ask(question, mode)`：领域内自由编排，产出带溯源的答案 + 完整观测。

### 4.2 两种模式

| mode | 实现 | 适用 |
|---|---|---|
| `deep`（默认） | V3 自定义 StateGraph（14 节点） | 复杂 / 一句多问 / 多跳 |
| `fast` | V1 `create_react_agent` + 4 工具自由组合 | 简单单轮 |

### 4.3 deep 模式工作流（StateGraph，`heavy_tier.py:678`）

```
START → decompose ──> router ──(条件)──> vector_tool ──> grade ──(条件)──> generate ─┐
                              ├──────────> extract_entities → generate_cypher → validate_cypher ─(条件)─> correct_cypher(回 validate) / execute_cypher → generate_cypher_answer ─┤
                              └──────────> direct_answer ────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
                                                                    └──> loop_check ─(条件)──> router（还有子问题）/ summarize → END
```

| 节点 | 职责 | 提示词可变点 |
|---|---|---|
| `decompose` | 拆子问题（有序） | `decompose_system_prompt`（层级说明） |
| `router` | function-calling 选工具 | `router_system_prompt`（工具规则 + 层级） |
| `vector_tool` | 执行向量检索 | 无（走 core 的 tool） |
| `grade` | 相关性判断 | `grade_system_prompt`（较通用） |
| `generate` | 生成答案 + DataReference | `generate_system_prompt` + `DataReference_Example` |
| `extract_entities`/`generate_cypher`/`validate_cypher`/`correct_cypher`/`execute_cypher`/`generate_cypher_answer` | Text2Cypher 链 | `core.py` 的 `cypher_prompt` |
| `direct_answer`/`loop_check`/`summarize` | 兜底 / 循环 / 汇总 | 较通用 |

### 4.4 契约六件（`_derive_contract` → `graphrag_ask` 返回）

```python
{
  "answer": str,            # 答案 + 末尾 DataReference 溯源
  "in_domain": bool,        # 命中工具/带溯源/有 cypher 任一即域内
  "confidence": float,      # 启发式：子问题完成率 × 降级惩罚
  "retrieval_state": {"tools_used": [...], "node_ids": [...], "cypher": str|None},
  "latency_hint": "deep"|"fast",
  "call_trace": [{"node": str, "summary": str}],
  "cost": {"elapsed_sec", "llm_calls", "tool_calls", "token_usage"},
  "elapsed_sec": float,
}
```

### 4.5 开发步骤

1. **改 `core.py` 的 `cypher_prompt`**：层级结构说明 + 关系方向**正反例**（参考实现给了 9 条规则 + 4 组正反例，新领域要重写这些例子）+ `cypher_query_corrector` 里 `"REGULATION" in …` 的标签过滤。
2. **改 `heavy_tier.py` 的 5 个提示词 + `DataReference_Example`**：把「银行会计/章/节/条/款/会计分录/会计科目」换成新领域层级；`DataReference_Example` 的溯源字段换成新领域字段。
3. **改 `core.py` 三个 tool description + `graph_tool` docstring**。
4. **改 `graphrag_mcp_server.py` 的 `GRAPH_TOOL` description**：正空间/负空间/契约六件说明/「何时调用」。
5. **保持无状态不变量**（§6），`graphrag_ask` 入口逻辑不因新领域而变。

### 4.6 重档验收

- 契约六件结构恒在（含异常兜底也返回同构结构 + `elapsed_sec`）；
- 答案溯源可回查（DataReference 的 id 能定位到节点）；
- 域外问题不越界（`in_domain=False`，Harness 换引擎）；
- 护栏逮错（负样本）能暴露适配器弱点（参考 P0 spike 的「崩溃兜住」「口径纠正」2/2）。

---

## 5. 新领域接入端到端流程（step-by-step）

1. **建子图 + 向量索引**（Neo4j）：按 §2.2 确定层级；多子图共库则保留 `regulation_id` 之类的子图锁字段；为可检索文本层建向量索引。
2. **生成 `schema.json`**：用 `gen_schema.py`（参考实现产出、冻结），子图唯一权威声明——标签/属性/关系/样例值。**不动态采样 Neo4j**。
3. **写 `notes.md`**：§0 锁子图（最高频坑）→ §1 工具用法 + 三件套编排（轻/重档不同）→ 业务专属坑（语义去重口径等）。
4. **改 `config.py`**：三常量 + 索引名/检索查询 + 阈值（§2.3 #1/#2/#3）。
5. **改 `core.py`**：tool description + cypher_prompt + corrector 过滤（§2.3 #4/#5）。
6. **改 `heavy_tier.py`**：5 提示词 + DataReference（§2.3 #6）。
7. **改 `graphrag_mcp_server.py`**：tool description 正负空间（§2.3 #7）。
8. **写 `switch/prompts/*.md`** 两档 block（memory/agents/notes × light/heavy），并注册（§2.3 #8）。
9. **注册 MCP + 提示词**：openclaw.json + cordis.patch.yml + MEMORY.md + AGENTS.md（见部署清单 DEPLOY.md §3，5 处联动）。
10. **验证**：三件套 9/9 → 护栏逮错 → 两档对照 benchmark（§7）。
11. **部署发布**：见 [部署清单](../../graphrag-mcp/DEPLOY.md) §〇「部署路径导航」——资源就位 → 改 `config.py` → 注册 + 提示词 + 切档 → 验证。

---

## 6. 红线与不变量（禁止改，否则破坏系统契约）

1. **无状态不变量**（`heavy_tier.py:graphrag_ask` 头注释）：昂贵资源（llm/graph/向量检索器/workflow 定义）模块级只加载一次；**MemorySaver + thread_id + 编译实例必须每调新建**，不得提升为模块级/按 session 缓存。否则同一 session 多次调用会串起局部对话记忆，破坏 SPEC §6.2「KGAdapter 无状态」。
2. **轻档纯向量检索、无 LLM**：`llm_calls=0`。别把轻档「顺手」改成带 LLM 的合成，那是重档的活。
3. **schema.json 是子图唯一权威**（`schema.py`）：不动态采样 Neo4j，避免无关子图元数据混入 + adapter/harness 两份 schema 漂移。
4. **tool description 必须写正负空间**：这是 Harness 路由成败的关键（graphrag-2026-advances.md §6.5），不是可省略的文档。
5. **cost 块恒在**：轻/重档、异常兜底路径都要返回同构 cost（`_zero_cost` / `_cost_block`）。
6. **两档互斥激活**：`--mode` 决定暴露哪套工具；正常部署一域一档，两档同域互斥是论文 A/B 对照的实验设计，不是常态。

---

## 7. 验证与验收标准

- **三件套遵从 9/9**：域内 / 域外 / 降级三类各 3 题，路由正确率 100%（验证 → 跨域路由 → 如实降级）。
- **护栏逮错（负样本）**：专触发适配器弱点的样本，Harness 能独立逮住（参考 P0 spike 2/2）。
- **两档对照 benchmark**：轻档 top-K 随机漏检 vs 重档稳定补全，量化「独立验证」价值。
- **轻档阈值**：`LIGHT_IN_DOMAIN_THRESHOLD=0.8`（首条相似度）作为默认，按新领域数据分布可调，但需留决策记录（参考 Jean 11-08 的「max 而非均值」裁决）。

---

## 8. 参考实现索引（代码 → 文档）

| 想知道什么 | 看哪里 |
|---|---|
| 领域三常量 + 索引/查询/阈值长什么样 | `graphrag-mcp/config.py` |
| 向量检索器/tool/graph_tool/cypher_prompt 怎么建 | `graphrag-mcp/core.py` |
| 轻档两工具完整实现 | `graphrag-mcp/light_tier.py` |
| 重档 14 节点 workflow + 契约六件 | `graphrag-mcp/heavy_tier.py` |
| MCP 入口 + 两档互斥 + tool description | `graphrag-mcp/graphrag_mcp_server.py` |
| 两档提示词 block（MEMORY/AGENTS/notes） | `graphrag-mcp/switch/prompts/*.md` |
| 档位切换 5 处联动 | `graphrag-mcp/switch/switch_graphrag_mode.py` |
| 测试套件（纯逻辑/集成/E2E） | `graphrag-mcp/tests/`（6 个 test 文件 + conftest + _mode_guard） |
| 上机部署 5 处联动 + 网络依赖 | `graphrag-mcp/DEPLOY.md` |
