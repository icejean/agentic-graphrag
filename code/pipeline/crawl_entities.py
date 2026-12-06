"""爬取「解读(文字)」+「指引」两类实体，落 interpretations/guidance 表，并给 junction 表补 FK。

- 文字解读：c100015 + c100016（视频/图解解读跳过，省存储）
- 指引：c100022（正文为文字）
- 幂等：article_id 唯一；URL 已在 junction 表里，直接抓正文页。
"""
import re
import sys
import time
import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import config
import crawler
import parser as P

INTERP_CHANNELS = ('c100015', 'c100016')
GUIDANCE_CHANNELS = ('c100022',)


def ensure_tables(cur):
    for name in ('interpretations', 'guidance'):
        cur.execute(f'''
            CREATE TABLE IF NOT EXISTS {name} (
              id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
              article_id VARCHAR(64) NOT NULL UNIQUE,
              title TEXT, channel_code VARCHAR(32), url VARCHAR(512),
              content_html MEDIUMTEXT,
              created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
        ''')


def _collect(cur, junction, table, channels):
    out, seen = [], set()
    cur.execute(f'SELECT article_id, url, title FROM {junction}')
    for aid, url, title in cur.fetchall():
        ch = re.search(r'/zcfgk/(c\d+)/', url or '')
        ch = ch.group(1) if ch else None
        if ch in channels and aid and aid not in seen:
            seen.add(aid)
            path = re.sub(r'^https?://[^/]+', '', url)
            out.append((table, aid, ch, config.FGK_BASE + path, title))
    return out


def _extract_title(html):
    import re as _re
    m = _re.search(r'<h1[^>]*>(.*?)</h1>', html, _re.S) or \
        _re.search(r'<title[^>]*>(.*?)</title>', html, _re.S)
    if m:
        t = _re.sub(r'<[^>]+>', '', m.group(1))
        t = _re.sub(r'\s+', ' ', t).strip()
        return t
    return ''


def crawl_entities(limit=None):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    ensure_tables(cur)
    targets = _collect(cur, 'related_interpretations', 'interpretations', INTERP_CHANNELS) \
            + _collect(cur, 'related_guidance', 'guidance', GUIDANCE_CHANNELS)
    if limit:
        targets = targets[:limit]
    print(f'[entities] 待爬 {len(targets)} 个（解读文字+指引）')
    ok = fail = 0
    for table, aid, ch, url, jtitle in targets:
        try:
            html = crawler.http_get(url)
            o = P.parse_content(html)
            title = jtitle or _extract_title(html)
            cur.execute(
                f'INSERT IGNORE INTO {table} (article_id, title, channel_code, url, content_html) '
                f'VALUES (%s,%s,%s,%s,%s)',
                (aid, title, ch, url, o['content_html']))
            ok += 1
        except Exception as e:
            fail += 1
            if fail <= 10:
                print(f'  [fail] {table} {aid}: {e}')
        time.sleep(config.REQUEST_DELAY)
    print(f'[entities done] ok={ok} fail={fail}')
    cur.close(); conn.close()


def _add_col(cur, table, col, ddl):
    cur.execute(f"SHOW COLUMNS FROM {table} LIKE '{col}'")
    if not cur.fetchone():
        cur.execute(ddl)


def add_fk():
    """给 related_interpretations / related_guidance 补 FK 列并回填（幂等）。"""
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    _add_col(cur, 'related_interpretations', 'interpretation_id',
             'ALTER TABLE related_interpretations ADD COLUMN interpretation_id BIGINT UNSIGNED NULL')
    _add_col(cur, 'related_interpretations', 'idx_relinterp_target',
             'ALTER TABLE related_interpretations ADD KEY idx_relinterp_target (interpretation_id)')
    cur.execute('''UPDATE related_interpretations r JOIN interpretations i ON i.article_id = r.article_id
                   SET r.interpretation_id = i.id''')
    _add_col(cur, 'related_guidance', 'guidance_id',
             'ALTER TABLE related_guidance ADD COLUMN guidance_id BIGINT UNSIGNED NULL')
    _add_col(cur, 'related_guidance', 'idx_relguid_target',
             'ALTER TABLE related_guidance ADD KEY idx_relguid_target (guidance_id)')
    cur.execute('''UPDATE related_guidance r JOIN guidance g ON g.article_id = r.article_id
                   SET r.guidance_id = g.id''')
    cur.execute('SELECT COUNT(*) FROM related_interpretations WHERE interpretation_id IS NOT NULL')
    print(f'related_interpretations 有 FK: {cur.fetchone()[0]}')
    cur.execute('SELECT COUNT(*) FROM related_guidance WHERE guidance_id IS NOT NULL')
    print(f'related_guidance 有 FK: {cur.fetchone()[0]}')
    cur.close(); conn.close()


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--fk-only', action='store_true')
    args = ap.parse_args()
    if args.fk_only:
        add_fk()
    else:
        crawl_entities(args.limit)
        add_fk()
