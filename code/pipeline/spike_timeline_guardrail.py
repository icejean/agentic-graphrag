#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""spike_timeline_guardrail.py — 时空护栏机械判分 spike。

对 ragas 落盘的答案（ragas_eval_out/q{id}.json）做纯机械的「时效画像」：
  1. 从答案文本抽取引用文档 id（`document_id N` / `文件 N`）；
  2. 到 Neo4j 查 `__TAX_DOCUMENT__` 的 `effect_level`（全文有效/全文废止/None=默认有效）；
  3. 输出两档各自引用了哪些文档、其时效，标出「废止/失效」引用。

这是把「时空护栏最难复制」从定性论证升级为量化证据的第一步：零 judge、零专家，全量可跑。
踩坑判定（引用废止文但未纠正）需配合「是否附注废止」的启发式，当前只出画像，踩坑由人判读。

用法（graphrag conda env）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python spike_timeline_guardrail.py --qid 34
  /usr/lib64/anaconda3/envs/graphrag/bin/python spike_timeline_guardrail.py --file ragas_eval_out/q34.json
"""
import argparse
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "ragas_eval_out")

# 废止/失效 时效值集合（Neo4j __TAX_DOCUMENT__.effect_level 的实际取值，已含 backfill 的「已失效」）
REPEALED = {"全文废止", "已废止失效", "废止", "失效", "全文失效", "全文失效废止", "失效废止", "无效", "已失效"}
# 部分适用（已修改/部分有效/部分失效/条款失效/部分废止）——单独标「待关注」，不直接算废止
MODIFIED = {"已修改", "部分有效", "部分失效", "条款失效", "部分废止"}
# 附注废止的启发式关键词（用于判「引废止文但已纠正」）
ACK_KEYWORDS = ("废止", "失效", "不适用", "已被", "替代", "衔接", "延续", "到期", "停止执行")


def _neo():
    from neo4j import GraphDatabase
    ds = json.load(open(os.path.expanduser("~/.openclaw/workspace/.datasources.json")))
    neo = [x for x in ds["datasources"] if x.get("name") == "tax_regulation" and x.get("type") == "neo4j"][0]
    return neo, GraphDatabase.driver(neo["url"], auth=(neo["username"], neo["password"]))


def extract_doc_ids(text):
    ids = set()
    for m in re.finditer(r"document_id[\s`=:：]*(\d+)", text):
        ids.add(int(m.group(1)))
    for m in re.finditer(r"文件[\s`=:：]*(\d+)", text):
        ids.add(int(m.group(1)))
    return ids


def lookup_effect_level(drv, neo, doc_ids):
    out = {}
    with drv.session(database=neo.get("database", "neo4j")) as s:
        for did in sorted(doc_ids):
            rec = s.run(
                "MATCH (d:__TAX_DOCUMENT__ {document_id:%d}) "
                "RETURN d.title AS t, d.effect_level AS e LIMIT 1" % did
            ).single()
            if rec:
                out[did] = (rec["t"], rec["e"])
            else:
                out[did] = ("?", "NOT_FOUND")
    return out


def analyze(neo, drv, answer):
    ids = extract_doc_ids(answer)
    prof = lookup_effect_level(drv, neo, ids)
    repealed = {did: info for did, info in prof.items() if info[1] in REPEALED}
    modified = {did: info for did, info in prof.items() if info[1] in MODIFIED}
    # 粗启发式：整个答案是否含「附注废止」关键词（只作提示，不替代人工判读）
    ack = any(k in answer for k in ACK_KEYWORDS)
    return {"cited": prof, "repealed": repealed, "modified": modified, "ack_any": ack}


def _report(tier, ans, res):
    print(f"=== {tier}（答案 {len(ans)} 字，引用文档 {len(res['cited'])} 个）===")
    for did, (title, eff) in sorted(res["cited"].items()):
        mark = "  <== 废止!" if eff in REPEALED else ("  ~已修改/部分适用~" if eff in MODIFIED else "")
        print(f"  doc {did}: {eff or '(默认有效)'} | {title[:38]}{mark}")
    if res["repealed"]:
        print(f"  → 引用废止文档 {sorted(res['repealed'])}；答案是否附注废止/延续：{res['ack_any']}")
    else:
        print("  → 未引用废止文档")
    if res["modified"]:
        print(f"  → 引用已修改/部分适用文档 {sorted(res['modified'])}")
    print()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", type=int, default=None)
    ap.add_argument("--file", type=str, default=None)
    args = ap.parse_args()

    path = args.file or os.path.join(OUT_DIR, f"q{args.qid}.json")
    if not os.path.isfile(path):
        raise SystemExit(f"找不到 {path}，请先跑 ragas_eval.py --qid {args.qid}")

    q = json.load(open(path))
    print(f"题 #{(q.get('id') or args.qid)}：{q.get('question', '')}\n")
    neo, drv = _neo()
    try:
        for tier in ("light", "heavy"):
            ans = q[tier]["answer"]
            _report(tier, ans, analyze(neo, drv, ans))
    finally:
        drv.close()


if __name__ == "__main__":
    main()
