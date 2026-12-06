"""税收法规库爬取配置：从 .datasources.json 读 demo MySQL 连接。

密码只在本文件内读取、用于 pymysql 连接，绝不打印/回显到 stdout/日志。
"""
import json
import os

# .datasources.json 位置（OpenClaw workspace 优先）
_DS_FILE = os.environ.get(
    "DATAAI_DATASOURCES_FILE",
    os.path.expanduser("~/.openclaw/workspace/.datasources.json"),
)

DB_NAME = "tax_regulation"

# fgk.chinatax.gov.cn 接口
FGK_BASE = "https://fgk.chinatax.gov.cn"
LIST_API = "https://www.chinatax.gov.cn/getFileListByCodeId"
ASSOC_API = "https://www.chinatax.gov.cn/queryManuscriptAssociation"
SEARCH_API = "https://www.chinatax.gov.cn/search5/search/s"

# 频道：code -> (channelId, 名称)。channelId 需从各 list 页的 var channelId 提取。
# 已验证（P0）：c100006=全量聚合 5025；子频道见下。
CHANNELS = {
    "c100006": "29a88b67e4b149cfa9fac7919dfb08a5",  # 政策法规文件(全量聚合)
    "c100009": "d34fa7ad03f84f4caed12f5c2beae099",  # 法律 75
    "c100010": "e1cd1569d1ea4a25a11041248925a081",  # 行政法规 65
    "c100012": "470b437b304f434396500a1e2edc7f28",  # 税务规范性文件 1927
    "c102416": "2cb303fdee614232b79552d52bb057d6",  # 财税文件 1533
    "c100013": "4c1a5be62f6d44d48f386f630dcebbc5",  # 其它文件 490
    "c102424": "7778c3a40a344de3a36ca88a2548f5f8",  # 工作通知 814
    "c102440": "fa1726b47078490fa0a4522194185e8d",  # (未知) 35
    "c100011": "0ac34e96afbb4be28844f18eef412421",  # 税务部门规章 86
}

# 爬虫礼貌参数
REQUEST_DELAY = 0.8          # 每请求间隔秒
RETRY_TIMES = 3
RETRY_BACKOFF = 2.0
PAGE_SIZE = 50

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"


def _load_datasource():
    with open(_DS_FILE, encoding="utf-8") as f:
        d = json.load(f)
    for ds in d.get("datasources", []):
        if ds.get("name") == "demo" and ds.get("type") == "mysql":
            return ds
    raise RuntimeError("demo mysql datasource not found")


def mysql_conn_kwargs():
    """返回 pymysql.connect(**kw) 所需参数（不含明文回显）。"""
    ds = _load_datasource()
    return {
        "host": ds["host"],
        "port": int(ds["port"]),
        "user": ds["username"],
        "password": ds["password"],
        "charset": "utf8mb4",
        "database": DB_NAME,
    }
