"""补抓广东正文内联附件：重扫已爬 content_html，把正文 /files/ 链接补进 attachments。

背景：gd_parser 初版只抓 div.relAtt，漏了正文 #zoomcon 里的内联附件（转发文的被转发文件 .doc 等，
实测 ~321 个）。本脚本只读 content_html 重解析、按 (document_id, url) 去重补插，不碰网络、不碰全国数据。

用法：python3 backfill_gd_attachments.py [--apply]   # 默认 dry-run 打印缺口
"""
import sys
import pymysql

sys.path.insert(0, '.')
import config
import gd_parser as G

SOURCE = "guangdong"


def main(apply=False):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    cur.execute("SELECT id, url, content_html FROM documents WHERE source=%s", (SOURCE,))
    docs = cur.fetchall()
    print(f"[backfill] 重扫 {len(docs)} 份广东文档")

    added = 0
    docs_with_new = 0
    for did, url, html in docs:
        if not html:
            continue
        parsed = G.parse_content(html, url)  # url 用于解析相对附件路径
        want = parsed['attachments']
        if not want:
            continue
        cur.execute("SELECT url FROM attachments WHERE document_id=%s", (did,))
        existing = {r[0] for r in cur.fetchall()}
        missing = [a for a in want if a['url'] not in existing]
        if not missing:
            continue
        docs_with_new += 1
        for a in missing:
            if apply:
                cur.execute("INSERT INTO attachments (document_id, filename, url, file_type) "
                            "VALUES (%s,%s,%s,%s)",
                            (did, a['filename'], a['url'], a['file_type']))
            added += 1
        if not apply and docs_with_new <= 5:
            print(f"  doc{did}: +{len(missing)} 附件, 例 {missing[0]['filename'][:40]}")

    cur.close(); conn.close()
    print(f"[backfill] {'补插' if apply else 'dry-run'}：{docs_with_new} 份文档缺 {added} 个内联附件")
    if not apply:
        print("[backfill] 加 --apply 才落库")


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    main(apply=args.apply)
