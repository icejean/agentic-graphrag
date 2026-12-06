"""P2 文档层级拆分解析器：先 DOM 分片，后逐段清洗。

按 SPEC：空白归一 → 用「元素边界 + 文本标记 + style 缩进」分片 → 层级归类 → 前缀归父 → 逐段清洗（table→markdown）。
"""
import re
from html import unescape
from bs4 import BeautifulSoup

CN = '一二三四五六七八九十百零'


def _norm(t):
    """去全部空白（用于标记检测，修"第\n一条"拆行）。"""
    return re.sub(r'\s+', '', t)


def _seq(t, lvl):
    tn = _norm(t)
    if lvl == '款':
        m = re.match(f'^([{CN}]+)、', tn)
        return m.group(1) + '、' if m else None     # 编号款有号；缩进款无
    if lvl == '项':
        m = re.match(f'^（([{CN}]+)）', tn)
        return '（' + m.group(1) + '）' if m else None
    m = re.match(f'^第([{CN}]+){lvl}', tn)
    return '第' + m.group(1) + lvl if m else None


def _table_md(table):
    rows = []
    for tr in table.find_all('tr'):
        cells = [td.get_text(' ', strip=True) for td in tr.find_all(['td', 'th'])]
        rows.append(cells)
    if not rows:
        return ''
    ncol = max(len(r) for r in rows)
    lines = ['| ' + ' | '.join(r + [''] * (ncol - len(r))) + ' |' for r in rows]
    lines.insert(1, '| ' + ' | '.join(['---'] * ncol) + ' |')
    return '\n' + '\n'.join(lines) + '\n'


def _detect_level(text, indented):
    """检测层级。用 re.match（开头匹配），不用 re.search（避免命中正文内的"第三条"）。"""
    t = _norm(text)
    if re.match(f'^第[{CN}]+章', t):
        return '章'
    if re.match(f'^第[{CN}]+节', t):
        return '节'
    if re.match(f'^（[{CN}]+）', t):
        return '项'
    if re.match(f'^第[{CN}]+条', t):
        return '条'
    if re.match(f'^[{CN}]+、', t):
        return '款'          # 一二三型编号段
    if indented:
        return '款'          # 缩进段
    return None              # 续文，归父


def text_lines(content_html):
    """正文 → 干净行列表。**空格连 inline、换行连块**（<br>/块标签），
    覆盖 <p>/<div>/<span>+<br> 三种正文格式（旧版只查 <p>，漏 div/span）；
    <table> 转 markdown 表格（否则压平成流水账，丢行列关系）。"""
    soup = BeautifulSoup(content_html or '', 'html.parser')
    arc = soup.select_one('.arc_cont') or soup
    for br in arc.find_all('br'):
        br.replace_with('\n')
    for table in arc.find_all('table'):
        if len(table.find_all('td')) >= 2:   # 真数据表（多格）→ markdown
            table.replace_with(_table_md(table))
        else:                                # 布局表（单格 border=0 包裹正文）→ 解包取文本
            table.replace_with(table.get_text(' '))
    text = arc.get_text(' ')              # 空格连 inline，\n 保留块边界
    lines = [re.sub(r'\s+', ' ', l).strip() for l in text.split('\n')]
    return [l for l in lines if l]


def clean_html(content_html):
    """正文 → 纯文本（每块一行），与 text_lines 同口径。"""
    return '\n'.join(text_lines(content_html))


def classify_structure(content_html):
    """P1.5 结构分类：基于行首标记（re.match），不是整篇 re.search。"""
    has_chapter = has_article = has_numbered = False
    for raw in text_lines(content_html):
        t = _norm(raw)
        if re.match(f'^第[{CN}]+章', t):
            has_chapter = True
        elif re.match(f'^第[{CN}]+条', t):
            has_article = True
        elif re.match(f'^[{CN}]+、', t):
            has_numbered = True            # 款（一、）
        elif re.match(f'^（[{CN}]+）', t):
            has_numbered = True            # 项（（一））
    if has_chapter and has_article:
        return '章条型'          # 章+条（款/项是条的子层，不算混合）
    if has_chapter and has_numbered:      # 章 + 一二三（无条，款/项顶层）
        return '混合'
    if has_article:
        return '条型'
    if has_numbered:
        return '一二三型'
    return '无层级'


def parse(content_html, structure_type=''):
    """拆 content_html → clauses 列表 [{level, seq, content, parent_id, id}]。"""
    if structure_type == '无层级':
        return []      # 无层级不拆，全文留文档节点
    soup = BeautifulSoup(content_html or '', 'html.parser')
    arc = soup.select_one('.arc_cont') or soup

    # 提取块：保留前导空白用于缩进检测
    blocks = []
    for p in arc.find_all('p'):
        for t in p.find_all('table'):
            t.replace_with(_table_md(t))
        raw = p.get_text(' ')            # 不 strip，保留前导空白
        if not raw.strip():
            continue
        indented = ('text-indent' in (p.get('style') or '')) or raw.lstrip('\r\n\t ').startswith('　')
        txt = unescape(re.sub(r'\s+', ' ', raw)).strip()
        blocks.append((txt, indented))

    # 跳过目录段：从"目　录"行起，跳到第一个非缩进的章
    for i, (txt, indented) in enumerate(blocks):
        t = _norm(txt)
        if len(t) <= 3 and '目' in t and '录' in t:
            for j in range(i + 1, len(blocks)):
                if not blocks[j][1] and re.match(f'^第[{CN}]+章', _norm(blocks[j][0])):
                    blocks = blocks[j:]
                    break
            else:
                blocks = blocks[i + 1:]
            break

    clauses = []
    cur = {'章': None, '节': None, '条': None, '款': None}

    def _parent_of(lvl):
        if lvl == '节':
            return cur['章']
        if lvl == '条':
            return cur['节'] or cur['章']
        if lvl == '款':
            return cur['条']
        if lvl == '项':
            return cur['款'] or cur['条']
        return None

    for txt, indented in blocks:
        lvl = _detect_level(txt, indented)
        if lvl is None:
            # 前缀归父：续文并入当前节点
            for k in ('款', '条', '章'):
                if cur[k] is not None:
                    cur[k]['content'] += ' ' + txt
                    break
            continue
        parent = _parent_of(lvl)
        node = {'level': lvl, 'seq': _seq(txt, lvl), 'content': txt,
                'parent_id': parent['id'] if parent else None, 'id': len(clauses)}
        clauses.append(node)
        if lvl == '章':
            cur = {'章': node, '节': None, '条': None, '款': None}
        elif lvl == '节':
            cur['节'] = node; cur['条'] = None; cur['款'] = None
        elif lvl == '条':
            cur['条'] = node; cur['款'] = None
        elif lvl == '款':
            cur['款'] = node
        # 项 是叶，不更新 cur

    return _merge_tail(clauses)


def _is_attachment_cont(text):
    """附件续行：编号列表("1." "2、")、裸数字、或文件名(.doc/.pdf等)。"""
    t = _norm(text)
    if re.match(r'^\d+[\.、]', t):
        return True
    if re.match(r'^\d+$', t):
        return True
    if re.search(r'\.(doc|docx|pdf|xls|xlsx|wps|zip|rar|ppt)$', t):
        return True
    return False


# 发文单位机构名后缀（用于显式识别落款）
ORG_SUFFIX = r'(总局|总署|部|委|局|厅|署|办|会|司|院|行|中心|公司|联合社|组织)$'


def _is_issuer(text):
    """发文单位：短文本且以机构名后缀结尾。"""
    t = (text or '').strip()
    if not t or len(t) > 50:
        return False
    return bool(re.search(ORG_SUFFIX, t))


def _merge_tail(clauses):
    """合并文件尾部：附件块合并为 level='附件'，落款(发文单位+日期)合并为 level='落款'。

    尾部 = 结尾连续的「款且 seq=None」。按语义分组：
    - 特此…：保留（结束语）
    - 附件…：附件起始，后续编号/文件名块并入
    - 其余（发文单位+日期）：落款
    """
    if not clauses:
        return clauses
    tail_start = len(clauses)
    for i in range(len(clauses) - 1, -1, -1):
        c = clauses[i]
        if not (c['level'] == '款' and c['seq'] is None):
            tail_start = i + 1
            break
    tail = clauses[tail_start:]
    if not tail:
        return clauses
    groups = []  # [(kind, [nodes])]
    for c in tail:
        t = _norm(c['content'])
        if re.match(r'^特此', t) or re.match(r'^请.{0,6}执行', t):
            kind = '特此'          # 结束语（特此…/请…执行）
        elif re.match(r'^附件', t) or re.match(r'^附表', t):
            kind = '附件'
        elif groups and groups[-1][0] == '附件' and _is_attachment_cont(t):
            kind = '附件'
        elif _is_issuer(c['content']) or re.match(r'^\d{4}年\d{1,2}月\d{1,2}日', t):
            kind = '落款'          # 发文单位（机构名后缀）+ 日期
        else:
            kind = '落款'          # 兜底（其余尾部块归落款）
        if groups and groups[-1][0] == kind:
            groups[-1][1].append(c)
        else:
            groups.append([kind, [c]])
    new_tail = []
    for kind, nodes in groups:
        if kind in ('附件', '落款'):
            new_tail.append({'level': kind, 'seq': None,
                             'content': ' '.join(n['content'] for n in nodes),
                             'parent_id': None, 'id': None})
        else:  # 特此 保留原样
            new_tail.extend(nodes)
    merged = clauses[:tail_start] + new_tail
    for i, c in enumerate(merged):
        c['id'] = i
    return merged


def extract_toc(content_html):
    """提取目录段（"目　录" + 缩进章列表），返回纯文本；无目录返回 None。"""
    soup = BeautifulSoup(content_html or '', 'html.parser')
    arc = soup.select_one('.arc_cont') or soup
    blocks = []
    for p in arc.find_all('p'):
        raw = p.get_text(' ')
        if not raw.strip():
            continue
        indented = raw.lstrip('\r\n\t ').startswith('　')
        txt = re.sub(r'\s+', ' ', raw).strip()
        blocks.append((txt, indented))
    for i, (txt, indented) in enumerate(blocks):
        t = _norm(txt)
        if len(t) <= 3 and '目' in t and '录' in t:
            toc = []
            for j in range(i + 1, len(blocks)):
                txt2, ind2 = blocks[j]
                if not ind2:               # 第一个非缩进块 = 目录结束
                    break
                toc.append(txt2)
            return '\n'.join(toc) if toc else None
    return None


# 层级顺序（小的更高层）；父级必须比子级层级更高（或 None=文件），兼容变深度
ORDER = {'章': 0, '节': 1, '条': 2, '款': 3, '项': 4, '附件': 5, '落款': 5}


def check_split(clauses, structure_type):
    """确定性检查分拆结果，返回 [(problem_type, node_id, detail)]。

    只查「父级层级必须高于子级」（否则是乱序 bug）；不查重复序号（多附件文档
    各准则重编号是合法结构，重复章/条不算错）。
    """
    problems = []
    if structure_type == '无层级':
        if len(clauses) > 0:
            problems.append(('无层级不应有节点', -1, f'{len(clauses)} 个节点'))
        return problems
    by_id = {c['id']: c for c in clauses}
    for c in clauses:
        p = by_id.get(c['parent_id']) if c['parent_id'] is not None else None
        if p is None:
            continue                       # 顶层（文件），合法
        if ORDER.get(p['level'], 9) >= ORDER.get(c['level'], 9):
            problems.append(('父级非法', c['id'],
                             f"{c['level']}({c['seq']}) 父级={p['level']} 层级不高于子"))
    return problems
