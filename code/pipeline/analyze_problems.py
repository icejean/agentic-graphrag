"""分析 llm_check_status 里的质检结果：问题率、分布、高问题文件、问题归类。"""
import json
import sys
from collections import Counter
import pymysql

sys.path.insert(0, '.')
import config


def categorize(issue):
    if any(k in issue for k in ('特此', '落款', '结尾', '结束语', '发文单位', '成文日期')):
        return '落款/特此'
    if any(k in issue for k in ('施行', '施行日')):
        return '施行日期'
    if '附件' in issue or '附表' in issue:
        return '附件'
    if '引言' in issue or '引导' in issue or '通知' in issue and '引言' in issue:
        return '引言'
    if '款' in issue or '项' in issue:
        return '款/项粒度'
    if '条' in issue:
        return '条'
    return '其他'


def main():
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM llm_check_status')
    total = cur.fetchone()[0]
    cur.execute("SELECT status, COUNT(*) FROM llm_check_status GROUP BY status")
    status_cnt = dict(cur.fetchall())
    print(f'=== 总体（{total} 份已质检）===')
    for st in ('ok', 'problems', 'error'):
        print(f'  {st}: {status_cnt.get(st, 0)}')

    cur.execute("SELECT document_id, problems FROM llm_check_status WHERE status='problems'")
    rows = cur.fetchall()
    print(f'\n=== 问题数分布（{len(rows)} 份有问题）===')
    dist = Counter()
    cat = Counter()
    high = []  # (did, n, issues)
    for did, probs in rows:
        p = json.loads(probs) if probs else []
        n = len(p)
        dist[n] += 1
        high.append((did, n, p))
        for x in p:
            cat[categorize(x.get('issue', ''))] += 1
    for k in sorted(dist):
        print(f'  {k} 个问题: {dist[k]} 份')
    avg = sum(n for _, n, _ in high) / max(1, len(high))
    print(f'平均每份问题数: {avg:.1f}')

    print('\n=== 问题归类（按 issue 关键词）===')
    for k, n in cat.most_common():
        print(f'  {k}: {n}')

    print('\n=== 高问题文件（前 12，按问题数）===')
    cur.execute('SELECT id, structure_type, title FROM documents')
    doc_meta = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    for did, n, p in sorted(high, key=lambda x: -x[1])[:12]:
        st, title = doc_meta.get(did, ('?', '?'))
        print(f'  doc {did} [{st}] {n}问题 {title[:30]}')
        for x in p[:2]:
            print(f'      - {x.get("issue", "")[:55]}')
    cur.close(); conn.close()


if __name__ == '__main__':
    main()
