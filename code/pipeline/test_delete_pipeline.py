#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""test_delete_pipeline.py — 逐份删子图 + 增量重建 端到端测试（可复用）。

按文件是否「被引用」自动分流两条链路：
  1. 护栏：被引用文件 → build_graph --delete 应拒绝（删 0 份，状态不变）。
  2. 完整删+重建：未引用文件 → --delete 删子图 + 级联删孤儿解读/指引，--incremental 恢复。

依赖：build_graph.py 同目录；Neo4j(tax_regulation) + MySQL(tax_regulation 库)。

用法（graphrag conda 环境）：
  python3 test_delete_pipeline.py --doc-id 270      # 被引用 → 护栏拒绝
  python3 test_delete_pipeline.py --doc-id 7274     # 未引用 → 删+重建

★ 会真删图数据（第 2 链路），务必先确认所选 doc-id 是「可删」的测试对象。
"""
import argparse
import json
import os
import subprocess
import sys

import pymysql
from neo4j import GraphDatabase

sys.path.insert(0, '.')
import config

_HERE = os.path.dirname(os.path.abspath(__file__))
_DS = json.load(open('/home/ubuntu/.openclaw/workspace/.datasources.json'))
_NEO = next(x for x in _DS['datasources'] if x['name'] == 'tax_regulation')

_results = []


def check(name, actual, expected):
    ok = (actual == expected)
    _results.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: 实际={actual} 期望={expected}")


def _drv():
    return GraphDatabase.driver(_NEO['url'], auth=(_NEO['username'], _NEO['password']))


def incoming_refs(drv, did):
    """入向 CITES|RELATED 计数（排除自己），与 build_graph 护栏同口径。"""
    with drv.session() as s:
        c1 = s.run("MATCH (src)-[r:CITES]->(t) WHERE t.document_id=$x AND NOT (src.document_id IN [$x]) "
                   "RETURN count(r) AS c", x=did).single()['c']
        c2 = s.run("MATCH (src:__TAX_DOCUMENT__)-[r:RELATED]->(d:__TAX_DOCUMENT__) "
                   "WHERE d.document_id=$x AND NOT (src.document_id IN [$x]) RETURN count(r) AS c", x=did).single()['c']
    return c1 + c2


def doc_state(drv, did):
    """返回 {doc: DOC节点数, item: ITEM节点数, interps: [interpretation_id...]}。"""
    with drv.session() as s:
        nd = s.run("MATCH (d:__TAX_DOCUMENT__ {document_id:$x}) RETURN count(d) AS c", x=did).single()['c']
        ni = s.run("MATCH (n:__TAX_ITEM__ {document_id:$x}) RETURN count(n) AS c", x=did).single()['c']
        interps = [r['iid'] for r in s.run(
            "MATCH (d:__TAX_DOCUMENT__ {document_id:$x})-[:HAS_INTERPRETATION]->(i) "
            "RETURN i.interpretation_id AS iid", x=did).data()]
    return {'doc': nd, 'item': ni, 'interps': interps}


def interp_present(drv, iid):
    with drv.session() as s:
        return s.run("MATCH (i:__TAX_INTERPRETATION__ {interpretation_id:$y}) RETURN count(i) AS c", y=iid).single()['c']


def interp_orphaned(drv, iid, did):
    """解读是否只被 did 关联（孤儿判定，与级联删同口径）。"""
    with drv.session() as s:
        linkers = [r['d'] for r in s.run(
            "MATCH (d:__TAX_DOCUMENT__)-[:HAS_INTERPRETATION]->(i:__TAX_INTERPRETATION__ {interpretation_id:$y}) "
            "RETURN d.document_id AS d", y=iid).data()]
    return linkers == [did]


def mysql_in_graph(table, id_col, id_val):
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute(f"SELECT in_graph FROM {table} WHERE {id_col}=%s", (id_val,))
    r = cur.fetchone()
    cur.close(); conn.close()
    return r[0] if r else None


def run(cmd):
    return subprocess.run([sys.executable, os.path.join(_HERE, cmd[0]), *cmd[1:]],
                          capture_output=True, text=True).stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--doc-id', type=int, required=True)
    args = ap.parse_args()
    did = args.doc_id

    drv = _drv()
    n_in = incoming_refs(drv, did)
    cited = n_in > 0
    print(f"doc{did}: 入向引用 {n_in} → {'【护栏】被引用，应拒绝删除' if cited else '【完整】未引用，删+重建'}")

    pre = doc_state(drv, did)
    pre_ig = mysql_in_graph('documents', 'id', did)
    # 删除前记录各解读的孤儿状态（删除后节点已没了，不能再现算）
    pre_orphan = {iid: interp_orphaned(drv, iid, did) for iid in pre['interps']}
    print(f"  pre: DOC={pre['doc']} ITEM={pre['item']} 解读={pre['interps']} in_graph={pre_ig}")

    out = run(['build_graph.py', '--delete', str(did)])
    print("  --delete 输出:")
    for line in out.strip().splitlines():
        print(f"    {line}")

    if cited:
        # 护栏：应删 0 份，状态完全不变
        post = doc_state(drv, did)
        check('护栏删 0 份(DOC)', post['doc'], pre['doc'])
        check('护栏删 0 份(ITEM)', post['item'], pre['item'])
        check('护栏 in_graph 不变', mysql_in_graph('documents', 'id', did), pre_ig)
        check('护栏解读保留', post['interps'], pre['interps'])
    else:
        # 删除后：DOC/ITEM=0，孤儿解读被级联删 + in_graph=0，共享解读保留
        post = doc_state(drv, did)
        check('删除后 DOC=0', post['doc'], 0)
        check('删除后 ITEM=0', post['item'], 0)
        check('删除后 in_graph=0', mysql_in_graph('documents', 'id', did), 0)
        for iid in pre['interps']:
            if pre_orphan[iid]:
                check(f'孤儿解读 {iid} 被级联删', interp_present(drv, iid), 0)
                check(f'孤儿解读 {iid} in_graph=0', mysql_in_graph('interpretations', 'id', iid), 0)
            else:
                check(f'共享解读 {iid} 保留', interp_present(drv, iid), 1)

        # 增量重建
        out2 = run(['build_graph.py', '--apply', '--incremental'])
        print("  --incremental 输出:")
        for line in out2.strip().splitlines():
            print(f"    {line}")

        post2 = doc_state(drv, did)
        check('重建后 DOC 恢复', post2['doc'], pre['doc'])
        check('重建后 ITEM 恢复', post2['item'], pre['item'])
        check('重建后 in_graph=1', mysql_in_graph('documents', 'id', did), 1)
        check('重建后解读恢复', post2['interps'], pre['interps'])
        for iid in pre['interps']:
            if pre_orphan[iid]:
                check(f'孤儿解读 {iid} in_graph 恢复=1', mysql_in_graph('interpretations', 'id', iid), 1)

    drv.close()
    passed = sum(_results)
    print(f"\n结果: {passed}/{len(_results)} 通过")
    sys.exit(0 if passed == len(_results) else 1)


if __name__ == '__main__':
    main()
