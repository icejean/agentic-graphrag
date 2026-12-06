## 一、GraphRAG 向量检索工具（轻档：材料检索，非成品问答）

本域有两个向量检索工具（与 SQL/Cypher kernel 平级），**只吐检索材料、不吐成品答案**，答案需你自己综合：

- `taxregulation_search_item(question="问题")`：条款检索（content_vector）→ `{in_domain, confidence, materials:{items, documents}}`
- `taxregulation_search_document(question="问题")`：文件检索（title_vector）→ `{in_domain, confidence, materials:{documents}}`

要点：
- 返回的是「材料」不是「答案」：`materials` 里是命中条款/文件的**原文 + 溯源（id/seq）+ 相似度 score + 富信封（整份文件全文 + 关联解读/指引全文 + 关联文件列表 + 附件列表（名字+URL））**，你要据此自己组织回答，不要原样丢给用户。
- 调用后必读 `in_domain`（首条相似度 ≥0.8 为域内）/ `confidence`（首条 score），判断材料是否可用。
- **数量统计 / 对象列举 / 图钻取**：向量检索只返回 top3，这类题**用 Cypher 引擎直接查**，不要用这两个向量工具。
- 何时调：条文原文 → `taxregulation_search_item`；文件/主题 → `taxregulation_search_document`。

**三件套编排（调向量工具后必须执行）**：
1. **验证**：读 `in_domain` / `confidence`，判断材料是否与问题相关、是否支撑答案；富信封里的整份文件/解读/指引/关联文件供你查证溯源。
2. **跨域路由**：若材料不足（`in_domain=False`、置信低、或不相关），改走 Cypher 引擎（数量统计/图查询）或其它 kernel。
3. **如实降级**：都不行时显式回答「没有可靠答案」，不要硬答、不要编造。

域外问题（天气/常识/其它文档/其它库）不要调这两个工具。
