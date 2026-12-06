#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""core.py — 共享运行时状态（LLM / Embedding / Neo4j / 向量工具 / Text2Cypher 基础设施）。

模块级单例：llm/llm2/embeddings/graph、schema/_structured_schema/cypher_schema、
两个向量检索工具（document_tool/item_tool）、graph_chain/graph_tool、cypher_query_corrector。
轻档、重档都从这里取。与参考实现 kg_regulation 的差异：税收域只有 2 个向量工具
（文件级 + 条款级），且检索查询是「富信封」（见 config.py）。
"""
import os
import json

from config import (
    NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD, NEO4J_DATABASE,
    DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL,
    OLLAMA_URL, EMBED_MODEL, TOP_K, KG_NOTES,
    document_index_name, document_retrieval_query,
    item_index_name, item_retrieval_query,
)
from schema import build_schema

# 代理处理：httpx/openai 会优先读 ALL_PROXY(socks5)，但本机 socksio 未装会报错。
# 撇掉 ALL_PROXY，走 http_proxy/https_proxy（127.0.0.1:7890 HTTP 代理，可 CONNECT 直连 https）。
os.environ.pop("ALL_PROXY", None)
os.environ.pop("all_proxy", None)

from langchain_openai import ChatOpenAI
from langchain_community.embeddings import OllamaEmbeddings
from langchain_neo4j import Neo4jGraph
from langchain_neo4j import Neo4jVector
from langchain_core.tools.retriever import create_retriever_tool
from langchain_core.prompts import PromptTemplate
from langchain_neo4j import GraphCypherQAChain
from langchain_core.tools import tool
from langchain_neo4j.chains.graph_qa.cypher_utils import CypherQueryCorrector, Schema

# ----------------------------------------------------------------------------
# LLM / Embedding / Neo4j 初始化
# ----------------------------------------------------------------------------
verbose = False
ThinkingMode = False  # True=深度思考(V3) / False=快捷(V1 ReAct)

# llm：绑定工具，用于分拆/路由/相关性/生成
llm = ChatOpenAI(
    base_url=DEEPSEEK_BASE_URL,
    api_key=DEEPSEEK_API_KEY,
    model=DEEPSEEK_MODEL,
    temperature=0,
    max_tokens=4096,
    reasoning_effort="none",  # deepseek-v4-flash 关 CoT，匹配书稿非 reasoning 行为
)
# llm2：不绑定工具，用于 Cypher 生成/验证
llm2 = ChatOpenAI(
    base_url=DEEPSEEK_BASE_URL,
    api_key=DEEPSEEK_API_KEY,
    model=DEEPSEEK_MODEL,
    temperature=0,
    max_tokens=4096,
    reasoning_effort="none",
)

embeddings = OllamaEmbeddings(
    base_url=OLLAMA_URL,
    model=EMBED_MODEL,
)

os.environ["NEO4J_URI"] = NEO4J_URI
os.environ["NEO4J_USERNAME"] = NEO4J_USER
os.environ["NEO4J_PASSWORD"] = NEO4J_PASSWORD
graph = Neo4jGraph(url=NEO4J_URI, username=NEO4J_USER, password=NEO4J_PASSWORD, database=NEO4J_DATABASE)

top_k = TOP_K
schema, _structured_schema = build_schema()
# notes.md 整份注入 Text2Cypher 提示词（M+S「notes 模型专属」外延：让生成的 Cypher 更准）。
# 作为 schema 的 value 传入，notes 里的 {} 是值不是模板占位符，不会被 PromptTemplate 二次解析。
with open(KG_NOTES, encoding="utf-8") as f:
    _notes_content = f.read()
cypher_schema = schema + "\n\n### 本知识域检索与 Cypher 生成经验（notes.md）\n" + _notes_content

# 覆写 Neo4jGraph 的 structured_schema，锁到 tax_regulation 子图，避免串库
graph.structured_schema = _structured_schema

# 文件级向量工具（title_vector）
document_vector = Neo4jVector.from_existing_index(
    embeddings,
    url=NEO4J_URI,
    username=NEO4J_USER,
    password=NEO4J_PASSWORD,
    index_name=document_index_name,
    retrieval_query=document_retrieval_query,
)
document_retriever = document_vector.as_retriever(search_kwargs={"k": top_k})
document_tool = create_retriever_tool(
    document_retriever,
    "document_tool",
    "检索税收法规文件（按文件名/主题找相关法规文件），返回文件元数据+全文+关联解读/指引/关联文件列表。",
)

# 条款级向量工具（content_vector）
item_vector = Neo4jVector.from_existing_index(
    embeddings,
    url=NEO4J_URI,
    username=NEO4J_USER,
    password=NEO4J_PASSWORD,
    index_name=item_index_name,
    retrieval_query=item_retrieval_query,
)
item_retriever = item_vector.as_retriever(search_kwargs={"k": top_k})
item_tool = create_retriever_tool(
    item_retriever,
    "item_tool",
    "检索税收法规条款原文（按条文内容找相关条款），返回条款+所属整份文件全文+关联解读/指引/关联文件列表。",
)

# ----------------------------------------------------------------------------
# Text2Cypher 图检索工具
# ----------------------------------------------------------------------------
cypher_prompt = """
你是一个将自然语言用户问题转为 Cypher 查询的助手。
以下是图数据库的 Schema（注意关系是有向的，箭头方向不可颠倒）：
{schema}
Schema的结构是
1.税收法规根：对应节点标签为 __TAX_REGULATION__（虚拟根，整图唯一，无正文）。
2.法规文件：对应节点标签为 __TAX_DOCUMENT__，属性 document_id(文件id)、article_id(官方id)、
  title(标题)、channel_name(频道名)、structure_type(结构类型：条型/章条型/一二三型/混合/无层级)、
  source(来源：fgk=全国 / guangdong=广东地方)、region(行政区域：全国=NULL/省级=广东省/市级=广州市…)、
  level(层级：全国/省级/市级)、effect_level(效力状态：全文有效/全文废止/已修改/全文失效/尚未生效/空，空默认有效)、
  issue_date(成文日期)、publish_date(发布日期)。所有文件 BELONGSTO 指向根。
3.条款：对应节点标签为 __TAX_ITEM__（统一标签，不区分章/节/条/款/项），属性 clause_id(条款id)、
  document_id(所属文件id)、seq(序号，如"第一条"/"一、"/"（一）")、depth(嵌套深度，1=顶层)、
  content(正文)、seq_no(文件内流水序，重组文本用)。
  - 层级：条款之间靠 BELONGSTO 边(子→父)+depth 属性表达；顶层条款 BELONGSTO 指向文件，
    内层条款 BELONGSTO 指向父条款。
  - 无层级短通知是「整篇」条款节点：clause_id 为负数，content=全文，seq=NULL。
4.解读：对应节点标签为 __TAX_INTERPRETATION__，属性 interpretation_id、title、content(正文)、source、region、level（随源文件）。
5.指引：对应节点标签为 __TAX_GUIDANCE__，属性 guidance_id、title、content(正文)。
关系类型：
- BELONGSTO（层级归属，方向=子→父）：ITEM→ITEM(内层)、ITEM→DOCUMENT(顶层)、DOCUMENT→REGULATION(根)。
- CITES（正文内联引用，方向=源→目标）：DOC→DOC / DOC→ITEM / ITEM→DOC / ITEM→ITEM。
- RELATED（关联文件，方向=源→目标）：DOC→DOC。
- HAS_INTERPRETATION（文件→解读）：DOC→INTERPRETATION。
- HAS_GUIDANCE（文件→指引）：DOC→GUIDANCE。
请按照这个说明来匹配用户问题中的实体、属性与Schema中的标签与属性。
注意事项：
- 所有节点带 domain='tax_regulation'，同库混有 business_rules/stackoverflow 等无关子图，
  查税收法规必须加 `WHERE n.domain='tax_regulation'` 过滤，或从根 __TAX_REGULATION__ 出发
  沿 BELONGSTO 遍历。
- 条款是统一 ITEM 标签，靠 depth 区分层级（1=顶层），别按「章/节/条/款」分标签。
- 内层条款的 document_id 属性直接给所属文件 id，无需沿 BELONGSTO 链上溯。
- 整篇节点 clause_id<0 的 content 即全文，别再往下拆。
- 税收法规有时效性：历史问题要按 issue_date/publish_date 找当时生效的文件；失效文件
  （effect_level=全文废止/全文失效）也保留在图里，检索时不要按 effect_level 过滤，交给 LLM 综合。
- 地方文件有适用范围：region(行政区域)/level(层级) 标注适用范围——某市文件只适用该市、某省文件只适用该省、
  全国文件全国适用。回答地方税收问题要匹配提问对象的地域，别把 A 市的规则套到 B 市。
请为用户问题生成符合上述 Schema的Cypher 查询，要求：
1、关系方向要求：
1）从下层节点开始，依次沿 BELONGSTO 箭头向上（`-[:BELONGSTO]->`），
   例如： (n:`__TAX_ITEM__`)-[:BELONGSTO]->(d:`__TAX_DOCUMENT__`)。
2）如果有需要，最终可以到达根节点 `__TAX_REGULATION__`。
3）变量名顺序请按照：item→document→regulation（解读/指引另用 interp/guid）。
2. 各标签名必须双下划线完整包裹。
3. 实体与属性参数要求：
1）用户问题中可能包括文件标题、条款序号(第X条/一、/（一）)、频道名、结构类型等实体及其属性值，
   你要严格根据用户问题后列出的实体与属性值来生成Cypher语句及相关实体按属性值的过滤条件。
2）如果用户问题的后面没有列出实体与属性的值，请参考对话的上下文生成Cypher语句及可能的实体过滤条件。
3）不要生成使用参数占位符的过滤条件，比如"document.document_id = $document_id"，
   因为问题是一段文本，并没有单独的占位符参数传递给Cypher语句。
4. 只输出Cypher语句，不要输出其它任何的信息，也不要用任何东西包裹Cypher语句。
5. **关系方向正确示例**
   MATCH (i:`__TAX_ITEM__`)-[:BELONGSTO]->(d:`__TAX_DOCUMENT__`)-[:BELONGSTO]->(r:`__TAX_REGULATION__`)
   WHERE d.domain='tax_regulation'
   RETURN count(i) AS total_items;
6. **关系方向错误示例**
   MATCH (i:`__TAX_ITEM__`)<-[:BELONGSTO]-(d:`__TAX_DOCUMENT__`)
   WHERE d.domain='tax_regulation'
   RETURN count(i) AS total_items;
7. **实体与属性参数引用正确示例**：
   示例1：
   问题：
   查询标题含「增值税起征点」的法规文件有哪些。
   生成的Cypher：
   MATCH (d:`__TAX_DOCUMENT__`)
   WHERE d.domain='tax_regulation' AND d.title CONTAINS '增值税起征点'
   RETURN d.document_id AS doc_id, d.title AS title;
   示例2：
   问题：
   统计《中华人民共和国增值税暂行条例》一共有多少条。
   生成的Cypher：
   MATCH (d:`__TAX_DOCUMENT__` {{title:'中华人民共和国增值税暂行条例'}})
   MATCH (i:`__TAX_ITEM__`)-[:BELONGSTO]->(d)
   WHERE i.domain='tax_regulation'
   RETURN count(i) AS total_items;
8. **实体与属性参数引用错误示例**：
   示例1：
   问题：
   查询第六章涉及多少个会计科目。
   生成的Cypher：
   MATCH (subject:__OPER_REGULATION_SUBJECT__)-[:BELONGSTO]->(scenario:__OPER_REGULATION_SCENARIO__)
   RETURN count(subject) AS total_subjects;
   改正示例（税收域没有会计科目/章标签，应查条款）：
   MATCH (i:`__TAX_ITEM__`)
   WHERE i.domain='tax_regulation' AND i.content CONTAINS '第六章'
   RETURN count(i) AS total_items;
9. 输出要求：
   只输出生成的Cypher语句，不要输出任何其它额外的信息，也不要调用任何工具。
用户问题：
{query}
用户问题中的实体标签与属性值：
{entities}
Cypher 查询：
"""
directed_prompt = PromptTemplate(
    input_variables=["schema", "query", "entities"],
    template=cypher_prompt,
)

# 图检索工具 graph_tool（快捷模式 V1 用；V3 走自定义 extract→generate→validate→… 流程）
from langchain_neo4j import GraphCypherQAChain
from langchain_core.tools import tool

graph_chain = GraphCypherQAChain.from_llm(
    llm=llm,
    graph=graph,
    cypher_prompt=directed_prompt,
    top_k=100,
    allow_dangerous_requests=True,
    verbose=verbose,
)


@tool
def graph_tool(query: str) -> str:
    """在知识图谱中执行 Cypher 问答，回答税收法规的有关问题。"""
    return graph_chain.invoke({"schema": cypher_schema, "query": query, "entities": []})["result"]


# 3 个检索工具 + 绑定到 llm（router 节点用 function-calling 动态选工具）
tools = [document_tool, item_tool, graph_tool]
llm = llm.bind_tools(tools)

# CypherQueryCorrector：根据 schema 在本地纠正关系方向（书稿用法，锁 tax_regulation 关系）
corrector_schema = []
for el in _structured_schema.get("relationships", []):
    if "TAX" in el["start"] and "TAX" in el["end"]:
        corrector_schema.append(Schema(el["start"], el["type"], el["end"]))
cypher_query_corrector = CypherQueryCorrector(corrector_schema)
