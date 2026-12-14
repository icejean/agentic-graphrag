# Agentic GraphRAG：从单体优化到确定性治理 · [English](README-en.md)

> **Agentic GraphRAG: From Monolithic Optimization to Deterministic Governance — the main driver and trust guarantee for *stably* exceeding experts**

本仓库是论文 **《从单体优化到确定性治理：Agentic GraphRAG 稳定超专家的主驱动与信任保证》** 的源码与数据，覆盖税收法规知识图谱的完整建图管线、两档（轻/重）MCP 适配器、评测体系与全量证据。

论文已发表于 arXiv：**[arXiv:2612.16401](https://arxiv.org/abs/2612.16401)**。正文见 [`paper/graphrag-paper-draft-v3.md`](paper/graphrag-paper-draft-v3.md)（中文定稿）。

---

## 一句话主张

大语言模型的非确定性是高精度领域落地的根本障碍，任何采样参数都无法在单体内部消除它。本文在税收法规知识图谱上实证：

- **① 确定性治理是质量的主驱动**——把领域检索经验外部化为 `notes.md` 客观规则（「语义编程」的「超参数调优」），把 Pilot 结论层准确率从 90.9%（带轮间非确定）稳定收敛到 100%。
- **② 独立验证是确定性的兜底措施和信任保证，而非「更准」**——baseline 推高后重档不再显著改变准确率（100 题 round3：轻 95% / 重 96%，差 1 点不显著），却交付「经过独立核验的答案」。

一句话 novelty：**让确定性计算引擎反向验证概率性检索引擎**——用 Cypher 确定性重算核验 GraphRAG 的检索与答案。

与已发表的《Multi-engine Joint State Data Analysis》（[arXiv:2611.00807](https://arxiv.org/abs/2611.00807) · [仓库](https://github.com/icejean/multi-engine-joint-state-data-analysis)）互补：前者精确**计算**结构化数据，本文精确**检索**运用业务知识；两者共享同一套 **M+S 运作机制**（M=多轮自主迭代、S=一次性注入）。

**延伸阅读**：作者已出版著作 **《GraphRAG实战》**（系统讲解 GraphRAG 的原理与实践）——[出版介绍](https://mp.weixin.qq.com/s/u1dRaxawTtsNpJRu813ITg) · [配套仓库](https://github.com/icejean/GraphRAG)。

---

## 仓库结构

```
agentic-graphrag/
├── paper/                  # 论文 + 设计文档
│   ├── graphrag-paper-draft-v3.md    ← 中文定稿（第三稿）
│   ├── graphrag-kgadapter-dev-guide.md
│   └── ...                # 架构、2026 进展
├── code/
│   ├── mcp/                # 税收法规 KGAdapter（两档 MCP 服务器）
│   │   ├── core.py heavy_tier.py light_tier.py schema.py
│   │   ├── graphrag_agent.py taxregulation_mcp_server.py
│   │   ├── switch/         # 轻/重档切换 + 两档 prompt
│   │   └── tests/          # 单测 + 集成 + 两档 e2e（含深圳 e2e）
│   └── pipeline/           # KG 建图 + 评测管线（67 个脚本 + schema.sql）
│       ├── crawler.py clause_parser.py build_graph.py build_embedding.py …  # 建图链
│       ├── ragas_eval.py bonus_metric.py exceeds_expert_eval.py trust_axis_recompute.py …  # 评测链
│       └── schema.sql      # MySQL tax_regulation 库结构
├── data/
│   ├── qa_gold.json        # 评测 gold 全集（2000 条，含质量标注）
│   ├── benchmark/          # 抽样基准（100 题 / 20 题 / 信任轴 / 确定性）
│   └── resources/          # tax_regulation_notes.md + schema.json（「S 锚点」）
├── specs/                  # 11 份 SPEC（建图/两档 MCP/ragas/超专家/…）
├── results/                # 全量评测证据
│   ├── 20q-eval-report.md  # 20 题两档测评报告
│   ├── trust-axis-*.md     # 信任轴（确定性轴）结果
│   ├── round1/ round2/ round3/         # 100 题 × 3 轮逐题结果
│   ├── ragas_eval_out/                  # ragas 评估逐题产物
│   └── pass3_*/                          # pass@3 逐题结果（信任轴）
└── chats/                  # DataAI Portal 实际对话记录（4 个 HTML）
```

每个文件的详细用途见 [`MANIFEST.md`](MANIFEST.md)。

---

## 两档架构

| | 轻档（light tier） | 重档（heavy tier） |
|---|---|---|
| 主 Agent（Harness） | 自生成 + 自验证 | 独立验证 |
| 辅 Agent（LangGraph） | 无 | 生成 |
| 定位 | 单 Agent 基线 | 生成/验证分离（外证） |

- **契约六件**：MCP 适配器返回可溯源的结构化契约 `answer / in_domain / confidence / retrieval_state / call_trace / cost`。
- **时空护栏**：文件的 `region / level / source / effect_level` 属性，防止「引废止文件当现行依据、引当前文件处理历史问题」。
- **确定性来源的主从二分**：治理（过程侧）做质量、验证（输出侧）做信任。

---

## 数据

### 法规文件（documents）

知识图谱由官方税务局网站的税收法规文件构建，三源合计 **8,331 份**（均公开、无版权问题），另有解读 1,466 份、指引 3 份：

| source | 法规文件 | 出处 | 解读 |
|---|---|---|---|
| `fgk`（全国） | 5,025 | fgk.chinatax.gov.cn 政策法规库 | 1,054 |
| `guangdong`（广东） | 3,239 | guangdong.chinatax.gov.cn 地方性法规 | 180 |
| `shenzhen`（深圳） | 67 | shenzhen.chinatax.gov.cn 地方性法规（计划单列市） | 232 |

文件正文与层级存于 MySQL（结构见 `code/pipeline/schema.sql`），图存于 Neo4j（`__TAX_*__` 节点），可从 [`neo4j.dump`](https://huggingface.co/datasets/JeanYe/tax-regulation-knowledge-graph) 直接下载，或用 `code/pipeline/` 爬虫重建。

### gold 题库（qa_gold）

`data/qa_gold.json` 为评测 gold 全集 **2000 条**，三源均为官方税务局网站公开内容（无版权问题）。也可从 HuggingFace 直接下载：[`tax-regulation-qa-gold`](https://huggingface.co/datasets/JeanYe/tax-regulation-qa-gold)（2000 条 + 字段/来源/题型分布/引用说明）：

| source | 数量 | 出处 |
|---|---|---|
| `fgk` | 571 | fgk.chinatax.gov.cn 法规库「关联政策问答」 |
| `guangdong` | 1099 | guangdong.chinatax.gov.cn「政策文件 > 热点问答」 |
| `shenzhen` | 323 | shenzhen.chinatax.gov.cn「政策文件 > 热点问答」 |
| `constructed` | 7 | 题面修正（补地域/钉时间） |

每条的字段含 `answer_type`（binary/semantic/numeric/list）、`region`（全国/广东省/深圳市）、`gold_qualified`（质量门槛 1281 通过）、`gold_outdated`（110 条时效性专项，用于时空护栏测试）。质量门槛与分层抽样规范见 [`specs/gold-curation-spec.md`](specs/gold-curation-spec.md)。

数据截至 **2026-11-04**，不含三个来源（fgk / guangdong / shenzhen）此后新增的文件。纳入最新文件走统一增量管线（主闸为 `in_graph` 标志，规范见 [`specs/tax-kg-incremental-pipeline-spec.md`](specs/tax-kg-incremental-pipeline-spec.md)）。**增量爬取无需专门脚本或参数，直接重跑同一个爬虫**（`crawler.py` / `gd_crawler.py` / `sz_crawler.py`，手工触发）：靠 `(source, article_id)` 唯一键幂等 upsert + resume 跳过已爬文件，新文件以 `in_graph=0` 落库、正文（`content_html`）有变化的文件重置 `in_graph=0` 触发重处理、未变的保持不动。随后：

1. 新文件落库（`in_graph=0`）→ `scan_all --only-null` 分类 `structure_type` → `llm_run --only-new` 条款拆分；
2. **地方→全国搭桥**：省市级/计划单列市文件（广东、深圳）正文**没有内联超链接**（全国 fgk 有 5,004 个），须用 `gd_citation_extract.py` / `sz_citation_extract.py` 从正文抽《X》→ 标题精确匹配 → 合成 `inline_refs`（广东 3,939 条、74% 指向全国）。**不搭桥则地方文件无引用网络，检索时够不到全国框架**；
3. `fill_refs --only-null` 条级回填 → `build_graph --incremental` 按 `document_id` MERGE（据 `inline_refs` 建 CITES 边）→ `build_embedding --missing` 补向量 → 置 `in_graph=1`。

**从头建图（全量一次性）**与增量不同，要点：

1. **三源全量爬取、且多一个「数据清洗」阶段**：`crawler.py`（全国）/ `gd_crawler.py`（广东）/ `sz_crawler.py`（深圳）→ `scan_all.py` 分类 → `llm_run.py` 拆分 → 数据清洗（`fix_parent_id.py` / `fix_toc.py` / `classify_scope.py` / `resplit_scope.py`）→ 搭桥（`gd/sz_citation_extract.py`）→ `fill_refs.py` 回填；
2. **`build_graph.py` 全量重建、且必须先结构后向量**：全量模式 `DETACH DELETE` 整图重建（单事务分批 `LIMIT 20000` 防超限）会**丢掉已写的 embedding**，因此先定结构、再跑 `build_embedding.py`；增量模式则按 `document_id` MERGE、不动既有节点。完整流程与踩坑清单见 [`specs/tax-kg-construction-spec.md`](specs/tax-kg-construction-spec.md)。

---

## 复现

Python 依赖已冻结在 [`requirements.txt`](requirements.txt)（`pip install -r requirements.txt`，含 langgraph/neo4j/ragas/langchain 等）。

完整复现需要以下运行时环境（均不包含在本仓库）：

1. **Neo4j 图数据库** `tax_regulation`：由 `code/pipeline/` 建图链从公开法规源构建（`build_graph.py` + `build_embedding.py`，bge-m3 向量）。**也可直接下载已建好的图数据**（约 2GB）[`neo4j.dump`](https://huggingface.co/datasets/JeanYe/tax-regulation-knowledge-graph)，用 `neo4j-admin database load` 载入，跳过爬取 + 建图 + 向量化。dump 已清理为**纯税收法规域子图**，只含 `__TAX_*__` 六类标签（`__TAX_DOCUMENT__`/`__TAX_ITEM__`/`__TAX_INTERPRETATION__`/`__TAX_ATTACHMENT__`/`__TAX_GUIDANCE__`/`__TAX_REGULATION__`），无其它无关子图。
2. **MySQL 数据库** `tax_regulation`：含 `documents` 等表；`qa_gold` 表已导出为 `data/qa_gold.json`，可 `INSERT` 回填。
3. **DeepSeek API**：密钥经本地 `.datasources.json` 或后端凭证文件读取（见 `code/mcp/config.py`），**绝不入库**。
4. **DataAI Portal 运行环境（完全复现必需）**：两档架构的 Harness Agent（外层编排 / 独立验证）运行在 **DataAI Portal + DeepSeek Harness / OpenClaw 后端**之上。DataAI Portal 目前**不开源**；部分复现可参考开源版 [DataAI](https://github.com/icejean/dataai_with_jupyterlab_and_rstudio)了解更多，并需自行实现 **MCP Cypher 执行引擎**（即「确定性重算核验 GraphRAG 检索」所依赖的确定性计算通道）。

评测入口：

- 两档基准：`code/pipeline/exceeds_expert_eval.py`（超专家测评，标准见 `specs/exceeds-expert-spec.md`）
- ragas 四层指标：`code/pipeline/ragas_eval.py`（标准见 `specs/ragas-exceeds-gold-spec.md`）
- 信任轴/确定性：`code/pipeline/trust_axis_recompute.py`

---

## 来路

本仓库的落地不是一次灵光乍现，而是一条长期路线的水到渠成：

- 《GraphRAG实战》与《GraphRAG实战 II》把 GraphRAG 的原理与实践系统成书；
- 《Multi-engine Joint State Data Analysis》（[arXiv:2611.00807](https://arxiv.org/abs/2611.00807)）把「多引擎 × 持久上下文」的机制讲清；
- 本仓库再把 Harness Agent 的编排与独立验证、MCP 的按需插拔、DataAI Portal 的集成，真正落到税收法规这一高精度领域。

罗马不是一天建成的。税收法规域的落地，是上述每一步**厚积薄发、水到渠成**的结果；建图、评测、两档对照、时空护栏的全部证据都公开在此，可复现、可核算。

时代的洪流滚滚向前，AI 时代是百年未有之大变局，天地广阔，大有作为，容得下八仙过海，各显神通；做好自己，是走得更远的正道。

鹰击长空，鱼翔浅底，万类霜天竞自由，希望人们都用体育精神去竞争，让 AI 更快更好地赋能各行各业。

---

## 许可

代码与数据均采用 [MIT License](LICENSE)。税收法规条文与热点问答为官方公开内容，无版权问题。

论文作者：Jean Ye（[@icejean](https://github.com/icejean)）。
