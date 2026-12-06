"""扫描无层级文档，出「补充分拆」清单。

对每份无层级文档：清洗成纯文本 → 用综合正则（章/节/条/款/项，中文+阿拉伯，
各种括号/点号，行首匹配）本地匹配层级标记 → 输出建议补充分拆的清单。

行首匹配（re.match）而非全文 re.search，避免把「根据税法第八条」这种交叉引用当结构。
"""
import sys
import re
from collections import Counter, defaultdict
from bs4 import BeautifulSoup
import pymysql

sys.path.insert(0, '.')
import config

CN = '一二三四五六七八九十百零'
N = f'[{CN}0-9]'


def text_lines(html):
    soup = BeautifulSoup(html or '', 'html.parser')
    arc = soup.select_one('.arc_cont') or soup
    for br in arc.find_all('br'):
        br.replace_with('\n')
    text = arc.get_text(' ')
    lines = [re.sub(r'\s+', ' ', l).strip() for l in text.split('\n')]
    return [l for l in lines if l]


def level_of(line):
    """判断一行开头是哪个层级标记（None=无）。"""
    t = re.sub(r'\s+', '', line)
    if re.match(rf'^第{N}+章', t): return '章'
    if re.match(rf'^第{N}+节', t): return '节'
    if re.match(rf'^第{N}+条', t): return '条'
    if re.match(rf'^{N}+[、.]', t): return '款'
    if re.match(rf'^[（(]{N}+[）)]', t): return '项'
    return None


def classify(html):
    """综合分类：章/节/条/款/项，中文+阿拉伯，行首匹配。"""
    hc = hs = ha = hn = hx = False
    for line in text_lines(html):
        lv = level_of(line)
        if lv == '章': hc = True
        elif lv == '节': hs = True
        elif lv == '条': ha = True
        elif lv == '款': hn = True
        elif lv == '项': hx = True
    if hc and ha: return '章条型'
    if hc and (hn or hx): return '混合'
    if hc: return '章条型'
    if ha: return '条型'
    if hn or hx: return '一二三型'
    return '无层级'


def main(out=None):
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute("SELECT id, article_id, title, content_html FROM documents WHERE structure_type='无层级'")
    rows = cur.fetchall()
    cur.close(); conn.close()

    results = []  # (did, article_id, title, new_type, levels, n_lines)
    for did, aid, title, html in rows:
        new = classify(html)
        if new != '无层级':
            levels = [level_of(l) for l in text_lines(html)]
            lv_set = sorted(set(x for x in levels if x))
            results.append((did, aid, title, new, lv_set))

    print(f"=== 无层级 {len(rows)} 份，建议补充分拆 {len(results)} 份 ===")
    by_type = Counter(r[3] for r in results)
    for k, n in by_type.most_common():
        print(f"  {k}: {n}")
    print("\n=== 清单 ===")
    for did, aid, title, new, lv_set in results:
        print(f"  doc{did} article_id={aid} → {new} [{'/'.join(lv_set)}] 《{str(title)[:38]}》")

    if out:
        with open(out, 'w', encoding='utf-8') as f:
            for did, aid, title, new, lv_set in results:
                f.write(f"{did}\t{aid}\t{new}\t{'/'.join(lv_set)}\t{title}\n")
        print(f"\n已写清单到 {out}")

    return results


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=None, help='输出清单到文件')
    args = ap.parse_args()
    main(args.out)
