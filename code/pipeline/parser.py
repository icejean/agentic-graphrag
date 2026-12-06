"""正文页解析：从 fgk.chinatax.gov.cn 正文页 HTML 提取结构化信息。

输出：
- article_id（<meta name="articleId">）
- effect_level（<span class="xg">全文有效/部分有效/...）
- issue_date（成文日期）
- content_html（<div class="arc_cont"> 原始 HTML，含内联引用、附件链接）
- inline_refs[]（正文内指向其它法规的内联 <a> 交叉引用）
- attachments[]（附件链接）

粒度/层级列一律不在此解析（留待 P1.5 结构普查 + P2 回填）。
"""
import re
from bs4 import BeautifulSoup


def extract_article_id(html):
    m = re.search(r'<meta name="articleId" content="([^"]+)"', html)
    return m.group(1) if m else None


def _article_id_from_url(url):
    m = re.search(r'/c(\d+)/content\.html', url or '')
    return m.group(1) if m else None


def _parent_text(a):
    p = a.find_parent('p')
    if p is None:
        return None
    return re.sub(r'\s+', ' ', p.get_text(' ', strip=True)).strip()


def parse_content(html):
    """解析正文页 HTML，返回 dict。"""
    soup = BeautifulSoup(html, 'html.parser')
    out = {
        'article_id': extract_article_id(html),
        'effect_level': None,
        'issue_date': None,
        'content_html': None,
        'inline_refs': [],
        'attachments': [],
    }

    # 效力状态 + 成文日期
    xg = soup.select_one('.arc_date .xg')
    if xg:
        out['effect_level'] = xg.get_text(strip=True)
    dt = soup.select_one('.arc_date .date')
    if dt:
        t = dt.get_text(strip=True)
        m = re.search(r'成文日期[:：]\s*([^\s]+)', t)
        if m:
            out['issue_date'] = m.group(1)

    # 正文
    arc = soup.select_one('.arc_cont')
    if arc is not None:
        out['content_html'] = str(arc)
        ch = out['content_html']
        for a in arc.find_all('a', href=True):
            href = a['href'].strip()
            txt = re.sub(r'\s+', ' ', a.get_text(' ', strip=True)).strip()
            if '/zcfgk/' in href and '/content.html' in href:
                out['inline_refs'].append({
                    'ref_text': txt,
                    'ref_context': _parent_text(a),
                    'target_url': href,
                    'target_article_id': _article_id_from_url(href),
                    'position': ch.find(href),
                })
            elif ('/files/' in href
                  or href.lower().endswith(('.doc', '.docx', '.pdf', '.xls', '.xlsx', '.zip'))):
                out['attachments'].append({
                    'filename': txt or href.rstrip('/').split('/')[-1],
                    'url': href,
                    'file_type': '.' + href.lower().rsplit('.', 1)[-1] if '.' in href else '',
                })

    return out
