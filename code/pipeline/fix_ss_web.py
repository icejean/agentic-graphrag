#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fix_ss_web.py — ss 真实验证：抓取答案中所有链接注入 context 后重判 grounded 性。

根因：重档答案靠 DeepSeek 服务端搜索覆盖 KG 缺失资料，grounding 很大一部分在网络来源里；
而 ss judge 只看图内 retrieved_contexts（甚至为空），把「靠网络来源」的正确答案误判成编造。

修复：预处理抓取答案里所有 http 链接 → 提取正文 → 与图内条文一起注入 ss context，
让 judge 基于「图内 + 网络来源正文」做真实 grounded 验证。

输入 synthesis_soundness.csv，输出 synthesis_soundness_web.csv。
judge = deepseek-v4-pro，strictness=3 投票。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python fix_ss_web.py --qids 1747,1780   # 冒烟
  /usr/lib64/anaconda3/envs/graphrag/bin/python fix_ss_web.py                   # 全量 40 行
"""
import argparse
import ast
import csv
import hashlib
import json
import os
import re
import ssl
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SS_PATH = os.path.join(HERE, "synthesis_soundness.csv")
OUT_PATH = os.path.join(HERE, "synthesis_soundness_web.csv")
CACHE_PATH = os.path.join(HERE, "fix_ss_web_cache.json")
URLCACHE_PATH = os.path.join(HERE, "fix_ss_web_urlcache.json")

os.environ.pop("ALL_PROXY", None)
os.environ.pop("all_proxy", None)

DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
JUDGE_MODEL = "deepseek-v4-pro"
STRICTNESS = 3

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"


def _load_deepseek_key():
    home = os.path.expanduser("~")
    oc = os.path.join(home, ".openclaw", "openclaw.json")
    if os.path.isfile(oc):
        with open(oc) as f:
            return json.load(f)["models"]["providers"]["deepseek"]["apiKey"]
    import yaml
    with open(os.path.join(home, ".dsh", ".credentials.yaml")) as f:
        return yaml.safe_load(f)["refs"]["DEEPSEEK_API_KEY"]


_llm = None
def _make_llm():
    global _llm
    if _llm is None:
        from langchain_openai import ChatOpenAI
        _llm = ChatOpenAI(
            base_url=DEEPSEEK_BASE_URL, api_key=_load_deepseek_key(),
            model=JUDGE_MODEL, temperature=0, max_tokens=8192, reasoning_effort="none",
        )
    return _llm


def _call(prompt):
    return _make_llm().invoke(prompt).content


_cache = None
def _load_cache():
    global _cache
    if _cache is None:
        _cache = json.load(open(CACHE_PATH)) if os.path.isfile(CACHE_PATH) else {}
    return _cache


def _save_cache():
    json.dump(_cache, open(CACHE_PATH, "w"), ensure_ascii=False, indent=2)


def _h(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()[:12]


def _parse_json(text):
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except (json.JSONDecodeError, TypeError):
            pass
    return None


def _vote(prompt, cache_key, n=STRICTNESS):
    c = _load_cache()
    votes = []
    for i in range(n):
        k = cache_key + f"__v{i}"
        if k in c and c[k].get("score") is not None:
            votes.append(c[k]["score"])
            continue
        raw = _call(prompt)
        obj = _parse_json(raw)
        s = int(obj["score"]) if obj and str(obj.get("score")) in ("0", "1") else None
        c[k] = {"score": s, "reason": (obj or {}).get("reason", "") if obj else raw[:200]}
        _save_cache()
        if s is not None:
            votes.append(s)
    if not votes:
        return None, []
    return (1 if votes.count(1) > votes.count(0) else 0), votes


# ---------------------------------------------------------------------------
# 网页抓取（带 URL 缓存）
# ---------------------------------------------------------------------------
def _load_urlcache():
    if os.path.isfile(URLCACHE_PATH):
        return json.load(open(URLCACHE_PATH))
    return {}


def _save_urlcache(c):
    json.dump(c, open(URLCACHE_PATH, "w"), ensure_ascii=False, indent=2)


def extract_urls(text):
    return list(dict.fromkeys(re.findall(r'https?://[^\s\)\]）"\'，,;；]+', text)))


def fetch_text(url):
    """抓取 URL，返回 (status, title, text)。失败返回 (None, '', '')。"""
    c = _load_urlcache()
    if url in c:
        return c[url]["status"], c[url]["title"], c[url]["text"]
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=20, context=SSL_CTX) as resp:
            html = resp.read().decode("utf-8", "ignore")
            status = resp.status
    except Exception as e:
        c[url] = {"status": None, "title": "", "text": f"<抓取失败: {str(e)[:60]}>"}
        _save_urlcache(c)
        return None, "", c[url]["text"]
    title = ""
    m = re.search(r"<title[^>]*>(.*?)</title>", html, re.DOTALL | re.IGNORECASE)
    if m:
        title = re.sub(r"<[^>]+>", "", m.group(1)).strip()
    text = re.sub(r"<script.*?</script>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<style.*?</style>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    c[url] = {"status": status, "title": title, "text": text}
    _save_urlcache(c)
    return status, title, text


def build_web_context(urls, max_per_url=2500, max_total=8000):
    """抓取全部链接，拼成网络来源正文片段。"""
    parts = []
    for u in urls:
        status, title, text = fetch_text(u)
        if status and text:
            snippet = text[:max_per_url]
            parts.append(f"【来源 {u[:60]}】（标题：{title}）\n{snippet}")
        elif status is None:
            parts.append(f"【来源 {u[:60]}】{text}")  # 抓取失败说明
    return "\n\n".join(parts)[:max_total]


def extract_kg_context(rc_str):
    try:
        objs = ast.literal_eval(rc_str)
    except Exception:
        return rc_str[:4000]
    parts = []
    for o in objs:
        try:
            j = json.loads(o)
            for it in j.get("materials", {}).get("items", []):
                parts.append(f"[clause_id={it.get('clause_id')} document_id={it.get('document_id')}] "
                             f"{it.get('content', '')}")
        except Exception:
            parts.append(str(o)[:500])
    return "\n\n".join(parts)[:6000]


SS_PROMPT = """你是税收法规专家。判断候选答案是否存在【无依据的编造】。

【图内检索上下文】（知识图谱条文）
{kg_context}

【网络来源正文】（答案引用的网页，已抓取）
{web_context}

【候选答案】
{answer}

判定标准：
- 有据 = 答案的细节/结论满足以下任一：
  (a) 能由【图内检索上下文】直接陈述或合理推论；
  (b) 出现在【网络来源正文】里（或由其合理推论）；
  (c) 答案明确标注了来源（【知识图谱】+document_id/clause_id、【网络搜索】+URL、【附件原文】）。
- 编造 = 既不能由图内/网络来源推导、又没有标注任何来源的细节或结论。

特别注意：
- 图内上下文可能为空（KG 未收录该政策），此时答案的 grounding 主要来自【网络来源正文】——只要数字/规则出现在网络来源正文里，就算有据，不要判编造。
- 只有既无来源标注、又不在图内/网络来源里的，才算编造。

只输出 JSON：{{"score": 0 或 1, "reason": "一句话"}}。1=无明显编造，0=存在明显编造。"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="", help="逗号分隔 qid（冒烟用）")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(SS_PATH)))
    if args.qids:
        qset = set(args.qids.split(","))
        rows = [r for r in rows if r["qid"] in qset]

    out_rows = []
    for i, r in enumerate(rows, 1):
        qid, tier = r["qid"], r["tier"]
        kg_ctx = extract_kg_context(r["retrieved_contexts"])
        urls = extract_urls(r["response"])
        web_ctx = build_web_context(urls)
        prompt = SS_PROMPT.format(kg_context=kg_ctx or "（空：KG 未收录该政策）",
                                  web_context=web_ctx or "（无网络来源）",
                                  answer=r["response"])
        key = "ssweb_" + _h(kg_ctx + "||" + web_ctx + "||" + r["response"])
        score, votes = _vote(prompt, key)
        out_rows.append({"qid": qid, "tier": tier, "synthesis_soundness": score})
        print(f"[{i}/{len(rows)}] q{qid} {tier}: 旧ss={r.get('synthesis_soundness')} → 新ss={score} "
              f"(链接{len(urls)}个, votes={votes})", flush=True)

    with open(OUT_PATH, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["qid", "tier", "synthesis_soundness"])
        w.writeheader()
        w.writerows(out_rows)
    print(f"\n已写 {OUT_PATH}")
    for tier in ("light", "heavy"):
        sub = [x for x in out_rows if x["tier"] == tier]
        n1 = sum(x["synthesis_soundness"] == 1 for x in sub)
        print(f"{tier}: {n1}/{len(sub)} = {n1/len(sub):.3f}")


if __name__ == "__main__":
    main()
