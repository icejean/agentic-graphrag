# 税收法规知识图谱 · 深圳地方性法规增量 SPEC

> 目标：把 shenzhen.chinatax.gov.cn 的地方性法规、内联解读、热点问答并入 tax_regulation 知识图谱，补齐图谱最后一个广东地级市缺口。
> 现状：全国 5,025 份（fgk）+ 广东 22 区域（guangdong，**无深圳市**）已入图。深圳是计划单列市、独立税收立法，法规只在自己局网，广东站导航树不含它。
> 代码：`dataai-test/data/tax_documents/`。本文是 `tax-kg-guangdong-spec.md` 的姊妹增量章节，复用其全链路约定（`tax-kg-construction-spec.md` 的 schema/管线）。

## 〇、决策定稿（Jean 2026-11-25）

1. **总局政策法规 8866 不爬**：它是 USO 搜索聚合（混入税法小课堂/创意视频/办税小知识等非法规内容），且其法规子集与全国 5025 重叠。**只爬「地方政策法规」67 篇**。
2. **执行顺序**：①地方性文件 → ②补齐对全国文件的引用链接 → ③内联解读（随①一起爬）→ ④独立解读（380 篇，**稍后**）→ ⑤热点问答 gold（411 篇）→ ⑥建图+向量 → ⑦ragas 评估。
3. **`source='shenzhen'`、`region='深圳市'`、`level='市级'`**（唯一键沿用 `(source, article_id)`，防 ID 撞车）。
4. **热点问答 region 复用三分类**（全国/广东省/深圳市，`classify_region.py` 已含深圳市标签），不默认全标深圳市。
5. **热点问答 gold 入库前 LLM 精判 suitable**（2026-11-26 定稿）：只卡「内容形态」——答案是否「直接转贴条文」vs「综合/适用/判断」，**不卡地域**（region 只打标签）。`suitable=false` 落 `sz_rdwd_rejected.jsonl` 留档不入库；`region`/`answer_type` 留 NULL 待 `classify_region.py`/`classify_qa_type.py` 事后补（与广东同口径）。**非中文翻译件（英/俄/日/法，94 篇）在 list 层排除**，不进精判。

## 一、深圳站结构探查结论（2026-11-25 实测）

| 项 | 深圳站 | 广东站（对照） |
|---|---|---|
| 法规列表 | `/sztaxapp/fgk/list`，**USO 搜索架构** `/usoso/search.do`（表单 POST，非 JSON） | POST `policy_list.jsp`（HTML） |
| 频道参数 | `channelId`：地方 `7d7b5f11231f414692cb26468ee14751`、总局 `6ab56c660d454ff9b29a4eb02909b9da`（从 tab onclick 提取） | 导航树 `li-level2` onclick |
| 地方法规量 | 地方政策法规 **67 篇**（总局 8866 跳过） | 广东省+21 市 3,239 篇 |
| 热点问答列表 | 静态分页 `common_list.shtml` + `common_list_{2..N}.shtml`，`createPageHTML(...,28,...,406)` 判停/算总页数（**28/页、406 篇**） | AJAX `/gdtaxejs/common/search/{id}`（JSON 带 total） |
| 问答详情 | `/sztax/zcwj/rdwd/YYYYMM/{32位uuid}.shtml`，正文 `<UCAPCONTENT>` | 同 `<UCAPCONTENT>` |
| 问答形态 | 406 篇 = **45 周报聚合**（「12366每周咨询热点」，编号 `1.问：…答：…` 多问答）+ **267 单条轻问答**（标题=问句，正文多直接引条文转贴）+ **94 非中文翻译件**（英/俄/日/法，排除） | 三种：编号多问答/图片长图/单条 |
| 政策解读列表 | 静态分页 `/sztax/zcwj/zcjd/common_list.shtml`，380 篇 | 文档内「政策解读：」h5 段 |

**spike A 结论（2026-11-25 已收口）**：
- **列表契约**：POST `/sztaxapp/fgk/list`（**非** search.do——search.do 是「全文搜索」iframe，与法规列表无关）。字段与广东 `policy_list.jsp` 同名：`pageNo/pageSize=10/display=none/taxType/channelId/showItem/wordType/yearType/publishOrg/beginDate/endDate/contentKey/pagination_input`；`channelId=7d7b5f11231f414692cb26468ee14751`（地方政策法规）→ **共 67 篇 / 7 页**（`共N篇/共M页` 判停）。
- **列表项**：`<li class="clearfix">` → `<span class="title">`(a href title=标题) + `<span class="fwh">`(**文号，深圳列表为空**) + `<span class="fwrq">`(发文日期，如 2026-10-21)。
- **详情 URL**：`/sztax/zcwj/zcfgk/dfzcfgk/YYYYMM/{32位uuid}.shtml`（`dfzcfgk`=地方政策法规库）。
- **详情结构（与广东同构，gd_parser 可复用）**：正文 `UCAPCONTENT` + `#zoomcon`；meta `ArticleTitle`/`PubDate`/`ContentSource`/`ColumnKeywords`；效力「有效性」字段。
- **内联解读**：正文内 `<a href="/sztax/zcwj/zcjd/YYYYMM/{uuid}.shtml">关于《…》的解读</a>` → 落 interpretations + related_interpretations。
- **文号**：列表 `.fwh` 为空，文号需从标题/正文提取（标题常含「…公告2023年第2号」）。

## 二、schema（无新增，复用广东已建的四列）

广东增量已加好 `source/region/level/in_graph` 四列 + 唯一键 `(source, article_id)`，深圳**零 schema 改动**，只需：

- `documents`/`interpretations` 插入时显式传 `source='shenzhen'`、`region='深圳市'`、`level='市级'`；
- `qa_gold` 插入时 `source='shenzhen'`（`region` 由 `classify_region.py` 三分类填）。

## 三、工作项清单（按执行顺序）

| 序 | 工作项 | 脚本 | 产出 | 依赖 | 状态 |
|---|---|---|---|---|---|
| **A** | 深圳站侦查 spike | — | 67 清单枚举契约 + 详情页结构（正文/文号/解读链接/附件） | 无 | 待做 |
| **B** | 地方性文件爬取 | `sz_crawler.py` + `sz_parser.py` | 67 篇 → `documents`（source=shenzhen）+ attachments + 内联解读链接 | A | 待做 |
| **C** | 引用链接补齐（地方→全国搭桥） | `sz_citation_extract.py` | `inline_refs`（深圳→全国/广东/深圳）+ `fill_refs.py` 条级回填 | B | 待做 |
| **D** | 内联解读爬取 | 随 B 的 `fetch_interpretations` | `interpretations` + `related_interpretations`（HAS_INTERPRETATION 边） | B | 待做 |
| **E** | 条款拆分 | 复用 `llm_split.py`/`llm_run.py` | 67 篇 → `clauses_llm` | B | 待做 |
| **F** | 建图 + 向量 | 复用 `build_graph.py`（增量 MERGE）+ `build_embedding.py` | source=shenzhen 入图 + title/content 向量 | C/D/E | 待做 |
| **G** | 热点问答 gold | `sz_rdwd_crawler.py` | 406 篇 → 排除非中文 94 → 拆 QA（45 周报 + 267 单条）→ LLM 精判 suitable → `qa_gold`(source=shenzhen) + `sz_rdwd_rejected.jsonl`；region/answer_type 事后 `classify_region.py`/`classify_qa_type.py` 补 | 无（静态爬虫独立，可与 A 并行） | 进行中 |
| **H** | 独立解读（稍后） | `sz_zcjd_crawler.py` | 380 篇 → `interpretations` | 无 | 延后 |
| **I** | ragas 评估 | 复用 `ragas_eval.py` | 深圳 gold 纳入税域两档评估 | G | 延后 |

> 第一批（本次执行）：A → B → C → D → E → F。G 可与 A 并行（静态分页爬虫，不依赖 search.do spike）。H/I 稍后。

## 四、引用链接补齐（地方→全国搭桥，核心价值）

> 深圳正文无内联 `<a>` 超链接，但正文文本有《…》引用交待。复用 `gd_citation_extract.py` 的「抽《X》→ 标题/文号匹配 → 合成 inline_refs」机制，与全国/广东同构，后续 `fill_refs.py` + `build_graph.py`（CITES 边）零改动。

- **脚本** `sz_citation_extract.py`：模板 `gd_citation_extract.py`，改 `source='guangdong'` → `source='shenzhen'`。抽《X》+ ref_context → 标题精确匹配（norm 归一）→ 落 inline_refs（document_id/ref_text/ref_context/target_article_id/target_url）。
- **★地方→全国搭桥**：CITES 边让检索时返回关联的全国文件，AI/Harness 沿引用边自主检索被引的全国法规（独立验证/溯源可达范围从深圳本地扩到全国框架）。预期**深圳→全国占比高于广东**（深圳 67 篇多为执行全国政策的落地文，大量引用财税文件/总局公告）。
- **已知缺口（与广东同，延后 refine）**：①文号兜底=0（全国无干净文号字段）；②嵌套《》标题被截断。深圳主要靠**标题精确匹配**覆盖全国文件。
- **安全**：只 INSERT 深圳行的 inline_refs（document_id → source=shenzhen），全国/广东行不动；原 content_html 只读；回退 = DELETE 深圳 inline_refs。

## 五、数据流

```
sz_crawler.py ──► documents(source=shenzhen, region=深圳市, level=市级)
sz_parser.py      interpretations（内联解读）/ related_interpretations / attachments
     │
     ▼
scan_all.py --only-null     （复用：分类深圳文档 structure_type）
     ▼
sz_citation_extract.py      （新：抽《X》→标题/文号解析→inline_refs，地方→全国搭桥）
     ▼
llm_split.py / llm_run.py   （复用：条款拆分）
     ▼
fill_refs.py                （复用：inline_refs 条级回填 source/target clause）
     ▼
build_graph.py              （复用：增量 MERGE，DOC 节点带 level/region）
     ▼
build_embedding.py          （复用：title_vector/content_vector 增量补算）
```

## 六、增量处理

沿用 11-24 收口的统一增量管线（`in_graph` 三表语义 + `test_delete_pipeline.py` 删除/重建护栏）：

- `in_graph=0` 捞深圳新增文档 → 分类 → 引用抽取 → 拆分 → 回填 → embedding → 增量 MERGE 入图 → 置 1。
- 存量全国 5025 + 广东 3239 不动，只处理 source=shenzhen 的新文件。

## 七、验收标准

| 项 | 验收 |
|---|---|
| schema | 零新增；深圳行 source=shenzhen、region=深圳市、level=市级，唯一键 `(source, article_id)` 正确 |
| 爬取 | 67 篇地方文件 + 内联解读落库；无「总局政策法规」混入；article_id 唯一、断点续爬幂等 |
| 引用 | inline_refs 只增深圳行；深圳→全国 CITES 占比统计；fill_refs 条级回填（source/target clause）与全国同口径 |
| 拆分 | 深圳文档 structure_type 分类正确、clauses_llm 悬空=0（复用全国验收口径） |
| 落图 | DOC/ITEM/INTERPRETATION 节点计数与 MySQL 对齐；DOC 带 level/region；CITES + HAS_INTERPRETATION 边正确 |
| 向量 | 深圳 title_vector/content_vector 增量补齐 |
| gold | 406 篇热点问答：非中文翻译件排除；suitable=true 落 qa_gold(source=shenzhen)、false 落 rejected.jsonl；region 三分类（全国/广东省/深圳市）与 answer_type 分类正确 |
| 增量 | 二次跑不重算全国/广东，只处理 source=shenzhen 的 in_graph=0 |

## 八、待 spike / 已裁决

1. ~~总局 8866 爬不爬~~ → **Jean 裁决（11-25）**：不爬，只爬地方 67。
2. ~~rdwd region 口径~~ → **Jean 裁决（11-25）**：复用三分类（全国/广东省/深圳市）。
3. ~~A. search.do POST 契约~~ → **已收口（11-25）**：列表走 POST `/sztaxapp/fgk/list`（非 search.do），字段同广东 `policy_list.jsp`，channelId=地方 `7d7b…ee14751`，共 67 篇/7 页；详情页 `UCAPCONTENT`+`#zoomcon`，内联解读链接在正文。见 §一。
4. ~~深圳地方文件正文容器~~ → **已确认（11-25）**：`UCAPCONTENT` + `#zoomcon`，与广东同构，`gd_parser.py` 大概率可直接复用（改 BASE/URL/文号提取）。
5. **全国文件文号索引**（引用链接的 refine 点）：`gd_citation_extract.py` 的 `wh2` 只对 guangdong 建，深圳 target 全国靠标题精确匹配为主；若需文号兜底，要先给全国 fgk 文档建文号索引（延后）。
6. ~~build_graph 增量 MERGE~~ → **11-24 已收口**（统一增量管线），深圳照走，无需再 spike。

## 九、e2e 验证与时空护栏发现（2026-11-25）

**测试脚本**：`taxregulation_mcp/tests/test_shenzhen_e2e.py`（7 passed + 1 xfailed，45.8s）。分层：轻档检索（确定性，深圳特有题命中 region=深圳市）＋重档问答（宽松，answer 引深圳法规+数值正确）＋时空护栏缺口（xfail 文档化）。

**★独立验证纠错的证据点（论文可复用）**：

题「深圳土地增值税预征率是多少？」——「土地增值税预征率」是高频主题，21 市都有几乎同名的公告：

- **轻档（纯向量，无 region 过滤）**：top-3 返回**阳江/云浮/肇庆**同名公告，深圳文档未进 top-3 → 时空护栏在纯向量路径失效（bge-m3 把「深圳」只当一个 token，压不过跨市同质内容）。
- **重档（taxregulation_ask）**：LLM 工作流 + graph_tool（Cypher 可按 region 过滤）+ Harness 读 retrieval_state 独立验证 → 纠正为深圳正确口径（命中深圳文档 + 正确预征率 1.5%/3.5%/5%/8%）。

**寓意**：当检索存在语义歧义（高频主题跨多区域），确定性重算 + 独立验证是纠错的唯一来源，印证「独立验证是确定性来源」（[[dataai-graphrag-integration]] / [[dataai-graphrag-differentiation]]）。这是重档相对轻档「题类相关」优势的一个具体锚点（穷举/审计/跨域歧义类题）。

**修复方向（待拍板）**：①轻档向量检索加 region 过滤/重排；②Harness 侧按题面地名重排；③维持现状靠重档 graph_tool 兜底 + 把「轻档不保 region」写进轻档工具负空间。
