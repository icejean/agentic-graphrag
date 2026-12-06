# 税收法规知识图谱 · 统一增量管线 SPEC

> 目标：管线**统一处理全国(fgk) + 地方(guangdong)文件**，支持**增量批处理**。
> 背景：全国/地方都会不断发布新法规；当前管线是「全量一次性」设计（build_graph 全量重建、
> llm_run 无增量、fill_refs 全量回填），加广东后 + 未来新文件都需要增量。
> 复现体例对齐 `tax-kg-construction-spec.md` / `tax-kg-guangdong-spec.md`。

## 〇、决策定稿（Jean 2026-11-23）

1. **定期重爬 = 手工触发**（`crawler.py` + `gd_crawler.py` 手动跑，不上 cron）。
2. **build_graph 增量 MERGE**：不删已 `in_graph` 文件的节点；新增文件按 `document_id` MERGE。
3. **修订/删除 = 逐份删子图**：写代码删指定文件的子图（其 DOC + ITEM 节点及关联边），
   数据行不动、`in_graph` 置 0 记录「已从图删除」；重新入图由「重爬 + 增量 MERGE」负责。粒度最合理（管线本就逐份处理文件），
   可手工单个删、也可代码批量删。

## 一、现状增量缺口

| 阶段 | 现状 | 缺口 |
|---|---|---|
| 爬取 crawler.py / gd_crawler.py | 幂等（唯一键 + resume） | ✅ 已支持（手工触发） |
| scan_all.py | 有 `--only-null` | ✅ 已支持 |
| gd_citation_extract.py | 重跑会重复插 inline_refs | ❌ 需幂等 |
| llm_run.py | `WHERE structure_type!='无层级'`，无 source 过滤、无增量 | ❌ 需 `--only-new` |
| fill_refs.py | 处理全部 inline_refs | ❌ 需 `--only-null`（只回填空列） |
| build_graph.py | `DETACH DELETE` 全量重建 | ❌ 需增量 MERGE + 逐份删子图 |
| build_embedding.py | （待查，大概率全量） | ❓ 需 `--missing`（只 embed 缺向量） |

## 二、统一增量管线（主闸 = `in_graph`）

```
新文件落库（in_graph=0, structure_type=NULL）
  → scan_all --only-null            （补 structure_type）
  → llm_run --only-new              （只拆 llm_split_status 为空 且 structure_type!='无层级'）
  → gd_citation_extract             （只处理广东、且 refs 未生成，幂等）
  → fill_refs --only-null           （只回填 source/target clause 空列）
  → build_graph --incremental       （按 document_id MERGE 新文件，不 DETACH DELETE 全国）
  → build_embedding --missing       （只 embed 缺向量的节点）
  → 置 in_graph=1
```

- **source 天然统一**：各脚本都按 `documents.id` + `content_html` 工作，不区分全国/地方；
  `source`/`region`/`level` 只是 DOC 节点的属性，供检索过滤。
- **各阶段幂等**：可安全重跑（只处理「未完成」状态），不重复、不破坏既有结果。

## 三、build_graph 增量 MERGE + 逐份删子图

### 3.1 增量 MERGE（新增文件）
- 只处理 `in_graph=0` 的文档：MERGE 其 DOC + ITEM + BELONGSTO + CITES（来自 inline_refs）+ 关联边。
- 不碰已 `in_graph` 文件的节点/边。
- 实现：复用现有 build_graph 的节点/边创建逻辑，但「读全量 MySQL」改「读 in_graph=0 的文档 + 它们的 refs/clauses」，
  「DETACH DELETE 清旧」去掉（增量不加）。

### 3.2 逐份删子图（修订/删除回退，Jean 2026-11-24 定稿）
- 命令：`build_graph.py --delete <document_id>...`（单份或批量清单）。
- **护栏**：查该文件 `CITES|RELATED` 入边（排除删除清单内的源，避免自引用/批量互引误拦）；
  有别的文件引用 → **拒绝删除**，只能走增量 MERGE 更新。
- **级联删孤儿**：该文件关联的解读/指引节点，若「除删除清单外」无别的文档关联 → 一并 DETACH DELETE。
- **删**：`__TAX_ITEM__{document_id:X}` + `__TAX_DOCUMENT__{document_id:X}`（DETACH DELETE）。
- **MySQL**：数据行（content/clauses_llm/inline_refs/attachments）不动、由重爬负责；`in_graph` 置 0
  （documents + 被删孤儿 interpretations/guidance），记录「已从图删除」。
- 说明：护栏「被引用的不能删」直接消掉了旧版「入向被引边级联」的已知限制——能删的文件必然无人引，删它不伤任何入向边。

## 四、各阶段改造清单

| 脚本 | 改动 |
|---|---|
| llm_run.py | 加 `--only-new`：`... AND id NOT IN (SELECT document_id FROM llm_split_status WHERE status IN ('done','excluded'))` |
| gd_citation_extract.py | 幂等：按 `(document_id, target_article_id)` 查已存在 inline_refs 跳过 |
| fill_refs.py | 加 `--only-null`：只回填 `source_clause_id IS NULL` 的 refs |
| build_graph.py | `--incremental`（读 in_graph=0 增量）+ `--delete <did>`（删子图） |
| build_embedding.py | `--missing`（只 embed 缺向量节点，待查现有实现再定） |

## 五、验收标准

| 项 | 验收 |
|---|---|
| 增量拆分 | 二次跑 `llm_run --only-new` 0 新增（已拆全跳过）；llm_split_status 与 clauses_llm 对齐 |
| 增量构边 | `build_graph --incremental` 后新增 DOC/ITEM/CITES 计数与 MySQL `in_graph=0` 对账；已 in_graph 节点数不变 |
| 逐份删 | `--delete` 后该文件子图（DOC+ITEM+边）全清、`in_graph=0`；重跑管线可重建 |
| 幂等 | gd_citation_extract 重跑 0 重复 inline_refs；fill_refs --only-null 重跑 0 变化 |
| 全国不扰动 | 增量/删除操作后全国 5025 份 DOC/ITEM/边计数不变 |
