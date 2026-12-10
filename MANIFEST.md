# 文件清单（MANIFEST）

本文按目录分组说明仓库内每个文件的作用，覆盖论文、源码（MCP 服务器 + KG 管线）、数据、SPEC 与评测证据。

> 结果目录 `results/` 内每题的 `q{gid}.json` 是同一结构的逐题产物，按「目录级说明 + 单文件样例」方式解释，不逐条展开（共 604 个）。

---

## 根目录

| 文件 | 作用 |
|---|---|
| `README.md` | 仓库总览：一句话主张、结构、两档架构、数据、复现环境、许可 |
| `README-en.md` | 仓库总览（英文版） |
| `MANIFEST.md` | 本文件清单 |
| `MANIFEST-en.md` | 本文件清单（英文版） |
| `LICENSE` | MIT 许可 |
| `requirements.txt` | graphrag 环境依赖（conda env: graphrag，Python 3.12，含 langgraph/neo4j/ragas/langchain 等全套） |
| `.gitignore` | 忽略 `__pycache__`/`.ipynb_checkpoints`/`.pytest_cache`/`.docx`/`.env`/`.datasources.json` 等 |

---

## paper/ — 论文与设计文档（12）

| 文件 | 作用 |
|---|---|
| `graphrag-paper-draft-v3.md` | **中文定稿（第三稿）**《从单体优化到确定性治理》——确定性治理主驱动 + 独立验证信任保证 |
| `graphrag-paper-draft-v3-en.md` | **英文稿**（arXiv LaTeX 的来源） |
| `gen_tex.py` | 从英文稿生成 `graphrag-paper.tex`（标题/摘要抽取、引用替换、pandoc 转换、Unicode 处理） |
| `graphrag-paper.tex` | arXiv 投稿 LaTeX 源码 |
| `graphrag-paper.pdf` | 编译好的 arXiv 投稿 PDF（25 页） |
| `refs.bib` | 参考文献（BibTeX，33 条） |
| `appendix-question-list-en.md` | 题目清单英译（115 个唯一题目：pilot 20 + scaled 100，5 题重叠；仅题面） |
| `appendix-question-list-zh-en.md` | 题目清单中英对照（逐题校对用） |
| `gen_appendix.py` | 从基准 JSON 生成两份题目清单附件 |
| `graphrag-kgadapter-dev-guide.md` | KGAdapter 开发指南（8 可变点复制法，一域一 MCP 工具） |
| `graphrag-2026-advances.md` | 2026 年 GraphRAG 相关进展调研（KAG/LightRAG/LegalGraphRAG 等） |
| `graphrag-architecture-one-pager.md` | 架构一页纸 |

---

## code/mcp/ — 税收法规 KGAdapter（两档 MCP 服务器）

### 核心模块

| 文件 | 作用 |
|---|---|
| `config.py` | 域专属常量（KG_NAME/KG_SCHEMA/KG_NOTES）+ Neo4j/DeepSeek 连接参数加载（只读外部 `.datasources.json`/后端凭证，密钥不入库） |
| `core.py` | 共享运行时状态：LLM / Embedding / Neo4j / 向量工具 / Text2Cypher 基础设施 |
| `schema.py` | 从 `KG_SCHEMA`（schema.json）渲染文本 + 结构化 schema 的纯函数 |
| `cost.py` | 成本观测块（cost）纯函数 |
| `graphrag_agent.py` | taxregulation-mcp 公共入口（facade） |
| `light_tier.py` | 轻档两个向量检索工具（重档子集，SPEC §4.1） |
| `heavy_tier.py` | 重档 GraphRAG Adapter（V3 自定义 agent + 契约 + 入口） |
| `taxregulation_mcp_server.py` | MCP server 入口（注册工具、契约六件 `answer/in_domain/confidence/retrieval_state/call_trace/cost`） |
| `REGISTER.md` | MCP 注册说明 |

### switch/ — 档位切换（OpenClaw + DeepSeek Harness 双后端）

| 文件 | 作用 |
|---|---|
| `switch_taxregulation_mode.py` | 切换轻/重档，一次切 5 处：OpenClaw（`openclaw.json` MCP 注册 + `MEMORY.md` 提示词）、DSH/DeepSeek Harness（`cordis.patch.yml` MCP 注册 + `AGENTS.md` 提示词）、共享 `tax_regulation_notes.md` |
| `prompts/notes.light.md` / `notes.heavy.md` | 两档共享的 notes 提示词（检索经验，论文「S 锚点」运行时形态） |
| `prompts/memory.light.md` / `memory.heavy.md` | OpenClaw 两档的 MEMORY 提示词 |
| `prompts/agents.light.md` / `agents.heavy.md` | DSH（DeepSeek Harness）两档的 AGENTS 提示词 |

### tests/ — 测试

| 文件 | 作用 |
|---|---|
| `conftest.py` | pytest fixture（连接/档位环境） |
| `_mode_guard.py` | 档位守卫（测试前校验当前档位） |
| `test_mcp_server.py` | MCP server 单元测试 |
| `test_derive_contract.py` | 契约六件推导测试 |
| `test_graphrag_agent.py` | Agent facade 测试 |
| `test_light_tier.py` | 轻档向量检索工具测试 |
| `test_harness_e2e.py` | 重档 e2e（8/8） |
| `test_harness_e2e_light.py` | 轻档 e2e（6/6） |
| `test_shenzhen_e2e.py` | 深圳（地方口径/时空护栏）e2e |

---

## code/pipeline/ — KG 建图 + 评测管线（64 .py + 2 .sh + schema.sql）

### 配置与 LLM 基础设施

| 文件 | 作用 |
|---|---|
| `config.py` | 爬取配置：`.datasources.json` 读 MySQL 连接、fgk 频道码、爬虫礼貌参数 |
| `llm_split.py` | LLM 拆分：法规原文发给 DeepSeek，按规则拆成 章/节/条/款/项/附件/落款 节点 |
| `llm_run.py` | LLM 拆分 + 质检 + 落库（spike 迭代与全量通用） |
| `llm_check.py` | LLM 质检切分结果（原文 + 切分 JSON → DeepSeek 查是否正确） |
| `analyze_problems.py` | 分析质检结果：问题率、分布、高问题文件、问题归类 |

### 爬虫（全国 fgk）

| 文件 | 作用 |
|---|---|
| `crawler.py` | 全国税收法规库爬虫：列表 → 正文 → 关联 → 落库（fgk.chinatax.gov.cn） |
| `parser.py` | 全国站正文页解析（HTML → 结构化信息） |
| `crawl_entities.py` | 爬取「解读（文字）」+「指引」两类实体，落 interpretations/guidance 表 |
| `crawl_qa.py` | 爬取关联问答答案正文，落 `qa_gold` 表（gold 题库） |

### 爬虫（广东）

| 文件 | 作用 |
|---|---|
| `gd_crawler.py` | 广东地方税收法规爬虫：导航树 → 列表分页 → 正文+附件+解读 → 落库 |
| `gd_parser.py` | 广东站正文/解读页解析 |
| `gd_rdwd_crawler.py` | 广东热点问答（rdwd）爬虫 → 拆问答 → 落 qa_gold(source='guangdong') |
| `gd_citation_extract.py` | 广东正文文件引用抽取 + 解析 → 合成 inline_refs（与全国同构） |

### 爬虫（深圳）

| 文件 | 作用 |
|---|---|
| `sz_crawler.py` | 深圳地方税收法规爬虫：POST 法规库列表 → 分页 → 正文+附件+内联解读 → 落库 |
| `sz_parser.py` | 深圳站正文/解读页解析 |
| `sz_rdwd_crawler.py` | 深圳热点问答爬虫 → 拆问答 → LLM 精判 suitable → 落 qa_gold(source='shenzhen') |
| `sz_zcjd_crawler.py` | 深圳独立政策解读（zcjd）爬虫：枚举 → 标题匹配 documents → 命中才下载 |
| `sz_citation_extract.py` | 深圳正文文件引用抽取 → 合成 inline_refs（与全国/广东同构） |

### 拆解与结构清洗

| 文件 | 作用 |
|---|---|
| `clause_parser.py` | P2 文档层级拆分解析器：先 DOM 分片，后逐段清洗 |
| `classify_scope.py` | 拆解范围分类 + 一般法律降级 |
| `scan_all.py` | P1.5 结构普查：扫描全库文档，分类 structure_type |
| `scan_nolevel.py` | 扫描无层级文档，出「补充分拆」清单 |
| `reclassify.py` | 用修正后的 classify_structure 重分类全库，更新 structure_type |
| `resplit_529.py` | 重拆被 P1.5 分类 bug 误判的文档 |
| `resplit_scope.py` | 重新拆分被误降级的 12 部税务相邻法律 |
| `fix_toc.py` | 剔除目录段（TOC）重复节点 |
| `fix_parent_id.py` | 修复 clauses_llm.parent_id：本地 0 基序号 → 全局 id |

### 建图与回填

| 文件 | 作用 |
|---|---|
| `build_graph.py` | 税收法规 KG 构边：MySQL(tax_regulation) → Neo4j(tax_regulation) |
| `build_embedding.py` | 给 KG 节点建向量索引（bge-m3 / 1024 维 / COSINE） |
| `fill_refs.py` | inline_refs 粒度回填：source_clause_id / target_clause_id + granularity |
| `backfill_seq_no.py` | 补 `seq_no`（文件内流水序），定向 UPDATE，不重建图、不丢 embedding |
| `backfill_node_attrs.py` | 把 source/region/level 写回 Neo4j DOC + INTERPRETATION 节点 |
| `backfill_doc_timeliness.py` | 回填文件时效字段到 Neo4j DOC 节点（从 MySQL documents 表） |
| `backfill_expiry.py` | 回填「到期失效」文档的 effect_level（方案 A） |
| `backfill_repeal_refs.py` | 回填「被后续文件废止」文档的 effect_level（inline_refs 来源） |
| `backfill_interp_content.py` | 回填解读/指引正文 content 到 Neo4j（清洗成纯文本） |
| `backfill_gd_attachments.py` | 补抓广东正文内联附件（重扫 content_html 补 attachments） |
| `migrate_split.py` | 把单一 associations 表拆成 4 张表（关联文件/解读/指引/问答） |
| `migrate_gd.py` | 广东增量 schema 迁移（加 source/region/level/in_graph + 改唯一键） |
| `schema.sql` | MySQL `tax_regulation` 库完整结构 |

### gold 治理与抽样

| 文件 | 作用 |
|---|---|
| `qa_gold_quality.py` | 评估 gold 质量：LLM 判内容形态 + 抽核心法规 → 机械校验可回答案性/时效性 → 标记 gold_qualified/gold_outdated |
| `classify_qa_type.py` | 扫描 qa_gold，用 DeepSeek 标注题型 answer_type（binary/semantic/numeric/list） |
| `classify_region.py` | 扫描广东问答，标注地域口径 region（全国/广东省/深圳市） |
| `sample_stratified.py` | 从可用 gold 分层抽 20 题（source×answer_type×region + 保底地方） |
| `sample_100.py` | 从可用 gold 分层抽 100 题（20 outdated + 80 正常，各自分层） |

### 评测（超专家 / ragas / Bonus / 严谨层）

| 文件 | 作用 |
|---|---|
| `exceeds_expert_eval.py` | 超专家完整测评管线（两阶段：正确性门槛 + 多维质量超越） |
| `exceeds_expert_preview.py` | 超专家新指标在 20 题留存答案上的预览 |
| `gen_20q_report.py` | 生成税域 20 题两档测评实验报告 md（迭代修订版结构） |
| `ragas_eval.py` | 税收法规域轻/重两档答案质量 ragas 评估（走 DSH e2e 提 context） |
| `bonus_metric.py` | Bonus 指标（完备度 C + 丰富度 R）正式脚本 |
| `aspect_critic_eval.py` | 严谨层 synthesis_soundness 批量判分（20 题两档） |
| `reverse_trap_eval.py` | 反向踩坑 judge（问历史引最新文）在 outdated 子集上的验证 |
| `subset_eval.py` | 4 道 semantic/list 题（q746/q1202/q1222/q1837）的补判 |

### spike（指标冒烟）

| 文件 | 作用 |
|---|---|
| `spike_bonus.py` | Bonus 指标冒烟（两题：q1 退票费 / q34 起征点） |
| `spike_aspect_critic.py` | 严谨层 synthesis_soundness rubric 冒烟（known-groups 定向验证） |
| `spike_timeline_guardrail.py` | 时空护栏机械判分 spike |

### 修复与复判（评测迭代中）

| 文件 | 作用 |
|---|---|
| `fix_decompose.py` | 修复 gold decompose 过度切分，重算 C/R |
| `fix_ss.py` | 修复 ss（synthesis_soundness）judge 误判，重判 grounded 性 |
| `fix_ss_web.py` | ss 真实验证：抓取答案中所有链接注入 context 后重判 |
| `judge_round3_stage1.py` | round3 全量 Stage 1 正确率判分（binary/numeric 读 CSV、semantic 走 sc3_） |
| `audit_q1222_sc3.py` | 对 q1222 三道 semantic 轮次重判 sc3，坐实 judge 方差 |
| `pass3_judge_3semantic.py` | 对 14 题并集里的 3 道 semantic 读已归档 3 轮答案判 sc3_ |
| `pass3_q45q217.py` | 对 round3 新暴露语义错题 q45/q217 跑 3 轮 pass@3 + sc3_ 判分 |
| `pass3_orchestrator.sh` | pass@3 多轮编排脚本 |
| `pass3_q909_run.sh` | q909 补跑 3 轮脚本 |

### 信任轴与测试

| 文件 | 作用 |
|---|---|
| `trust_axis_recompute.py` | 重算信任轴 4 指标（结论翻转率/逮住率/护栏触发率/outdated 踩坑率，17 题） |
| `test_delete_pipeline.py` | 逐份删子图 + 增量重建 端到端测试 |

---

## data/ — 数据（7）

| 文件 | 作用 |
|---|---|
| `qa_gold.json` | **评测 gold 全集 2000 条**（MySQL `qa_gold` 全表导出，19 列含 answer_type/region/gold_qualified/gold_outdated 标注）。三源 fgk 571 + 广东 1099 + 深圳 323 + constructed 7 |
| `benchmark/sample100.json` | 100 题分层抽样基准（20 outdated + 80 正常） |
| `benchmark/stratified_sample20.json` | 20 题分层抽样基准（超专家测评） |
| `benchmark/determinism29.json` | 29 题确定性测评集 |
| `benchmark/det10_qids.json` | 确定性测评的 10 题 qid 子集 |
| `resources/tax_regulation_notes.md` | **notes.md（论文「S 锚点」）**——领域检索经验外部化的客观规则 |
| `resources/tax_regulation_schema.json` | **schema.json（与 notes.md 成对的资源文件）**——图 schema 定义 |

---

## specs/ — 规范文档（11）

| 文件 | 作用 |
|---|---|
| `tax-kg-construction-spec.md` | **税收法规 KG 建图规范**（核心：统一 ITEM 标签/单一向量索引/层级 parent_id/构边） |
| `tax-kg-guangdong-spec.md` | 广东地方性法规并入图规范（3239 文档/43445 条款） |
| `tax-kg-shenzhen-spec.md` | 深圳地方性法规并入图规范（计划单列市） |
| `tax-kg-incremental-pipeline-spec.md` | 增量管线规范（逐份删子图 + 重建，护栏=被引拒绝删） |
| `taxregulation-mcp-spec.md` | **两档 MCP 契约规范**（契约六件 + 两档 wire 契约 §4.1） |
| `exceeds-expert-spec.md` | **超专家测评标准**（两阶段框架 + 4 量化维度 + 确定性轴 4 指标） |
| `ragas-exceeds-gold-spec.md` | ragas 超 gold 四层指标规范（机械/结论/语义/严谨） |
| `ragas-eval-spec.md` | ragas 评估指标规范（中文适配/题型路由/context 口径） |
| `bonus-metric-spec.md` | Bonus 指标（完备度 C + 丰富度 R）规范 |
| `gold-curation-spec.md` | gold 整理规范（三源采集/三条硬门槛/时效性专项/分层抽样） |
| `P2-clause-splitting-spec.md` | P2 文档层级拆分规范（LLM 嵌套 JSON 拆分） |

---

## results/ — 评测证据

### 顶层报告与汇总

| 文件 | 作用 |
|---|---|
| `20q-eval-report.md` | 20 题两档测评报告（迭代修订版，正文一~六 + 附录逐题） |
| `100q-light-heavy-answers.md` | 100 题全量：题目 + gold + 轻/重档答案 + 每题判分表 7 指标（知乎附件） |
| `trust-axis-17q-results.md` | 信任轴 17 题构成 + 每轮 correct + 4 指标 + 两处纠错 |
| `trust-axis-pass3-17q.md` | 信任轴 17 题 pass@3（翻转/逮住/触发/踩坑，知乎附件） |
| `exceeds_expert_eval_out.json` | 超专家测评 20 题最终结果（四维 + 溯源） |
| `bonus_metric_out_fixed.json` | Bonus 指标（C/R）最终结果 |
| `synthesis_soundness_fixed.csv` | 严谨层 ss 判分最终结果 |
| `trust_axis_17q_out.json` | 信任轴 17 题原始判分输出 |

### 逐题原始结果（每目录一组，每题一个 `q{gid}.json`）

| 目录 | 内容 |
|---|---|
| `round1/` | **100 题基准** + 9 题 `gold_outdated` 时效性起步集（每题含题目/gold/轻档答案/重档答案/判分字段）+ `ragas_scores_round1.csv` 汇总 |
| `round2/` | **100 题基准** + 41 题补充（28 题 `gold_outdated` 时效性扩充 + 6 题地方口径 + 7 题 `constructed` 题面修正）+ `exceeds_expert_eval_out_round12.json` 汇总 |
| `round3/` | **100 题基准** + 41 题补充（构成同 round2；**论文引用口径：轻 95% / 重 96%**）+ `ragas_scores.csv` 汇总 |
| `ragas_eval_out/` | ragas 评估逐题产物 + 3 个汇总 csv（`ragas_scores_100q.csv` / `ragas_scores_20q_full.csv` / `ragas_scores.csv`） |
| `pass3_round1/2/3/` | 信任轴 14 题并集 × 3 轮 pass@3（翻转率/逮住率证据）|
| `pass3_q45q217_r1/2/3/` | round3 新暴露语义错题 q45/q217 补跑 3 轮 |
| `pass3_q909_r1/2/3/` | 漏题 q909 补跑 3 轮（list 题，稳定答对）|

> 逐题 `q{gid}.json` 与顶层汇总的关系：原始 JSON 是判分中间产物（可重跑生成），`ragas_scores*.csv` 与顶层 `.md`/`_out.json` 是聚合后的证据。论文 §5 引用的正确率/超专家率/信任轴指标均由这些逐题 JSON 聚合而来。

---

## chats/ — DataAI Portal 实际对话记录与运行时截图

DataAI Portal 中 tax_regulation 知识图谱问答的真实会话导出（HTML）+ 运行时截图（PNG），展示两档适配器实际运行效果及与官方「粤税宝-智能咨询」的同题对比。

### 对话记录（HTML，4）

| 文件 | 作用 |
|---|---|
| `chat-0846c698.html` | 最早税域 MCP 工具可用性验证 + 增值税税率分档问答（全国口径） |
| `chat-414d8ffd.html` | 铁路电子客票退票费进项抵扣问答（带 document_id/clause_id 溯源） |
| `chat-9785cd49.html` | Schema/notes 用法笔记 + 资源综合利用增值税即征即退（并行查询） |
| `chat-b7c890dc.html` | 深圳土地增值税预征率（地方口径 / 时空护栏） |

### 运行时截图（PNG，11）

| 文件 | 作用 |
|---|---|
| `tax_regulation-1.PNG`、`-2.PNG`、`-3.PNG`、`-4.PNG`、`-6.PNG`、`-11.PNG` | DataAI Portal 对话截图（6 张） |
| `tax_regulation-5.PNG`、`-7.PNG`、`-8.PNG` | 官方「粤税宝-智能咨询」对话截图（3 张，同题对比） |
| `tax_regulation-9.PNG`、`-10.PNG` | Neo4j Browser 查看 KG Schema 截图（2 张） |
