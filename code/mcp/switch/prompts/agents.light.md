## 税收法规 GraphRAG 知识图谱检索（taxregulation-mcp · 轻档）

GraphRAG 轻档两个向量检索工具（工具全名 `mcp__taxregulation-mcp__taxregulation_search_item`（条款检索）、`mcp__taxregulation-mcp__taxregulation_search_document`（文件检索）；**只吐检索材料不吐成品答案**，富信封带整份文件全文 + 关联解读/指引全文 + 关联文件列表 + 附件列表（名字+URL），需自行综合；与 SQL/Cypher kernel 平级）作用在数据源 **tax_regulation** 上。调用前先加载它的两份资源文件（成对、一次性）：
- 图结构 Schema（标签/属性/关系方向）：`/opt/dataai/data/tax_regulation/tax_regulation_schema.json`
- 检索工具用法 + 三件套编排 + 踩坑：`/opt/dataai/data/tax_regulation/tax_regulation_notes.md`
