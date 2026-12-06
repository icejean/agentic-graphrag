# 税收法规知识图谱 · 广东地方性法规增量 SPEC

> 目标：把 guangdong.chinatax.gov.cn 的省级（广东省）+ 市级（21 市）地方税收法规并入 tax_regulation 知识图谱。
> 现状：全国 5,025 份（fgk）已全链路入图。本文定义广东增量的爬取、schema 变更、增量处理。
> 代码：`dataai-test/data/tax_documents/`。本文是 `tax-kg-construction-spec.md` 的增量章节，复用其全链路约定。

## 〇、决策定稿（Jean 2026-11-23）

1. **加 `region` 列**，各市都有（不是只存 `level` 粗粒度，市级要能区分到 21 个市）。
2. **全国性法规只从 fgk 爬**：广东站「总局政策法规」是总局文件转发，不重复爬。
   广东站只有「关联解读」（附件 + 政策解读），**无**关联问答 / 关联文件 / 关联指引。
3. **唯一键 `article_id` → `(source, article_id)`**（source 命名空间，防未来加江苏/浙江时 ID 撞车）。

## 一、广东站结构探查结论（2026-11-23 实测）

| 项 | 广东站 | 全国 fgk（对照） |
|---|---|---|
| 列表接口 | POST `policy_list.jsp`（`channelId`+`pageNo`+`pageSize=20`，服务端渲染 HTML） | POST `getFileListByCodeId`（JSON） |
| 文章 ID | URL 里 `content_<uuid>.shtml` 的 **UUID**，正文无 `articleId` meta | 正文 `<meta name="articleId">` 数字串 |
| 正文容器 | `<div class="content" id="zoomcon">` | `<div class="arc_cont">` |
| 元数据 | meta `ArticleTitle/PubDate/ContentSource` + 页面「发文日期」label + 效力 `<span class="yxx">有效</span>` | `.arc_date .xg` + `.date` |
| 内联交叉引用 | **0 个超链接**；正文文本有《…》引用交待但 HTML 未加链接 | 有 `<a>` → CITES 边（5004） |
| 附件 | `附件：` h5 段，相对路径 `/files/….doc` | `arc_cont` 内 `/files/` 链接 |
| 关联 | **仅「政策解读」**（`政策解读：` h5 段 → `/gdsw/wzjd/…/content_<uuid>.shtml`） | 4 类：文档/解读/问答/指引 |

**频道树**（`policy_list.jsp` 左侧导航，`li-level1` 分类 × `li-level2` 区域）：

| 一级分类 | 二级（区域） | 爬取 |
|---|---|---|
| 总局政策法规（`zjfg`） | — | **跳过**（转发，重复） |
| 地方税收政策（`ssfg` 前缀路径） | 广东省 + 21 市 | ✅ 爬 |
| 规范性文件（`gfxw` 前缀路径） | 广东省 + 21 市 | ✅ 爬 |

**区域清单（22 个）**：广东省 + 广州市、珠海市、汕头市、佛山市、韶关市、河源市、梅州市、惠州市、汕尾市、东莞市、中山市、江门市、阳江市、湛江市、茂名市、肇庆市、清远市、潮州市、揭阳市、云浮市 + 横琴粤澳深度合作区。

- 路径段编码 `<类型前缀><城市缩写>`，如 `ssfggds`=省税法规广东省、`gfxwyfs`=规范性文件云浮市、`zjfg`=总局。可作 region 的交叉校验，但**以导航树 title 为准**（更权威、可动态解析，避免硬编码缩写表）。
- **分页（实测 11-23）**：列表 HTML 内 `<span class="pages_index_last">共N篇文章/共M页</span>` 给精确总数，`pageSize=20`，`pageNo=1..M` 递增到 M 止（无 total JSON，纯 HTML 判停）。实测 `广东省·地方政策法规` channelId=`0af77827…` → 共 1103 篇/56 页。
- **channelId 清单（44 个，实测从导航树解析）**：`地方政策法规` 与 `规范性文件` 各一套 22 区域（广东省 + 20 市 + 横琴）。爬虫应**动态解析导航树**拿 (分类, region, channelId)，不硬编码（channelId 是站点内部 UUID，可能变）。
- 解读页与文件页同构（`#zoomcon` + 同名 meta），同一解析器复用。

## 二、schema 变更（库 `tax_regulation`）

### 2.1 `documents`：加 4 列 + 改唯一键

```sql
ALTER TABLE documents
  ADD COLUMN source   VARCHAR(32) NOT NULL DEFAULT 'fgk' AFTER article_id,  -- 来源站点 fgk/guangdong/...
  ADD COLUMN region   VARCHAR(64) NULL        AFTER channel_name,           -- 行政区域（全国=NULL）
  ADD COLUMN level    VARCHAR(16) NOT NULL DEFAULT '全国' AFTER region,     -- 全国/省级/市级
  ADD COLUMN in_graph TINYINT(1) NOT NULL DEFAULT 0 AFTER structure_type,   -- 是否已入图谱
  DROP INDEX article_id,
  ADD UNIQUE KEY uq_doc_src_aid (source, article_id),
  ADD KEY idx_doc_level (level), ADD KEY idx_doc_region (region);

UPDATE documents SET source='fgk', level='全国', in_graph=1;   -- 存量 5,025 回填
```

- `level` 取值：`全国` / `省级` / `市级`（横琴折入「市级」，`region` 精确记名）。
- `region`：`全国`→NULL；`省级`→`广东省`；`市级`→`广州市`…`云浮市`/`横琴粤澳深度合作区`。
- `source`：`fgk`（全国）/ `guangdong`。全国爬虫 `crawler.py` 的 upsert **无需改**——`source` 有 `DEFAULT 'fgk'`，且唯一键已是 `(source, article_id)`，全国照常走默认值。广东插入必须显式传 `source='guangdong'`。

### 2.2 `interpretations`：同 4 列 + 改唯一键（决策 2+3 的延伸）

广东「关联解读」合并进现有 `interpretations` 表，其 `article_id` 同样唯一，需同构处理：

```sql
ALTER TABLE interpretations
  ADD COLUMN source   VARCHAR(32) NOT NULL DEFAULT 'fgk' AFTER article_id,
  ADD COLUMN region   VARCHAR(64) NULL        AFTER channel_code,
  ADD COLUMN level    VARCHAR(16) NOT NULL DEFAULT '全国' AFTER region,
  ADD COLUMN in_graph TINYINT(1) NOT NULL DEFAULT 0 AFTER content_html,
  DROP INDEX article_id,
  ADD UNIQUE KEY uq_interp_src_aid (source, article_id);

UPDATE interpretations SET source='fgk', level='全国', in_graph=1;   -- 存量 1,054 回填
```

- 解读同样进 Neo4j（`__TAX_INTERPRETATION__` 节点），所以 `in_graph` 一样适用；解读无条款拆分，`in_graph` 只表示「正文抓取 + 已落图」。

### 2.3 不动

- `guidance`（广东无指引，暂不迁）、`qa_gold`（广东无问答）。
- 各 `related_*` junction 表：它们 FK 到 `document_id`/`interpretation_id`（全局自增主键，跨 source 天然唯一），无需改。

## 三、爬取策略（新脚本 `gd_crawler.py` + `gd_parser.py`）

1. **列表**：解析导航树拿 (分类, region, channelId)，对「地方税收政策」「规范性文件」两个一级分类下的 22 个区域逐个 POST `policy_list.jsp`（channelId + pageNo 递增），翻页到空页止。
2. **去重**：`(source='guangdong', article_id=UUID)` 幂等 upsert（沿用 `ON DUPLICATE KEY UPDATE` 模式）。
   - **跨频道重叠**：同一份文可能同时出现在「地方税收政策」和「规范性文件」两个分类下 → 靠 UUID 唯一键天然去重，但 `channel_name` 取**首个命中**的分类（spike 验证重叠度，若重叠大则定一个优先序）。
   - **与全国重叠**：广东站「总局政策法规」不爬，故不产生。
3. **正文解析** `gd_parser.py`：`#zoomcon` → content_html；meta `ArticleTitle/PubDate/ContentSource` + 「发文日期」+ `.yxx` 效力；`附件：` h5 → attachments；`政策解读：` h5 → 解读链接（uuid + url）。
4. **解读**：抓 `政策解读` 链接 → 落 `interpretations`（source='guangdong', level/region 随源文件）+ `related_interpretations` 边（源 document_id → interpretation_id）。
5. **内联引用**：广东正文无 `<a>` 超链接（正文文本有《…》引用交待），交叉引用由「交叉引用预处理」（§四）从文本合成 `inline_refs`。

## 四、交叉引用预处理（地方→全国搭桥）

> 广东正文 0 个内联超链接（全国 5004 个 → CITES 边），不补则广东无引用网络。
> 预处理从正文抽《X》→ 标题精确匹配解析到 documents → 合成 inline_refs，与全国同构，
> 后续 fill_refs.py（条级回填）+ build_graph.py（CITES 边）统一复用、零改动。

- **脚本** `gd_citation_extract.py`：抽《X》+ 所在块（ref_context），标题精确匹配（norm 归一）解析到 documents，落 inline_refs（document_id/ref_text/ref_context/target_article_id/target_url）。文档级（source→target 去重）；条级（第Y条→target clause）由 fill_refs.py 顺带做。
- **结果（11-23 dry-run）**：正文《…》提及 17,237 → 标题命中 4,918 → 去重 **3,939 条 source→target**；**74% 广东→全国（2,900）+ 26% 广东→广东（1,039）**。
- **★地方→全国搭桥（Jean 定，核心价值）**：CITES 边让检索时**返回关联的全国文件**，AI/Harness 沿引用边**自主检索**被引的全国法规（独立验证/溯源的可达范围从广东本地扩到全国框架）。这是广东接入统一管线、与全国数据「合图」才能兑现的收益。
- **安全**：只 INSERT 广东行的 inline_refs（document_id → source=guangdong），全国 5004 行不动；原 content_html 只读；备份表 `documents_gd_html_backup`；回退 = DELETE 广东 inline_refs。
- **已知缺口（延后 refine）**：①文号兜底 = 0（全国无干净文号字段、广东文号需归一化）；②嵌套《》标题被截断漏匹配。

## 五、数据流

```
gd_crawler.py ──► documents(source=guangdong, level, region)     全国 fgk（不动）
gd_parser.py      interpretations / related_interpretations / attachments
     │
     ▼
scan_all.py --only-null     （复用：分类新增广东文档 structure_type）
     ▼
gd_citation_extract.py      （新：抽《X》→标题解析→inline_refs，地方→全国搭桥）
     ▼
llm_split.py / llm_run.py   （复用：条款拆分，全国/广东同管线）
     ▼
fill_refs.py                （复用：inline_refs 回填条级 source/target clause）
     ▼
build_graph.py              （需小改：DOC 节点带 level/region；增量 MERGE 见 §六）
     ▼
build_embedding.py          （复用：title_vector/content_vector 增量补算）
```

- 复用链不变：`classify_scope`（税收域/相邻范围）、`fix_toc`、`fill_refs`（广东已合成 refs，照常回填）均按 `documents.id`+`content_html` 工作，**零改动**。

- **结构分类结果 + 名单/目录类超长无层级（Jean 11-23 裁决「保留现状」）**：
  - 广东 `structure_type` 分布：**一二三型 1836 / 无层级 1203 / 条型 110 / 章条型 87 / 混合 3**。
  - **超长无层级 = 名单/目录/表格类，非分类 bug**：软件产品名单、行政审批目录、废止文件目录、业户名单、单格布局表等，正文是表格/清单、无条款结构；文中「第X条 / 一、二、」是引用别法或表格内容、不在行首，`classify_structure`（`re.match` 只看行首）正确忽略 → 判无层级。
  - 广东无层级字数分布：**<1K 1121 / 1K-5K 61 / 5K-20K 15 / 20K-100K 6**（全国对应 1328 / 31 / 5 / 0，超长仅 1 份 8399 字）——差异是**数据特征**：广东把几百 KB 大名单内联正文发布，税总名单是短名单。
  - **处理（保留现状）**：整篇节点保留、标题向量可检索、富信封返回全文；`build_embedding` 对整篇节点截断 4000 字（名单深处不向量化，可接受）。

## 六、增量处理（`in_graph` 语义）

`in_graph` 是「全流程走完」的收口标志，子阶段继续靠现有表（`structure_type`、`llm_split_status`），不重复造状态机：

| in_graph | 含义 |
|---|---|
| 0（默认） | 已爬取落库，未走完 分类→拆分→embedding→落图 |
| 1 | 已全流程入 Neo4j（含向量） |

- 增量跑法：`WHERE in_graph=0` 捞新增文档 → `scan_all --only-null` → `gd_citation_extract` → `llm_split` → `fill_refs` → embedding → 合并入图 → 置 1。
- **`build_graph.py` 从「全量重建」改「增量 MERGE」**：现有实现 `DETACH DELETE` 全部 domain 节点再重建，对新增必须改按 `document_id` MERGE（节点/边按 document_id、clause_id、interpretation_id 幂等 upsert），否则每次增量都要重算全国 5025 份。这是本次唯一的非-trivial 代码改动，单独 spike。
- 存量全国 5025 份回填 `in_graph=1`，后续增量只处理广东新文件。

## 七、验收标准

| 项 | 验收 |
|---|---|
| schema | documents/interpretations 各有 source/region/level/in_graph 四列；唯一键 `(source, article_id)`；存量回填正确（全国 source=fgk、level=全国、in_graph=1） |
| 爬取 | 广东文档+解读落库，`article_id`（UUID）唯一、source=guangdong、level/region 与区域清单对账（22 区域全覆盖）；无「总局政策法规」混入 |
| 去重 | 同一 UUID 不重复；「地方税收政策」×「规范性文件」重叠去重正确 |
| 拆分 | 广东文档 structure_type 分类正确、clauses_llm 悬空=0、depth 违例=0（复用全国验收口径） |
| 落图 | DOC/ITEM/INTERPRETATION 节点计数与 MySQL 对齐；DOC 节点带 level/region；CITES 边（广东合成 ~3939 条、74% 广东→全国）+ HAS_INTERPRETATION 边正确 |
| 向量 | 广东 title_vector/content_vector 增量补齐 |
| 增量 | 二次跑增量不重算全国、只处理 in_graph=0 文档 |

## 八、待 spike / 已裁决

1. ~~频道重叠度~~ → **Jean 裁决（11-23）**：地方政策法规 1000+ 份 vs 规范性文件 100+ 份，大概率不重叠；`(source, article_id)` 唯一键兜底任何残余重叠，`channel_name` 取首个命中。
2. ~~分页边界~~ → **已确认（11-23）**：`共N篇/共M页` 判停，pageSize=20，pageNo 1..M（见 §一）。
3. **`build_graph.py` 增量 MERGE**（唯一未做的非-trivial 代码改动）：DETACH DELETE 改按 document_id 幂等 upsert，验并发/事务上限（沿用「串行」约定）。
4. ~~横琴~~ → **Jean 裁决（11-23）**：税务系统按**市级**管理，`level='市级'`、`region='横琴粤澳深度合作区'`。
5. ~~交叉引用文本提及抽取~~ → **已实现（11-23，标题匹配版）**：`gd_citation_extract.py` 合成 3,939 条 inline_refs（74% 广东→全国，见 §四）。**延后 refine**：①文号兜底（全国无文号字段、广东文号归一化）；②嵌套《》标题截断。

## 九、数据质量发现 + 附件节点（2026-11-25）

### 9.1 转发文漏网（10 条重复文件清单）

广东站「地方政策法规」频道混入 10 条总局转发文（`SKIP_CATEGORIES` 只跳过「总局政策法规」频道，转挂在「地方政策法规」下的总局文漏过），均错标为市级/省级 region，与全国 fgk 标题重叠：

| 错标 region | 标题 | 内容比对 |
|---|---|---|
| 东莞市/市级 | 公布一批全文失效废止的税务规范性文件目录的公告 | 格式差异(.doc 后缀) |
| 东莞市/市级 | 关于坚决查处第三方涉税服务违规收费行为的通知 | 格式差异(文号前缀) |
| 广东省/省级 | 中央、地方税务机构分设后有关税务行政复议问题的通知 | 一致 |
| 广东省/省级 | 明确流转税、资源税法规中"主管税务机关、征收机关"名称问题的通知 | 一致 |
| 江门市/市级 | 车辆购置税有关具体政策的公告 | 一致 |
| 肇庆市/市级 | 试点应用车辆购置税电子完税信息办理车辆登记业务的公告 | 格式差异(.doc 后缀) |
| 阳江市/市级 | 建筑安装业跨省异地工程作业人员个人所得税征收管理问题的公告 | stub(见附件) |
| 阳江市/市级 | 促进残疾人就业税收优惠政策相关问题的公告 | stub(见附件) |
| 阳江市/市级 | 税务机构改革有关事项的公告 | 一致 |
| 阳江市/市级 | 加快出口退税进度有关事项的公告 | 格式差异(全半角标点) |

- **结论**：10 条全是总局转发、无广东加码；8 条实质一致（4 完全一致 + 4 格式差异）、2 条残缺 stub（正文「见附件」，内容在 .doc 附件未抓）。gd 副本无独立价值。
- **处置（11-25 已执行）**：`build_graph.py --delete` 删图（10 条全部过护栏，无一条被拦）+ `in_graph` 置 1 软删除（后续 `--incremental` 跳过，MySQL 数据行保留不动）。doc id：7957 / 7959 / 8761 / 8765 / 8843 / 8869 / 8879 / 8893 / 8895 / 9029。

### 9.2 附件节点（新增 `__TAX_ATTACHMENT__`）

- **设计**：只存名字 + URL、不下载。`__TAX_ATTACHMENT__ {attachment_id(唯一), filename, url, file_type, document_id, source, region, level, domain}` + `HAS_ATTACHMENT` 边（DOCUMENT → ATTACHMENT）。
- **数据**：`attachments` 表 4,927 条（fgk 2,476 / 广东 2,393 / 深圳 58）。
- **实现**：`build_graph.py` 读 attachments 全量（不随 in_graph 过滤，MERGE 幂等回填存量）→ 建节点 + 建边 + `_delete_subgraphs` 级联删附件。
