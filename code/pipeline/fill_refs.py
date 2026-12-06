"""inline_refs 粒度回填：source_clause_id / target_clause_id + granularity 字符串。

- source：ref_context 空白归一后子串命中源文档 clause（LLM 会重排《》周围空格，须去空白比）。
  命中 clause 填 source_clause_id；granularity = seq（无 seq 的引言/落款填「引言/落款」）。
- target：ref_context 里解析第一个「第X条」（中文/阿拉伯数字），在目标文档定位该条填
  target_clause_id + granularity=「第X条」；无「第X条」的填 granularity=「全文」。
- 款/项级定位留二步。填不上的列留 NULL。

用法：python3 fill_refs.py [--apply]
"""
import sys
import re
from collections import defaultdict
import pymysql

sys.path.insert(0, '.')
import config

CN = '一二三四五六七八九十百零'


def cn_to_int(s):
    """中文数字 → int（支持 一二/十/百/千，如 一百二十六 → 126）。"""
    m = {'零': 0, '一': 1, '二': 2, '三': 3, '四': 4, '五': 5,
         '六': 6, '七': 7, '八': 8, '九': 9}
    if not s:
        return None
    total = 0
    section = 0
    num = 0
    for ch in s:
        if ch in m:
            num = m[ch]
        elif ch == '十':
            section += (num or 1) * 10
            num = 0
        elif ch == '百':
            section += (num or 1) * 100
            num = 0
        elif ch == '千':
            section += (num or 1) * 1000
            num = 0
        else:
            return None
    return total + section + num


def parse_tiao_num(s):
    """从文本解析第一个「第X条」的 X（返回 int 或 None）。"""
    m = re.search(r'第\s*([0-9]+|[一二三四五六七八九十百零]+)\s*条', s or '')
    if not m:
        return None
    g = m.group(1)
    if g.isdigit():
        return int(g)
    return cn_to_int(g)


def parse_tiao_after(text, anchor):
    """解析 anchor(ref_text 《...》) 之后第一个「第X条」的 X。

    段落常同时引多部法（"根据《A法》第3条、《B法》第5条"），取第一个「第X条」会
    错取成别的法的条号；锚定到 ref_text 之后才取到本引用自己的条号。
    """
    if not text:
        return None
    if anchor:
        pos = text.find(anchor)
        if pos >= 0:
            tail = text[pos + len(anchor):]
            # 截到「及」(及其实施条例/细则)、句末(。；)：
            # 「《X法》及其实施条例…第28条」的 28 属于别处，不能当成《X法》的条号。
            # 不放「《」「、」——「《A》第3条、《B》第5条」取首个(3)，「《A》、《B》第5条」共享(5)。
            m = re.search(r'[及。；]', tail)
            if m:
                tail = tail[:m.start()]
            return parse_tiao_num(tail)
    return parse_tiao_num(text)


def kuan_num(seq):
    """解析「X、」款号（中文/阿拉伯 → int）。一二三型文档用「一、二、三」编号，
    引用里常写成「第X条」，实际对应「X、」款。"""
    if not seq:
        return None
    s = re.sub(r'\s+', '', seq)
    m = re.match(rf'^([{CN}0-9]+)、', s)
    if not m:
        return None
    g = m.group(1)
    return int(g) if g.isdigit() else cn_to_int(g)


def norm(s):
    return re.sub(r'\s+', '', s or '')


def main(apply=False, only_null=False):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=not apply)
    cur = conn.cursor()

    # 1. 加列（幂等）
    for col in ('source_clause_id', 'target_clause_id'):
        cur.execute(f"SELECT COUNT(*) FROM information_schema.columns "
                    f"WHERE table_schema='tax_regulation' AND table_name='inline_refs' AND column_name='{col}'")
        if cur.fetchone()[0] == 0:
            cur.execute(f"ALTER TABLE inline_refs ADD COLUMN {col} BIGINT UNSIGNED NULL")

    # 2. 装载 clauses：doc -> list[(clause_id, seq, norm(seq+content), tiao_num, kuan_num)]
    cur.execute("SELECT document_id, id, seq, content FROM clauses_llm ORDER BY document_id, id")
    by_doc = defaultdict(list)
    for did, cid, seq, content in cur.fetchall():
        by_doc[did].append((cid, seq, norm((seq or '') + (content or '')),
                            parse_tiao_num(seq), kuan_num(seq)))

    # 3. 装载 target_article_id -> document_id
    cur.execute("SELECT article_id, id FROM documents")
    doc_by_aid = {aid: did for aid, did in cur.fetchall() if aid}

    # 4. 处理每条引用
    if only_null:
        cur.execute("SELECT id, document_id, ref_text, ref_context, target_article_id FROM inline_refs "
                    "WHERE source_clause_id IS NULL AND target_clause_id IS NULL "
                    "AND source_granularity IS NULL AND target_granularity IS NULL")
    else:
        cur.execute("SELECT id, document_id, ref_text, ref_context, target_article_id FROM inline_refs")
    refs = cur.fetchall()

    src_fill = tgt_fill = tgt_full = 0
    updates = []
    for rid, did, rt, ctx, taid in refs:
        # --- source ---
        src_id = None
        src_gran = None
        c = norm(ctx)
        hits = [cid for cid, seq, full, tn, kn in by_doc.get(did, []) if c and c in full]
        if len(hits) == 1:
            src_id = hits[0]
            # 找回 seq 描述 granularity
            seq = next(s for cid, s, f, tn, kn in by_doc[did] if cid == src_id)
            src_gran = seq if seq else None
            src_fill += 1
        # --- target ---
        tgt_id = None
        tgt_gran = None
        tgt_doc = doc_by_aid.get(taid)
        num = parse_tiao_after(ctx, rt)
        if num is not None and tgt_doc is not None:
            nodes = by_doc.get(tgt_doc, [])
            # 先按「第X条」匹配（中文/阿拉伯都归一成 int）
            cands = [cid for cid, seq, full, tn, kn in nodes if tn == num]
            if len(cands) == 1:
                tgt_id = cands[0]
            else:
                # 一二三型目标：引用「第X条」实指「X、」款（编号体系对不上）
                kcands = [cid for cid, seq, full, tn, kn in nodes if tn is None and kn == num]
                if len(kcands) == 1:
                    tgt_id = kcands[0]
            if tgt_id is not None:
                tgt_gran = next(s for cid, s, f, tn, kn in nodes if cid == tgt_id)
                tgt_fill += 1
        elif num is None and tgt_doc is not None:
            tgt_gran = '全文'
            tgt_full += 1

        updates.append((src_id, src_gran, tgt_id, tgt_gran, rid))

    n = len(refs)
    print(f"[fill] 总引用 {n}")
    print(f"  source 命中 {src_fill} ({src_fill/n*100:.0f}%)")
    print(f"  target 条级 {tgt_fill} ({tgt_fill/n*100:.0f}%)  全文 {tgt_full} ({tgt_full/n*100:.0f}%)")

    if not apply:
        print("[fill] dry-run，未落库。加 --apply 写入")
        return

    for src_id, src_gran, tgt_id, tgt_gran, rid in updates:
        cur.execute("UPDATE inline_refs SET source_clause_id=%s, source_granularity=%s, "
                    "target_clause_id=%s, target_granularity=%s WHERE id=%s",
                    (src_id, src_gran, tgt_id, tgt_gran, rid))
    conn.commit()
    print("[fill-done]")

    cur.close()
    conn.close()


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--only-null', action='store_true', help='只回填未处理的 refs（四列全 NULL）')
    args = ap.parse_args()
    main(apply=args.apply, only_null=args.only_null)
