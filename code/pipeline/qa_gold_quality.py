"""qa_gold_quality.py — 评估 gold 质量：LLM 判内容形态+抽核心法规 → 机械校验可回答案性+时效性 → 标记。

硬门槛（三条一票否决，Jean 11-26 定）：
  1. 内容形态   ：form=「转贴」（答案=条文逐字转贴无综合）→ 拒 verbatim
  2. 可回答案性 ：core_regs 有任一条不在 KG → 拒 unanswerable
  3. 操作流程   ：form=「操作」（电子税务局 how-to，法规 KG 答不了）→ 拒 operational

时效性【单独标记，不拒】（Jean 11-26）：核心法规命中文档 effect_level 含「废止/失效/无效」→
  gold_outdated=1（qualified 仍=1）。这类 gold 是「时空护栏/独立验证」专项测试用例：
  轻档无时空护栏会检索到废止法规（踩坑），重档独立验证会发现并自动修正（但用新文件、答案与旧 gold 不同）。

判定口径（Jean）：核心法规【可能多条】，全部核心法规在 KG 即可（附带提及/背景法规不算）。

标记：gold_qualified=1 通过 / 0 不通过 / NULL 未评；gold_reason 记硬拒原因；
  gold_outdated=1 时效性专项（可回答案但引废止法规）；gold_core_regs 记抽出的核心法规。

用法（graphrag conda 环境）：
  python3 qa_gold_quality.py --limit 30            # 试评 30 条（校准）
  python3 qa_gold_quality.py --source shenzhen     # 只评某源
  python3 qa_gold_quality.py --show                # 只看已评结果统计，不评
  python3 qa_gold_quality.py                       # 全量（只评 gold_qualified IS NULL，断点续跑）
"""
import argparse
import json
import re
import sys
import time
import urllib.request

import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import config
import sz_citation_extract as CE

_OPENCLAW = '/home/ubuntu/.openclaw/openclaw.json'
_MODEL = 'deepseek-v4-flash'
OUTDATED_KEYS = ('废止', '失效', '无效')
MISSING = object()  # 「真缺」哨兵，区别于「命中但 effect_level=None」


def _load_deepseek():
    return json.load(open(_OPENCLAW))['models']['providers']['deepseek']


def call_llm(prompt, retries=3):
    cfg = _load_deepseek()
    url = cfg['baseUrl'].rstrip('/') + '/v1/chat/completions'
    body = {'model': _MODEL, 'messages': [{'role': 'user', 'content': prompt}]}
    if 'v4' in _MODEL:
        body['reasoning_effort'] = 'none'
    data = json.dumps(body).encode()
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers={
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + cfg['apiKey'],
            })
            with urllib.request.urlopen(req, timeout=300) as r:
                resp = json.loads(r.read().decode())
            return resp['choices'][0]['message']['content'].strip()
        except Exception as e:
            if i == retries - 1:
                raise
            time.sleep(2 * (i + 1))


PROMPT = """你是税收问答 gold 质量评估器。判断这条问答是否适合作为知识图谱检索评测的 gold（用于检验 KG 能否检索到正确法规并回答）。

只输出 JSON，不要任何其它文字、不要 markdown 代码块：
{"form": "综合"|"转贴"|"操作", "core_regs": ["《...》", "..."]}

- form：答案内容形态。
  「转贴」=答案是某法规条文的逐字转贴，没有把规定转译/归纳/适用到所问的具体情境；
  「综合」=答案给出实质规则/结论（复述/归纳/适用/判断，含「因此/需区分情形/若…则/应…」这类综合结论）；
  「操作」=答案讲系统/流程操作步骤（如电子税务局如何办理），非法律规则。
- core_regs：支撑【最终结论】的核心法规标题（用《》括起、与原文一致），
  排除附带提及、背景说明、比较对照用的法规；可能有多条；
  若答案无任何法规依据（纯操作步骤/常识），给空数组 []。

问题：[[QUESTION]]
答案：[[ANSWER]]"""


def judge(question, answer):
    prompt = (PROMPT.replace('[[QUESTION]]', question)
                   .replace('[[ANSWER]]', (answer or '')[:1000]))
    out = call_llm(prompt)
    m = re.search(r'\{.*\}', out, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except Exception:
        return None
    form = (d.get('form') or '').strip()
    core = d.get('core_regs') or []
    if isinstance(core, str):
        core = [core]
    core = [str(x).strip() for x in core if str(x).strip()]
    return form, core


def ensure_columns(cur):
    cur.execute("SELECT column_name FROM information_schema.columns "
                "WHERE table_schema=DATABASE() AND table_name='qa_gold'")
    cols = {r[0] for r in cur.fetchall()}
    if 'gold_qualified' not in cols:
        cur.execute("ALTER TABLE qa_gold ADD COLUMN gold_qualified TINYINT(1) NULL")
    if 'gold_reason' not in cols:
        cur.execute("ALTER TABLE qa_gold ADD COLUMN gold_reason VARCHAR(64) NULL")
    if 'gold_core_regs' not in cols:
        cur.execute("ALTER TABLE qa_gold ADD COLUMN gold_core_regs JSON NULL")
    if 'gold_outdated' not in cols:
        cur.execute("ALTER TABLE qa_gold ADD COLUMN gold_outdated TINYINT(1) NULL")


def build_index(cur):
    """title2[norm(title)]=(effect_level) + wh2[norm(文号)]=(effect_level) + title_list(包含匹配用)。"""
    cur.execute("SELECT title, effect_level, raw_meta, source FROM documents WHERE article_id IS NOT NULL")
    title2, wh2, title_list = {}, {}, []
    for t, eff, rm, src in cur.fetchall():
        tn = CE.norm(t)
        if tn and tn not in title2:
            title2[tn] = eff
            title_list.append((tn, eff))
        if src == 'guangdong' and rm:
            try:
                dn = CE.norm(json.loads(rm).get('doc_number'))
                if dn and dn not in wh2:
                    wh2[dn] = eff
            except Exception:
                pass
    return title2, wh2, title_list


def resolve(core_reg, title2, wh2, title_list):
    """单条核心法规 → 命中文档的 effect_level（可能 None=效力未知）或 MISSING（真缺）。

    匹配口径：去尾部文号 → 太短跳过 → 精确 → 文号 → 包含（提取标题是文档标题的子串，
    兜底缩写「企业所得税法」vs「中华人民共和国企业所得税法」）。
    返回 MISSING 仅当「真缺」；命中但 effect_level=None 返回 None（≠MISSING，不误判为缺）。
    """
    inner = core_reg.strip('《》').strip()
    inner = re.sub(r'[（(]\s*\d{4}\s*年?\s*第?\s*\d*\s*号\s*[）)]\s*$', '', inner)
    n = CE.norm(inner)
    if not n or len(n) < 6:
        return ''  # 太短/空（如「公告」），噪声，不视为缺
    if n in title2:
        return title2[n]
    wh = CE.parse_wh(inner)
    if wh and wh in wh2:
        return wh2[wh]
    for tn, eff in title_list:  # 包含匹配（子串兜底）
        if n in tn:
            return eff
    return MISSING


def classify(form, core_regs, title2, wh2, title_list):
    """返回 (qualified, reason, outdated)。

    - verbatim / operational / unanswerable → 硬拒（qualified=0）
    - 引废止法规 → qualified=1 但 outdated=1（单独标，供时空护栏/独立验证专项评估）
    - core_regs 空（未引法规的规则描述）不拒——规则可能仍在 KG（如平台信息报送）
    """
    if form == '转贴':
        return 0, 'verbatim', 0
    if form == '操作':
        return 0, 'operational', 0
    outdated = 0
    for r in core_regs:
        eff = resolve(r, title2, wh2, title_list)
        if eff is MISSING:
            return 0, 'unanswerable', 0  # 引用了 KG 没有的法规
        if (eff or '') and any(k in eff for k in OUTDATED_KEYS):
            outdated = 1
    return 1, None, outdated


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=None, help='试评 N 条')
    ap.add_argument('--source', type=str, default=None, help='只评某 source')
    ap.add_argument('--show', action='store_true', help='只看统计不评')
    ap.add_argument('--reset', action='store_true', help='清空 gold_qualified 重评')
    args = ap.parse_args()

    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    ensure_columns(cur)

    if args.reset:
        cur.execute("UPDATE qa_gold SET gold_qualified=NULL, gold_reason=NULL, gold_core_regs=NULL, gold_outdated=NULL")
        print(f"[reset] 清空 {cur.rowcount} 条 gold_qualified")
        return

    if args.show:
        _show_stats(cur)
        return

    title2, wh2, title_list = build_index(cur)
    print(f"[idx] 标题 {len(title2)} / 文号 {len(wh2)}")

    sql = "SELECT id, question, answer, source FROM qa_gold WHERE gold_qualified IS NULL"
    params = []
    if args.source:
        sql += " AND source=%s"
        params.append(args.source)
    sql += " ORDER BY id"
    if args.limit:
        sql += " LIMIT %s"
        params.append(args.limit)
    cur.execute(sql, params)
    rows = cur.fetchall()
    print(f"[eval] 待评 {len(rows)} 条（model={_MODEL}）")

    stats = {}
    t0 = time.time()
    for i, (qid, q, a, src) in enumerate(rows, 1):
        try:
            r = judge(q, a)
        except Exception as e:
            print(f"  [{qid}] 判失败: {str(e)[:80]}")
            continue
        if r is None:
            print(f"  [{qid}] 输出无法解析，跳过")
            continue
        form, core = r
        qualified, reason, outdated = classify(form, core, title2, wh2, title_list)
        cur.execute("UPDATE qa_gold SET gold_qualified=%s, gold_reason=%s, gold_core_regs=%s, gold_outdated=%s WHERE id=%s",
                    (qualified, reason, json.dumps(core, ensure_ascii=False), outdated, qid))
        key = 'qualified·outdated' if outdated else (reason or 'qualified')
        stats[key] = stats.get(key, 0) + 1
        if i % 20 == 0:
            print(f"  已评 {i}/{len(rows)}（{time.time()-t0:.0f}s）累计 {stats}", flush=True)

    conn.close()
    print(f"[done] 本批评完 {len(rows)} 条，耗时 {time.time()-t0:.0f}s")
    print(f"  分布: {stats}")


def _show_stats(cur):
    cur.execute("""SELECT source, gold_qualified, gold_outdated, gold_reason, COUNT(*)
                   FROM qa_gold WHERE gold_qualified IS NOT NULL
                   GROUP BY source, gold_qualified, gold_outdated, gold_reason
                   ORDER BY source, gold_qualified, gold_outdated, COUNT(*) DESC""")
    print("已评结果（source / qualified / outdated / reason / 数量）:")
    for src, q, od, reason, n in cur.fetchall():
        print(f"  {src:10s} qualified={q} outdated={od} reason={reason!r:14s} {n}")
    cur.execute("SELECT COUNT(*) FROM qa_gold WHERE gold_qualified IS NULL")
    print(f"未评 {cur.fetchone()[0]} 条")


if __name__ == '__main__':
    main()
