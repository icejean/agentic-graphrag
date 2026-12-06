#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""backfill_repeal_refs.py — 回填「被后续文件废止」文档的 effect_level（inline_refs 来源）。

背景：财税文件等频道 fgk 不给时效，其中一部分被**后续文件的「同时废止《X》」**点名作废。
这些废止关系若带超链接，就落在 inline_refs 表（ref_context 含「废止/失效」、被指向文档在
「废止/失效」之后）。本脚本用精口径抽出这些「被废止」目标，标 effect_level='已失效'。

与 backfill_expiry.py（有效期解析）互补：一个抓「到期失效」，一个抓「被后续废止」。
机械判定（零 LLM）。

用法：
  python3 backfill_repeal_refs.py            # dry-run，打印被废止的 None 文档清单
  python3 backfill_repeal_refs.py --apply    # 落库
"""
import argparse
import re
import sys

import pymysql

sys.path.insert(0, '.')
import config

REPEAL_KW = ("废止", "失效")


def _is_repeal_target(ref_text, ref_context):
    """ref_text 是否被「废止/失效」点名（同句内，且「废止」与 ref 之间无句号/分号隔断）。

    排除「废止第二条…。参见《X》」这类误判（废止的是条款，ref 是「参见」）。
    """
    if not ref_text or not ref_context:
        return False
    rt = ref_text.strip()
    for kw in REPEAL_KW:
        p = ref_context.find(kw)
        if p == -1:
            continue
        p2 = ref_context.find(rt, p)
        if p2 == -1:
            continue
        between = ref_context[p + len(kw):p2]
        # 同句（无句号/分号隔断）才算是「废止《ref》」
        if not re.search(r'[。；]', between) and len(between) <= 60:
            return True
    return False


def find_targets():
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute(
        "SELECT d.id, d.title, ir.ref_text, ir.ref_context "
        "FROM inline_refs ir JOIN documents d ON d.article_id = ir.target_article_id "
        "WHERE (ir.ref_context LIKE '%废止%' OR ir.ref_context LIKE '%失效%') "
        "AND (d.effect_level IS NULL OR d.effect_level='')"
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()

    targets = {}  # did -> (title, sample_context)
    for did, title, rtext, rctx in rows:
        if _is_repeal_target(rtext, rctx):
            targets[did] = (title, rctx[:60])
    return targets


def main(apply=False):
    targets = find_targets()
    print(f"[repeal-refs] 精口径「被后续废止」且 None 时效的文档: {len(targets)} 份")

    if not apply:
        print("\n=== 清单 ===")
        for did, (title, ctx) in sorted(targets.items()):
            print(f"  id={did} | {title[:44]}")
        return

    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    for did in targets:
        cur.execute("UPDATE documents SET effect_level='已失效' WHERE id=%s", (did,))
    cur.close()
    conn.close()
    print(f"[repeal-refs-apply] 已标 effect_level='已失效' {len(targets)} 份（仅 MySQL；需 backfill_doc_timeliness.py --apply 同步 Neo4j）")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    main(apply=args.apply)
