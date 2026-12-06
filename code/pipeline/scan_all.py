"""P1.5 结构普查：扫描全库（或新增）文档，用 classify_structure 分类 structure_type。

用途：新爬取的文档（如地方性税收法规）落库后 structure_type 为空，跑本脚本分类，
确定 章条型/条型/一二三型/混合/无层级，供后续「无层级不拆、其余 LLM 拆分」决策。

用法：
  python3 scan_all.py              # 只扫描报告分布（dry-run）
  python3 scan_all.py --apply      # 分类并回填 documents.structure_type
  python3 scan_all.py --only-null  # 只处理 structure_type 为空的（新增文档）
"""
import sys
import argparse
from collections import Counter
import pymysql

sys.path.insert(0, '.')
import config
import clause_parser as CP


def main(apply=False, only_null=False):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=apply)
    cur = conn.cursor()
    if only_null:
        cur.execute("SELECT id, structure_type, content_html FROM documents "
                    "WHERE structure_type IS NULL OR structure_type=''")
    else:
        cur.execute("SELECT id, structure_type, content_html FROM documents")
    rows = cur.fetchall()

    dist = Counter()          # 分类后各类型计数
    changed = Counter()       # (旧, 新) 变化计数
    for did, old_st, html in rows:
        new_st = CP.classify_structure(html)
        dist[new_st] += 1
        if new_st != (old_st or ''):
            changed[(old_st or '空', new_st)] += 1
            if apply:
                cur.execute("UPDATE documents SET structure_type=%s WHERE id=%s", (new_st, did))

    print(f"[scan] 共扫描 {len(rows)} 份文档")
    print("\n=== structure_type 分布 ===")
    for st in ('章条型', '条型', '一二三型', '混合', '无层级'):
        print(f"  {st}: {dist.get(st, 0)}")

    if changed:
        print(f"\n=== 分类变化 {sum(changed.values())} 份 ===")
        for (old, new), n in changed.most_common():
            print(f"  {old} → {new}: {n}")
        if not apply:
            print("\n[dry-run] 加 --apply 才回填 structure_type")
    else:
        print("\n[scan] 无分类变化（已全部正确分类）")
    print("[scan-done]")

    cur.close()
    conn.close()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='回填 structure_type')
    ap.add_argument('--only-null', action='store_true', help='只处理 structure_type 为空的')
    args = ap.parse_args()
    main(apply=args.apply, only_null=args.only_null)
