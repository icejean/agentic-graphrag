"""用修正后的 classify_structure（查 <p>+<div>）重分类全库，更新 structure_type。

修复 P1.5 分类 bug：旧版只查 <p>，漏 <div> 正文，529 份有结构的文档被误判无层级。
"""
import sys
import pymysql

sys.path.insert(0, '.')
import config
import clause_parser as CP


def main():
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    cur.execute("SELECT id, structure_type, content_html FROM documents")
    rows = cur.fetchall()
    changed = 0
    from collections import Counter
    dist = Counter()
    for did, st, html in rows:
        new = CP.classify_structure(html)
        if new != st:
            cur.execute("UPDATE documents SET structure_type=%s WHERE id=%s", (new, did))
            changed += 1
            dist[(st, new)] += 1
    print(f"[reclassify] 共更新 {changed} 份")
    for (old, new), n in dist.most_common():
        print(f"  {old} → {new}: {n}")
    # 最终分布
    cur.execute("SELECT structure_type, COUNT(*) FROM documents GROUP BY structure_type")
    print("\n最终 structure_type 分布:")
    for st, n in cur.fetchall():
        print(f"  {st}: {n}")
    cur.close(); conn.close()


if __name__ == '__main__':
    main()
