# 税收法规知识图谱构建 SPEC（完整工程 · 可复现）

> 目标：把 fgk.chinatax.gov.cn 的 5,025 份税收法规文档，建成 Neo4j 知识图谱。
> 代码：`dataai-test/data/tax_documents/`。本文覆盖全链路，逐阶段可复现。

## 〇、数据流总览

```
P1 爬取 ──► P1.5 结构普查 ──► P2 拆分(LLM) ──► 数据清洗 ──► inline_refs 回填 ──► 构边成图(Neo4j)
crawler.py   clause_parser.py    llm_split.py      fix_parent_id   fill_refs.py       build_graph.py
parser.py    (classify)          llm_run.py        fix_toc         分类/重拆           ↓
  │              │                 │               classify_scope   resplit_scope      Neo4j kg_main
  ▼              ▼                 ▼               ▼               ▼                  (domain=tax_regulation)
documents    structure_type     clauses_llm      clauses_llm       inline_refs        __TAX_* 节点 + 边
inline_refs   (6 类)            (60095 节点)     (清洗后)         (source/target clause_id)
```

## 一、设计决策（定稿）

### 1.1 统一 ITEM 标签（Jean 2026-11-21 定）
- 建图用**统一节点标签 `__TAX_ITEM__`**，不区分 章/节/条/款/项。
- 层级靠 **`parent_id` 边 + 显式 `depth` 属性** 落进图（`depth` 即 level）。
- 单一向量索引：对 `content` 建 embedding 即覆盖全文；检索只用一个向量索引，返回最相关子图。
- **整篇 ITEM 节点**：没拆分的无层级短通知各建一个「整篇」ITEM 节点（`content`=全文纯文本，`clause_id=-document_id` 负数区分于拆分条，`depth=1`，`seq=NULL`），保证单一向量索引覆盖全部税收文档（4,999 份，26 份降级非税法律不占索引）。
- 拆解只追求两条验收标准：**① 层级结构正确 ② 文本不重叠**（不执着各层名称）。

### 1.2 B 方案范围（税收域 + 税收高频相邻）
- 只对**税收域 + 相邻**文档条款级拆分；一般法律留在 `documents` 表当被引锚点，不占 ITEM 节点。
- 分类规则（`classify_scope.py`）：标题含「税」=税收域；命中 ADJACENT 清单=相邻；其余=一般。
- ADJACENT 清单（二轮定稿）：海关/会计/行政复诉处许可强制/立法/价格/社保/环保/固废/矿产/土地/房地产/海南自贸港 + 公司法/票据法/劳动合同法/合伙企业法/个人独资/企业破产法/残保/反垄断/反不正当竞争/外商投资/电商。
- 结果：法律频道 75 份 → 税收域 18 + 相邻 29 全拆；一般 28 份降级（民法典/刑法/民诉法/证券法/保险法…）。
- 民法典 1MB 截断随之解决（降级，不需分块重拆）。

### 1.3 gold 策略（问答留 gold 不进图）
- 关联问答（policyQA）当 gold 题库，只进 `qa_gold` 表，**不进 KG**。
- KG 边只取 policyDocument / policyInterpretation / policyGuidance。

## 二、数据模型

### 2.1 MySQL（schema.sql，库 `tax_regulation`）
- 实体表：`documents`(article_id唯一, content_html, structure_type) / `clauses_llm`(depth, seq, content, parent_id) / `interpretations` / `guidance` / `qa_gold`(gold) / `attachments`。
- 边表：`inline_refs`(document_id, source_clause_id, target_article_id, target_clause_id, position) / `related_files`(document→document) / `related_interpretations` / `related_guidance` / `related_qa`(gold)。

### 2.2 Neo4j 图模型（`kg_main`，`domain='tax_regulation'`）
| 节点标签 | 关键属性 | 数量 |
|---|---|---|
| `__TAX_REGULATION__` | name, domain(锁域) | 1（虚拟根，整图连通） |
| `__TAX_DOCUMENT__` | document_id(唯一), article_id, title, channel, structure_type, **title_embedding**(向量) | 5,025 |
| `__TAX_ITEM__` | clause_id(唯一；负数=整篇节点), seq, content, depth, document_id, **seq_no**(流水序), content_embedding(向量) | 98,584 |
| `__TAX_INTERPRETATION__` | interpretation_id(唯一), article_id, title, url | 1,054 |
| `__TAX_GUIDANCE__` | guidance_id(唯一), article_id, title, url | 3 |

| 边 | 方向 | 来源 | 数量 |
|---|---|---|---|
| `BELONGSTO` | 子→父 | clauses_llm.parent_id + 整篇→DOC + 文档→根 | 103,609 |
| `CITES` | 源→目标 | inline_refs | 5,004 |
| `RELATED` | 文档→文档 | related_files | 3,226 |
| `HAS_INTERPRETATION` | 文档→解读 | related_interpretations | 1,055 |
| `HAS_GUIDANCE` | 文档→指引 | related_guidance | 7 |

## 三、各阶段

### 3.0 P0 频道核对
- 验 `c100006`（全量聚合 total=5025）覆盖全部；子频道 c100009 法律/c100010 行政法规/c100012 规范性文件/c102416 财税文件/c100013 其它/c102424 工作通知/c102440 国务院文件/c100011 规章。接口见 `config.py` CHANNELS。

### 3.1 P1 爬取（`crawler.py` + `parser.py`）
- 列表接口 `getFileListByCodeId` + 正文页 `.arc_cont` + 关联接口 `queryManuscriptAssociation`。
- `parser.py` 从正文页抽 article_id / content_html / inline_refs（正文内 `<a>` 交叉引用，position=href 在 content_html 的偏移）/ attachments。
- 落 `documents` / `inline_refs` / `associations`（后 migrate_split.py 拆 4 张 junction）。
- 结果：documents 5,025，inline_refs 5,004。

### 3.2 P1.5 结构普查（`clause_parser.py classify_structure`）
- 段首正则（re.match 非 search）判 章/节/条/款：`第[中文]+章/节/条`、`[中文]+、`、`（[中文]+）`。
- 6 类：一二三型 3,130 / 条型 272 / 章条型 258 / 混合 1 / 无层级 1,364。
- **无层级 = 短通知/批复**，不拆（留文档级节点，建整篇 ITEM 节点）。
- **★分类 bug（三轮已修）**：旧版只查 `<p>`，漏三种正文格式 → 共 1,752 份被误判无层级。①`<div>` 正文（529 份）→ 查 `<p>`+`<div>` 叶子块；②`<span>`+`<br>` 正文（1,217 份）→ 统一口径「**空格连 inline、换行连块**」（`get_text(' ')` 连 inline、`<br>`→换行），`clean_html` 四处同口径；③阿拉伯清单（167 份，名单/目录类非条款不拆）+ 项（6 份）→ classify 补「项（（一））」检测。`reclassify.py` + `resplit_529.py`（split-only）+ `scan_nolevel.py`。

### 3.3 P2 拆分（`llm_split.py` + `llm_run.py`，详见 P2-clause-splitting-spec.md）
- LLM 返回**嵌套 JSON（children 表达从属）**，非 flat depth。SPLIT_PROMPT 规则：无重叠（父 content 只含自己文本）、发文对象/引言/条款/落款/附件作顶层。
- `llm_run.py process_one`：拆分(flash) + 质检(pro) + `flatten_nodes` 展平 + 落 clauses_llm。
- 结果：64,742 节点（原始），经范围降级 + 三轮分类修复重拆后最终 **97,220 节点 / 3,635 文档**。
- **落库坑（已修根因）**：flatten_nodes 的 id/parent_id 是文档内本地 0 基序号，落库须两段式——先插 parent_id=NULL 拿 `cur.lastrowid` 建 local→global `id_map`，再二次 UPDATE 回填 parent_id（同 fill_clauses.py 模式）。旧版直接写本地序号导致 72% 悬空。

### 3.4 数据清洗
- `fix_parent_id.py`：栈式重建 parent_id（只读 depth+插入序，幂等，修旧数据遗留）。
- `fix_toc.py`：删目录段重复。判据=「无条后代 + 同文档同 seq 有条正文副本」，删 396 节点/36 文档。**约定：任何重拆后必跑 fix_toc**（clean_html 剥目录不可靠，已裁决）。
- `classify_scope.py`：B 方案范围分类，一般法律 28 份降级（删 6233 节点）。
- `resplit_scope.py`：重拆误降级的 12 部相邻法律（公司法等，Jean 二轮更正）。
- 结果：clauses_llm 97,220 节点 / 3,635 文档，悬空 0、depth 违例 0。

### 3.5 inline_refs 回填（`fill_refs.py`）
- 加 `source_clause_id` / `target_clause_id` 列（FK 到 clauses_llm.id）。
- source：`ref_context` 空白归一后子串命中源文档 clause（LLM 会重排《》周围空格，须去空白比）。
- target：三类文本匹配 bug 已修——
  1. **取错条号**：段落引多部法时取第一个「第X条」=别法的条号 → 锚定到 ref_text 之后取（`parse_tiao_after`）。
  2. **及其实施条例**：「《X法》及其实施条例…第28条」的 28 属别处 → 锚点后断在「及/。；」。
  3. **条↔款编号错配**：一二三型文档用「一、二、三」款，引用却写「第X条」→ `kuan_num` 回退把条号映射到「X、」款。
- 结果：source 1,796(36%) / target 条级 364(7%，全验证正确) / 全文 4,351(87%) / 条→条 167。
- **教训（必写）**：目标粒度解析别信"段落里第一个第X条"，要锚定到具体《…》之后、断在"及/句末"，且一二三型目标条→款回退。

### 3.6 构边成图（`build_graph.py`，MySQL → Neo4j）
- 节点：根 `__TAX_REGULATION__`(虚拟，整图连通) + DOC（全量 5,025）+ ITEM（拆分条 97,220 + 整篇 1,364，`clause_id=-document_id` 区分）+ INTERPRETATION + GUIDANCE。
- 整篇 ITEM 节点：无层级文档各建一个，`content`=clean_html 全文纯文本（兼容 `<p>`/`<div>`/`<span>`+`<br>`；**表格：多格 `<td>` 数据表→markdown，单格 `<td>` 布局表→解包取文本**；`get_text` 剥标签+解码实体，验证 0 HTML 标记/0 实体）。
- 边：BELONGSTO（顶层 ITEM→DOC + 层级 ITEM→ITEM + 文档→根，方向全「子→父」）+ CITES（4 组合：文档→文档/条→文档/文档→条/条→条）+ RELATED + HAS_INTERPRETATION + HAS_GUIDANCE。
- 连通性：根 ← 5,025 文档 ← 98,584 条款，单一连通树（与银行 kg_regulation 的根节点同构）。
- **三个坑**：
  1. `cited_docs` 列索引错位（refs 是 5 列，误用 r[4]=target_clause_id 当 article_id → 应 r[3]=target_article_id）。
  2. OR 版 MATCH 不走索引只落 1528/5004 → 4 种组合各走索引 MATCH。
  3. `DETACH DELETE` 单事务 27 万命令超限打到 Neo4j critical error → 分批 `WITH n LIMIT 20000 DETACH DELETE n` 循环。
- **seq_no（文件内流水序）**：`__TAX_ITEM__` 加 `seq_no` 属性=文件内 flatten 前序（= 文档顺序），重组文件/章节文本用 `document_id + seq_no` 排序。探查确认 LLM 返回 JSON 按原始顺序组织、flatten 前序=文档顺序。拆分条款 seq_no=0,1,2…；整篇节点 seq_no=0。`backfill_seq_no.py` 定向补（不重建图、不丢 embedding）。

### 3.7 建 embedding + 向量索引（`build_embedding.py`，bge-m3 / 1024 维 / COSINE）
- Ollama `http://yangcloud.com.cn:11434` 挂 `bge-m3`（566M / 1024 维），`/api/embed` 批处理（每批 100 条）。
- `title_vector`：`__TAX_DOCUMENT__.title_embedding`（5,025 条，快）；`content_vector`：`__TAX_ITEM__.content_embedding`（97,220 条，慢）。
- **顺序**：先建结构（含 seq_no）→ 再算 embedding。`build_graph` 重建会 DETACH DELETE 丢掉已写的 embedding，故结构定稿后才跑 embedding（或重建后重算）。
- **三个坑**：
  1. `build_graph --apply` 与 content embedding 并发跑，撞 Neo4j 事务内存上限（`dbms.memory.transaction.total.max` 358MB）→ OOM。务必串行。
  2. Ollama 单个批次请求偶发挂起（空串/超长文本/批量 100 单独测都秒回，但进程偶发卡在某个 batch）→ `embed_batch` 超时 60s、不重试、单批失败跳过继续（`[embed-skip]`），加 `flush=True` 实时看进度。
  3. bge-m3 上下文 **8192 token（8K）**（`model_info.bert.context_length`，非 Ollama `/api/ps` 显示的 4096）。content 最长：拆分条款 6,207 字符；**整篇节点 8,399 字符（1 份无层级文档，≈8.4K token 略超 8192）**。★备忘：这 1 份略超 8K（doc5644《电子发票电子化报销入账归档试点通过验收单位名单（第三批）》，8399 字符，尾部是一长串 518 家验收单位名单），BGE-M3 自动截断尾部几个单位名，无实质影响，未做特殊处理。

## 四、踩坑清单（汇总）

1. **parent_id 本地序号**：flatten_nodes 写本地 0 基序号 → 落库两段式 id_map（已修根因）。
2. **目录段重复**：LLM 把目录当正文 → fix_toc.py 事后兜底（不修 clean_html 根因，已裁决）。
3. **截断**：民法典 1MB → 降级解决（不需分块）。
4. **阿拉伯条编号**：`第N条`（阿拉伯）505 节点，正则须兼容 `[0-9]`。
5. **LLM 质检噪声**：pro 判 28.4% 高估约 50 倍（确定性实测 0.5%），根因=目录锚定+漏项假报+落款/附件固有模糊。**语义深度错误大半是假阳性，不重跑。**
6. **inline_refs 三类文本匹配**：取错条号/及其实施条例/条↔款编号错配（见 3.5）。
7. **构边三坑**：列索引/OR-MATCH/单事务超限（见 3.6）。
8. **clean_html 只抽 `<p>` 漏 `<div>`/`<span>` 正文**：正文有三种格式（`<p>`/`<div>`/`<span>`+`<br>`），旧 clean_html 只抽 `<p>` 导致正文空。改统一口径「**空格连 inline、换行连块**」——`get_text(' ')` 连 inline 元素、`<br>` 转换行，全量验证 0 HTML 标记/0 实体。
9. **P1.5 分类只查 `<p>` 漏三种格式**：共 1,752 份有条款结构的文档被误判无层级、从未拆解（`<div>` 529 + `<span>`+`<br>` 1,217 + 项 6，另有 167 份阿拉伯清单是名单/目录类非条款不拆）。修 classify_structure（查 `<p>`/`<div>`/`<span>`，补项检测），重分类重拆（无层级 3115→1363、clauses→97240）。**教训：分类与拆分的正文提取口径必须同一套；正文格式不止 `<p>` 一种。**
10. **章条型被误标「混合」（已修）**——`classify_structure` 原逻辑「章+条+款/项→混合」，把「条下的款/项」当成「顶层的款」，166 份章条型法律误标混合。修法=去掉「章+条+款/项→混合」，**「章+条→章条型」（款/项是条的子层）**，「混合」只留给「章+一二三（无条，款/项顶层）」。修后章条型 30→258、混合 229→1（真混合仅 doc1402 公路内河货物运输业税收管理操作规程）。只改标签不改拆分，重建图同步 structure_type。
11. **表格被压平丢行列**：旧 clean_html 把 `<table>` 压成流水账（`get_text` 顺序拼 `<td>`），LLM 看不懂行列。修=`text_lines` 里 `<table>` 转 markdown（复用 `_table_md`）。★**关键区分**：多格 `<td>` 数据表→markdown；**单格 `<td>` 布局表（`border=0` 包裹正文）→解包取文本**，否则增值税暂行条例等正文被布局表包裹的文档会把条款裹进 `|...|` 误判无层级（连带修 doc2031 恢复条型 66 节点）。四文件 clean_html 统一 `from clause_parser import clean_html` 单一事实源。

## 五、验收标准

| 阶段 | 验收 |
|---|---|
| P1 爬取 | documents=5,025、inline_refs=5,004，article_id 唯一 |
| P1.5 普查 | structure_type 6 类计数对账，无层级 1,364 |
| P2 拆分 | clauses_llm 悬空 parent_id=0、depth=parent.depth+1 违例=0；确定性语义层级校验（父<子）违例 ≈0.5% |
| 数据清洗 | 目录段重复清除、范围分类正确、节点数对账 |
| inline_refs 回填 | source/target clause_id 指向有效 clause，抽样溯源正确 |
| 构边成图 | Neo4j 节点/边计数与 MySQL 对齐：DOC 5,025、ITEM 98,584（97,220 拆分 + 1,364 整篇）、BELONGSTO 103,609、CITES 5,004、RELATED 3,226、HAS_INTERPRETATION 1,055、HAS_GUIDANCE 7 |
| 向量索引 | `title_vector`（5,025）+ `content_vector`（97,220）建齐，相似度检索命中正确；content 长度基本 < 8K token（拆分条款 max 6,207 字符；整篇节点 1 份 8,399 字符略超——尾部是验收单位名单，BGE-M3 自动截断无实质影响） |

## 六、脚本索引

| 脚本 | 作用 |
|---|---|
| `crawler.py` / `parser.py` | P1 爬取 + 正文解析 |
| `crawl_entities.py` | 爬解读(c100015/016 文字解读，刻意跳过图解/视频/问答)+指引(c100022) |
| `crawl_qa.py` | 爬 gold 问答 |
| `clause_parser.py` | P1.5 结构分类 + 规则版拆分（参考） |
| `scan_all.py` | P1.5 结构普查：扫描文档分类 structure_type（`--only-null` 处理新增文档如地方性法规，`--apply` 回填） |
| `reclassify.py` | 全库重分类（分类口径修复后重跑） |
| `llm_split.py` / `llm_run.py` / `llm_check.py` | P2 LLM 嵌套 JSON 拆分+质检+落库 |
| `fix_parent_id.py` | parent_id 重建 |
| `fix_toc.py` | 删目录段重复 |
| `classify_scope.py` | B 方案范围分类 |
| `resplit_scope.py` | 重拆误降级法律 |
| `resplit_529.py` | 重拆被 P1.5 分类 bug 误判的文档（split-only） |
| `fill_refs.py` | inline_refs 回填 |
| `build_graph.py` | MySQL → Neo4j 构边成图（含 seq_no） |
| `build_embedding.py` | bge-m3 embedding + 向量索引（title/content） |
| `backfill_seq_no.py` | 定向补 seq_no（不重建图、不丢 embedding） |
| `scan_nolevel.py` | 扫描无层级文档出补充分拆清单 |
| `migrate_split.py` | associations 拆 4 张 junction 表 |
