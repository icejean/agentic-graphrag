"""税收法规 KG 拆解范围分类 + 一般法律降级。

B 方案（Jean 2026-11-21 定）：只对「税收域 + 税收高频相邻」文档做条款级拆分，
一般法律（民法典/刑法/公司法/民诉法…）不进图，留在 documents 表当被引锚点
（inline_refs 按 target_article_id 指过去），不占 clauses_llm 节点。

分类规则（确定性、可复现）：
  1. 税收域：标题含「税」（税种法/征管法/关税法/增值税相关决定）
  2. 相邻：标题命中 ADJACENT 清单（税收执法高频引用的行政/经济/资源/环保/土地法）
  3. 一般：其余全部（民商法/刑法/程序法/社会法…）

只处理「法律」频道 c100009（75 份）。行政法规/其它文件是否同类问题留待后续看。
用法：python3 classify_scope.py [--apply]   # 不带 --apply 只打印三张清单
"""
import sys
import re
from collections import Counter
import pymysql

sys.path.insert(0, '.')
import config

# 税收高频相邻清单（标题子串匹配）
ADJACENT = [
    '海关法', '会计法', '行政复议法', '行政处罚法', '行政许可法',
    '行政强制法', '行政诉讼法', '立法法', '价格法', '社会保险法',
    '环境保护法', '固体废物', '矿产资源法', '土地管理法', '房地产管理法',
    '海南自由贸易港法',
    # Jean 2026-11-21 更正：以下同为税务相邻
    '公司法', '票据法', '劳动合同法', '合伙企业法', '个人独资企业法',
    '企业破产法', '残疾人保障法', '反垄断法', '反不正当竞争法',
    '外商投资法', '电子商务法',
]


def classify(title):
    t = title or ''
    if '税' in t:
        return '税收域'
    for a in ADJACENT:
        if a in t:
            return '相邻'
    return '一般'


def main(apply=False):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=not apply)
    cur = conn.cursor()
    cur.execute("""
        SELECT d.id, d.title,
               (SELECT COUNT(*) FROM clauses_llm c WHERE c.document_id=d.id) nodes
        FROM documents d WHERE d.channel_code='c100009' ORDER BY d.id
    """)
    rows = cur.fetchall()

    buckets = {'税收域': [], '相邻': [], '一般': []}
    for did, title, nodes in rows:
        buckets[classify(title)].append((did, title, nodes))

    for b in ('税收域', '相邻', '一般'):
        tot = sum(n for _, _, n in buckets[b])
        print(f"\n=== {b}（{len(buckets[b])} 份，{tot} 节点）===")
        for did, title, nodes in buckets[b]:
            print(f"  doc{did:>5} {nodes:>4}  {str(title)[:40]}")

    general_ids = [d for d, _, _ in buckets['一般']]
    general_nodes = sum(n for _, _, n in buckets['一般'])
    print(f"\n[scope] 拟降级「一般」{len(general_ids)} 份，删 {general_nodes} 节点")

    if not apply:
        print("[scope] dry-run（未落库），加 --apply 才删")
        return

    # 落库：删一般法律条款节点，标记 excluded
    for did in general_ids:
        cur.execute("DELETE FROM clauses_llm WHERE document_id=%s", (did,))
        cur.execute("UPDATE llm_split_status SET status='excluded', node_count=0 "
                    "WHERE document_id=%s", (did,))
        cur.execute("DELETE FROM llm_check_status WHERE document_id=%s", (did,))
    conn.commit()
    cur.execute("SELECT COUNT(*) FROM clauses_llm")
    print(f"[scope] 已降级，clauses_llm 剩余节点 {cur.fetchone()[0]}")

    cur.close()
    conn.close()
    print("[scope-done]")


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    main(apply=args.apply)
