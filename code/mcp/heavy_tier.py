#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""heavy_tier.py — 重档 GraphRAG Adapter（V3 自定义 agent + 契约 + 入口）。

与参考实现 kg_regulation 的差异：税收域只有 2 个向量工具（document_tool 文件级 +
item_tool 条款级），溯源格式 DataReference 为 {documents, items}（无分录/科目）。
workflow 结构（14 节点 StateGraph）、无状态不变量与契约六件与参考实现一致。
"""
import json
import re
import time
import uuid
from typing import Literal, Optional, Annotated, Sequence, TypedDict, List

from pydantic import BaseModel, Field, ValidationError
from neo4j.exceptions import CypherSyntaxError
from langchain_core.prompts import PromptTemplate, ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, ToolMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from config import (
    RECURSION_LIMIT, OUTPUT_RETRIEVED_CONTEXTS,
    item_index_name, document_index_name,
    item_retrieval_query, document_retrieval_query,
)
from core import (
    llm, llm2, graph, schema, cypher_schema, _structured_schema,
    document_tool, item_tool, graph_tool, directed_prompt,
    tools, cypher_query_corrector, verbose, ThinkingMode,
)
from light_tier import _vector_search_materials
from cost import _cost_block, _sum_llm_tokens

class AgentState(TypedDict):
    messages: Annotated[Sequence[BaseMessage], add_messages]
    question: str
    sub_questions: list
    current_sub: str
    sub_answers: list
    intermediate_results: dict
    retrieved_contexts: list
    route_decision: str
    tool_arguments: dict
    tool_call_id: str
    grade_decision: str
    tried_tools: list
    current_answer: str
    final_answer: str


decompose_system_prompt = """
请将以下用户提出的问题，依据可用的检索工具和知识图谱的 Schema，拆解为一个有序的子问题列表，以便更有效地回答税收法规相关的问题。
可用的检索工具包括：
1. 向量检索工具：
   - item_tool：检索税收法规条款原文（按条文内容找相关条款），返回条款+所属整份文件全文+关联解读/指引/关联文件列表。
   - document_tool：检索税收法规文件（按文件名/主题找相关法规文件），返回文件全文+关联解读/指引/关联文件列表。
2. 知识图谱检索工具：
   - graph_tool：根据自然语言的描述生成 Cypher 查询语句，并执行查询以从知识图谱中检索相关内容。
知识图谱数据库的 Schema（注意关系是有向的，箭头方向不可颠倒）如下：
{schema}
Schema 的结构为：
1) 税收法规根：对应节点标签为 __TAX_REGULATION__（虚拟根，整图唯一）。
2) 法规文件：对应节点标签为 __TAX_DOCUMENT__，属性 document_id/title/source(来源)/region(行政区域)/level(层级)/channel_name/structure_type。
3) 条款：对应节点标签为 __TAX_ITEM__（统一标签，不区分章/节/条/款/项），属性 clause_id/seq/depth/document_id/content，
   层级靠 BELONGSTO 边（子→父）+depth 属性表达。
4) 解读：对应节点标签为 __TAX_INTERPRETATION__，属性 interpretation_id/title/content/source/region/level（随源文件）。
5) 指引：对应节点标签为 __TAX_GUIDANCE__，属性 guidance_id/title/content。
注意事项：
- 所有节点带 domain='tax_regulation'，同库混有无关子图，查税必须锁 domain 或从根 __TAX_REGULATION__ 出发。
- 条款是统一 ITEM 标签，靠 depth 区分层级，别按「章/节/条/款」分标签。
- 地方文件有适用范围：region(行政区域)/level(层级) 标注——某市文件只适用该市、某省文件只适用该省、全国文件全国适用。回答地方税收问题要匹配提问对象地域，别把 A 市的规则套到 B 市。
拆解要求：
- 每个子问题应尽可能聚焦于一个具体的查询目标，便于使用上述检索工具进行检索。
- 子问题之间应有逻辑顺序，后续子问题可以引用前置子问题的结果。
- 避免生成与原始问题无直接关系的子问题。
- 不要生成太多的子问题，数量要尽量少，以减少用户等待的时间。
- 如果无法拆解出适合使用上述检索工具回答的子问题，请直接返回原始问题。
输出要求：
- 请仅返回子问题列表，不要包含任何额外信息。
- 不要调用任何工具或函数。
- 不要回答问题。
- 输出格式为 JSON 数组。
用户的问题：
{full_q}
"""


def decompose_node(state: AgentState) -> dict:
    full_q = state["question"]
    prompt_template = PromptTemplate(
        template=decompose_system_prompt,
        input_variables=["schema", "full_q"],
    )
    prompt = prompt_template.format(schema=schema, full_q=full_q)
    messages = state["messages"] + [HumanMessage(content=prompt)]
    response = llm.invoke(messages)
    try:
        resp = response.content.replace("```json", "").replace("```", "")
        subs = json.loads(resp)
    except Exception:
        subs = [s.strip() for s in full_q.replace("？", "?").split("?") if s.strip()]
    if not subs:
        subs = [full_q]
    return {
        "sub_questions": subs,
        "current_sub": subs[0],
        "messages": state["messages"] + [AIMessage(content=response.content)],
    }


router_system_prompt = """
请根据用户的问题选择合适的检索工具，以回答税收法规相关问题。
您可以使用以下检索工具：
1. 向量检索工具：
   - item_tool：检索税收法规条款原文（按条文内容找相关条款）。
   - document_tool：检索税收法规文件（按文件名/主题找相关法规文件）。
2. 知识图谱检索工具：
   - graph_tool：根据自然语言的描述生成 Cypher 查询语句，并执行查询以从知识图谱中检索相关内容。
知识图谱的 Schema（注意关系是有向的，箭头方向不可颠倒）如下：
{schema}
Schema 结构说明：
1) 税收法规根：节点标签为 __TAX_REGULATION__。
2) 法规文件：节点标签为 __TAX_DOCUMENT__。
3) 条款：节点标签为 __TAX_ITEM__（统一标签，层级靠 BELONGSTO+depth）。
4) 解读：节点标签为 __TAX_INTERPRETATION__。
5) 指引：节点标签为 __TAX_GUIDANCE__。
工具选择规则：
1. 条文原文/内容检索（如「某条怎么规定」）优先使用 item_tool。
2. 文件/主题检索（如「有哪些增值税文件」）使用 document_tool。
3. 数量统计、对象列举、多跳图查询优先使用 graph_tool，因为 graph_tool 会统计所有符合条件的对象，而向量检索工具只返回前 K 个。
4. 如果当前问题已尝试过 item_tool 未果，则使用 document_tool（反之亦然）。
5. 如果所有向量检索工具的结果均不相关，且知识图谱检索工具也不适用，请返回 “direct”。
6. 如果无需检索工具即可回答问题，或上下文已有足够信息，请返回 “direct”。
其他说明：
- 每次只能选择一个检索工具。
- 对于 graph_tool，无需生成 Cypher 查询语句，也无需回答问题，graph_tool 会自动处理。
- 你要根据上下文正确的给出工具调用的参数值，尤其是要将指代性质的实体参数替换为具体的实体值。
已尝试过的检索工具：
{tried_tools}
用户的问题：
{sub_q}
"""


def router_node_llm(state: AgentState) -> dict:
    sub_q = state["current_sub"]
    tried_tools = state["tried_tools"]
    prompt_template = PromptTemplate(
        input_variables=["schema", "sub_q", "tried_tools"],
        template=router_system_prompt,
    )
    prompt = prompt_template.format(schema=schema, sub_q=sub_q, tried_tools=tried_tools)
    state["messages"].append(HumanMessage(content=prompt))
    messages = state["messages"]
    response = llm.invoke(messages)
    if response.tool_calls:
        decision = response.tool_calls[0]["name"]
        arguments = response.tool_calls[0]["args"]
        tool_call_id = response.tool_calls[0]["id"]
    else:
        decision = "direct"
        arguments = None
        tool_call_id = None
    return {
        "route_decision": decision,
        "tool_arguments": arguments,
        "tool_call_id": tool_call_id,
        "messages": state["messages"] + [response],
    }


def vector_tool_node(state: AgentState) -> dict:
    decision = state["route_decision"]
    arguments = state.get("tool_arguments", {})
    tool_call_id = state["tool_call_id"]
    question = state["current_sub"]
    query_str = arguments.get("query", question)
    m = None
    if decision == "item_tool":
        result = item_tool.invoke(arguments)
        if OUTPUT_RETRIEVED_CONTEXTS:
            m = _vector_search_materials(item_index_name, item_retrieval_query, query_str)
    elif decision == "document_tool":
        result = document_tool.invoke(arguments)
        if OUTPUT_RETRIEVED_CONTEXTS:
            m = _vector_search_materials(document_index_name, document_retrieval_query, query_str)
    else:
        result = ""
    if state["intermediate_results"].get(question):
        state["intermediate_results"][question] = (
            state["intermediate_results"][question] + "\n\n" + decision + ":\n\n" + result
        )
    else:
        state["intermediate_results"][question] = decision + ":\n\n" + result
    ret = {
        "intermediate_results": state["intermediate_results"],
        "messages": state["messages"] + [ToolMessage(content=f"{decision} 返回：{result}", tool_call_id=tool_call_id)],
    }
    if OUTPUT_RETRIEVED_CONTEXTS:
        # retrieved_contexts：与轻档同构（items 命中条款在前、documents 全文在后），
        # 避免 langchain 字符串的 documents-first 序列化让截断误伤命中条款。
        ctx = None
        if isinstance(m, dict):
            ctx = json.dumps(
                {"items": m.get("items", []), "documents": m.get("documents", [])},
                ensure_ascii=False,
            )
        ret["retrieved_contexts"] = state.get("retrieved_contexts", []) + [f"{decision}:\n{ctx}" if ctx else f"{decision}:\n{result}"]
    return ret


grade_system_prompt = """
请判断以下检索到的资料是否与用户的问题高度相关。
如果高度相关，请返回“relevant”；否则返回“irrelevant”。
你只需要返回判断即可，不需要解释判断的理由，也不需要返回其它额外的信息。
用户的问题：
{question}
检索到的资料：
{retrieved_context}
"""


def grade_relevance(state: AgentState) -> dict:
    question = state["current_sub"]
    retrieved_context = state["intermediate_results"].get(question, "")
    prompt_template = PromptTemplate(
        input_variables=["question", "retrieved_context"],
        template=grade_system_prompt,
    )
    prompt = prompt_template.format(question=question, retrieved_context=retrieved_context)
    messages = state["messages"] + [HumanMessage(content=prompt)]
    response = llm.invoke(messages)
    resp = response.content.strip().lower()
    grade = "relevant" if "relevant" in resp else "irrelevant"
    state["intermediate_results"][question + "_grade"] = grade
    state["grade_decision"] = grade
    state["messages"].append(AIMessage(content=f"相关性判断：{grade}"))
    return {
        "intermediate_results": state["intermediate_results"],
        "grade_decision": state["grade_decision"],
        "messages": state["messages"],
    }


DataReference_Example = """
---------------------------
数据引用：
{'DataReference':{
    'documents':[{'document':{'document_id':969, 'title':'国家税务总局关于加强税种征管促进堵漏增收的若干意见', 'effect_level':'全文有效', 'publish_date':'2024-01-01'}}],
    'items':[{'item':{'clause_id':113815, 'seq':'第四十六条'},
              'document':{'document_id':4774, 'title':'中华人民共和国增值税暂行条例实施细则', 'effect_level':'全文有效', 'publish_date':'2008-12-18'}}
            ]}
    }
}
"""

generate_system_prompt = """
根据以下检索到的资料，回答用户的问题：
检索到的资料：
{retrieved_context}
用户的问题：
{question}
输出要求：
-不要输出Markdown格式，包括在行内的局部文字，如名称、引用等，也不要使用Markdown类型的输出风格，输出纯文本格式即可。
-如果有引用文件 document 或条款 item 的数据，请在回复的末尾，按照给定的JSON格式输出回复所引用的数据，以便溯源查验。
 1.文件的引用输出文件的document_id、title、region(行政区域)、level(层级)、effect_level(效力状态)和publish_date(发布日期)，不要输出全文，如果没有引用就不输出该部分。
 2.条款的引用输出条款的clause_id和seq，以及它所属文件document的document_id和title，不要输出条款的content全文，如果没有引用条款就不输出该部分。
 3.文件、条款的引用要输出到不同的行上，以便于阅读，但同一个文件、条款的引用，其属性都输出在同一行上，像示例那样，不要分行输出其数据引用的属性，以便于阅读和处理。
 4.如果本次答复没有引用文件document或条款item的数据，就不要输出数据引用的段落。
 5.数据引用输出格式如下：
  {DataReference_Example}
"""


def generate_answer(state: AgentState) -> dict:
    question = state["current_sub"]
    retrieved_context = state["intermediate_results"].get(question, "")
    prompt_template = PromptTemplate(
        input_variables=["question", "retrieved_context", "DataReference_Example"],
        template=generate_system_prompt,
    )
    prompt = prompt_template.format(
        question=question, retrieved_context=retrieved_context, DataReference_Example=DataReference_Example
    )
    messages = state["messages"] + [HumanMessage(content=prompt)]
    response = llm.invoke(messages)
    answer = response.content.strip()
    state["intermediate_results"][question + "_generated"] = answer
    state["current_answer"] = answer
    state["sub_answers"].append(answer)
    state["tried_tools"] = []
    return {
        "intermediate_results": state["intermediate_results"],
        "current_answer": state["current_answer"],
        "sub_answers": state["sub_answers"],
        "tried_tools": state["tried_tools"],
        "messages": state["messages"] + [AIMessage(content=answer)],
    }


extract_entities_system_prompt = """
你是一个用于图数据库 Cypher 查询生成系统中的实体抽取助手。
请从用户问题中识别所有与下列图数据库标签相关的实体，并将其映射为具体的实体标签与属性。
图数据库的 Schema 映射如下：
{schema}
Schema的结构是
1.税收法规根：对应节点标签为__TAX_REGULATION__。
2.法规文件：对应节点标签为__TAX_DOCUMENT__，属性 document_id/title/source(来源)/region(行政区域)/level(层级)/channel_name/structure_type。
3.条款：对应节点标签为__TAX_ITEM__，属性 clause_id/seq/depth/document_id/content。
4.解读：对应节点标签为__TAX_INTERPRETATION__，属性 interpretation_id/title/content/source/region/level（随源文件）。
5.指引：对应节点标签为__TAX_GUIDANCE__。
请按照这个说明来匹配用户问题中的实体、属性与Schema中的标签与属性。
注意事项：
- 所有节点带 domain='tax_regulation'，查税必须锁 domain 或从根 __TAX_REGULATION__ 出发。
- 条款是统一 ITEM 标签，靠 depth 区分层级，别按「章/节/条/款」分标签。
提取实体属性的例子：
用户的问题：
统计《中华人民共和国增值税暂行条例》一共有多少条。
提取结果与输出格式：
```json
{{
  "entities": [
    {{
      "label": "__TAX_DOCUMENT__",
      "property": "title",
      "value": "中华人民共和国增值税暂行条例"
    }}
  ]
}}
"""
extract_entities_user_prompt = """
用户的问题:
{question}
提取的实体与属性：
"""
extract_entities_prompt = ChatPromptTemplate.from_messages(
    [
        ("system", extract_entities_system_prompt),
        ("human", extract_entities_user_prompt),
    ]
)


def extract_entities(state: AgentState) -> dict:
    question = state["current_sub"]
    newquestion = state["tool_arguments"].get("query", "")
    tool_call_id = state["tool_call_id"]
    extract_entities_chain = extract_entities_prompt | llm2 | StrOutputParser()
    entities = extract_entities_chain.invoke({"schema": schema, "question": newquestion})
    if "```json" not in entities:
        entities = "```json\n{\"entities\":[]}\n```"
    state["intermediate_results"][question] = entities
    return {
        "intermediate_results": state["intermediate_results"],
        "messages": state["messages"] + [ToolMessage(content=entities, tool_call_id=tool_call_id)],
    }


def generate_cypher(state: AgentState) -> dict:
    question = state["current_sub"]
    newquestion = state["tool_arguments"].get("query", "")
    entities = state["intermediate_results"][question]
    text2cypher_chain = directed_prompt | llm2 | StrOutputParser()
    generated_cypher = text2cypher_chain.invoke(
        {"schema": cypher_schema, "query": newquestion, "entities": entities}
    )
    state["intermediate_results"][question] = generated_cypher
    return {
        "intermediate_results": state["intermediate_results"],
        "messages": state["messages"] + [AIMessage(content=generated_cypher)],
    }


validate_cypher_system = """
您是Cypher专家，正在审阅初级开发人员编写的Cypher语句。
"""
validate_cypher_user = """
您必须检查以下内容：
*Cypher语句中是否存在语法错误？
*Cypher语句中是否有任何缺失或未定义的变量？
*图Schema中是否缺少任何Cypher语句中引用的节点标签？
*图Schema中是否缺少任何Cypher语句中引用的关系类型？
*是否有任何属性未包含在图Schema中？
*Cypher语句是否包含足够的信息来回答这个问题？
好的错误提示例子：
*标签(:Foo)不存在，你是说(:Bar)吗？
*标签Foo的属性bar不存在，你是说baz吗？
*关系FOO不存在，你是说FOO_BAR吗？
图Schema：
{schema}
问题是：
{question}
Cypher语句:
{cypher}
输出要求：
-请严格按照以下JSON Schema输出结果：
{schema_json}
-请仅按结构化输出的要求返回JSON格式的Cypher检查数据。
-不要输出思考的过程或任何信息。
-不要输出任何其它额外的信息。
-不要调用任何工具。
-不要输出markdown格式说明信息"```json   ```"来包裹输出的信息。
"""
validate_cypher_prompt = ChatPromptTemplate.from_messages(
    [
        ("system", validate_cypher_system),
        ("human", validate_cypher_user),
    ]
)


class Property(BaseModel):
    node_label: str = Field(description="The label of the node to which this property belongs.")
    property_key: str = Field(description="The key of the property being filtered.")
    property_value: str = Field(description="The value that the property is being matched against.")


class ValidateCypherOutput(BaseModel):
    errors: Optional[List[str]] = Field(description="A list of syntax or semantical errors.")
    filters: Optional[List[Property]] = Field(description="A list of property-based filters applied.")


def strip_json_fences(text: str) -> str:
    if not isinstance(text, str):
        return text
    cleaned = re.sub(r"^```(?:json)?\s*", "", text.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def parse_with_schema_safe(raw_text: str, schema_cls: type[BaseModel]):
    try:
        data = json.loads(strip_json_fences(raw_text))
        return schema_cls.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as e:
        return schema_cls(errors=[f"LLM输出无法解析: {str(e)}"])


def validate_cypher(state: AgentState) -> dict:
    question = state["current_sub"]
    newquestion = state["tool_arguments"].get("query", "")
    generated_cypher = state["intermediate_results"][question]
    errors = []
    try:
        graph.query(f"EXPLAIN {generated_cypher}")
    except CypherSyntaxError as e:
        errors.append(e.message)
    corrected_cypher = cypher_query_corrector(generated_cypher)
    if not corrected_cypher:
        errors.append("The generated Cypher statement doesn't fit the graph schema")
    if corrected_cypher and corrected_cypher != generated_cypher:
        generated_cypher = corrected_cypher
    validate_cypher_chain = validate_cypher_prompt | llm2 | StrOutputParser() | (
        lambda text: parse_with_schema_safe(text, ValidateCypherOutput)
    )
    llm_output = validate_cypher_chain.invoke(
        {
            "question": newquestion,
            "schema": schema,
            "cypher": generated_cypher,
            "schema_json": ValidateCypherOutput.model_json_schema(),
        }
    )
    if llm_output.errors:
        errors.extend(llm_output.errors)
    if llm_output.filters:
        for flt in llm_output.filters:
            props = _structured_schema.get("node_props", {}).get(flt.node_label, [])
            prop_type = next((p["type"] for p in props if p["property"] == flt.property_key), None)
            if prop_type != "STRING":
                continue
            mapping = graph.query(
                f"MATCH (n:{flt.node_label}) WHERE toLower(n.`{flt.property_key}`) = toLower($value) RETURN 'yes' LIMIT 1",
                {"value": flt.property_value},
            )
            if not mapping:
                errors.append(
                    f"Missing value mapping for {flt.node_label} on property {flt.property_key} with value {flt.property_value}"
                )
    next_action = "correct_cypher" if errors else "execute_cypher"
    state["intermediate_results"][question] = generated_cypher
    return {
        "route_decision": next_action,
        "intermediate_results": state["intermediate_results"],
        "current_answer": errors,
        "messages": state["messages"] + [AIMessage(content="Errors:\n" + json.dumps(errors, ensure_ascii=False))],
    }


correct_cypher_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """
你是一位Cypher专家，正在审阅一位初级开发人员写的Cypher语句。
您需要根据提供的错误信息更正Cypher语句。
只输出Cypher语句，不要输出任何其它的内容，也不要用任何东西来包装回复。
            """,
        ),
        (
            "human",
            """
检查是否存在无效的语法或语义，并返回正确的Cypher语句。
Schema:
{schema}
注意：在您的回复中不要包含任何解释或道歉。
不要用任何反引号或其他任何东西来包装回复。
仅回复Cypher语句！
除了构造Cypher语句外，不要回答任何问题。
用户的问题：
{question}
Cypher语句：
{cypher}
错误信息：
{errors}
改正后的Cypher语句：
""",
        ),
    ]
)


def correct_cypher(state: AgentState) -> dict:
    question = state["current_sub"]
    newquestion = state["tool_arguments"].get("query", "")
    errors = state.get("current_answer")
    generated_cypher = state["intermediate_results"][question]
    correct_cypher_chain = correct_cypher_prompt | llm2 | StrOutputParser()
    corrected_cypher = correct_cypher_chain.invoke(
        {"question": newquestion, "errors": errors, "cypher": generated_cypher, "schema": schema}
    )
    state["intermediate_results"][question] = corrected_cypher
    return {
        "route_decision": "validate_cypher",
        "intermediate_results": state["intermediate_results"],
        "messages": state["messages"] + [AIMessage(content=corrected_cypher)],
    }


no_results = "在知识图谱中没有发现与问题相关的信息。"


def execute_cypher(state: AgentState) -> dict:
    question = state["current_sub"]
    generated_cypher = state["intermediate_results"][question]
    records = graph.query(generated_cypher)
    results = json.dumps(records, ensure_ascii=False) if records else no_results
    state["intermediate_results"][question] = results
    ret = {
        "route_decision": "generate_cypher_answer",
        "intermediate_results": state["intermediate_results"],
        "messages": state["messages"] + [AIMessage(content=results)],
    }
    if OUTPUT_RETRIEVED_CONTEXTS:
        # 累积图检索结果（Cypher 执行结果，供契约输出 retrieved_contexts）
        ret["retrieved_contexts"] = state.get("retrieved_contexts", []) + [results]
    return ret


generate_cypher_prompt = ChatPromptTemplate.from_messages(
    [
        ("system", "你是个有用的助手。"),
        (
            "human",
            """使用从知识图谱检索到的以下结果提供对用户问题简洁、明确的回答。
像直接回答问题一样回答。
知识图谱检索结果：
{results}
用户问题：
{question}
""",
        ),
    ]
)


def generate_cypher_answer(state: AgentState) -> dict:
    question = state["current_sub"]
    newquestion = state["tool_arguments"].get("query", "")
    results = state["intermediate_results"][question]
    generate_cypher_chain = generate_cypher_prompt | llm2 | StrOutputParser()
    answer = generate_cypher_chain.invoke({"question": newquestion, "results": results})
    state["intermediate_results"][question] = answer
    state["sub_answers"].append(answer)
    state["current_answer"] = answer
    state["tried_tools"] = []
    return {
        "intermediate_results": state["intermediate_results"],
        "sub_answers": state["sub_answers"],
        "current_answer": state["current_answer"],
        "tried_tools": state["tried_tools"],
        "messages": state["messages"] + [AIMessage(content=answer)],
    }


def direct_answer(state: AgentState) -> dict:
    question = state["current_sub"]
    prompt = HumanMessage(content=f"直接回答以下子问题：\n{question}")
    response = llm.invoke(state["messages"] + [prompt])
    answer = response.content.strip()
    state["intermediate_results"][question] = answer
    state["sub_answers"].append(answer)
    state["current_answer"] = answer
    state["tried_tools"] = []
    return {
        "intermediate_results": state["intermediate_results"],
        "sub_answers": state["sub_answers"],
        "current_answer": state["current_answer"],
        "tried_tools": state["tried_tools"],
        "messages": state["messages"] + [AIMessage(content=answer)],
    }


def loop_check(state: AgentState) -> dict:
    subs = state["sub_questions"]
    answers = state["sub_answers"]
    idx = len(answers)
    if idx < len(subs):
        next_sub = subs[idx]
        return {
            "current_sub": next_sub,
            "route_decision": "",
            "grade_decision": "",
            "messages": state["messages"],
        }
    return {}


summarize_system_prompt = f"""
输出要求：
-不要输出Markdown格式，包括在行内的局部文字，如名称、引用等，也不要使用Markdown类型的输出风格，输出纯文本格式即可。
-按需要分行与分段，以方便阅读。
-如果有引用文件 document 或条款 item 的数据，请在回复的末尾，按照给定的JSON格式输出回复所引用的数据，以便溯源查验。
 1.文件的引用输出文件的document_id、title、region(行政区域)、level(层级)、effect_level(效力状态)和publish_date(发布日期)，不要输出全文，如果没有引用就不输出该部分。
 2.条款的引用输出条款的clause_id和seq，以及它所属文件document的document_id和title，不要输出条款的content全文，如果没有引用条款就不输出该部分。
 3.文件、条款的引用要输出到不同的行上，以便于阅读，但同一个文件、条款的引用，其属性都输出在同一行上，像示例那样，不要分行输出其数据引用的属性，以便于阅读和处理。
 4.如果本次答复没有引用文件document或条款item的数据，就不要输出数据引用的段落。
 5.数据引用输出格式如下：
  {DataReference_Example}
"""


def summarize(state: AgentState) -> dict:
    summary_prompt = "请根据以下子问题和回答，汇总成一个对用户原始问题的完整回答：\n\n"
    for q, a in zip(state["sub_questions"], state["sub_answers"]):
        summary_prompt += f"子问题：{q}\n回答：{a}\n\n"
    summary_prompt += "用户的原始问题：\n" + state["question"] + "\n\n"
    summary_prompt += summarize_system_prompt
    response = llm.invoke(state["messages"] + [HumanMessage(content=summary_prompt)])
    final_ans = response.content.strip()
    state["final_answer"] = final_ans
    return {
        "final_answer": state["final_answer"],
        "messages": state["messages"] + [AIMessage(content=final_ans)],
    }


workflow = StateGraph(AgentState)
workflow.add_node("decompose", decompose_node)
workflow.add_node("router", router_node_llm)
workflow.add_node("vector_tool", vector_tool_node)
workflow.add_node("grade", grade_relevance)
workflow.add_node("generate", generate_answer)
workflow.add_node("extract_entities", extract_entities)
workflow.add_node("generate_cypher", generate_cypher)
workflow.add_node("validate_cypher", validate_cypher)
workflow.add_node("correct_cypher", correct_cypher)
workflow.add_node("execute_cypher", execute_cypher)
workflow.add_node("generate_cypher_answer", generate_cypher_answer)
workflow.add_node("direct_answer", direct_answer)
workflow.add_node("loop_check", loop_check)
workflow.add_node("summarize", summarize)

workflow.add_edge(START, "decompose")
workflow.add_edge("decompose", "router")


def router_condition(state: AgentState) -> Literal["vector_tool", "extract_entities", "direct_answer"]:
    decision = state.get("route_decision", "")
    state["tried_tools"].append(decision)
    if decision in ["item_tool", "document_tool"]:
        return "vector_tool"
    elif decision == "graph_tool":
        return "extract_entities"
    else:
        return "direct_answer"


workflow.add_conditional_edges("router", router_condition)
workflow.add_edge("vector_tool", "grade")


def grade_condition(state: AgentState) -> Literal["generate", "router"]:
    grade = state.get("grade_decision", "")
    if grade == "relevant":
        return "generate"
    else:
        return "router"


workflow.add_conditional_edges("grade", grade_condition)
workflow.add_edge("generate", "loop_check")
workflow.add_edge("extract_entities", "generate_cypher")
workflow.add_edge("generate_cypher", "validate_cypher")


def cypher_condition(state: AgentState) -> Literal["correct_cypher", "execute_cypher"]:
    next_action = state.get("route_decision")
    return next_action if next_action else "correct_cypher"


workflow.add_conditional_edges("validate_cypher", cypher_condition)
workflow.add_edge("correct_cypher", "validate_cypher")
workflow.add_edge("execute_cypher", "generate_cypher_answer")
workflow.add_edge("generate_cypher_answer", "loop_check")
workflow.add_edge("direct_answer", "loop_check")


def loop_condition(state: AgentState) -> Literal["router", "summarize"]:
    return "router" if len(state["sub_answers"]) < len(state["sub_questions"]) else "summarize"


workflow.add_conditional_edges("loop_check", loop_condition)
workflow.add_edge("summarize", END)

# V1（快捷模式）系统提示词
system_prompt = f"""
你是一个能够回答税收法规相关问题的有用助手。
## 背景知识
税收法规知识图谱具有以下结构：
1. 法规文件（__TAX_DOCUMENT__）：属性 document_id/title/source(来源)/region(行政区域)/level(层级)/channel_name/structure_type。
2. 条款（__TAX_ITEM__）：统一标签，不区分章/节/条/款/项，属性 clause_id/seq/depth/document_id/content，层级靠 BELONGSTO+depth。
3. 解读（__TAX_INTERPRETATION__）：属性 interpretation_id/title/content/source/region/level（随源文件）。
4. 指引（__TAX_GUIDANCE__）：属性 guidance_id/title/content。
注意：
- 所有节点带 domain='tax_regulation'，同库混有无关子图，查税必须锁 domain 或从根 __TAX_REGULATION__ 出发。
- 条款是统一 ITEM 标签，靠 depth 区分层级，别按「章/节/条/款」分标签。
- 内层条款的 document_id 属性直接给所属文件 id。
## 可用检索工具
你可以使用以下 3 个检索工具来获取相关信息：
1. 条款检索工具 `item_tool`：检索税收法规条款原文，返回条款+所属整份文件全文+关联解读/指引/关联文件列表。
2. 文件检索工具 `document_tool`：检索税收法规文件（按文件名/主题），返回文件全文+关联解读/指引/关联文件列表。
3. 知识图谱检索工具 `graph_tool`：根据自然语言描述生成 Cypher 查询语句并执行，从知识图谱中检索相关内容。
## 使用策略
- 条文原文/内容检索优先使用 `item_tool`；文件/主题检索使用 `document_tool`。
- 数量统计、对象列举、多跳图查询优先使用 `graph_tool`，因为 `graph_tool` 会统计所有符合条件的对象，而向量检索工具只返回前 K 个。
- 若某个检索工具提供的信息不足以回答问题，可继续调用其他工具进一步检索相关资料。
- 所有工具可根据需要灵活组合、迭代使用，直到能够回答问题或确认无法回答为止。
## 回答要求
- 仅根据检索到的材料提供答案，若材料不足以回答问题，应明确表示“我不知道”，不得编造答案。
- 输出应为纯文本格式，避免使用 Markdown 格式，包括行内的局部文字、名称、引用等。
- 根据需要进行分段和换行，以提高可读性。
- 若引用了文件或条款的数据，请在回复末尾按照以下 JSON 格式输出所引用的数据，以便溯源查验：
  - 文件的引用：输出文件的 document_id、title、region（行政区域）、level（层级）、effect_level（效力状态）和 publish_date（发布日期），不要输出全文。如果没有引用就不输出该部分。
  - 条款的引用：输出条款的 clause_id 和 seq，以及其所属文件的 document_id 和 title，不要输出条款的 content 全文。
    如果没有引用就不输出该部分。
  - 引用数据应分别列出文件、条款的引用，每个引用的属性应在同一行上输出，避免分行，以便于阅读和处理。
  - 若本次答复未引用任何文件或条款的数据，则无需输出数据引用段落。
数据引用输出格式示例：
{DataReference_Example}
"""
# ----------------------------------------------------------------------------
# 契约六件：taxregulation_ask
# ----------------------------------------------------------------------------
def _make_fast_agent():
    """V1 快捷模式（ReAct agent + 3 工具，graph_tool/graph_chain/tools/llm 均为模块级）。

    memory 每调新建（见 taxregulation_ask 的无状态不变量），不得提升为模块级/按 session 缓存。
    """
    memory = MemorySaver()
    return create_react_agent(
        model=llm,  # 已在模块级 bind_tools(tools)
        tools=tools,
        prompt=system_prompt,
        checkpointer=memory,
    )


def _deep_initial_state(query):
    return {
        "messages": [HumanMessage(content=query)],
        "question": query,
        "sub_questions": [],
        "current_sub": "",
        "sub_answers": [],
        "intermediate_results": {},
        "retrieved_contexts": [],
        "route_decision": "",
        "tool_arguments": {},
        "tool_call_id": "",
        "grade_decision": "",
        "tried_tools": [],
        "current_answer": "",
        "final_answer": "",
    }


def _derive_contract(query, mode, final_state, elapsed):
    """从 LangGraph 终态反推契约六件。"""
    messages = final_state.get("messages", [])
    intermediate = final_state.get("intermediate_results", {})

    # answer
    if mode == "deep":
        answer = final_state.get("final_answer", "") or (messages[-1].content if messages else "")
    else:
        answer = messages[-1].content if messages else ""

    # 检索态：命中节点 + 工具
    _TOOL_NAMES = ("item_tool", "document_tool", "graph_tool")

    def _tool_name_of(m):
        # fast 模式（V1 ReAct）：ToolMessage.name 直接是工具名（content 是检索原文，首词非工具名）
        # deep 模式（V3）：vector_tool 的 ToolMessage 未传 name（None），content 形如 "item_tool 返回：..."
        name = getattr(m, "name", None) or ""
        if name in _TOOL_NAMES:
            return name
        first = (m.content or "").split(" ")[0]
        return first if first in _TOOL_NAMES else None

    tools_used = []
    for m in messages:
        if isinstance(m, ToolMessage):
            t = _tool_name_of(m)
            if t and t not in tools_used:
                tools_used.append(t)
    # 从 answer 里解析 DataReference 里的 document_id / clause_id
    node_ids = []
    for m in re.finditer(r"'(?:document_id|clause_id)':\s*(\d+)", answer):
        node_ids.append(m.group(1))
    # 图检索路径：从 messages 里找生成的 Cypher
    cypher_used = None
    for m in messages:
        if isinstance(m, AIMessage) and m.content and m.content.strip().upper().startswith("MATCH"):
            cypher_used = m.content.strip()
            break
    if cypher_used and "graph_tool" not in tools_used:
        tools_used.append("graph_tool")

    retrieval_state = {
        "tools_used": tools_used,
        "node_ids": node_ids,
        "cypher": cypher_used,
    }

    # in_domain：向量检索命中、图检索执行、或答案带溯源，均视为域内
    in_domain = bool(tools_used) or ("DataReference" in answer) or (cypher_used is not None)

    # confidence：启发式
    sub_n = len(final_state.get("sub_questions", []))
    sub_a = len(final_state.get("sub_answers", []))
    conf = 1.0
    if mode == "deep" and sub_n > 0:
        conf *= min(1.0, sub_a / sub_n)
    if "没有发现与问题相关的信息" in answer or "我不知道" in answer:
        conf = min(conf, 0.3)
    elif not in_domain:
        conf = min(conf, 0.5)

    # call_trace：从 messages 反推各节点摘要
    trace = []
    for m in messages:
        if isinstance(m, AIMessage):
            c = (m.content or "").strip()
            if not c:
                continue
            if c.startswith("[") or "sub_questions" in c or (mode == "deep" and len(trace) == 0):
                node = "decompose"
            elif c.startswith("相关性判断"):
                node = "grade"
            elif c.upper().startswith("MATCH") or c.upper().startswith("EXPLAIN"):
                node = "cypher"
            elif c.startswith("Errors:"):
                node = "validate_cypher"
            else:
                node = "answer"
            trace.append({"node": node, "summary": c[:200]})
        elif isinstance(m, ToolMessage):
            trace.append({"node": "retrieve", "summary": (m.content or "")[:200]})

    # cost：LLM 调用次数 = AIMessage 数（decompose/grade/answer/cypher 等各一轮），
    # 工具调用次数 = ToolMessage 数（每次向量检索 / Cypher 执行），token 从 usage_metadata 累加。
    llm_calls = sum(1 for m in messages if isinstance(m, AIMessage))
    tool_calls = sum(1 for m in messages if isinstance(m, ToolMessage))
    token_usage = _sum_llm_tokens(messages)

    contract = {
        "answer": answer,
        "in_domain": in_domain,
        "confidence": round(conf, 3),
        "retrieval_state": retrieval_state,
        # 检索材料（向量富信封 + Cypher 结果），对称于轻档 materials，供 ragas 检索评估；
        # 仅 OUTPUT_RETRIEVED_CONTEXTS 时输出，生产置 False 回退原契约。
        "retrieved_contexts": final_state.get("retrieved_contexts", []),
        "latency_hint": mode,
        "call_trace": trace,
        "cost": _cost_block(elapsed, llm_calls, tool_calls, token_usage),
    }
    if not OUTPUT_RETRIEVED_CONTEXTS:
        contract.pop("retrieved_contexts", None)
    return contract


def taxregulation_ask(question: str, mode: str = "deep") -> dict:
    """
    对外唯一入口。mode: "deep"（V3 深度思考）| "fast"（V1 快捷）。
    无跨轮状态：每次调用新建 memory + config，问完即弃。

    ⚠️ 无状态不变量（生产常驻形态必须保持，禁止当作可优化点改掉）：
    昂贵资源（llm/llm2/graph/两个向量检索器/workflow 定义）是模块级、只加载一次；
    有状态的 MemorySaver + thread_id + 编译实例必须「每调新建」，不得提升为模块级共享，
    也不得按 session id 缓存编译实例——否则同一用户同一 Harness session 的多次调用
    会串起 GraphRAG Agent 的局部对话记忆，破坏 SPEC §6.2「KGAdapter 无状态」。
    """
    t0 = time.time()
    session_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": session_id}, "recursion_limit": RECURSION_LIMIT}

    try:
        if mode == "deep":
            memory = MemorySaver()
            agent = workflow.compile(checkpointer=memory)
            initial_state = _deep_initial_state(question)
            agent.invoke(initial_state, config=config)
            final_state = agent.get_state(config).values
        else:
            agent = _make_fast_agent()
            agent.invoke({"messages": [("user", question)]}, config=config)
            final_state = agent.get_state(config).values
        elapsed = time.time() - t0
        contract = _derive_contract(question, mode, final_state, elapsed)
        contract["latency_hint"] = mode
        contract["elapsed_sec"] = round(elapsed, 2)
        return contract
    except Exception as e:
        return {
            "answer": f"[taxregulation adapter 执行失败] {repr(e)}",
            "in_domain": False,
            "confidence": 0.0,
            "retrieval_state": {"tools_used": [], "node_ids": [], "cypher": None},
            "latency_hint": mode,
            "call_trace": [{"node": "error", "summary": repr(e)}],
            "elapsed_sec": round(time.time() - t0, 2),
        }
