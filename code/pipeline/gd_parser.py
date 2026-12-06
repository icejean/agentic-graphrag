"""广东站正文/解读页解析：从 guangdong.chinatax.gov.cn 正文页提取结构化信息。

与全国 parser.py 的差异：
  - 正文容器 #zoomcon（非 .arc_cont）
  - 无 articleId meta，article_id 从 URL content_<uuid>.shtml 提取
  - 元数据：meta ArticleTitle/PubDate/ContentSource + div.memo(发文字号) + #lawfwrq(发文日期) + .yxx(效力)
  - 附件 div.relAtt、政策解读 div.xgjd；「相关政策文件」div.xgwj 是 JS 动态空占位，不抓
  - 正文无内联 <a> 交叉引用（广东无 CITES 边）
"""
import re
from bs4 import BeautifulSoup
from urllib.parse import urljoin


def article_id_from_url(url):
    """从 /gdsw/.../content_<uuid>.shtml 提取 UUID。"""
    m = re.search(r'/content_([0-9a-f]{32})\.shtml', url or '')
    return m.group(1) if m else None


def channel_code_from_path(href):
    """从 /gdsw/<栏目>/... 提取栏目段（ssfggds/gfxwyfs/zjfg...）。"""
    m = re.search(r'/gdsw/([^/]+)/', href or '')
    return m.group(1) if m else None


def parse_content(html, url, article_id=None):
    """解析正文页 HTML，返回 dict。url 用于解析相对附件路径。"""
    soup = BeautifulSoup(html, 'html.parser')
    if article_id is None:
        article_id = article_id_from_url(url)

    def meta(name):
        m = soup.select_one(f'meta[name="{name}"]')
        return m.get('content') if m else None

    # 正文容器
    zc = soup.select_one('#zoomcon')
    content_html = str(zc) if zc else None

    # 效力（.yxx 有效/失效/废止…）
    effect_level = None
    yxx = soup.select_one('.yxx')
    if yxx:
        effect_level = yxx.get_text(strip=True)

    # 发文日期（#lawfwrq，回退 meta PubDate）
    publish_date = None
    fwrq = soup.select_one('#lawfwrq')
    if fwrq:
        publish_date = fwrq.get_text(strip=True)
    if not publish_date:
        publish_date = meta('PubDate')

    # 发文字号（div.memo，如「国家税务总局广东省税务局公告2026年第2号」）
    doc_number = None
    memo = soup.select_one('.memo')
    if memo:
        doc_number = memo.get_text(' ', strip=True).strip()

    # 附件（两处：div.relAtt + 正文 #zoomcon 内联 /files/ 链接——转发文的被转发文件常内联在正文）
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

    # 正文内联附件链接（排除法规内容页/外链，只留 /files/ 或已知扩展名）
    if zc:
        for a in zc.find_all('a', href=True):
            href = a['href'].strip()
            if '/files/' in href or re.search(r'\.(doc|docx|xls|xlsx|pdf|zip|rar|wps|et|ppt|pptx)$', href.lower()):
                _add_att(href, a.get_text(' ', strip=True).strip())

    # 政策解读（div.xgjd，wzjd 文字解读链接）
    interpretations = []
    xgjd = soup.select_one('div.xgjd')
    if xgjd:
        for a in xgjd.find_all('a', href=True):
            href = a['href'].strip()
            if not href or '/wzjd/' not in href:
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
