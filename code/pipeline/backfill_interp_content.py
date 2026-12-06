"""回填解读/指引正文 content 到 Neo4j（从 MySQL content_html 清洗成纯文本）。

解读 __TAX_INTERPRETATION__ / 指引 __TAX_GUIDANCE__ 节点原只存 title+url（缺正文），
本脚本补 content 属性（additive，不动现有结构/边/向量索引）。taxregulation_mcp 的
富检索信封需要「关联解读/指引全文」，这是它的前置数据任务。

用法：python3 backfill_interp_content.py [--apply]   # 不带 --apply 只打印统计+样例
"""
import sys
import json
import pymysql
from neo4j import GraphDatabase

sys.path.insert(0, '.')
import config
from clause_parser import clean_html

_DS = json.load(open('/home/ubuntu/.openclaw/workspace/.datasources.json'))
_NEO = next(x for x in _DS['datasources'] if x['name'] == 'tax_regulation')


def read_mysql():
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute("SELECT id, content_html FROM interpretations")
    interps = cur.fetchall()
    cur.execute("SELECT id, content_html FROM guidance")
    guidances = cur.fetchall()
    cur.close()
    conn.close()
    return interps, guidances


def main(apply=False):
    interps, guidances = read_mysql()
    # 空正文跳过（图解/视频/科普类解读页面正文 0 字符，不设 content 属性，
    # 检索查询靠 `content IS NOT NULL` 自然过滤）
    interp_clean = [(i, c) for i, h in interps if (c := clean_html(h)).strip()]
    guid_clean = [(i, c) for i, h in guidances if (c := clean_html(h)).strip()]
    all_rows = interp_clean + guid_clean
    skipped = len(interps) + len(guidances) - len(all_rows)
    avg_len = sum(len(c) for _, c in all_rows) // max(len(all_rows), 1)
    print(f"[backfill] 解读 {len(interp_clean)}/{len(interps)} + 指引 {len(guid_clean)}/{len(guidances)}"
          f" = {len(all_rows)}（跳过空正文 {skipped}），平均清洗后长度 {avg_len} 字符")

    if not apply:
        for i, c in interp_clean[:1]:
            print(f"--- 解读 {i} 清洗后前 200 字符 ---\n{c[:200]}\n")
        for i, c in guid_clean[:1]:
            print(f"--- 指引 {i} 清洗后前 200 字符 ---\n{c[:200]}\n")
        print("[backfill] dry-run，加 --apply 落库")
        return

    drv = GraphDatabase.driver(_NEO['url'], auth=(_NEO['username'], _NEO['password']))

    def chunk(rows, k):
        for i in range(0, len(rows), k):
            yield rows[i:i + k]

    with drv.session() as s:
        for c in chunk(interp_clean, 2000):
            s.run("UNWIND $rows AS r MATCH (n:__TAX_INTERPRETATION__ {interpretation_id:r[0]}) "
                  "SET n.content = r[1]", rows=c)
        for c in chunk(guid_clean, 2000):
            s.run("UNWIND $rows AS r MATCH (n:__TAX_GUIDANCE__ {guidance_id:r[0]}) "
                  "SET n.content = r[1]", rows=c)
        ni = s.run("MATCH (n:__TAX_INTERPRETATION__) WHERE n.content IS NOT NULL RETURN count(n)").single()[0]
        ng = s.run("MATCH (n:__TAX_GUIDANCE__) WHERE n.content IS NOT NULL RETURN count(n)").single()[0]
        print(f"[verify] 解读有 content {ni}/{len(interp_clean)}，指引有 content {ng}/{len(guid_clean)}")
    drv.close()
    print("[backfill-done]")


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    main(apply=args.apply)
