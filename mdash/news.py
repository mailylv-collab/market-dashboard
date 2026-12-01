"""新闻抓取 → 去重入库（SQLite）→ 规则分级（P0/P1/P2）→ 新 P0 即时推送。

信源（全部免费）：
  A 股/国内：财联社电报、东方财富全球资讯、巨潮资讯公告（只在日报模式拉，较慢）、新闻联播文字稿（日报模式）
  美国：美联储新闻稿 RSS、联邦公报 Federal Register（BIS/OFAC/USTR/SEC/总统文件）
"""
from __future__ import annotations

import hashlib
import html
import re
import sqlite3
import warnings
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone

import requests

from .config import CACHE_DIR, WATCHLIST

warnings.filterwarnings("ignore")
DB = CACHE_DIR / "news.db"
BJ = timezone(timedelta(hours=8))  # 统一用北京时间（中国无夏令时）


def bj_now() -> datetime:
    return datetime.now(BJ).replace(tzinfo=None)


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")

# ---------------------------------------------------------------- 分级规则
# (正则, 分值, 标签, 只看标题?)。分数累加：>=8 为 P0 突发，>=4 为 P1 重要，其余 P2 普通。
# “只看标题”用于容易被正文顺带提及而误判的规则（如政治局、战争）。
RULES = [
    # 国内政策 / 监管
    (r"^(?!.*(美联储|美国|欧洲央行|欧央行|日本央行|日银|英国央行|英央行|澳洲联储|加拿大央行|印度央行|俄罗斯央行|土耳其|韩国央行|瑞士央行|Fed)).*(降准|降息|下调.{0,8}(LPR|利率|准备金))", 8, "货币政策", True),  # 只算国内；海外央行另有规则
    (r"^(?!.*(美联储|美国|欧洲央行|欧央行|日本央行|日银|英国央行|英央行|澳洲联储|加拿大央行|印度央行|俄罗斯央行|土耳其|韩国央行|瑞士央行|Fed)).*(LPR|MLF|存款准备金率|逆回购操作|买断式逆回购)", 4, "货币政策", True),  # 例行操作/报价：P1 级
    (r"中央政治局|政治局会议|中央经济工作会议|国务院常务会议|国常会", 7, "顶层政策", True),
    (r"证监会|金融监管总局|国家金融监督管理总局|人民银行|^(?!.*(美联储|美国|欧洲央行|欧央行|日本央行|日银|英国央行|英央行|澳洲联储|加拿大央行|印度央行|俄罗斯央行|土耳其|韩国央行|瑞士央行|Fed)).*央行", 3, "监管", True),
    (r"印花税|平准基金|中央汇金|汇金.*增持|国家队|险资入市", 8, "托市资金", True),
    (r"IPO.*(暂停|收紧|放缓)|减持新规|退市新规|程序化交易", 6, "资本市场制度", False),
    (r"财政部|特别国债|专项债|赤字率|财政政策|化债", 3, "财政政策", True),
    (r"工信部|发改委|发展改革委|商务部|国资委|国家能源局|以旧换新|设备更新|行动方案|指导意见|实施方案|产业政策|新质生产力",
     2, "产业政策", True),
    (r"涨价|提价|供不应求|订单.*(大增|创新高)|出货量|销量.*(增|创)|价格.*(上涨|创新高)", 1, "行业景气", True),
    (r"立案调查|行政处罚|退市风险|终止上市", 4, "个股风险", True),
    (r"重大资产重组|借壳|控制权变更|要约收购", 4, "并购重组", True),
    (r"进展(的)?公告|提示性公告|问询函.*回复", -3, None, True),   # 进展类公告降级
    (r"业绩预告|业绩快报|预增|预亏|扭亏", 2, "业绩", True),
    (r"(?<!逆)回购|增持", 1, "回购增持", True),
    (r"减持", 1, "减持", True),
    # 外部冲击 / 中美
    (r"实体清单|Entity List|出口管制|export control|对华", 7, "中美与出口管制", True),
    (r"关税|制裁|tariff|sanction", 3, "贸易与制裁", True),
    (r"美联储|FOMC|鲍威尔|Federal Open Market|Powell", 3, "美联储", True),
    (r"(宣布|决定|维持|决议).{0,8}(加息|降息|利率)|利率决议|FOMC statement|rate (cut|hike)|target range", 4, "利率决议", False),
    (r"非农|(?-i:(?<![A-Za-z])(CPI|PCE|GDP|PMI)(?![A-Za-z]))", 2, "宏观数据", True),
    (r"战争|开战|空袭|导弹|海峡.*(封锁|关闭)|停火", 4, "地缘", True),
    (r"半导体|芯片|光刻|英伟达|NVIDIA|算力|(?-i:(?<![A-Za-z])AI(?![A-Za-z]))|人工智能", 1, "科技", True),
    (r"人民币.*(破|贬值|升值)|汇率", 2, "汇率", True),
    (r"熔断|暴跌|闪崩|跌停潮|千股跌停|千股涨停", 6, "市场异动", True),
]
SOURCE_BONUS = {"联邦公报": 1, "美联储": 2, "新闻联播": 0, "巨潮公告": 0, "财联社": 0, "东方财富": 0}
# 观点/转述类标题降级（不是事件本身）
OPINION = r"^[^：:]{1,12}(资管|证券|研报|分析师|首席|策略师|经济学家)[：:]|称|认为|预计|料将|或将"


def classify(title: str, content: str = "", source: str = "") -> tuple[str, int, list[str]]:
    full = f"{title} {content[:300]}"
    score, tags = SOURCE_BONUS.get(source, 0), []
    for pat, pts, tag, title_only in RULES:
        if re.search(pat, title if title_only else full, re.I):
            score += pts
            if tag and tag not in tags:
                tags.append(tag)
    if re.search(OPINION, title) and source not in ("美联储", "联邦公报"):
        score -= 2
    for w in WATCHLIST:
        if w and w in full:
            score += 5
            tags.append(f"自选:{w}")
    if "加红" in content[:20]:  # 财联社加红电报
        score += 3
    level = "P0" if score >= 8 else ("P1" if score >= 4 else "P2")
    return level, score, tags


# ---- 规则改了以后，用这个把库里已有条目重新分级
def reclassify_all():
    con = _db()
    rows = con.execute("SELECT id, title, content, source FROM items").fetchall()
    for iid, t, c, s in rows:
        lv, sc, tg = classify(t, c or "", s)
        con.execute("UPDATE items SET level=?, score=?, tags=? WHERE id=?", (lv, sc, ",".join(tg), iid))
    con.commit()
    con.close()
    return len(rows)


# ---------------------------------------------------------------- 信源
def _item(source, market, title, content, url, ts):
    title = (title or "").strip() or (content or "").strip()[:60]
    content = re.sub(r"\s+", " ", content or "").strip()
    level, score, tags = classify(title, content, source)
    iid = hashlib.sha1(f"{source}|{title}".encode()).hexdigest()[:16]
    return {"id": iid, "source": source, "market": market, "title": title, "content": content[:800],
            "url": url or "", "ts": ts, "level": level, "score": score, "tags": ",".join(tags)}


def src_cls():
    from .cn import ak_fn
    df = ak_fn("stock_news_global_cls", "stock_info_global_cls")(symbol="全部")
    out = []
    for r in df.itertuples():
        c = str(r.内容)
        m = re.match(r"【(.+?)】", c)
        title = str(r.标题) if str(r.标题).strip() and str(r.标题) != "nan" else (m.group(1) if m else c[:60])
        out.append(_item("财联社", "CN", title, c, "https://www.cls.cn/telegraph", f"{r.发布日期} {r.发布时间}"))
    return out


def src_em():
    from .cn import ak_fn
    df = ak_fn("stock_news_global_em", "stock_info_global_em")()
    return [_item("东方财富", "CN", r.标题, r.摘要, r.链接, str(r.发布时间)) for r in df.itertuples()]


def src_fed():
    raw = requests.get("https://www.federalreserve.gov/feeds/press_all.xml", timeout=30).content
    out = []
    for it in ET.fromstring(raw).iter("item"):
        t, link = it.findtext("title", ""), it.findtext("link", "")
        pub = it.findtext("pubDate", "")
        try:
            from email.utils import parsedate_to_datetime
            ts = _fmt(parsedate_to_datetime(pub).astimezone(BJ).replace(tzinfo=None))
        except (TypeError, ValueError):
            continue  # 时间解析不了就不收，避免旧闻被当成新闻
        out.append(_item("美联储", "US", t, it.findtext("description", ""), link, ts))
    return out[:30]


FR_AGENCIES = ["industry-and-security-bureau", "foreign-assets-control-office",
               "trade-representative-office-of-united-states", "securities-and-exchange-commission",
               "executive-office-of-the-president"]


def src_federal_register():
    params = [("per_page", "40"), ("order", "newest")] + [("conditions[agencies][]", a) for a in FR_AGENCIES]
    params += [("fields[]", f) for f in ("title", "html_url", "publication_date", "type", "abstract", "agencies")]
    params += [("conditions[type][]", t) for t in ("RULE", "PRORULE", "PRESDOCU")]
    js = requests.get("https://www.federalregister.gov/api/v1/documents.json", params=params, timeout=30).json()
    out = []
    for d in js.get("results", []):
        ag = "/".join(a.get("name", "") for a in d.get("agencies", []) if a.get("name"))[:60]
        t = f"[{d.get('type')}] {d.get('title')}"
        out.append(_item("联邦公报", "US", t, f"{ag}. {d.get('abstract') or ''}", d.get("html_url"),
                         d.get("publication_date", "")))
    return out


def src_cninfo(day: date | None = None):
    """巨潮当日公告（全市场，约 1 分钟）。只保留命中规则的，避免刷屏。"""
    import akshare as ak
    d = (day or bj_now().date()).strftime("%Y%m%d")
    df = ak.stock_zh_a_disclosure_report_cninfo(symbol="", market="沪深京", category="", start_date=d, end_date=d)
    out = []
    for r in df.itertuples():
        it = _item("巨潮公告", "CN", f"{r.简称}({r.代码})：{r.公告标题}", "", r.公告链接, str(r.公告时间))
        if it["score"] >= 4:
            out.append(it)
    return out


def src_cctv(day: date | None = None, back: int = 7):
    """新闻联播：默认补齐近 7 天（已入库的按 id 去重），保证"近 7 天"里的政策类不因库新而空着。"""
    import akshare as ak
    end = day or bj_now().date() - timedelta(days=1)
    out = []
    for i in range(back):
        d = end - timedelta(days=i)
        try:
            df = ak.news_cctv(date=d.strftime("%Y%m%d"))
        except Exception:
            continue
        out += [_item("新闻联播", "CN", r.title, r.content, "https://tv.cctv.com/lm/xwlb/", d.isoformat())
                for r in df.itertuples()]
    return out


FAST_SOURCES = [src_cls, src_em, src_fed, src_federal_register]
SLOW_SOURCES = [src_cninfo, src_cctv]


# ---------------------------------------------------------------- 存储
def _db():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS items(
        id TEXT PRIMARY KEY, source TEXT, market TEXT, title TEXT, content TEXT, url TEXT, ts TEXT,
        level TEXT, score INT, tags TEXT, fetched_at TEXT, pushed INT DEFAULT 0)""")
    return con


def collect(slow: bool = False) -> tuple[list[dict], list[str]]:
    """拉所有信源，返回（本次新增条目, 错误列表）。"""
    items, errors = [], []
    for fn in FAST_SOURCES + (SLOW_SOURCES if slow else []):
        try:
            items += fn()
        except Exception as e:
            errors.append(f"{fn.__name__}: {type(e).__name__} {str(e)[:120]}")
    con = _db()
    now = _fmt(bj_now())
    first_run = con.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0
    new = []
    for it in items:
        cur = con.execute("INSERT OR IGNORE INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?,0)",
                          (it["id"], it["source"], it["market"], it["title"], it["content"], it["url"], it["ts"],
                           it["level"], it["score"], it["tags"], now))
        if cur.rowcount:
            new.append(it)
    if first_run:  # 首次运行把历史条目标为已推送，避免一次性轰炸
        con.execute("UPDATE items SET pushed=1")
        new = []
    con.commit()
    con.close()
    return new, errors


def recent(hours: int = 24, levels=("P0", "P1")) -> list[dict]:
    con = _db()
    con.row_factory = sqlite3.Row
    since = _fmt(bj_now() - timedelta(hours=hours))
    q = (f"SELECT * FROM items WHERE ts GLOB '[0-9]*' AND ts>=? AND level IN ({','.join('?' * len(levels))}) "
         "ORDER BY level, score DESC, ts DESC")
    rows = [dict(r) for r in con.execute(q, (since[:10] if hours >= 24 else since, *levels))]
    con.close()
    return rows


def unpushed_p0() -> list[dict]:
    con = _db()
    con.row_factory = sqlite3.Row
    since = _fmt(bj_now() - timedelta(hours=36))[:10]  # 只推近期发布的，避免旧闻被当成突发
    rows = [dict(r) for r in con.execute("SELECT * FROM items WHERE level='P0' AND pushed=0 AND ts GLOB '[0-9]*' AND ts>=? ORDER BY ts", (since,))]
    con.close()
    return rows


def mark_pushed(ids: list[str]):
    con = _db()
    con.executemany("UPDATE items SET pushed=1 WHERE id=?", [(i,) for i in ids])
    con.commit()
    con.close()


def format_alert(it: dict) -> str:
    """Telegram HTML 卡片，篇幅控制在约 260 字内。"""
    e = html.escape
    tags = " ".join(f"#{t.replace(':', '_')}" for t in it["tags"].split(",") if t)
    body = it["content"]
    if body.startswith("【"):
        body = re.sub(r"^【.+?】", "", body)
    body = body[:180] + ("…" if len(body) > 180 else "")
    link = f'\n🔗 <a href="{e(it["url"])}">查看原文</a>' if it["url"] else ""
    return (f"🚨 <b>[{it['level']} 突发] {e(it['title'])}</b>\n\n{e(body)}\n\n"
            f"<b>信源：</b>{e(it['source'])} ｜ <b>时间：</b>{e(it['ts'])}\n<b>关联：</b>{e(tags)}{link}\n"
            f"<i>仅供研究，不构成投资建议</i>")
