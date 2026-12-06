#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""backfill_expiry.py — 回填「到期失效」文档的 effect_level（方案 A）。

背景：fgk 的财税文件/工作通知/其他文件频道页面不带时效标记（无 .arc_date .xg），
导致 ~2935 份文档 effect_level 为空。这些正是财税政策公告（时限性政策），到期后
被误当「默认有效」。本脚本从正文抽「有效期结束日」，已过期的标 effect_level='已失效'。

机械判定（零 LLM），与时空护栏判分口径对齐（见 spike_timeline_guardrail.py 的 REPEALED 集合）。

用法：
  python3 backfill_expiry.py            # dry-run，只打印统计 + 过期清单
  python3 backfill_expiry.py --apply    # 落库（UPDATE documents.effect_level='已失效'）
"""
import argparse
import html as H
import re
import sys
from datetime import date, timedelta

import pymysql

sys.path.insert(0, '.')
import config

# 结束日模式（显式「至/执行至/有效期至/施行至/执行期限至」+ 日期）
_END_DAY = re.compile(r'(?:至|执行至|有效期至|施行至|执行期限至|到)\s*(20\d{2})年(\d{1,2})月(\d{1,2})日')
_END_MONTH = re.compile(r'(?:至|执行至|有效期至|施行至|执行期限至|到)\s*(20\d{2})年(\d{1,2})月(?!\d)')
# 相对有效期「有效期X年」→ 需 issue_date 作锚
_REL_YEARS = re.compile(r'有效期\s*(\d{1,2})\s*年')
# 年省略结束日：「自2020年3月1日至5月31日」→ 结束年同开始年
_YEAR_OMIT = re.compile(r'自\s*(20\d{2})年\s*\d{1,2}月\s*\d{1,2}日(?:起)?\s*至\s*(\d{1,2})月\s*(\d{1,2})日')

ISSUE_RE = re.compile(r'(20\d{2})年(\d{1,2})月(\d{1,2})日')


def _text_of(html):
    t = re.sub(r'<[^>]+>', '', html or '')
    return H.unescape(re.sub(r'\s+', ' ', t))


def _mk(y, m, d):
    try:
        return date(y, m, d)
    except ValueError:
        return None


def end_dates(text, issue_date=None):
    """返回正文里所有解析到的「有效期结束日」date 列表。"""
    ends = []
    for m in _END_DAY.finditer(text):
        d = _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            ends.append(d)
    for m in _END_MONTH.finditer(text):
        # 无日：默认当月 1 日（保守，宁可晚一天也不早判过期）
        d = _mk(int(m.group(1)), int(m.group(2)), 1)
        if d:
            ends.append(d)
    # 年省略结束日（「自2020年3月1日至5月31日」→ 结束年同开始年）
    for m in _YEAR_OMIT.finditer(text):
        d = _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            ends.append(d)
    # 相对有效期：issue_date + N 年（issue_date 无则跳过）
    if issue_date:
        im = ISSUE_RE.search(str(issue_date))
        if im:
            base = _mk(int(im.group(1)), int(im.group(2)), int(im.group(3)))
            if base:
                for m in _REL_YEARS.finditer(text):
                    n = int(m.group(1))
                    # 粗略：+n 年（不处理闰日，误差 1 天可接受）
                    y = base.year + n
                    d = _mk(y, base.month, min(base.day, 28))
                    if d:
                        ends.append(d)
    return ends


def read_missing():
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute(
        "SELECT id, title, issue_date, content_html FROM documents "
        "WHERE effect_level IS NULL OR effect_level=''"
    )
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


# 元文档（废止/失效目录、优惠目录、企业名单、废止决定）标题关键词——其正文「至…日期」是
# 引用被废止文档的日期，非自身有效期，须排除，避免误标。
META_KW = ("废止", "失效", "目录", "名单")


def main(apply=False):
    rows = read_missing()
    now = date.today()
    expired = []
    has_end = 0
    skipped_meta = 0
    for did, title, issue, html in rows:
        if any(k in (title or "") for k in META_KW):
            skipped_meta += 1
            continue
        t = _text_of(html)
        ends = end_dates(t, issue_date=issue)
        if not ends:
            continue
        has_end += 1
        latest = max(ends)
        if latest < now:
            expired.append((did, title, issue, latest))

    print(f"[expiry] 无时效文档 {len(rows)} 份；排除元文档 {skipped_meta} 份；"
          f"能抽出结束日 {has_end} 份；已过期 {len(expired)} 份")

    if not apply:
        print("\n=== 过期清单（前 30）===")
        for did, title, issue, latest in expired[:30]:
            print(f"  id={did} 到期={latest} 成文={issue} | {title[:40]}")
        return

    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    n = 0
    for did, _, _, _ in expired:
        cur.execute("UPDATE documents SET effect_level='已失效' WHERE id=%s", (did,))
        n += 1
    cur.close()
    conn.close()
    print(f"[expiry-apply] 已标 effect_level='已失效' {n} 份（仅 MySQL；需再跑 backfill_doc_timeliness.py --apply 同步到 Neo4j）")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    main(apply=args.apply)
