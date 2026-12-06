# 税收法规域 两档答案质量 ragas 评估 SPEC

> 交付对象：税收法规 GraphRAG（taxregulation_mcp）轻/重两档答案质量的 ragas 评估方案与实现规格。
> 关联：`ragas_eval.py`（评估脚本）、`taxregulation-mcp-spec.md`（两档契约）、
> 数据 `qa_gold`（MySQL tax_regulation 库）+ `classify_qa_type.py`（题型分类）。
> 参考：银行域 `dataai-test/data/kg_regulation/two_tier_bench.py`（自定义二元 judge，未用 ragas，本次税域重新设计）。
> 方法学续篇：`ragas-exceeds-gold-spec.md`（「超 gold」答案的测评局限与指标分层调整，锚定题 #34）。

---

## 0. 一句话说明

在 gold（`qa_gold` 571 题）基础上，用 **ragas 0.3.2** 对税域轻/重两档答案做多维判分对比；针对财税域「能/不能、是/否、数值」这类**结论型/确定性**题目，用 `SimpleCriteriaScore` 自定义二值判分（而非 stock 连续打分），并**按题型 `answer_type` 路由指标**。

---

## 1. 三要素

| 原料 | 配置 | 说明 |
|---|---|---|
| judge LLM | `deepseek-v4-pro` | `base_url=https://api.deepseek.com/v1`，`temperature=0`，`reasoning_effort="none"`（关 CoT），key 从 `~/.openclaw/openclaw.json` 的 `models.providers.deepseek.apiKey` 读 |
| embedding | Ollama `bge-m3` | `http://yangcloud.com.cn:11434`，与建图向量索引一致（多语，天然支持中文） |
| gold | MySQL `tax_regulation.qa_gold` | 571 题，列 `question`/`answer`(ground_truth)/`source_regulation`/`aging`/`effect_level`/`answer_type` |

环境：conda `graphrag`（Python 3.12.12），装 `ragas==0.3.2` + `instructor==1.10.0`（零升级配方见记忆 `dataai-ragas-eval-env`）。

---

## 2. 评估管线（ragas_eval.py）

走 **e2e Harness**（`dsh --profile headless --session-id <id> "<题>"`，cwd=`/home/ubuntu/.dsh`），stdout=最终答案，stderr=reasoning。脚本自动切档：

```
1. 读 gold（id/question/answer/answer_type）
2. 切轻档 → dsh 跑题（--session-id session-ragas-l{id}）→ 轻档答案 + context
3. 切重档(deep) → dsh 跑题（--session-id session-ragas-h{id}）→ 重档答案 + context
4. 按 answer_type 分组 → ragas 答案指标 → 两档 context 指标 → 汇总轻 vs 重
```

- 轻档跑时只注册两向量检索工具（`taxregulation_search_item/document`），答案由 Harness 独立验证生成；重档跑时注册 `taxregulation_ask`（deep 模式 14 节点 agent）。
- 原始答案落盘 `ragas_eval_out/q{id}.json`（含两档 contexts），判分结果落 `ragas_eval_out/ragas_scores.csv`。
- `--qid N` 跑单题、`--limit N` 跑前 N 题、`--no-run` 复用已落盘答案重判分。

### 2.1 context 提取（关键机制）

`--session-id` 让 DSH 把完整对话落盘 `~/.dsh/sessions/<cwd>/<session-id>/session.jsonl.zstd`（含 tool/call + tool/result），
脚本从 zstd 提取 tool/result 作 context（复用 Portal `deepseek_harness._parse_dsh_session` 的思路）：

| 档 | context 来源 | 提取函数 |
|---|---|---|
| 轻档 | `taxregulation_search_*` 的 tool/result（向量富信封）+ **jupyter-mcp Cypher 结果**（`datasource=tax_regulation`） | `_extract_contexts` |
| 重档 | `taxregulation_ask` 的 tool/result（契约 JSON，取 `retrieved_contexts` 字段）+ **jupyter-mcp Cypher 结果**（`datasource=tax_regulation`） | `_extract_heavy_contexts` |

> 2026-11-27 修正：两档的 Harness 自主 jupyter Cypher（图检索）结果**也是答案 grounding 材料**，已纳入 context（`_session_tool_results` 返回值扩为 `(name, text, args)`，按 `arguments.datasource == "tax_regulation"` 识别）。否则轻档引文（多来自 Cypher 而非向量）会被 faithfulness 误判为「无据」。详见 `ragas-exceeds-gold-spec.md`。

**坑 1：代理** —— httpx/openai 优先读 `ALL_PROXY(socks5)`，本机未装 socksio 会报错，须 `os.environ.pop("ALL_PROXY")` 走 http 代理（同 `core.py`）。

**坑 2：DSH 大结果截断** —— DSH 对 >~25K 字的 tool/result 会截断并 spill 到 `/tmp/dsh-spill-*/...txt`（截断提示里带 spill 路径）。重档契约含 `retrieved_contexts` 后 ~30K 超限，故 `_extract_heavy_contexts` 检测 `(Omitted ... dsh-spill)` 标记，从 spill 文件读回完整契约。spill 路径随机（内部 session id 与 `--session-id` 不对应）、在 /tmp 有被清理风险，规模化可改用「契约放截断摘要 + 全量另写稳定文件」。

---

## 3. 题型分类（qa_gold.answer_type）

**方法**：`classify_qa_type.py` 用 `deepseek-v4-flash`（urllib 直连，不走 langchain）对 571 题**开放分类**——给 4 个参考题型但允许 LLM 返回其他标签，全量过一遍后合并。

**合并结果**（canonical 值）：

| answer_type | 题数 | 含义 | 判分方式 |
|---|---|---|---|
| `binary` | 296 | 二值判断：结论二元对立（能/不能、是/否、可以/不可以、需不需要） | 二值结论判分 |
| `semantic` | 198 | 语义解释：解释原理、流程条件、规定阐述 | stock 连续打分 |
| `numeric` | 47 | 确定性数值/事实：税率、比例、数量、日期、期限 | 关键数值判分 |
| `list` | 30 | 列举：列出多个项目/情形/科目/清单 | stock 连续打分（漏检视角） |

离群标签合并：`条件判断`→binary（本质"是否可以"）、`抵扣期限`→numeric（确定性日期）。

---

## 4. 指标路由（核心方法学）

| answer_type | 主判分指标 | 实现 | 公共锚 |
|---|---|---|---|
| `binary` | `binary_correct` | `SimpleCriteriaScore`，definition="最终结论是否一致，一致记 1 相反记 0"，strictness=3 | `answer_similarity` |
| `numeric` | `numeric_correct` | `SimpleCriteriaScore`，definition="关键数值/事实是否精确一致，全对 1 有错/缺 0"，strictness=3 | `answer_similarity` |
| `semantic` | `answer_correctness` | stock，中文适配 | `answer_similarity` |
| `list` | `answer_correctness` | stock，中文适配（FN 捕获漏检） | `answer_similarity` |

- `answer_similarity`（bge-m3 embedding，纯向量、无提示词）作**跨类型公共锚**，稳定可对比。
- `strictness=3`：`SimpleCriteriaScore` 自洽多数投票（内部强制奇数），降低 judge LLM 抖动。

### 4.1 两档 context 指标（检索质量，论文「逮漏检 + 独立验证」两根腿）

对**两档都有 context 的行**（轻档 materials / 重档 retrieved_contexts）追加检索质量指标：

| 指标 | 测什么 | 对应论文主张 |
|---|---|---|
| `context_recall` | 检索材料是否覆盖 gold 关键事实（漏检检测） | 重档「稳定补全」vs 轻档「top-K 随机漏检」 |
| `context_precision` | 检索材料是否都相关（噪声检测） | 重档带评级应更精确 |
| `faithfulness` | 答案是否忠实于检索材料（不编造） | 「独立验证是确定性来源」的接地度 |

- 三个指标都需中文适配（`adapt_prompts(language="chinese")`，加 3 次重试应对翻译抖动）。
- context 截断到每段 3000 字再喂 ragas（富信封太大）。

---

## 5. 方法学决策与发现

1. **中文提示词适配**（必做）：stock 指标默认英文提示词，中文内容判分有偏差。用
   `metric.adapt_prompts(language="chinese", llm=LangchainLLMWrapper(llm), adapt_instruction=True)` + `set_prompts()` 翻译（参数小写 `"chinese"`）。`answer_similarity` 纯 embedding 不需适配。参考 https://docs.ragas.io/en/v0.3.1/howtos/customizations/metrics/_metrics_language_adaptation/

2. **`answer_correctness` 对二值题不可靠**：它做 statement 级 TP/FP/FN 分类 + 语义相似度。当答案「结论错但论据丰富、语义与 gold 相关」时（如把"能抵扣"答成"不能抵扣"，但引对了法规条文），得模糊低分（实测 0.26），看不出结论反了。→ 二值题改用 `SimpleCriteriaScore` 二值判分。

3. **二值判分完美**：`SimpleCriteriaScore` + 自定义 definition（"结论是否一致"），实测冒烟题 #1 判出 light=1（对）/ heavy=0（错）。

4. **截溯源尾段无影响**：重档答案末尾「参考资料」段截去后，answer_correctness 仅 0.256→0.253，根因不在溯源段。

5. **冒烟基线**（题 #1「退票费电子发票能否抵扣」，binary）：重档 deep 模式把"可以抵扣"答成"不能抵扣"（过度推理），轻档 Harness 独立验证答对——`binary_correct` 精准捕获 light=1/heavy=0。

6. **重档检索材料契约化**（对称于轻档）：`heavy_tier.py` 加 `retrieved_contexts` 字段，在 `vector_tool_node`/`execute_cypher` 累积检索材料（向量富信封 + Cypher 结果），`_derive_contract` 输出。注意 `intermediate_results[question]` 会被 Cypher 路径反复覆盖（entities→cypher→results→answer），故单独用列表累积、不混进 generated answer。

   ⚠️ **`retrieved_contexts` 是 ragas 测评专用、暂且为之**：由 `config.py` 的 `OUTPUT_RETRIEVED_CONTEXTS` 开关控制（测评 True / 生产 False）。生产置 False 即回退原契约（不含 retrieved_contexts，同时省掉 vector_tool_node 里为测评多跑的一次向量检索）；配套的 `spill-policy.maxInlineBytes: 200000`（cordis.patch.yml）也是测评专用，生产可保持默认 50000。

7. **重档答案的独立验证发生在 Harness 层**（重要）：看 session 日志，Harness 调完 `taxregulation_ask` 后，又自己用 jupyter-mcp 跑 Cypher + web_search 做独立验证。故重档「检索材料」实际有**两份**——`taxregulation_ask` 契约内的 `retrieved_contexts`（MCP 内部检索）+ Harness 自己 jupyter/web 查的结果。当前 ragas 只评前者，后者要不要计入 context 需另定。

8. **重档截断修复后超专家水平，ragas 尺子不对**（退票费电子发票能否抵扣，chat-414d8ffd.html）：重档拿到完整 retrieved_contexts（无 DSH 截断）后，答案正确区分「税目（其他现代服务 6%）≠ 抵扣凭证（电子发票）」，再给五道关（主体/人员/票面/用途/程序）+ 红冲/时效提示，**超出一般业务专家水平、比 gold（官方一句话"可以抵扣"）更严谨**。由此暴露测评口径问题：`answer_correctness` 拿答案和精简 gold 逐条对齐，多讲的严谨细节被当 FP 倒扣分，「比 gold 严谨」反而低分。→ 结论型/严谨型答案应只用 `binary_correct`（结论一致）+ `answer_similarity`，不用 statement 级 `answer_correctness`。

9. **重档漂的根因=可复现的逻辑过推（非随机噪声）**：同一题多轮，重档反复答成"不能抵扣"，根因是引对了财税〔2017〕90号（退票费税目=其他现代服务），却把「税目」过度推理成「因此不能抵扣」，漏了「抵扣资格由**凭证**（电子发票）决定、与税目无关」（2024年第8号第七条/第十条）。这是「引对法规却推错结论」的具体失败模式，比"非确定"更精确、更好写进论文。

---

## 6. 已知问题与待办

1. **judge 抖动**：`answer_correctness` 轻档三跑 0.584→0.500→0.316，`binary_correct` 靠 strictness 多数投票较稳但仍非确定；重档 deep 答案生成本身也非确定（同一题不同轮结论可翻，见 §5.9 逻辑过推）。规模化建议每题多次判分取均值（或固定 seed + 记录方差）。
2. **溯源尾段未剥**：答案含 DataReference/参考资料尾段，当前判分时一并计入（实测影响小，但语义/列举题可再验证）。
3. **context 指标已上（两档）**：轻档从 `taxregulation_search_*` tool/result、重档从 `taxregulation_ask` 契约 `retrieved_contexts` 取材料，faithfulness/context_recall/context_precision 均已接入。
4. **DSH 截断已解决**：`spill-policy.maxInlineBytes` 调大到 200000（cordis.patch.yml），常见 3-4 context 不再截断；极端复杂题仍超限时 spill 回读兜底。
5. ~~重档 Harness 层独立验证未计入 context~~ **（已修正 2026-11-27）**：重档答案另经 Harness 的 jupyter Cypher 独立验证，这部分材料**已纳入 context**（`datasource=tax_regulation` 的 `run_code` 结果）。轻档的 jupyter Cypher 结果也一并纳入。web_search 结果暂仍不纳入（与知识图谱检索需逐条标来源边界，见 `notes.md`）。
6. **list 型漏检口径**：当前用 answer_correctness 的 FN 近似，未做专门 recall 指标，可后补。
7. **绝对分偏低 = 尺子不对**（§5.8）：gold 是精炼官方答复，重档答案更严谨（多讲细节）反而被 `answer_correctness` 当 FP 倒扣；结论型/严谨型答案应只用 `binary_correct` + `answer_similarity`。
8. **严谨度/有用性维度 ragas 量不了，需自定义**：ragas 现有指标只量「结论对错 / 语义贴近」，量不了「是否区分税目与抵扣凭证」「是否列出抵扣前提」这类专家严谨度。后续可用 `AspectCritic` 自定义维度（如「是否区分税目/凭证」「是否给出抵扣前提条件」），或另设专家评审。

---

## 7. 交付物清单

| 文件 | 作用 |
|---|---|
| `dataai-test/data/tax_documents/ragas_eval.py` | 两档评估主脚本（切档+dsh+context 提取+ragas 判分+路由汇总） |
| `taxregulation_mcp/heavy_tier.py` | 重档契约加 `retrieved_contexts`（检索材料输出，需同步到 `/opt/dataai/dist/`） |
| `dataai-test/data/tax_documents/ragas_eval_out/` | 答案落盘（q{id}.json，含两档 contexts）+ 判分结果（ragas_scores.csv） |
| `dataai-test/data/tax_documents/classify_qa_type.py` | 题型分类扫描脚本（flash 开放分类） |
| `qa_gold.answer_type` | 题型标注列（571 题，4 类 canonical 值） |

> 部署注意：DSH harness 加载 `/opt/dataai/dist/taxregulation_mcp/`（非 workspace），改 `heavy_tier.py` 后须同步到 dist 才生效。
