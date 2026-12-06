# 税收法规域 ragas 测评方法论 SPEC ——「超 gold」高质量答案的测评局限与指标调整

> 定位：评估**方法论**规格，回答「ragas 指标该怎么用、对『超 gold』答案有哪些系统性局限、框架与指标要如何调整」。
> 锚定案例：题 #34（小规模纳税人月/季起征点，时空护栏题）。全分析 + 根因归纳 + 调整方案。
> 关联：`ragas-eval-spec.md`（管线与实现，本文为其方法学续篇）、`ragas_eval.py`、
> `gold-curation-spec.md`（gold 硬门槛 + outdated 专项）、`dataai-graphrag-differentiation.md`（时空护栏论点）。
> 状态：2026-11-27 定稿（案例已复跑验证，指标调整方向待 Jean 拍板）。

---

## 0. 一句话

ragas 的 stock 指标（`answer_correctness` / `faithfulness` 等）本质是 **reference-based 判分**——拿答案和「参照」（gold 一句话 / 检索原文）逐句对齐；而重档的差异化价值恰恰是**超出参照**（比 gold 更严谨、对检索材料做综合推理与时空纠错）。于是「答案越好，reference-based 分越低」。本文以题 #34 为锚，把这一机制坐实，并给出分层指标调整方案。

---

## 1. 背景与核心假设

**核心假设（待测评框架验证，非已证结论）**：重档（taxregulation_ask + Harness 独立验证）在大多数情形下**超越人类业务专家**——快、准、全、细、更严谨，且**每个引用点都有出处、有护栏检查**。

这一假设对测评框架提出硬约束：**不能用「与 gold 的相似度」当唯一尺子**。因为：

- gold 是官方问答的**精炼一句话**（业务专家在「快速给结论」语境下的产物），天然不含重档多给的那层严谨细节；
- 重档的「超 gold」不是噪声，是**独立验证 + 时空护栏 + 富信封溯源**的确定性产出（每个多出的点都有 `clause_id`/`document_id`/`effect_level` 背书）。

测评框架要能**量化这个「超 gold」增量**，而不是把它判成「与 gold 不一致 = 错」。

---

## 2. 案例全分析：题 #34（时空护栏题）

### 2.1 题目与 gold

| 项 | 内容 |
|---|---|
| id | 34（qa_gold，`gold_outdated=1`） |
| 题 | 小规模纳税人月销售额超10万元但季度销售额不超30万能否免征增值税？ |
| answer_type | `binary` |
| source_regulation | 国家税务总局公告2023年第1号（`aging=全文废止`） |
| gold（官方答案） | 按月纳税→月超10万的当月不免；按季纳税→季不超30万可按规免税 |

**为什么选它**：来源法规已全文废止，是「时空护栏」的天然试金石——naive 检索会踩废止的 2023年1号，重档应能识别并纠正。

### 2.2 两档实际行为（工具调用全景）

两档都**不是**「只调一个工具」，而是 Harness Agent 自主编排多工具（这是设计，见 §2.4 澄清）：

| 档 | 主检索工具 | 图检索（jupyter Cypher） | 其他 |
|---|---|---|---|
| 轻档 | `taxregulation_search_item`/`_document`（2 次向量检索） | **9 次** `jupyter-mcp run_code`（`datasource=tax_regulation`，Neo4j Cypher） | bash×3、list_datasources×1 |
| 重档 | `taxregulation_ask`（1 次，契约含 retrieved_contexts ≈84KB） | **2 次** `jupyter-mcp run_code`（Cypher） | read×2 |

**关键事实**：轻档答案引用的关键条文——增值税法第二十三条（clause 46321）、2026年第10号第一条第（一）项（clause 9397）、增值税法实施条例第四十三条（clause 55710）——**全部来自 jupyter Cypher 的返回值，不是来自向量检索**。轻档的向量检索命中的是 2023年19号/征管公告等其它条文。

### 2.3 时空护栏的实证表现

重档答案（2343 字那轮）时空护栏**火力全开**，逐条显式纠错：

1. 「财税〔2023〕19号、总局2023年第1号公告…自 2026-01-01 起已不适用」；
2. 「月销售额10万以下免税政策已由**起征点**制度取代」（识别 2026 制度过渡）；
3. 「原2019年、2023年公告『扣除销售不动产』特别规定…现行制度下不再单列」；
4. 「『一经选择、一个会计年度内不得变更』出自已废止的总局2019年第4号、2023年第1号，不宜再作为现行依据引用」；
5. 点出临界歧义：「新法写『未**达到**起征点』，未再写『以下（含本数）』…恰好等于30万有解释空间」。

轻档同轮答案则**没有**做这层时空纠错——它直接用了现行 2026 文件（因为现行文档在向量检索里排前，见 §2.5），引文也来自 Cypher 但未显式标出「旧文废止、制度过渡」。

**结论**：这一题里，时空护栏差异**不在结论**（两档结论都对，`binary_correct` 双 1.0），而在**「是否识别并纠正过时依据」**——这是重档严谨度的具体形态，也是纯结论指标量不到的。

### 2.4 context 口径修复（一次根因排查）

初跑发现轻档 `faithfulness=0.30`、重档 `0.72`，差值大得可疑。排查 session 文件定位根因：

- 旧 `_extract_contexts`（轻档）只抓 `taxregulation_search_*` 的 tool/result（2 个），**漏了 9 次 jupyter Cypher**；
- 旧 `_extract_heavy_contexts`（重档）只解析 `taxregulation_ask` 契约的 `retrieved_contexts`（4 个），**漏了 2 次 jupyter Cypher**；
- 轻档引文几乎全在 jupyter 结果里 → ragas 拿答案对 2 个向量 context 判「无据」→ 0.30 是**纯测量假象**。

**设计澄清（Jean 定）**：轻档设计上就是让 Harness Agent **自主调向量检索 + 图检索（jupyter Cypher）**；重档是 `taxregulation_ask`（MCP 内部富信封 + 时空护栏）+ Harness 自主 Cypher。两档的 jupyter Cypher 结果**都是答案 grounding 材料**，必须一并纳入 context。

**修复**：`_extract_contexts` / `_extract_heavy_contexts` 增补「`jupyter-mcp__run_code` 且 `arguments.datasource == "tax_regulation"`」的结果。`_session_tool_results` 返回值从 `(name, text)` 扩为 `(name, text, args)`。

### 2.5 修复后跑分 + faithfulness 反转

| 指标 | light（修复前→后） | heavy（修复前→后） |
|---|---|---|
| binary_correct | 1.0 → 1.0 | 1.0 → 1.0 |
| answer_similarity | 0.824 → 0.830 | 0.825 → 0.839 |
| **faithfulness** | **0.300 → 0.969** | **0.718 → 0.514** |
| context_recall | 1.0 → 1.0 | 1.0 → 1.0 |
| context_precision | 1.0 → 0.811 | 1.0 → 0.739 |

（context 数：轻档 2→10、重档 4→18，因 dsh 非确定，每轮 jupyter 次数有波动。）

**轻档 0.30 → 0.97**：坐实根因是口径漏抓，轻档答案确实 well-grounded。

**重档 0.72 → 0.51（反而降）**：已逐一核对重档引用的 clause/doc id（46321/9397/55711/108/46348/1934/4036/2009/23/219/4163/85/142）**全部在 18 个 context 里**，所以这不是提取漏，是真实信号。

### 2.6 faithfulness 反转的根因

重档这轮答案（2343 字）的严谨点，绝大多数是**综合推理 + 历史对比 + 否定式陈述**：

- 「起征点按**计税期间**整体适用，不能把季度合计折算成月额度判断」（综合推理）；
- 「实务中一般按『不超过30万』掌握」（领域惯例，非 context 原句）；
- 「原2019/2023 公告『扣除销售不动产』…**现行不再单列**」（否定式，从"没有"推导）。

faithfulness 把答案拆成 statement 逐句对 context，这些**推理/否定/惯例**不在 context 原句里 → 判「无据」。轻档答案「老实复述检索原文」恰好是最讨 faithfulness 喜欢的形态，故轻 0.97 > 重 0.51 **不代表轻档更好**。

---

## 3. 根因归纳：reference-based 指标的「超参照」惩罚

### 3.1 指标 × 参照 × 对「超参照」答案的行为

| 指标 | 参照 | 判分机制 | 对「超参照」答案 |
|---|---|---|---|
| `binary_correct` / `numeric_correct` | gold **结论** | 只比结论一致（1/0） | **不罚**（忽略论据详略） |
| `answer_similarity` | gold（embedding） | 语义向量距离 | **轻度罚**（容忍细节补充） |
| `answer_correctness` | gold（statement 级） | 逐句 TP/FP/FN | **严重罚**（多讲=FP 倒扣） |
| `faithfulness` | context（statement 级） | 逐句是否在 context | **严重罚**（推理/否定/惯例判"无据"） |
| `context_recall` / `context_precision` | context vs gold | 检索质量 | 不涉答案本身 |

### 3.2 重档的价值 = 「超出参照」

重档的差异化（时空护栏 / 独立验证 / 富信封溯源）每一环都产出「参照里没有的东西」：

- 时空护栏 → 纠正过时依据（gold 可能还停在废止法规上）→ 相对 gold 是「不一致」，相对 context 是「否定式推理」；
- 独立验证 → 综合、交叉核对、给出例外与边界 → 相对 context 是「推理」；
- 富信封 → 完整出处 → 相对 gold 一句话是「多余」。

于是**用 reference-based 指标评重档，等于系统性惩罚它的价值**。这不是 ragas 的 bug，是「以单一参照为尺子」这一范式的固有天花板（任何逐句对齐框架 DeepEval/G-Eval/Prometheus 同病）。

### 3.3 收口：两条结论 + 一个根因 + 一个反转

**两条结论**（本轮已证）：
1. Ragas 指标对**轻档有效**——轻档答案在参照「射程内」（复述检索原文 + 结论与 gold 一致），距离≈质量；
2. Ragas 指标对**超 gold 水准的重档不合适**——它量不出「比参照强」的东西。

**一个根因**：reference-based 指标量的是「离参照的距离」，不是「质量」。轻档（参照内）距离≈质量、重档（超出参照）距离被读成偏差——两条结论是同一根因的两面。

**两个精度**：
- 不是所有指标都失效：`binary_correct`（只看结论）+ `answer_similarity`（embedding 锚）对重档照样有效（都 1.0 / 0.84）；失效的只是 statement 级 reference 指标（answer_correctness 对 gold、faithfulness 对 context）。
- 盲区比「尺子太短」更本质：它**分不清「更强」还是「更错」**——多讲的严谨（好）和多讲的错误（坏）都是同一个「FP/偏离参照」，量不了**方向**。

**一个反转（进论文的正面论据）**：测评框架的失灵本身，是「重档超 gold」的旁证——只有「超出参照」才会让它失灵；反过来，正因 reference 指标量不了方向，才需要四层框架里那层「更长的尺子」（机械层 effect_level 判对错、严谨层 AspectCritic/专家判「更强 vs 更错」）。这不是「Ragas 有缺陷」的被动陈述，而是「现有评测范式在『超参照』维度上有结构性盲区、需新增一层评测」的主动论证。

---

## 4. 指标调整方案（分层）

按「参照类型」把指标分四层，各自对应重档的一个可验证维度：

| 层 | 测什么 | 参照 | 指标/实现 | 状态 |
|---|---|---|---|---|
| **机械层** | 时空时效、文号正确、来源在 KG | KG 元数据（effect_level/aging） | 抽答案引文 → 查表 → 确定性判「引没引废止文件」 | ✅ 已落地（§4.2 backfill_expiry + spike_timeline_guardrail） |
| **结论层** | 结论对错 | gold 结论 | `binary_correct`/`numeric_correct`（SimpleCriteriaScore） | ✅ 已有 |
| **语义层** | 语义贴近 | gold（embedding） | `answer_similarity`（bge-m3） | ✅ 已有 |
| **完备/丰富层（新增）** | 完备性 + 超 gold 的量 | gold 原子陈述 | `C`（完备 recall）+ `R`（丰富膨胀比 `\|S_a\|/\|S_g\|`） | ✅ 定稿（`bonus-metric-spec.md`） |
| **严谨层** | 综合推理正确性（过度推理） | 所引条文（context） | `AspectCritic` rubric（`synthesis_soundness`，窄靶） | ✅ 方向已定（`bonus-metric-spec.md` §8.2） |

### 4.1 各层要点

1. **机械层（最硬、最可发表）**：时空护栏差异化正好可被 `effect_level`/`aging` 元数据**确定性**量化——「答案是否引用废止/失效文件」零 LLM 判分、零专家标注，全量可跑。这是把「时空护栏最难复制」从定性论证升级为量化证据的第一步，优先做。
2. **结论层**：唯一「可锚 gold 且不罚严谨」的指标，但只覆盖结论型（binary/numeric）题；semantic/list 仍需另想办法。
3. **语义层（`answer_similarity`，重定位为「失灵示波器」，2026-12-02 定）**：量的是「答案与 gold 的语义距离」，与 R 测的是**同一根轴的相反两端**（`R=C/Precision`，Precision = 答案里还停在 gold 内的比例，正是 similarity 估的量）。超 gold 答案以「发散于 gold」为特征，故它**不进超 gold 判分、不设阈值**（阈值无解：正确答案 R=31 时 similarity 仅 0.82，逐字复述却≈1.0）。定位 = **证明 reference-based similarity 失灵的示波器**：报告连续分布、画它与 R 的逆相关、作 C 的粗粒度跑题哨兵，永不二值化、永不进判据。
4. **严谨层（无人区）**：参照不是 gold（gold 自己就是被超越的那句）。三条候选：
   - **AspectCritic rubric**（自定义「是否区分税目/凭证」「是否给抵扣前提」「是否纠过时依据」）——可自动化，但引入 LLM-judge 自身偏差（盲评 swap 已坐实 confirm+position bias）；
   - **判定点清单**（从 `gold_core_regs` 展开成必须命中的判定点，判分=命中率）——锚法规原文、可复核，但需专家审定清单（Jean 只审得起几条 → 只能做**校准集**，不能铺全量）；
   - **专家盲评**（5 维 rubric 已定稿）——真锚，不可规模化。

### 4.2 机械层落地记录（2026-11-27）

**元数据缺口是结构性的**：fgk 的财税文件(1533)/工作通知(813)/其他文件(490) 三频道页面不带时效标记（无 `.arc_date .xg`），共 2836 份 `effect_level` 全空；只有规范性文件/法律/行政法规/部门规章频道带时效。这恰是「到期失效」踩坑重灾区（财税文件=核心政策公告）。

**backfill_expiry.py**（机械，零 LLM）：从正文抽「有效期结束日」（`至/执行至/有效期至/施行至…年…月…日` + 相对 `有效期X年` + 年省略 `自2020年3月1日至5月31日`），排除元文档（废止/失效/目录/名单 236 份），过期标 `effect_level='已失效'`。**已落库 396 份**（MySQL → `backfill_doc_timeliness.py` 同步 Neo4j），effect_level 有值文档 5396 → 5782。

**spike_timeline_guardrail.py**：机械判分器——抽答案引文 `document_id N`/`文件 N`（含 `=`/反引号变体）→ 查 `effect_level` → 出「时效画像」。判分口径：
- `REPEALED` = {全文废止, 已废止失效, 废止, 失效, 全文失效, 全文失效废止, 失效废止, 无效, 已失效}；
- `MODIFIED` = {已修改, 部分有效, 部分失效, 条款失效, 部分废止}（单独标「待关注」）。

**关键发现——「踩坑 vs 纠错」对比很弱**：id=34 / id=1034 上两档都答对、都引废止文、都（程度不同）承认废止。根因=Harness 的 jupyter Cypher 给轻档也喂了 `effect_level`，轻档并非「时空盲」。时空护栏真实差异是 **always-on（重档 MCP 内部）vs model-driven（轻档靠模型自己想起来查）**，是覆盖率/可靠性差异，只有规模化跑几十题才能量成「轻档踩坑率 vs 重档踩坑率」的速率差。

**剩余缺口（2026-11-27 追加核查「被后续文件废止」）**：~2539 份仍 None（默认有效）。原设想「其中不少被后续文件废止」，核查后**不成立**：
- 废止目录（id=1268 等）废的是 1990s-2000s 老文件，KG 命中率仅 1%（老文件没爬进来）；
- inline_refs 超链接废止全量精判仅 18 条，且混入「根据/按照」假阳性（连紧口径都误判 id=5438），真正无歧义「宣布废止《X》」只有 ~2 条。

→ 结论：2539 None 的主体是「fgk 不给财税文件标时效、但文件本身现行有效」，默认按有效处理是正确近似，不是待挖的废止富矿。**backfill 定稿 = 396 份（有效期解析）**；「到期 vs 正式废止」语义区分（`valid_until` 字段，方案 B）留待需要分开统计时加。

---

## 5. 无人区与待拍板

1. ~~「超 gold」维度的 ground truth 是什么~~ → **已解决（2026-11-28）**：完备/丰富层锚 gold 原子陈述（C/R），严谨层锚所引条文（AspectCritic）。真空已填，见 `bonus-metric-spec.md`。
2. ~~严谨层先押哪条参照~~ → **已解决（2026-11-28）**：走 AspectCritic rubric（`synthesis_soundness`，窄靶 = 综合结论是否与所引条文一致 / 是否过度推理）。Jean 定：无专家人力审判定点清单，选可自动化的 rubric。
3. ~~faithfulness 怎么处理~~ → **已解决（2026-11-28）**：从跨档对比拿掉 faithfulness（grounding 参照 = 检索缓存 ≠ 真相，且溯源查验已兜底、属冗余重复验证）；「推理是否有据」的窄靶改由严谨层 AspectCritic 承担。见 `bonus-metric-spec.md` §1。
4. **judge 抖动 + dsh 非确定**：同一题多轮，重档答案长度/结论/工具调用次数都漂，规模化须每题多次判分取均值 + 记录方差。

---

## 6. 关联文件

| 文件 | 作用 |
|---|---|
| `ragas-eval-spec.md` | 管线与实现规格（本文的方法学续篇） |
| `ragas_eval.py` | 评估主脚本（已含 jupyter Cypher 纳入 context 的修复） |
| `gold-curation-spec.md` | gold 三硬门槛 + outdated 专项（`gold_outdated`/`gold_core_regs`） |
| `backfill_expiry.py` | 机械回填「到期失效」文档 effect_level（有效期解析，396 份） |
| `backfill_repeal_refs.py` | 「被后续废止」inline_refs 精判（探索性，精度差仅 ~2 条，未采用） |
| `spike_timeline_guardrail.py` | 时空护栏机械判分器（引文→effect_level→时效画像） |
| `bonus-metric-spec.md` | Bonus 指标 SPEC（Coverage+Bonus 定量「超 gold」，Faithfulness 作扣分闸门；§5.1 的候选答案） |
| `dataai-test/data/kg_regulation/compare_answers.py` | 两档盲评 5 维 rubric（专家评审锚，已定稿） |

---

## 7. 上游 Ragas 版本演进与本方案的关系（2026-11-27 调研）

**版本现状**：本方案用 ragas 0.3.2；上游最新 0.4.4（2026-11 安全补丁），主版本 0.4.0（2025-12）改为实验中心 API（`ragas.metrics.collections` + `MetricResult` + `@experiment`，`evaluate()` 弃用）。上游 2026 基本停滞（1→11 月仅一个安全补丁），另出现社区硬分叉 `ragas-ng`（去 LangChain、LiteLLM、OpenTelemetry）。

**对本方案三个直接影响**：

| 本方案用 | v0.4 命运 |
|---|---|
| `SimpleCriteriaScore`（binary_correct/numeric_correct） | **移除，无直接替代** ⚠️ |
| `answer_similarity`（embedding 公共锚） | 改名 `SemanticSimilarity` |
| `AspectCritic`（严谨层候选） | `@discrete_metric()` 装饰器 / `Simple Criteria Scoring` |

**核心结论不变**：`AnswerCorrectness`（`reference` 替代 `ground_truths`）与 `Faithfulness` 仍 reference-based，**「超参照惩罚」未变**——再次印证 §3.3「这是范式属性、非版本 bug」。

**新方向（论文可引的外部论据）**：`Rubrics based scoring` / `Instance specific rubrics scoring` / `Simple Criteria Scoring` 成为官方一等公民——即 §4 严谨层「更长尺子」的官方工具化。**业界正朝 rubric/criteria-based 收敛**：量「超参照」只能靠 rubric，不靠 reference 对齐。

**判断**：暂不升级 0.4（升级要重写 `SimpleCriteriaScore` + 换 `@experiment`，收益仅「官方 rubric 工具」，而 rubric 的**内容**才是无人区）。真到严谨层落地时，再在「留 0.3.2 自定义 AspectCritic」vs「升 0.4 用官方 Rubrics」之间选。

---

## 8. 研究定位：从「幸福的烦恼」到「论文要填补的空白」

**前提链**：税收法规域大规模 KG（8331+ 文档、98584 条款、时空护栏/富信封/CITES）→ 重档独立验证 → 问答质量稳定超人类专家 → 有了 gold 可用于测评。

**「幸福的烦恼」= 前沿证据**：重档超 gold 之后，reference-based 自动化测评框架（Ragas 等）没有能衡量「超参照」质量的——这不是我们的缺口，是**论文要填的研究空白**。novelty 不是「做得更好」，是「做到了没人做过、现有工具都不适配」；「没有现成的尺子」恰恰是「到了前沿」的定义。

**评测方法论 = 主线的后半段（不是杂事）**：
- 前半段（能力）：KG + 独立验证 → 快准全细严、出处护栏、超专家；
- 后半段（方法论）：超 gold → reference-based 失灵 → 自建四层评测框架（机械/结论/语义/严谨，§4）。

**护城河（别人进无人区要先补齐的四样）**：真实域大规模 KG + 可用的 gold + 稳定超专家的系统 + 一套自建的评测框架。

**与「自建唯一路」同构**：此前判断「空白 = 中文财税法规原生图 + gold 基准不存在 → 税收 KG 自建唯一路」；现在是同一逻辑的下半句——**KG 自建了、gold 自建了，连量它质量的尺子也得自建**。

**边界（诚实的下一站）**：「超专家」当前是案例级（退票费/起征点/复工复业）+ 机制级（reference-based 量距离不量质量）证据；升级为统计级 claim 还差 571 条分层抽样量化（§5）。
