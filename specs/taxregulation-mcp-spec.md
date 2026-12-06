# taxregulation-mcp 设计规格（SPEC）

> 交付对象：税收法规 GraphRAG 适配器（KGAdapter）的设计与实现规格。
> 参考实现：graphrag-mcp（银行 kg_regulation，唯一既有领域）。
> 关联文档：`../../../taxregulation_mcp/REGISTER.md`（注册清单）、`../../../taxregulation_mcp/switch/switch_taxregulation_mode.py`（切档）、
> 银行域 [graphrag-integration-spec.md](../../../dataai-portal/docs/graphrag-integration-spec.md)、
> 税收数据 [tax-kg-construction-spec.md](tax-kg-construction-spec.md)。

---

## 0. 一句话说明

**taxregulation-mcp = 税收法规知识图谱（tax_regulation 数据源）的 KGAdapter**，与 graphrag-mcp peer 平级、一域一 MCP server，把税收法规 KG 封装成 Harness 可调用的问答/检索工具。

与银行域的**核心差异化**是「**富信封检索**」：向量检索命中一个条款/文件后，不只返回命中节点，还带出四层上下文（整份文件全文 + 关联解读/指引全文 + 关联文件列表 + 附件列表），供 Harness 独立验证查证——这是本文 §3 的设计重点，也是 GraphRAG 论文第二域的 novelty 支撑。

---

## 1. 领域模型映射（dev guide §2.2 三问）

| 问题 | 税收法规答案 |
|---|---|
| 层级链 | 根 `__TAX_REGULATION__`(1) → 文件 `__TAX_DOCUMENT__`(5025) → 条款 `__TAX_ITEM__`(98584 = 97220 拆分 + 1364 整篇) + 解读 `__TAX_INTERPRETATION__`(1054) + 指引 `__TAX_GUIDANCE__`(3) + 附件 `__TAX_ATTACHMENT__`(4927) |
| 向量索引 | **2 个**（银行 3 个）：`title_vector`(文件级，DOC.title) + `content_vector`(条款级，ITEM.content，**单一索引覆盖全文**) |
| 溯源格式 | `DataReference {documents, items}` —— 无 scenario/subject，比银行简单 |

**关系**：`BELONGSTO`(子→父：ITEM→ITEM 层级 / ITEM→DOC 顶层 / DOC→REGULATION 根，共 103609) + `CITES`(源→目标，正文内联引用 4 组合，5004) + `RELATED`(文档→文档，3226) + `HAS_INTERPRETATION`(1055) + `HAS_GUIDANCE`(7) + `HAS_ATTACHMENT`(文档→附件，4927)。

**关键差异点**：
- 条款是**统一 ITEM 标签**（不区分章/节/条/款/项），层级靠 `BELONGSTO` 边 + `depth` 属性（1=顶层）+ `seq_no` 流水序（重组文本）。
- 无层级短通知是「整篇」节点（`clause_id < 0`，content=全文）。
- **scope 锁**：所有节点带 `domain='tax_regulation'`，同库混有 business_rules/stackoverflow 等无关 demo 子图，查税必须 `WHERE n.domain='tax_regulation'`。

---

## 2. 富信封检索（核心差异化）

### 2.1 设计动机

银行域的向量检索只返回命中节点本身（一条条款碎片）。税收域定制为**返回命中节点的子图上下文**，让 Harness 独立验证时有弹药可查（论文「独立验证是确定性来源」的能力支撑）。

### 2.2 四层信封（实现在 `config.py` 的 `retrieval_query`）

```
L1 命中节点   ：条款本身（clause_id/seq/depth/content/score）
L2 整份文件   ：命中条款所属文件的元数据 + 全文（同文件所有 ITEM 按 seq_no 排序重组）
L3 关联扩展   ：解读全文（HAS_INTERPRETATION）+ 指引全文（HAS_GUIDANCE）+ 关联文件列表（RELATED）
L4 附件列表   ：所属文件的附件（HAS_ATTACHMENT），只存 filename/url/file_type（不下载），供溯源引用原文附件
```

- **同文件去重**：top_k 多个命中条款落在同一文件时，该文件的全文/解读/指引**只返回一次**（`COLLECT(DISTINCT document_id)` 分组），命中条款本身各自带 score 保留。返回结构 `{items:[命中条款], documents:[去重后的文件富信封]}`。
- **不截断**：解读/指引全文不截断（1M 上下文够用），最长解读 159KB 也原样返回。
- **实现要点**：条款的 `document_id` 属性直接给所属文件 id（无需沿 BELONGSTO 链上溯）；全文收集用 `(sib)-[:BELONGSTO*1..]->(doc)` 图遍历（顶层 1 跳、内层多跳），天然带索引；解读/指引/关联文件用 pattern comprehension（避免 OPTIONAL MATCH 笛卡尔积）。

### 2.3 两档共用

`retrieval_query` 定义在 `config.py` **一处**，轻档 `taxregulation_search_item`/`taxregulation_search_document` 和重档 `taxregulation_ask` 共用同一个富信封：
- 重档 LLM 自动拿到富上下文做更准的答案 + 溯源；
- 轻档把富材料交给 Harness 独立验证。

### 2.4 法规适用护栏（时效 + 地域）

> 税收法规智能问答有**两条关键护栏**：法规「**何时适用**」（时效性）和「**何地适用**」（地域性）。
> 大多数检索方案只做语义相似度，答不准「这条法规适用哪个时间、哪个地区」——因为**条款 content 本身不含地区/效力信息**，
> 纯向量匹配会把 A 市的条款匹配给 B 市的问题、把旧法规匹配给新问题，误导 AI。

**问题本质**：`__TAX_ITEM__.content` 是纯条款文本（如「房产税从租计征纳税期限…」），**不含地区/效力属性**。
向量检索是纯语义匹配，所以：
- 问「深圳市房产税纳税期限」→ 语义命中肇庆市/全国条款（content 无「深圳」，只有文件 region 能纠偏）；
- 问「从租计征纳税期限」（不点城市）→ 命中汕头市/广东省条款，若不辨 region 就把汕头口径当通用答案。

**设计**：靠富信封把护栏属性随命中节点一并返回——L2 整份文件的元数据带
`source`（全国/地方）、`region`（行政区域）、`level`（全国/省级/市级）、`effect_level`（效力状态）、`issue_date`/`publish_date`（时间锚）。
AI 沿 `document_id` 拿到命中条款所属文件的 region/level/effect_level，**用它们判断法规的适用时空**。

**验证（11-23，三个设计问题，纯图内分辨不靠 web）**：
1. **库外城市（深圳，测地域）**：问「深圳市房产税纳税期限」，向量命中肇庆市+全国。AI 用 region 识破「这是肇庆市/全国，不是深圳」（深圳市是计划单列市、直属税务总局，不在广东 21 市），诚实降级、不把肇庆口径套给深圳。
2. **泛化（不点城市，测地域）**：问「房产税从租计征纳税期限」，向量命中汕头市+广东省。AI 先抓全国基线（《房产税暂行条例》第七条「纳税期限由省级政府规定」），再按 region 逐一列出佛山/揭阳/横琴/汕头/广州各市口径（并标注广州 1986 已废止），明确「各市差异较大，跨市需逐地核对」——没有把汕头口径当通用答案。
3. **时效（退票费 vs 铁路电子客票，测时效，最硬）**：问「12306 退票费对应的电子发票（铁路电子客票）能否抵扣进项税」。官方参考实现「粤税宝」答「**不能抵扣**」，引的是 2017 年旧政策（财税〔2017〕90 号「退票费按其他生产生活服务缴税」）；本方案在语料里找到更新的 **2024 年第 8 号公告**（铁路客运电子发票新政：第一条退票业务可开铁路电子客票、第七条铁路电子客票是扣税凭证），答「**可以抵扣**」——与税总即问即答官方口径（fgk c100024/c5245291）**逐字一致**，并主动点出口径演变（2025 深圳/河北 12366 旧逻辑「不得抵扣」→ 2026 税务总局统一口径「具有抵扣功能」）。**同一问题，旧政策说不能抵扣、新政策说能抵扣，谁能沿时间线找到最新政策谁就对——时效护栏的铁证。**

**为什么是 GraphRAG 突出优势**：纯向量检索方案（无图、无富信封）只能返回条款碎片，AI 无从得知命中条款的地区/效力，
必然答错「何地/何时适用」；本方案用图结构（条款→文件→region/effect_level）把护栏属性送进上下文，**检索精确 + 护栏坚固两手都硬**。
护栏属性同时是「独立验证」可核对的事实锚点（接论文「独立验证是确定性来源」）。

---

## 3. 两档契约（SPEC §4.1 同域两档互斥）

| | 轻档（light） | 重档（heavy） |
|---|---|---|
| 暴露工具 | `taxregulation_search_item` + `taxregulation_search_document` | `taxregulation_ask(question, mode="deep"\|"fast")` |
| 返回 | `{in_domain, confidence, materials, cost}` | 契约六件（answer/in_domain/confidence/retrieval_state/latency_hint/call_trace + cost/elapsed_sec） |
| 跑 LLM？ | 否（纯向量检索，llm_calls=0） | 是（V3 14 节点 StateGraph / V1 ReAct） |
| 材料结构 | item→`{items, documents}`，document→`{documents}` | — |

- 轻档 `in_domain` = 首条（最高）相似度 ≥ 0.8（Jean 11-08 裁决：max 而非均值）；`confidence` = 首条 score。
- 重档 `in_domain` = 命中工具 / 带溯源 / 有 cypher 任一即域内；`confidence` = 子问题完成率 × 降级惩罚。
- ⚠️ **ragas 测评专用（临时）**：重档契约在「契约六件」之外临时多了 `retrieved_contexts`（检索材料，供 ragas 检索质量评估），由 `config.py` 的 `OUTPUT_RETRIEVED_CONTEXTS` 开关控制（测评 `True` / 生产 `False`）。生产置 `False` 即回退契约六件，且省掉测评多跑的一次向量检索。详见 `ragas-eval-spec.md`。

---

## 4. 数据前置（解读/指引正文回填）

解读/指引节点原只存 title+url（缺正文），富信封要返回「关联解读/指引全文」，故先做数据回填：

- `backfill_interp_content.py`：MySQL `interpretations`/`guidance` 的 `content_html` → `clause_parser.clean_html` 转纯文本 → 写 Neo4j `__TAX_INTERPRETATION__`/`__TAX_GUIDANCE__` 节点的 `content` 属性（按 interpretation_id/guidance_id 匹配，additive 不动结构）。
- **回填结果**：解读 **662/1054 有正文**（c100015 文字解读 660 + c100016 仅 2），392 份是图解/视频/问答（页面正文 0 字符、无 content）；指引 3 份全有。检索信封里 `interpretations` 只含 `content IS NOT NULL` 的条目。
- `build_graph.py` 已同步加 content 推送（未来重建图不再丢解读/指引正文）。

---

## 5. 八个可变点（照 dev guide §2.3 逐项）

| # | 可变点 | 位置 | 税收域实现 |
|---|---|---|---|
| 1 | 域三常量 | config.py | KG_NAME=tax_regulation + KG_SCHEMA/KG_NOTES（/opt/dataai/data/tax_regulation/） |
| 2 | 向量索引+检索查询 | config.py | title_vector/content_vector + 富信封 retrieval_query（§2） |
| 3 | 阈值/模型 | config.py | LIGHT_IN_DOMAIN_THRESHOLD=0.8 / deepseek-v4-flash / Ollama bge-m3 |
| 4 | 向量 tool description | core.py | document_tool + item_tool（2 个） |
| 5 | Text2Cypher 提示词 | core.py | 统一 ITEM + parent_id/depth + CITES/RELATED/HAS_* + domain 锁 + `"TAX"` corrector 过滤 |
| 6 | 重档提示词+溯源 | heavy_tier.py | decompose/router/generate/system + DataReference {documents, items} |
| 7 | MCP tool description | taxregulation_mcp_server.py | taxregulation_ask/search_item/search_document 正负空间 |
| 8 | 两档提示词 block+注册 | switch/prompts/*.md + 注册文件 | memory/agents/notes × light/heavy |

---

## 6. 注册与切档

**5 处联动**（`switch/switch_taxregulation_mode.py` 一键切）：
1. `~/.openclaw/openclaw.json` 的 `mcp.servers.taxregulation-mcp.args --mode`
2. `~/.dsh/profiles/headless/cordis.patch.yml` 的 `mcp-taxregulation-mcp.args --mode`
3. `~/.openclaw/workspace/MEMORY.md` 的「## 税收法规 GraphRAG」段
4. `~/.dsh/AGENTS.md` 的「## 税收法规 GraphRAG」段
5. `/opt/dataai/data/tax_regulation/tax_regulation_notes.md` 的 §一

**段边界坑**：税收段插在银行「## GraphRAG 知识图谱问答（graphrag-mcp）」**之前**（非文件尾），故税收 switch 的段边界是「## 税收法规 GraphRAG」→「## GraphRAG 知识图谱问答（graphrag-mcp）」，这样银行 switch 整段替换（`## GraphRAG` → 文件尾）不会误删税收段。

**工具名**：`taxregulation_*` 前缀（区别于银行 `graphrag_*`），避免两域同端注册时 Harness 路由歧义。

---

## 7. 测试基线

| 测试文件 | 层 | 结果 |
|---|---|---|
| test_derive_contract.py | 纯逻辑（契约反推，无 LLM） | 5/5 |
| test_light_tier.py | 轻档（真实向量检索 + 富信封结构） | 12/12 |
| test_mcp_server.py | MCP server（schema + stdio e2e） | 4/4 |
| test_graphrag_agent.py | 集成（真实 LLM） | 6/6 |
| **test_harness_e2e.py** | **Harness E2E 重档**（经 DSH headless） | **8/8（8:41）** |
| **test_harness_e2e_light.py** | **Harness E2E 轻档** | **6/6（2:29）** |

E2E 覆盖：域内路由 / 域外不路由 / 降级 / 护栏逮错（负样本）+ 轻档「统计走 Cypher 不误调向量」。

---

## 8. 踩坑

1. **天气↔气象语义重叠**：税收语料含「气象」条款，bge-m3 把「今天天气怎么样」判成 0.811 误报 `in_domain=True`（**轻档纯向量阈值的已知局限**，重档 LLM 能正确拒绝）。实测税收域**域外基线 ~0.79**（非银行域 ~0.70-0.73，因 9.8 万条全文更宽）。轻档域外题选无语义重叠的（如「冒泡排序」）。
2. **bolt+ssc 自签 SSL**：tax_regulation 数据源是 `bolt+ssc://localhost:7687`（非银行 `bolt://yangcloud.com.cn:7687`），neo4j driver 原生支持，但 langchain_neo4j 需实测连通（已通）。
3. **解读/指引正文不全**：仅 662/1054 解读有正文，392 图解/视频/问答无正文（§4）。
4. **段顺序**：税收段必须插在银行 GraphRAG 段之前（§6）。
5. **ITEM 的 document_id 直连**：内层条款的 `document_id` 属性直接给所属文件 id，别沿 BELONGSTO 链上溯找文件。

---

## 9. 多维差异化（相对纯语义检索方案，Jean 11-23 定）

> 本方案相对「纯向量 RAG」在**多个维度同时占优**，且多数维度依赖 GraphRAG（图）+ Cypher 引擎（确定性重算）——两者都是本方案独有，难以被「加个向量库」复制。

| 维度 | 本方案 | 纯语义检索方案 |
|---|---|---|
| **适用时空护栏** | 富信封带 `region/level/effect_level/date`，判「何地/何时适用」 | 只返回条款碎片，同类法规跨地区落地差异时必然误导 AI |
| **检索上下文密度** | 富信封四层（命中节点 + 整份文件全文 + 解读/指引/关联文件 + 附件列表） | 孤立 top-K 碎片，无上下文 |
| **引用网络** | CITES 交叉连接（广东 3939 条、74% 搭桥全国、76% 条款级） | 无引用图 |
| **格式鲁棒性** | 统一 `__TAX_ITEM__` 标签 + `depth`/`parent_id` 表达层级，不执着章/节/条/款名称 | —（工程巧劲） |
| **确定性校验** | Harness 独立验证 + Cypher 引擎重算（逮漏检/纠错） | 纯 LLM 判断，无确定性来源 |

- **最难复制的两点**：「时空护栏」是「图结构 + 富信封」的产物；「Cypher 确定性重算」是「图引擎 + 独立验证」的产物——都不是加个向量库能有的。
- **定性证据已成立**：深圳/泛化/退票费三题（§2.4）证明护栏生效——退票费题里本方案答「可以抵扣」与税总官方口径逐字一致，而官方参考实现「粤税宝」答「不能抵扣」（停在 2017 旧政策），本方案反而赢了官方参考实现；Harness 还逮住 AI 初稿「季度 30 万过度推广」错误。
- **定量待补**：「超越一般业务专家」的硬结论由 **571 条 qa_gold 的 ragas 量化**支撑（下一步），把「我感觉」变「数据说」，接论文「独立验证是确定性来源」主线。

---

## 10. 域特点 → 方案设计（为什么税收法规是 GraphRAG 杀手级场景，Jean 11-23 定）

> 税收法规政策文件的域特点，决定了「纯语义检索必然踩坑」，也决定了本方案的设计取舍。这是比 §9 更靠前的一层——先论证「这个域**天生需要**时空护栏 + 依据链」，再论证「本方案在这个域碾压其它」。

**域特点（Jean 多年财税背景）**：
1. **时效性强、经常调整**：税率/起征点/优惠政策频繁变，且新旧口径常并存（退票费案例：2017 旧口径「不能抵扣」vs 2024 新口径「可以抵扣」）。
2. **地方差异多、层层转发加措施**：全国政策 → 省转发加省措施 → 市转发加市措施，各省甚至各市都不同（广东 21 市同类文件加起来几千份）。
3. **文件格式多样**：章/节/条/款/项、一二三型、表格、名单…格式五花八门。

**域特点 → 方案对策的严丝合缝映射**：

| 域特点 | 纯语义检索必踩的坑 | 本方案对策 |
|---|---|---|
| 时效强、频繁调整 | 答成「旧政策」（粤税宝就是） | 时效护栏：`effect_level`/`issue_date`/`publish_date`，沿时间线找最新生效 |
| 层层转发、各加措施 | 答成「别的市」或「别的层级」 | 地域护栏：`region`（哪）/`level`（全国/省/市） |
| 层层转发的「依据链」 | 给不出「这条市规定依据哪条省规定」 | **CITES 引用边**：市文件→省文件的「依据」边，织成可溯源网 |
| 文件格式多样 | 抽不出条款 | 统一 `__TAX_ITEM__` 标签 + `depth`/`parent_id`，不执着层级名称 |

**「依据链」是最难抄的一环**：市转发省、省转发全国，层层加码或细化——这不只是「地域多」，而是「层级链 + 依据链」。
CITES 边把「市 → 省 → 全国」的引用关系建进图，AI 才能像老专家一样判断「这个市的规定和上级一不一致、有没有加码」。
纯语义检索只给语义相似片段，给不了这条依据链。

**结论**：税收法规域「天生需要」时空护栏 + 依据链；而这两者都依赖 GraphRAG（图）+ Cypher（确定性重算），
是「建图工程 + 领域理解」的叠加，复制成本极高——这就是本方案「难抄」的根。
