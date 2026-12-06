"""深圳独立政策解读(zcjd)爬虫：枚举 380 → 标题《X》匹配 documents → 命中才下载+链接。

来源：shenzhen.chinatax.gov.cn「政策文件 > 政策解读」栏目 zcjd。
列表：静态分页 /sztax/zcwj/zcjd/common_list.shtml + common_list_{N}.shtml（26 页/380 篇，404 判停）。
匹配：解读标题「关于《X》的解读」里的《X》→ norm 精确匹配 documents.title（复用 sz_citation_extract 口径）。

策略（Jean 11-26 拍板）：
  - 只下载能定位到具体文档的解读（标题《X》精确命中 documents.title），定位不到的跳过不处理；
  - source 口径 A：source='shenzhen'（按发布站点），region='深圳市'/level='市级'，channel_code='zcjd'。

落库：interpretations + related_interpretations（document_id → 命中的被解读文档，供 build_graph 挂 HAS_INTERPRETATION 边）。
幂等：interpretations 唯一键 (source, article_id)；related 唯一键 (document_id, article_id)。

用法（graphrag conda 环境）：
  python3 sz_zcjd_crawler.py --list-only     # 只枚举 + 匹配统计，不下载
  python3 sz_zcjd_crawler.py --limit 10      # 试爬 10 篇命中
  python3 sz_zcjd_crawler.py                 # 全量命中下载
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request

import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import config
import sz_parser as S
import sz_citation_extract as CE

BASE = "https://shenzhen.chinatax.gov.cn"
ZCJD_LIST = BASE + "/sztax/zcwj/zcjd/"
SOURCE = "shenzhen"
REGION = "深圳市"
LEVEL = "市级"
CHANNEL_CODE = "zcjd"
UA = {"User-Agent": config.UA}

# 列表项：<a href=".../zcjd/YYYYMM/32hex.shtml" title="...">
ITEM = re.compile(r'<a href="(/sztax/zcwj/zcjd/\d{6}/[0-9a-f]{32}\.shtml)"\s+title="([^"]*)"')
DETAIL_HREF = re.compile(r'/([0-9a-f]{32})\.shtml$')


def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(config.RETRY_TIMES):
        try:
            return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            if attempt == config.RETRY_TIMES - 1:
                raise
            time.sleep(config.RETRY_BACKOFF * (attempt + 1))
        except Exception as e:
            if attempt == config.RETRY_TIMES - 1:
                raise
            time.sleep(config.RETRY_BACKOFF * (attempt + 1))
    raise RuntimeError("unreachable")


def list_all():
    """枚举全部 zcjd 解读 (title, url, uuid)，404 判停。"""
    items, page = [], 1
    while True:
        url = ZCJD_LIST + ("common_list.shtml" if page == 1 else f"common_list_{page}.shtml")
        try:
            html = http_get(url)
        except urllib.error.HTTPError:
            break
        found = ITEM.findall(html)
        if not found:
            break
        seen = set()
        for href, title in found:
            if href in seen:
                continue
            seen.add(href)
            m = DETAIL_HREF.search(href)
            items.append({
                "uuid": m.group(1) if m else None,
                "title": title.strip(),
                "url": href if href.startswith("http") else BASE + href,
            })
        page += 1
        time.sleep(config.REQUEST_DELAY)
    return items


def build_indexes(cur):
    """标题索引 title2[norm(title)]=(doc_id, article_id, source) + 广东文号 wh2。"""
    cur.execute("SELECT id, article_id, title, source, raw_meta FROM documents WHERE article_id IS NOT NULL")
    title2, wh2 = {}, {}
    for did, aid, t, src, rm in cur.fetchall():
        tn = CE.norm(t)
        if tn and tn not in title2:
            title2[tn] = (did, aid, src)
        if src == 'guangdong' and rm:
            try:
                dn = CE.norm(json.loads(rm).get('doc_number'))
                if dn and dn not in wh2:
                    wh2[dn] = (did, aid, src)
            except Exception:
                pass
    return title2, wh2


def match_doc(title, title2, wh2):
    """解读标题 → 命中的被解读文档 (doc_id, article_id, source) 或 None。"""
    m = re.search(r'《([^》]+)》', title)
    if not m:
        return None
    inner = m.group(1)
    hit = title2.get(CE.norm(inner))
    if hit:
        return hit
    wh = CE.parse_wh(inner)
    if wh and wh in wh2:
        return wh2[wh]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-only", action="store_true", help="只枚举 + 匹配统计，不下载")
    ap.add_argument("--limit", type=int, default=None, help="只下载前 N 篇命中")
    args = ap.parse_args()

    items = list_all()
    print(f"[list] 共 {len(items)} 篇解读")

    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    title2, wh2 = build_indexes(cur)
    print(f"[idx] 标题索引 {len(title2)} / 文号索引 {len(wh2)}")

    matched, unmatched = [], []
    for it in items:
        hit = match_doc(it["title"], title2, wh2)
        if hit:
            matched.append((it, hit))
        else:
            unmatched.append(it)
    print(f"[match] 可定位 {len(matched)} / {len(items)}；不可定位 {len(unmatched)}")

    if args.list_only:
        print("\n不可定位样本(前 20)：")
        for it in unmatched[:20]:
            print(f"  ✗ {it['title'][:56]}")
        return

    if args.limit:
        matched = matched[:args.limit]

    n_ok = n_nocontent = n_fail = 0
    for it, (doc_id, aid, src) in matched:
        try:
            html = http_get(it["url"])
            content = S.parse_content(html, it["url"], it["uuid"])
            content_html = content["content_html"]
            # 解读正文
            cur.execute("""
                INSERT INTO interpretations
                  (source, article_id, title, channel_code, url, region, level, content_html, in_graph)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0)
                ON DUPLICATE KEY UPDATE
                  title=VALUES(title), url=VALUES(url), region=VALUES(region),
                  level=VALUES(level), content_html=VALUES(content_html)
            """, (SOURCE, it["uuid"], it["title"], CHANNEL_CODE, it["url"],
                  REGION, LEVEL, content_html))
            cur.execute("SELECT id FROM interpretations WHERE source=%s AND article_id=%s",
                        (SOURCE, it["uuid"]))
            iid = cur.fetchone()[0]
            # 链接到被解读文档
            cur.execute("""
                INSERT IGNORE INTO related_interpretations
                  (document_id, title, url, article_id, interpretation_id)
                VALUES (%s,%s,%s,%s,%s)
            """, (doc_id, it["title"], it["url"], it["uuid"], iid))
            n_ok += 1
            if content_html is None:
                n_nocontent += 1
                print(f"[no-content] {it['uuid'][:8]} 《{it['title'][:32]}》")
            else:
                print(f"[ok] {it['uuid'][:8]} → doc{src}:{aid} 《{it['title'][:32]}》")
        except Exception as e:
            n_fail += 1
            print(f"[fail] {it['uuid']}: {str(e)[:100]}")
        time.sleep(config.REQUEST_DELAY)

    cur.close(); conn.close()
    print(f"[done] 命中下载 {n_ok}（无正文 {n_nocontent}）/ 失败 {n_fail}；跳过不可定位 {len(unmatched)}")


if __name__ == '__main__':
    main()
