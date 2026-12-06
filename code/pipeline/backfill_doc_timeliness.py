"""回填税收法规文件的时效字段到 Neo4j DOC 节点（从 MySQL documents 表）。

税收法规有时效性：effect_level（全文有效/全文废止/已修改/全文失效/尚未生效/空）+
issue_date（成文日期）+ publish_date（发布日期）。原建图只推了 title/channel/structure_type，
漏了时效——富信封检索要带时效信息（历史税收问题需适用当时的法规，交给 LLM 综合，
不能简单按效力过滤失效文件）。

用法：python3 backfill_doc_timeliness.py [--apply]   # 不带 --apply 只打印统计
"""
import sys
import json
import pymysql
from neo4j import GraphDatabase

sys.path.insert(0, '.')
import config

_DS = json.load(open('/home/ubuntu/.openclaw/workspace/.datasources.json'))
_NEO = next(x for x in _DS['datasources'] if x['name'] == 'tax_regulation')


def read_mysql():
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute("SELECT id, effect_level, issue_date, publish_date FROM documents")
    rows = cur.fetchall()
    cur.close()
    conn.close()
    # 空字符串效力归一为 None（不写空串，检索按 IS NOT NULL 过滤）
    return [(r[0], (r[1] or '').strip() or None, r[2], r[3]) for r in rows]


def main(apply=False):
    rows = read_mysql()
    has_effect = sum(1 for r in rows if r[1])
    has_issue = sum(1 for r in rows if r[2])
    has_pub = sum(1 for r in rows if r[3])
    print(f"[backfill] DOC 时效回填 {len(rows)} 份：有 effect_level {has_effect}、"
          f"有 issue_date {has_issue}、有 publish_date {has_pub}")

    if not apply:
        for r in rows[:3]:
            print(f"  样例: id={r[0]} effect_level={r[1]!r} issue={r[2]!r} publish={r[3]!r}")
        print("[backfill] dry-run，加 --apply 落库")
        return

    drv = GraphDatabase.driver(_NEO['url'], auth=(_NEO['username'], _NEO['password']))

    def chunk(rows, k):
        for i in range(0, len(rows), k):
            yield rows[i:i + k]

    with drv.session() as s:
        for c in chunk(rows, 2000):
            s.run("UNWIND $rows AS r MATCH (d:__TAX_DOCUMENT__ {document_id:r[0]}) "
                  "SET d.effect_level = r[1], d.issue_date = r[2], d.publish_date = r[3]",
                  rows=c)
        n = s.run("MATCH (d:__TAX_DOCUMENT__) WHERE d.effect_level IS NOT NULL RETURN count(d)").single()[0]
        nd = s.run("MATCH (d:__TAX_DOCUMENT__) WHERE d.publish_date IS NOT NULL RETURN count(d)").single()[0]
        print(f"[verify] 有 effect_level {n}/5025，有 publish_date {nd}/5025")
    drv.close()
    print("[backfill-done]")


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    main(apply=args.apply)
