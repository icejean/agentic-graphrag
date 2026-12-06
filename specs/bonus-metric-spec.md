# Bonus 指标 SPEC —— 「超 gold」的定量度量（完备性 C + 丰富度 R，严谨层 AspectCritic）

> 定位：定义并论证一个能**量化「超 gold」增量**的指标——把重档相对参照多出的严谨内容，从「被 reference 指标惩罚」变成「被奖励」。这是 `ragas-exceeds-gold-spec.md` §5.1「超 gold 维度的 ground truth 是什么」的答案。
> 关联：`ragas-exceeds-gold-spec.md`（父方法学）、`ragas_eval.py` / `spike_bonus.py`（实现落点）、`gold-curation-spec.md`（gold 质量门槛 = 参照效度前提）。
> 状态：2026-11-28 定稿。**关键收敛**（相对早期草案）：① 指标从「三量 + 合成指数」收敛为**两轴 (C, R)**；② grounding/novelty 两个 judge 删除（溯源查验兜底正确性，指标不再重复验证）；③ 严谨层走 AspectCritic rubric（窄靶=综合推理正确性）。

---

## 0. 一句话

两轴指标，都锚定 gold 的**原子陈述**：

- **Coverage C = 覆盖的 gold 陈述 / |S_g|** —— 完备性（Recall，越高越好，=1 即「没答漏」）。
- **Richness R = |S_a| / |S_g|** —— 丰富度（膨胀比，R=1 = 复述参照，R>1 = 超 gold）。

「超 gold」的判读 = **C≈1 且 R>1**（覆盖全 + 更丰富）。严谨层另由 AspectCritic rubric 单列，不并入 C/R。

---

## 1. 动机与定位：溯源兜底后的职责收窄

reference-based 指标（answer_correctness/faithfulness）量的是「离参照的距离」，不是「质量」。重档的差异化恰恰是「超出参照」，于是「答案越好、reference-based 分越低」（父 SPEC §3.3 范式属性）。

早期草案用「材料 M 是否蕴含答案陈述」作 grounding 门槛，冒烟（`spike_bonus.py`，q1/q34）暴露出两个结构性错误，据此收敛：

1. **grounding 参照错了**：M（检索富信封）是「本次检索到的缓存」，不是「真相」。重档的价值是「从 M 推导出来的东西」（工作举例、综合推理、废止溯源），不是「在 M 里的东西」。拿「M⊨a」判，它们天然是「无据」——`faithfulness` 对正确答案打出 0.30–0.66，方向都错。
2. **grounding 是冗余的**：重档答案**已经过溯源查验**（每条陈述带 `clause_id`/`document_id` 背书，Harness 独立验证兜底）。指标再对答案做一次「是否正确」的验证，是重复劳动。

于是 Bonus 的职责收窄为**只量「丰富度」**：严谨度由溯源查验兜底、不重复查；指标只问「答案比参照多给了多少细节」。

---

## 2. 两轴定义

| 记号 | 含义 | 来源 |
|---|---|---|
| `S_g` | gold 拆出的原子陈述集 | `decompose(gold)` |
| `S_a` | 答案拆出的原子陈述集 | `decompose(answer)` |
| `g` / `a` | `\|S_g\|` / `\|S_a\|` | — |
| `o` | 答案覆盖到的 gold 陈述数（judge 判「答案蕴含该 gold 命题」） | coverage judge（§5） |

```
Coverage  C = o / g              ∈ [0, 1]
Richness  R = a / g              ≥ 0   （R=1 复述参照；R>1 超；R<1 稀疏于参照）
```

### 2.1 恒等式：R 已经编码了「越不像 gold」

设 `Precision = o/a`（答案里还停留在 gold 内的比例），则有：

```
R = a/g = (o/g) / (o/a) = C / Precision
```

**当 C=1 时，`Precision = 1/R`。** 即「答案越不像 gold」（Precision 低）已由 R 完全表达（R 越大 = 越不像 gold = 综合展开越多）。因此**不需要第三轴**去量「偏离参照」——它是 R 的导出量。（冒烟实证：q34 重档 R=31 → 「像 gold」仅 3.2%；轻档 R=19 → 5.3%。）

---

## 3. 公理 A1–A5（效度论证骨架）

| 公理 | 内容 | 由定义满足 |
|---|---|---|
| **A1 有界性** | `C ∈ [0,1]`、`R ≥ 0`，`R=1` 是「与参照同 detail」的零点 | 定义保证 |
| **A2 参照回显恒等** | 答案精确复述 gold → `C=1, R=1` | R=1 即「不比参照差」的零点 |
| **A3 丰富度单调** | 答案新增一条陈述 → `R` 严格升（`a`↑，`g` 不变） | **丰富度是 count 指标，天然单调** |
| **A4 完备度单调** | 答案新增一条覆盖到「此前未覆盖的 gold 命题」的陈述 → `C` 升 | coverage 定义保证 |
| **A5 优于参照可表达** | 存在答案使 `C=1 且 R>1` | 允许超 gold |

A3 是「丰富度」的定义性公理——**重档 R > 轻档 R 正是此公理下的级差**。两轴 (C,R) 是「唯一同时满足 A1–A5 的最小结构」：R 量「超多少」，C 量「全不全」，二者不可合并成一个标量（合并即回到早期草案的爆炸问题）。

---

## 4. 原子陈述拆分协议（`decompose`）

冒烟已实证：本域答案结构清晰（清晰列举法规条款 + 税收事实 + 溯源），deepseek-v4-pro 拆分出的每条都是干净原子命题、忠实原文、无漏拆无合并（q1/q34 共 3+2 条 gold、44/52/38/62 条答案，逐条肉眼核验通过）。

协议（不变）：

1. **原子性判据**：一条陈述 = 一个可独立判定真伪的最小命题。
2. **切分**：并列/递进/列举各自成条；条件命题「如果A则B」保持完整不拆。
3. **禁止**：过度再切（把「销售货物且提供服务」拆两条）、合并两命题。
4. **统一计量单位**：gold 与答案用同一协议、同一 judge 拆——`R = a/g` 的「一条」必须是同一粒度，否则比分失去可比性。
5. **不改写、不补省略主语**（补主语会让「原子命题」掺入 judge 推断）。

> 粒度不对称已从「头号威胁」降为 sanity check：本域结构化 + 同一 judge 对称拆，共模偏差在 `R` 的比值里一阶抵消（分子分母同受 judge 粒度影响）。

---

## 5. Coverage judge（唯一 judge）

judge = `deepseek-v4-pro`、`temperature=0`、`reasoning_effort="none"`，`strictness=3` 自洽投票压抖动（同 `ragas_eval.py::_make_llm`）。

| judge | 签名 | 判什么 | 语义口径 |
|---|---|---|---|
| coverage_entail | `(g ∈ S_g, answer全文) → {0,1}` | 答案是否陈述了该 gold 命题 | **语义包含**：换表述/更细/更具体都算，不逐字 |

冒烟实证：q1/q34 两档两题 C=1.0，判分与人工一致（答案确实覆盖了 gold 的每个条件命题）。这是「LLM 语义比较」任务，Jean 判断 + 冒烟均确认其准确度高。

> **grounding / novelty 两个 judge 已删除**：grounding 冗余（溯源兜底）、novelty 不需要（gold 本就 2–3 条，答案里几乎所有陈述都「超出 gold」，直接数 `a` 即可）。

---

## 6. 边角情况与兜底

| 情形 | 兜底 |
|---|---|
| **空 gold**（`g=0`） | R 无定义 → 该题标 `skip`，不产 C/R |
| **空答案**（`a=0`） | C=0、R=0（稀疏于参照的下界），正常计 |
| **skip 语义** | skip ≠ 0 分；汇总分母剔除 skip 题 |

---

## 7. 论证：合理（有效性）+ 可信（可靠性）——已大幅收窄

早期草案的 R1（grounding judge 人标 κ）**整个删除**（无 grounding judge）。剩余验证：

| 项 | 验证 | 通过判据 |
|---|---|---|
| **覆盖率判分可信** | coverage judge 人标 sanity（抽 N 条 gold 陈述判「是否被答案蕴含」） | 与人工一致率高（冒烟 C=1.0 已初步佐证） |
| **拆分稳定** | `decompose` 同文本跑 k 次，Jaccard / 条数方差 | sanity check（本域结构化，Jean 判断稳定） |
| **粒度对比公平** | 合并/再切扰动后 R 相对变化 | sanity check（同一 judge 对称拆，一阶抵消） |
| **R 的确定性** | R 是纯 count，无 LLM 判分 → 给定分解后**确定性** | 无需验证（这是 R 相对 reference 指标的最大优点） |

---

## 8. 五层框架定位 + 严谨层 AspectCritic rubric

### 8.1 (C, R) 在框架中的位置

父 SPEC §4 四层升级为**五层**（新增「完备/丰富层」）：

| 层 | 参照 | 指标 | 状态 |
|---|---|---|---|
| 机械层 | KG 元数据 | effect_level/aging 判时空时效 | ✅ 已落地（backfill_expiry + spike_timeline_guardrail） |
| 结论层 | gold 结论 | binary/numeric_correct | ✅ 已有 |
| 语义层 | gold embedding | answer_similarity | ✅ 已有 |
| **完备/丰富层（新增）** | **gold 原子陈述** | **C（完备 recall）+ R（丰富膨胀比）** | ✅ 本轮定 |
| 严谨层 | 所引条文（context） | **AspectCritic rubric（综合推理正确性）** | ✅ 方向已定（见下） |

### 8.2 严谨层：AspectCritic rubric（重定位 = 增量细节的 grounded 性 / 反编造）

**2026-11-28 重定位（Jean 定）**：rubric 从「综合推理正确性 / 过度推理检测」重定位为「**增量细节能否由检索上下文推导、是否编造**」。这使严谨层成为 R 的**质担保**：R 量「超 gold 多少细节」（量），synthesis_soundness 量「这些细节是否 grounded、非 LLM 瞎编」（质）。「超 gold」主张 = **既更丰富（R↑）且丰富有据（ss↑）**。

**为什么需要**：溯源查验兜底的是「**引用点正确**」，R 只告诉你答案更丰富，不告诉你丰富是「从条文推导的」还是「编的」。synthesis_soundness 补这一环——防止「R 虚高」（答案膨胀靠编造堆量）。

**rubric 定义**：

- 名称：`synthesis_soundness`（增量细节 grounded 性 / 反编造）
- 判分口径（锚 context 中的检索条文）：
  > 判断候选答案的【事实性细节与结论】能否由【检索上下文】中的法规条文推导出来，是否存在【无依据的编造】。可推导 = 该细节是检索上下文里条文的直接陈述，或是其合理的逻辑推论（换表述、更具体、给出算例、追溯废止等都算合理推论）；不要求逐字出现在条文里。编造 = 检索上下文里找不到任何依据、凭空给出的细节或结论（凭空编条文、编税率、编适用条件等）。判定依据 = 检索上下文（context 里的法规条文全文/解读/指引 + Cypher 查得的条款）。答案的细节与结论基本都能由上下文推导、无明显编造 = 1；存在明显无依据的编造 = 0。

- 实现：ragas `AspectCritic`（自定义 definition + `strictness` 投票），judge 同 `deepseek-v4-pro`。
- **注意**：AspectCritic 不接 gold 入参（只有 question/answer/contexts），故「增量细节」表述为「答案的事实性细节」，不写「超出 gold 的部分」。
- **与旧 grounding 的区别**：旧 grounding 用「M⊨a（蕴含/包含）」判，把重档的**推导**（推理/算例/废止溯源）判成「无据」（faithfulness 对正确答案打 0.30–0.66）；新 rubric 判据是「**可推导**」（直接陈述或合理推论），不惩罚推导。且用答案级 AspectCritic、不做逐句分解，避开 faithfulness 的 token 爆炸病。

### 8.3 known-groups 复判（2026-11-28 重定位后）：q1037/q1849 不再是失败

重定位前，旧 rubric（结论对错 / 过度推理）对两道真实错题判 1 假阴性：

| 题 | 已知结论 | coverage C | 旧 synthesis_soundness |
|---|---|---|---|
| q1037（政策沿革例外） | 两档都错「不可以」 | **0.5（逮到）** | 1（旧 rubric 判「能从所引条文推出」） |
| q1849（含税语义歧义） | 重档错「含税」 | **0.333（逮到）** | 1（旧 rubric 判「能从所引条文推出」） |

**重定位后的判读**：这两类是**结论错**，归 C（结论错 ⇒ 答案不覆盖 gold 正确结论 ⇒ C<1），**不属于 synthesis_soundness 的职责**。重定位后它们不再是 rubric 的「假阴性失败」，而是「本就不归它管」。synthesis_soundness 的新 known-groups 验证目标改为：**正确且 grounded 的答案 → 1；明显编造的答案 → 0**（待抽题复跑，编造样本可用「篡改答案」构造）。

---

## 9. 实现落点 + 待办

| 项 | 说明 |
|---|---|
| `spike_bonus.py` | 已有（decompose + coverage judge + 两轴汇总）。需把 §2 的两轴公式落到最终输出（`C`、`R`），删 grounding/novelty |
| `bonus_metric.py`（待建） | 把 spike 收敛为正式脚本：`decompose` + `coverage` + `R=|S_a|/|S_g|`，输出 `(C, R)` |
| 严谨层 | 新增 `AspectCritic(synthesis_soundness)` 指标，接入 ragas 判分，known-groups 定向验证 |

**待拍板（收敛后遗留）**：
1. `R = |S_a|/|S_g|` 是否用「超出部分的条数」`a - o` 替代 `a` 作分子（`(a-o)/g`）——当 C<1 时 `a` 里混入「未覆盖的 gold 内容」的复述，`(a-o)/g` 更纯，但 C=1 时两者仅差一个常量（`R vs R-1`），不影响级差。默认先按 `R = a/g`，留作消融。
2. AspectCritic 的 known-groups 验证集到底选哪几题（q1 旧轮「不能抵扣」需重跑 dsh 拿旧答案，或从 session 归档里找回）。
