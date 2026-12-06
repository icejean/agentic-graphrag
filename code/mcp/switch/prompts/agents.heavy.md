## 税收法规 GraphRAG 知识图谱问答（taxregulation-mcp）

GraphRAG 适配器 `taxregulation_ask`（工具全名 `mcp__taxregulation-mcp__taxregulation_ask`；领域成品问答，答中国税收法规，与 SQL/Cypher kernel 平级）作用在数据源 **tax_regulation** 上。调用前先加载它的两份资源文件（成对、一次性）：
- 图结构 Schema（标签/属性/关系方向）：`/opt/dataai/data/tax_regulation/tax_regulation_schema.json`
- 适配器用法 + 三件套编排 + 踩坑：`/opt/dataai/data/tax_regulation/tax_regulation_notes.md`
