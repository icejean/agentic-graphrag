"""深圳站正文/解读页解析：从 shenzhen.chinatax.gov.cn 正文页提取结构化信息。

与 gd_parser.py 的差异（同套 chinatax CMS，仅 URL 形态 + 解读栏目不同）：
  - article_id 从 URL 末段 /<32位hex>.shtml 提取（无 content_ 前缀）
  - 栏目段从 /zcfgk/<栏目>/ 提取（dfzcfgk=地方政策法规库）
  - 政策解读链接栏目是 /zcjd/（gd 是 /wzjd/）
  - 正文容器 #zoomcon、meta ArticleTitle/PubDate/ContentSource、附件 div.relAtt、
    政策解读 div.xgjd 均与广东一致，直接复用
  - 列表 .fwh / 详情 .memo 发文字号为空、效力 .yxx 多数无 → doc_number/effect_level 留 None
"""
import re
from bs4 import BeautifulSoup
from urllib.parse import urljoin


def article_id_from_url(url):
    """从 /.../dfzcfgk/202610/<32位hex>.shtml 提取 UUID（末段）。"""
    m = re.search(r'/([0-9a-f]{32})\.shtml', url or '')
    return m.group(1) if m else None


def channel_code_from_path(href):
    """从 /sztax/zcwj/zcfgk/<栏目>/... 提取栏目段（dfzcfgk=地方政策法规库）。"""
    m = re.search(r'/zcfgk/([^/]+)/', href or '')
    return m.group(1) if m else None


def parse_content(html, url, article_id=None):
    """解析正文页 HTML，返回 dict。url 用于解析相对附件/解读路径。"""
    soup = BeautifulSoup(html, 'html.parser')
    if article_id is None:
        article_id = article_id_from_url(url)

    def meta(name):
        m = soup.select_one(f'meta[name="{name}"]')
        return m.get('content') if m else None

    # 正文容器
    zc = soup.select_one('#zoomcon')
    content_html = str(zc) if zc else None

    # 效力（gd 用 .yxx；深圳多数页面无 .yxx，返回 None）
    effect_level = None
    yxx = soup.select_one('.yxx')
    if yxx:
        effect_level = yxx.get_text(strip=True)

    # 发文日期（#lawfwrq 深圳无，回退 meta PubDate）
    publish_date = None
    fwrq = soup.select_one('#lawfwrq')
    if fwrq:
        publish_date = fwrq.get_text(strip=True)
    if not publish_date:
        publish_date = meta('PubDate')

    # 发文字号（.memo 深圳多为空，留 None）
    doc_number = None
    memo = soup.select_one('.memo')
    if memo:
        doc_number = memo.get_text(' ', strip=True).strip() or None

    # 附件（div.relAtt + 正文内联 /files/）
    attachments = []
    _seen_href = set()

    def _add_att(href, txt):
        if not href or href in _seen_href:
            return
        _seen_href.add(href)
        attachments.append({
            'filename': txt or href.rstrip('/').split('/')[-1],
            'url': urljoin(url, href),
            'file_type': '.' + href.lower().rsplit('.', 1)[-1] if '.' in href else '',
        })

    relatt = soup.select_one('div.relAtt')
    if relatt:
        for a in relatt.find_all('a', href=True):
            _add_att(a['href'].strip(), a.get_text(' ', strip=True).strip())

    if zc:
        for a in zc.find_all('a', href=True):
            href = a['href'].strip()
            if '/files/' in href or re.search(r'\.(doc|docx|xls|xlsx|pdf|zip|rar|wps|et|ppt|pptx)$', href.lower()):
                _add_att(href, a.get_text(' ', strip=True).strip())

    # 政策解读（div.xgjd，/zcjd/ 文字解读链接）
    interpretations = []
    xgjd = soup.select_one('div.xgjd')
    if xgjd:
        for a in xgjd.find_all('a', href=True):
            href = a['href'].strip()
            if not href or '/zcjd/' not in href:
                continue
            interpretations.append({
                'article_id': article_id_from_url(href),
                'title': a.get_text(' ', strip=True).strip(),
                'url': urljoin(url, href),
            })

    return {
        'article_id': article_id,
        'title': meta('ArticleTitle'),
        'content_source': meta('ContentSource'),
        'doc_number': doc_number,
        'effect_level': effect_level,
        'publish_date': publish_date,
        'content_html': content_html,
        'attachments': attachments,
        'interpretations': interpretations,
    }
