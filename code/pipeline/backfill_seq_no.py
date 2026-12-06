"""给 __TAX_ITEM__ 节点补 seq_no（文件内流水序），定向 UPDATE，不重建图、不丢 embedding。

seq_no = 文件内 flatten 前序（= 文档顺序）。拆分条款按 clause_id 升序编号；
整篇节点（clause_id<0）seq_no=0。
"""
import sys
import json
from collections import defaultdict
import pymysql
from neo4j import GraphDatabase

sys.path.insert(0, '.')
import config

_DS = json.load(open('/home/ubuntu/.openclaw/workspace/.datasources.json'))
_NEO = next(x for x in _DS['datasources'] if x['name'] == 'tax_regulation')


def main():
    # MySQL：按 (document_id, id) 读，算 seq_no
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute("SELECT id, document_id FROM clauses_llm ORDER BY document_id, id")
    rows = cur.fetchall()
    cur.close(); conn.close()

    updates = []
    cur_did = None
    sn = 0
    for cid, did in rows:
        if did != cur_did:
            cur_did = did
            sn = 0
        updates.append((sn, cid))
        sn += 1

    drv = GraphDatabase.driver(_NEO['url'], auth=(_NEO['username'], _NEO['password']))
    # 拆分条款
    with drv.session() as s:
        for i in range(0, len(updates), 5000):
            chunk = updates[i:i + 5000]
            s.run("UNWIND $rows AS r MATCH (n:__TAX_ITEM__ {clause_id: r[1]}) "
                  "SET n.seq_no = r[0]", rows=chunk)
        # 整篇节点 seq_no=0
        s.run("MATCH (n:__TAX_ITEM__) WHERE n.clause_id < 0 SET n.seq_no = 0")
    print(f"[seq_no] 已补 {len(updates)} 个拆分条款 + 整篇节点")
    drv.close()
    print("[seq_no-done]")


if __name__ == '__main__':
    main()
