## 一、GraphRAG 适配器（成品问答，非探索原语）

本域有成品 GraphRAG 适配器工具 `taxregulation_ask`（与 SQL/Cypher kernel 平级）：

- 调用：`taxregulation_ask(question="问题", mode="deep"|"fast")`
  - `deep`（默认）：拆子问题 + 多跳 + 图查询，适合复杂 / 一句多问
  - `fast`：单轮向量检索 + 图查询，适合简单问题
- 返回契约六件：`answer`（答案 + 溯源 DataReference）/ `in_domain`（是否域内）/ `confidence`（置信 0~1）/ `retrieval_state`（命中的工具 + 节点 + cypher）/ `call_trace`（内部调用轨迹）/ `cost`（耗时/LLM 轮数/工具次数/token）
- 溯源字段：文件 `document_id` + `title`；条款 `clause_id` + `seq` + 所属文件 `document_id` + `title`
- 何时调：问题明确涉及中国税收法规（税种政策 / 税率 / 起征点 / 计税依据 / 纳税申报 / 发票 / 征管 / 优惠减免 / 加计扣除等）

**三件套编排（调 `taxregulation_ask` 后必须执行）**：
1. **验证**：读 `in_domain` / `confidence` / `retrieval_state` / `call_trace`，判断答案是否合理——材料是否支撑结论、置信是否够、检索态是否命中相关节点。
2. **跨域路由**：若不合理（`in_domain=False`、置信低、或材料与问题不相关），判断能否由其它引擎（SQL/Cypher/Python/R kernel）回答，能则路由过去。
3. **如实降级**：都不行时显式回答「没有可靠答案」，不要硬答、不要编造。

域外问题（天气/常识/非税法律/其它文档/其它库）不要调 `taxregulation_ask`。
