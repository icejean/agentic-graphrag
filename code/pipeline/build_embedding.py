"""给税收 KG 节点建向量索引（bge-m3 / 1024 维 / COSINE）。

- __TAX_DOCUMENT__.title → title_embedding（快）
- __TAX_ITEM__.content → content_embedding（慢，含整篇负数 clause_id 节点）

用法：
  python3 build_embedding.py --target title|content              # 全量（读 MySQL）
  python3 build_embedding.py --target title|content --missing     # 增量：只 embed 缺向量的节点（读 Neo4j）
"""
import sys
import json
import argparse
import urllib.request

import pymysql
from neo4j import GraphDatabase

sys.path.insert(0, '.')
import config

OLLAMA = "http://yangcloud.com.cn:11434/api/embed"
DIM = 1024
MAX_LEN = 4000  # bge-m3 上下文 8192 token（中文约 1.5~2 token/字），截断到 4000 字防 400
_DS = json.load(open('/home/ubuntu/.openclaw/workspace/.datasources.json'))
_NEO = next(x for x in _DS['datasources'] if x['name'] == 'tax_regulation')


def _meta(target):
    """target → (label, id_prop, text_prop, emb_prop)。"""
    if target == 'title':
        return '__TAX_DOCUMENT__', 'document_id', 'title', 'title_embedding'
    return '__TAX_ITEM__', 'clause_id', 'content', 'content_embedding'


def embed_batch(texts, retries=2):
    """批量计算 bge-m3 embedding，返回 list[list[float]]。超时/失败重试一次后跳过。"""
    body = json.dumps({"model": "bge-m3", "input": texts}).encode()
    for attempt in range(retries):
        try:
            req = urllib.request.Request(OLLAMA, data=body,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                resp = json.loads(r.read())
            return resp['embeddings']
        except Exception as e:
            if attempt == retries - 1:
                raise
            import time
            time.sleep(2)


def load_texts(target, missing=False):
    """读待 embedding 的 (id, text)。missing=True 时从 Neo4j 读缺向量的节点（含整篇负数节点）。"""
    label, id_prop, text_prop, emb_prop = _meta(target)
    if missing:
        drv = GraphDatabase.driver(_NEO['url'], auth=(_NEO['username'], _NEO['password']))
        with drv.session() as s:
            recs = s.run(f"MATCH (n:{label}) WHERE n.{emb_prop} IS NULL "
                         f"RETURN n.{id_prop} AS id, n.{text_prop} AS text").data()
        drv.close()
        return [(r['id'], r['text'] or '') for r in recs]
    # 全量：读 MySQL（只覆盖 clauses_llm 拆分条；整篇负数节点不在 MySQL，靠 --missing 补）
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    if target == 'title':
        cur.execute("SELECT id, title FROM documents")
    else:
        cur.execute("SELECT id, content FROM clauses_llm")
    rows = [(r[0], r[1] or '') for r in cur.fetchall()]
    cur.close(); conn.close()
    return rows


def main(target, missing=False):
    rows = load_texts(target, missing=missing)
    BATCH = 20
    print(f"[embed] target={target}，共 {len(rows)} 条，批量 {BATCH}")
    label, id_prop, _, emb_prop = _meta(target)

    drv = GraphDatabase.driver(_NEO['url'], auth=(_NEO['username'], _NEO['password']))
    done = 0
    skipped = 0
    for i in range(0, len(rows), BATCH):
        chunk = rows[i:i + BATCH]
        texts = [t[:MAX_LEN] for _, t in chunk]  # 超长截断，防 bge-m3 400
        try:
            embs = embed_batch(texts)
            payload = [[cid, emb] for (cid, _), emb in zip(chunk, embs)]
            with drv.session() as s:
                s.run(f"UNWIND $rows AS r "
                      f"MATCH (n:{label} {{{id_prop}: r[0]}}) "
                      f"SET n.{emb_prop} = r[1]", rows=payload)
            done += len(chunk)
        except Exception as e:
            skipped += len(chunk)
            print(f"[embed-skip] 批次 {i} 失败跳过: {str(e)[:80]}", flush=True)
        if (done + skipped) % 500 == 0 or (done + skipped) == len(rows):
            print(f"[embed] 完成{done} 跳过{skipped} / {len(rows)}", flush=True)
    # 建向量索引（IF NOT EXISTS 幂等）
    with drv.session() as s:
        s.run(f"CREATE VECTOR INDEX {target}_vector IF NOT EXISTS "
              f"FOR (n:{label}) ON (n.{emb_prop}) "
              f"OPTIONS {{indexConfig: {{`vector.dimensions`: {DIM}, `vector.similarity_function`: 'cosine'}}}}")
        print(f"[embed] 向量索引 {target}_vector 已建")
    drv.close()
    print("[embed-done]")


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--target', required=True, choices=['title', 'content'])
    ap.add_argument('--missing', action='store_true', help='只 embed 缺向量的节点（增量）')
    args = ap.parse_args()
    main(args.target, missing=args.missing)
