"""广东地方税收法规爬虫：导航树 → 列表分页 → 正文+附件+解读 → 落库。

用法：
  python3 gd_crawler.py --list-channels                     # 只解析导航树打印频道清单
  python3 gd_crawler.py --region 广东省 --limit 5           # 试爬广东省（两类都爬）
  python3 gd_crawler.py --limit 20                          # 试爬 20 份
  python3 gd_crawler.py                                     # 全量（44 频道）
  python3 gd_crawler.py --article <uuid> --region 广东省     # 单份调试

原则：幂等（source+article_id 唯一，断点续爬）；全国性文件只从 fgk 爬，广东站「总局政策法规」跳过。
"""
import argparse
import http.cookiejar
import json
import re
import sys
import time
import urllib.parse
import urllib.request

import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import config
import gd_parser as G

GD_BASE = "https://guangdong.chinatax.gov.cn"
GD_LIST = "https://guangdong.chinatax.gov.cn/siteapps/webpage/gdtax/fgk/ssfgk/policy_list.jsp"
SOURCE = "guangdong"

# 导航树里要跳过的（总局转发 + 查询工具，不是区域频道）
SKIP_CATEGORIES = {"总局政策法规", "按文号查询", "按税种查询", "按规费查询", "按年份查询"}

_OPENER = None


def _opener():
    global _OPENER
    if _OPENER is None:
        cj = http.cookiejar.CookieJar()
        _OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    return _OPENER


def _req(method, url, data=None, timeout=30):
    headers = {
        'User-Agent': config.UA,
        'Referer': GD_LIST,
    }
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=UTF-8'
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    last = None
    for attempt in range(config.RETRY_TIMES):
        try:
            with _opener().open(req, timeout=timeout) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:
            last = e
            time.sleep(config.RETRY_BACKOFF * (attempt + 1))
    raise last


def http_get(url, **kw):
    return _req('GET', url, **kw)


def http_post(url, data):
    return _req('POST', url, data=data)


# ---------- 导航树 → 频道 ----------

def parse_channels(html):
    """解析左侧导航树，返回 [(category, region, channel_id)]。"""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    channels = []
    for l1 in soup.select('li.li-level1'):
        h2 = l1.select_one('h2.level1_drop > a')
        if not h2:
            continue
        cat = (h2.get('title') or h2.get_text(' ', strip=True)).strip()
        if cat in SKIP_CATEGORIES:
            continue
        for l2 in l1.select('li.li-level2'):
            a = l2.select_one('h3.level2_drop > a')
            if not a:
                continue
            region = a.get_text(' ', strip=True).strip()
            m = re.search(r"'([0-9a-f]{32})'", a.get('onclick') or '')
            if not m:
                continue
            channels.append((cat, region, m.group(1)))
    return channels


def level_of(region):
    return '省级' if region == '广东省' else '市级'


# ---------- 列表 ----------

def list_page(channel_id, page, size=config.PAGE_SIZE):
    """POST 列表页，返回原始 HTML。"""
    return http_post(GD_LIST, {
        'pageNo': page, 'pageSize': size, 'display': 'none', 'taxType': '',
        'channelId': channel_id, 'showItem': '', 'parentId': '', 'openStatus': '',
        'title': '', 'wordType': '', 'yearType': '', 'publishOrg': '',
        'beginDate': '', 'endDate': '', 'contentKey': '',
    })


def parse_list(html):
    """从列表 HTML 抽 total 和 items。"""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    total = None
    m = re.search(r'共(\d+)篇文章/共(\d+)页', html)
    if m:
        total = int(m.group(1))
    items = []
    for li in soup.select('.ssfgk-result-list ul li.clearfix'):
        a = li.select_one('.title a')
        if not a:
            continue
        href = a.get('href')
        if not href:
            continue
        fwh = li.select_one('.fwh')
        fwrq = li.select_one('.fwrq')
        items.append({
            'article_id': G.article_id_from_url(href),
            'title': a.get('title') or a.get_text(' ', strip=True),
            'url': urllib.parse.urljoin(GD_BASE, href),
            'doc_number': fwh.get_text(' ', strip=True).strip() if fwh else None,
            'publish_date': fwrq.get_text(' ', strip=True).strip() if fwrq else None,
            'channel_code': G.channel_code_from_path(href),
        })
    return total, items


# ---------- 落库 ----------

def _conn():
    return pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)


def upsert_document(cur, item):
    cur.execute(
        """INSERT INTO documents
           (source, article_id, title, channel_code, channel_name, region, level,
            publish_date, url, raw_meta, in_graph)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0)
           ON DUPLICATE KEY UPDATE
             title=VALUES(title), channel_name=VALUES(channel_name), region=VALUES(region),
             level=VALUES(level), publish_date=VALUES(publish_date),
             url=VALUES(url), raw_meta=VALUES(raw_meta)""",
        (SOURCE, item['article_id'], item['title'], item['channel_code'],
         item['channel_name'], item['region'], item['level'],
         item['publish_date'], item['url'], json.dumps(item['raw_meta'], ensure_ascii=False)))
    cur.execute("SELECT id FROM documents WHERE source=%s AND article_id=%s",
                (SOURCE, item['article_id']))
    return cur.fetchone()[0]


def update_content(cur, doc_id, content):
    # 内容变化才重置 in_graph=0（触发增量重处理）；未变保持 in_graph 不动
    cur.execute("SELECT content_html FROM documents WHERE id=%s", (doc_id,))
    old_html = cur.fetchone()[0]
    reset = (old_html != content['content_html'])
    if reset:
        cur.execute("UPDATE documents SET effect_level=%s, content_html=%s, in_graph=0 WHERE id=%s",
                    (content['effect_level'], content['content_html'], doc_id))
    else:
        cur.execute("UPDATE documents SET effect_level=%s, content_html=%s WHERE id=%s",
                    (content['effect_level'], content['content_html'], doc_id))


def insert_attachments(cur, doc_id, atts):
    for a in atts:
        cur.execute("""INSERT IGNORE INTO attachments (document_id, filename, url, file_type)
                       VALUES (%s,%s,%s,%s)""",
                    (doc_id, a['filename'], a['url'], a['file_type']))


def upsert_interpretation(cur, interp, region, level):
    cur.execute(
        """INSERT INTO interpretations (source, article_id, title, channel_code, url, region, level, in_graph)
           VALUES (%s,%s,%s,%s,%s,%s,%s,0)
           ON DUPLICATE KEY UPDATE title=VALUES(title), url=VALUES(url),
             region=VALUES(region), level=VALUES(level)""",
        (SOURCE, interp['article_id'], interp['title'], 'wzjd',
         interp['url'], region, level))
    cur.execute("SELECT id FROM interpretations WHERE source=%s AND article_id=%s",
                (SOURCE, interp['article_id']))
    return cur.fetchone()[0]


def insert_related_interpretation(cur, doc_id, interp_id, interp):
    cur.execute("""INSERT IGNORE INTO related_interpretations
                   (document_id, title, url, article_id, interpretation_id)
                   VALUES (%s,%s,%s,%s,%s)""",
                (doc_id, interp['title'], interp['url'], interp['article_id'], interp_id))


def _already_crawled(cur, doc_id):
    cur.execute("SELECT content_html IS NOT NULL FROM documents WHERE id=%s", (doc_id,))
    return bool(cur.fetchone()[0])


# ---------- 主流程 ----------

def fetch_interpretations(cur, doc_id, content, region, level):
    """抓取文档的「政策解读」，落 interpretations + related_interpretations。"""
    for interp in content['interpretations']:
        if not interp['article_id']:
            continue
        iid = upsert_interpretation(cur, interp, region, level)
        insert_related_interpretation(cur, doc_id, iid, interp)
        # 解读正文（未抓过才抓）
        cur.execute("SELECT content_html FROM interpretations WHERE id=%s", (iid,))
        if cur.fetchone()[0] is None:
            try:
                ihtml = http_get(interp['url'])
                icontent = G.parse_content(ihtml, interp['url'], interp['article_id'])
                cur.execute("UPDATE interpretations SET content_html=%s WHERE id=%s",
                            (icontent['content_html'], iid))
            except Exception:
                pass  # 解读正文抓取失败不阻塞主文档


def crawl_item(cur, it, region, level, channel_name):
    """单份文档：列表条目已 upsert，这里抓正文+附件+解读。"""
    doc_id = upsert_document(cur, it)
    if _already_crawled(cur, doc_id):
        return doc_id, 'skip'
    content = G.parse_content(http_get(it['url']), it['url'], it['article_id'])
    if content['article_id'] is None:
        content['article_id'] = it['article_id']
    update_content(cur, doc_id, content)
    insert_attachments(cur, doc_id, content['attachments'])
    fetch_interpretations(cur, doc_id, content, region, level)
    return doc_id, 'ok'


def crawl_channel(cur, cat, region, channel_id, limit=None, stats=None):
    """爬一个 (category, region) 频道，分页到空。"""
    level = level_of(region)
    total, page1 = parse_list(list_page(channel_id, 1))
    if total == 0:
        print(f"[ch] {cat}/{region} 共 0 篇，跳过")
        return 0
    total_pages = (total + config.PAGE_SIZE - 1) // config.PAGE_SIZE
    print(f"[ch] {cat}/{region} 共 {total} 篇 / {total_pages} 页")
    items = list(page1)
    pages = [1]
    for p in range(2, total_pages + 1):
        pages.append(p)
    ok = skip = fail = 0
    for p in pages:
        if p == 1:
            its = items
        else:
            _, its = parse_list(list_page(channel_id, p))
        for it in its:
            if not it['article_id']:
                continue
            it.update({'channel_name': cat, 'region': region, 'level': level,
                       'raw_meta': {'category': cat, 'region': region, 'channel_id': channel_id,
                                    'doc_number': it.get('doc_number'), 'publish_date': it.get('publish_date'),
                                    'title': it.get('title'), 'url': it.get('url')}})
            try:
                _, st = crawl_item(cur, it, region, level, cat)
                if st == 'ok':
                    ok += 1
                else:
                    skip += 1
            except Exception as e:
                fail += 1
                print(f"[fail] {it['article_id']} {e}")
            if limit is not None and ok >= limit:
                print(f"[ch] 已达 limit={limit}，停止")
                return ok
            if (ok + skip + fail) % 20 == 0:
                print(f"[prog] {cat}/{region} {ok + skip + fail}/{total} ok={ok} skip={skip} fail={fail}", flush=True)
            time.sleep(config.REQUEST_DELAY)
        time.sleep(config.REQUEST_DELAY)
    print(f"[ch-done] {cat}/{region} ok={ok} skip={skip} fail={fail}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--list-channels', action='store_true')
    ap.add_argument('--region', default=None, help='只爬某区域（如 广东省）')
    ap.add_argument('--category', default=None, help='只爬某分类（地方政策法规/规范性文件）')
    ap.add_argument('--limit', type=int, default=None, help='总条数上限（试爬用）')
    ap.add_argument('--article', default=None, help='单份调试：content_<uuid>')
    args = ap.parse_args()

    list_html = http_get(GD_LIST)
    channels = parse_channels(list_html)

    if args.list_channels:
        for cat, region, cid in channels:
            print(f"{cat:8s} {region:12s} {cid} level={level_of(region)}")
        print(f"[channels] 共 {len(channels)} 个频道")
        return

    # 过滤
    if args.region:
        channels = [c for c in channels if c[1] == args.region]
    if args.category:
        channels = [c for c in channels if c[0] == args.category]
    if not channels:
        print("[channels] 无匹配频道")
        return
    print(f"[channels] 待爬 {len(channels)} 个频道: "
          + ", ".join(f"{c}/{r}" for c, r, _ in channels))

    conn = _conn()
    cur = conn.cursor()

    # 单份调试
    if args.article:
        aid = args.article
        region = args.region or '广东省'
        level = level_of(region)
        url = None
        # 从列表找该 uuid 的 url（在已过滤频道里找）
        for cat, reg, cid in channels[:1]:
            total, items = parse_list(list_page(cid, 1))
            for it in items:
                if it['article_id'] == aid:
                    url = it['url']
        if not url:
            print("[article] 未在首页列表找到该 uuid，请用 --region 缩小范围")
            return
        it = {'article_id': aid, 'title': '', 'url': url, 'channel_code': G.channel_code_from_path(url),
              'channel_name': channels[0][0], 'region': region, 'level': level,
              'raw_meta': {}}
        doc_id, st = crawl_item(cur, it, region, level, channels[0][0])
        print(f"[article] doc_id={doc_id} status={st}")
        cur.close(); conn.close()
        return

    # 批量爬：limit 是全局「新爬文档数」上限，逐频道递减
    remaining = args.limit
    total_ok = total_skip = total_fail = 0
    for cat, region, cid in channels:
        ok = crawl_channel(cur, cat, region, cid, limit=remaining)
        total_ok += ok
        if remaining is not None:
            remaining -= ok
            if remaining <= 0:
                break
    # 收尾对账
    cur.execute("SELECT COUNT(*) FROM documents WHERE source=%s", (SOURCE,))
    n_doc = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM interpretations WHERE source=%s", (SOURCE,))
    n_interp = cur.fetchone()[0]
    cur.close(); conn.close()
    print(f"[gd-done] 本批 ok={total_ok}；库里广东文档累计 {n_doc}、解读 {n_interp}")


if __name__ == '__main__':
    main()
