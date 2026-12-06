"""剔除目录段(TOC)重复节点。

现象：LLM 把文档的「目录」也当正文拆了，目录里的 编/章/节 标题与正文章节重复，
造成文本重叠（同一章节标题出现两次）。

判据（安全方向，只删「有正文同名且正文带条」的目录副本）：
  一个 编/章/节 节点是目录条目，当且仅当——
    (a) 它自己没有「条」后代（目录只列标题，不含条文）；
    (b) 同一文档存在同 seq 的另一个 编/章/节 节点、且那个节点有「条」后代（=正文）。

  这样：
    - 真目录副本 → 删；
    - 截断文档（整篇 0 条，如民法典）→ 不删（无正文副本，交给重拆）；
    - 阿拉伯编号条（第1条）→ 正常识别，正文章有后代，不误删。

只删 编/章/节 标题节点，绝不删「条」节点（条文文本不动）。
"""
import sys
import re
from collections import defaultdict, Counter
import pymysql

sys.path.insert(0, '.')
import config

CN = '一二三四五六七八九十百零'


def is_tiao(seq):
    return bool(seq) and re.match(rf'^第\s*[{CN}0-9]+\s*条', seq or '')


def is_struct(seq):
    return bool(seq) and re.match(rf'^第\s*[{CN}0-9]+\s*(编|章|节)', seq or '')


def normseq(s):
    return re.sub(r'\s+', '', s or '')


def main(dry_run=False):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=False)
    cur = conn.cursor()
    cur.execute("SELECT id, document_id, depth, seq, parent_id, content "
                "FROM clauses_llm ORDER BY document_id, id")
    rows = cur.fetchall()
    by_id = {r[0]: r for r in rows}
    children = defaultdict(list)
    for r in rows:
        if r[4] is not None:
            children[r[4]].append(r[0])

    # 子树是否含条
    has_tiao = {}
    def st(nid):
        if nid in has_tiao:
            return has_tiao[nid]
        r = by_id[nid]
        if is_tiao(r[3]):
            has_tiao[nid] = True
            return True
        res = any(st(c) for c in children[nid])
        has_tiao[nid] = res
        return res
    for r in rows:
        st(r[0])

    # 按 (doc, normseq) 分组，找「有条正文 + 无条目录」并存的组
    groups = defaultdict(lambda: {'has': set(), 'no': set()})
    for r in rows:
        if is_struct(r[3]):
            k = (r[1], normseq(r[3]))
            if has_tiao[r[0]]:
                groups[k]['has'].add(r[0])
            else:
                groups[k]['no'].add(r[0])

    toc_ids = set()
    for k, g in groups.items():
        if g['has'] and g['no']:
            toc_ids |= g['no']

    # 校验：toc 里绝不能有条（is_struct 已保证），也绝不能是有条正文
    assert all(not is_tiao(by_id[i][3]) for i in toc_ids)
    assert all(not has_tiao[i] for i in toc_ids)

    by_doc = Counter(by_id[i][1] for i in toc_ids)
    print(f"[toc] 目录条目候选 {len(toc_ids)} 个，跨 {len(by_doc)} 份文档")

    if dry_run:
        print("[toc] dry-run，前 12 份：", [(f'doc{d}', c) for d, c in by_doc.most_common(12)])
        return

    # 删除
    for i in toc_ids:
        cur.execute("DELETE FROM clauses_llm WHERE id=%s", (i,))
    conn.commit()
    print(f"[toc] 已删除 {len(toc_ids)} 个目录条目")

    # 校验：孤儿（parent 指向已删节点）、悬空、depth、条数不变
    cur.execute("SELECT COUNT(*) FROM clauses_llm c "
                "WHERE c.parent_id IS NOT NULL AND c.parent_id NOT IN (SELECT id FROM clauses_llm)")
    print(f"[verify] 悬空 parent_id: {cur.fetchone()[0]}")
    cur.execute("SELECT COUNT(*) FROM clauses_llm")
    print(f"[verify] 剩余节点: {cur.fetchone()[0]}")

    cur.close()
    conn.close()
    print("[toc-done]")


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    main(dry_run=args.dry_run)
