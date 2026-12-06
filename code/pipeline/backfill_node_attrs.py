"""把 source/region/level 写回 Neo4j DOC + INTERPRETATION 节点（schema 变更后一次性回填）。

in_graph 是管线处理标志（MySQL 侧增量用），不进图。本脚本幂等（SET 覆盖），只写属性不删节点。
用法：python3 backfill_node_attrs.py
"""
import sys
import json
import pymysql
from neo4j import GraphDatabase

sys.path.insert(0, '.')
import config

_DS = json.load(open('/home/ubuntu/.openclaw/workspace/.datasources.json'))
_NEO = next(x for x in _DS['datasources'] if x['name'] == 'tax_regulation')


def main():
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute("SELECT id, source, region, level FROM documents")
    docs = cur.fetchall()
    cur.execute("SELECT id, source, region, level FROM interpretations")
    interps = cur.fetchall()
    cur.close(); conn.close()

    drv = GraphDatabase.driver(_NEO['url'], auth=(_NEO['username'], _NEO['password']))
    with drv.session() as s:
        for i in range(0, len(docs), 5000):
            c = [[r[0], r[1], r[2], r[3]] for r in docs[i:i + 5000]]
            s.run("UNWIND $rows AS r MATCH (d:__TAX_DOCUMENT__ {document_id:r[0]}) "
                  "SET d.source=r[1], d.region=r[2], d.level=r[3]", rows=c)
        for i in range(0, len(interps), 5000):
            c = [[r[0], r[1], r[2], r[3]] for r in interps[i:i + 5000]]
            s.run("UNWIND $rows AS r MATCH (n:__TAX_INTERPRETATION__ {interpretation_id:r[0]}) "
                  "SET n.source=r[1], n.region=r[2], n.level=r[3]", rows=c)
    drv.close()
    print(f"[backfill] DOC {len(docs)} + 解读 {len(interps)} 的 source/region/level 已写回 Neo4j")


if __name__ == '__main__':
    main()
