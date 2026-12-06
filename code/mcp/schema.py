#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""schema.py — 从 KG_SCHEMA（schema.json）渲染文本 + 结构化 schema 的纯函数。"""
import json

from config import KG_SCHEMA

def _render_prop(name, meta):
    """把 schema.json 里单个属性渲染成书稿那行文本（options > min/max > example）。"""
    typ = (meta.get("type") or "").upper()
    if "options" in meta:
        opts = json.dumps(meta["options"], ensure_ascii=False)
        return f"  - `{name}`: {typ} Available options: {opts}"
    if "min" in meta and "max" in meta:
        return f"  - `{name}`: {typ} Min: {meta['min']}, Max: {meta['max']}"
    return f"  - `{name}`: {typ} Example: {meta.get('sample', '')}"


def build_schema():
    """从 KG_SCHEMA（schema.json）加载结构化 schema，渲染成文本 + 结构化 schema。

    不再动态采样 Neo4j：schema.json 是子图唯一权威声明（生成工具产出、冻结），
    避免无关子图元数据混入 + adapter 与 harness 两份 schema 漂移。
    返回 (文本 schema 用于嵌提示词, 结构化 _structured_schema 用于 CypherQueryCorrector/ValidateCypher)。
    """
    with open(KG_SCHEMA, encoding="utf-8") as f:
        s = json.load(f)

    lines = ["Node properties:"]
    node_props = {}
    for lbl, node in s.get("nodes", {}).items():
        lines.append(f"- **{lbl}**")
        props = node.get("properties") or {}
        node_props[lbl] = []
        for name, meta in props.items():
            if not isinstance(meta, dict):
                continue
            lines.append(_render_prop(name, meta))
            node_props[lbl].append({
                "property": name,
                "type": (meta.get("type") or "").upper(),
            })

    lines.append("Relationship properties:")
    lines.append("The relationships:")
    rel_struct = []
    for rtype, rmeta in s.get("relationships", {}).items():
        for pair in rmeta.get("pairs", []):
            start, end = pair["from"], pair["to"]
            lines.append(f"(:{start})-[:{rtype}]->(:{end})")
            rel_struct.append({"start": start, "type": rtype, "end": end})

    structured = {"node_props": node_props, "relationships": rel_struct}
    return "\n".join(lines), structured
