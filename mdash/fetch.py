"""数据拉取：FRED（免费 CSV，无需 key）和 SEC EDGAR 13F（免费，需在环境变量里声明 User-Agent）。

所有原始响应缓存到 data/，同一天内重复运行不重复请求。
"""
from __future__ import annotations

import io
import json
import os
import time
import xml.etree.ElementTree as ET
from datetime import date

import pandas as pd
import requests

from .config import CACHE_DIR

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={sid}"


def _cache_path(name: str):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / name


def _get(url: str, headers: dict | None = None, cache_name: str | None = None, max_age_h: float = 12) -> bytes:
    if cache_name:
        p = _cache_path(cache_name)
        if p.exists() and (time.time() - p.stat().st_mtime) < max_age_h * 3600:
            return p.read_bytes()
    last = None
    for attempt in range(3):
        try:
            r = requests.get(url, headers=headers or {}, timeout=30)
            r.raise_for_status()
            if cache_name:
                _cache_path(cache_name).write_bytes(r.content)
            return r.content
        except requests.RequestException as e:  # 网络抖动重试
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"请求失败 {url}: {last}")


# ---------------------------------------------------------------- FRED
def fred_series(sid: str) -> pd.Series:
    raw = _get(FRED_CSV.format(sid=sid), cache_name=f"fred_{sid}.csv")
    df = pd.read_csv(io.BytesIO(raw))
    df.columns = ["date", "value"]
    df["date"] = pd.to_datetime(df["date"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")  # FRED 用 "." 表示缺值
    return df.dropna().set_index("date")["value"].rename(sid)


def h41_frame(series_map: dict) -> pd.DataFrame:
    """H.4.1 四项合成一张表（百万美元），并算净流动性 = 总资产 - TGA - RRP。"""
    df = pd.concat({k: fred_series(sid) for k, (sid, _) in series_map.items()}, axis=1).dropna()
    df["net_liq"] = df["assets"] - df["tga"] - df["rrp"]
    return df


# ---------------------------------------------------------------- SEC 13F
def _sec_headers() -> dict:
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    if not ua or "@" not in ua:
        raise RuntimeError(
            "未设置 SEC_USER_AGENT。SEC 要求声明联系方式，例如：\n"
            '  $env:SEC_USER_AGENT = "YourName your@email.com"'
        )
    return {"User-Agent": ua, "Accept-Encoding": "gzip, deflate"}


def latest_13f_filings(cik: int, n: int = 2) -> list[dict]:
    h = _sec_headers()
    raw = _get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json", h, f"sec_sub_{cik}.json")
    rec = json.loads(raw)["filings"]["recent"]
    out = []
    for form, acc, fdate, rdate in zip(rec["form"], rec["accessionNumber"], rec["filingDate"], rec["reportDate"]):
        if form == "13F-HR":  # 只取原始申报；13F-HR/A 修订版先忽略
            out.append({"acc": acc, "filed": fdate, "period": rdate})
        if len(out) >= n:
            break
    return out


def _info_table_xml(cik: int, acc: str) -> bytes:
    h = _sec_headers()
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
    idx = json.loads(_get(folder + "/index.json", h, f"sec_idx_{acc}.json", max_age_h=24 * 365))
    names = [i["name"] for i in idx["directory"]["item"] if i["name"].lower().endswith(".xml")]
    table = [n for n in names if n.lower() != "primary_doc.xml"]
    if not table:
        raise RuntimeError(f"{acc} 里没找到持仓表 XML")
    time.sleep(0.2)  # SEC 限速 10 次/秒，留余量
    return _get(f"{folder}/{table[0]}", h, f"sec_tbl_{acc}.xml", max_age_h=24 * 365)


def parse_info_table(xml_bytes: bytes) -> pd.DataFrame:
    """解析 13F 持仓表 → 每行：cusip, name, cls, put_call, shares, value(美元)。"""
    root = ET.fromstring(xml_bytes)
    rows = []
    for el in root.iter():
        if not el.tag.endswith("infoTable"):
            continue
        f = {c.tag.split("}")[-1]: c for c in el}
        amt = {c.tag.split("}")[-1]: (c.text or "") for c in f["shrsOrPrnAmt"]} if "shrsOrPrnAmt" in f else {}
        rows.append({
            "cusip": (f["cusip"].text or "").strip(),
            "name": (f["nameOfIssuer"].text or "").strip(),
            "cls": (f["titleOfClass"].text or "").strip() if "titleOfClass" in f else "",
            "put_call": (f["putCall"].text or "").strip().upper() if "putCall" in f else "",
            "shares": float(amt.get("sshPrnamt", 0) or 0),
            "value": float((f["value"].text or "0").strip()),  # 2023 起单位为美元
        })
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    return df.groupby(["cusip", "put_call"], as_index=False).agg(
        name=("name", "first"), cls=("cls", "first"), shares=("shares", "sum"), value=("value", "sum"))


def diff_13f(curr: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:
    """对比两季持仓。flow = 股数变化 × 估算单价（本季价，清仓用上季价），单位美元。"""
    m = curr.merge(prev, on=["cusip", "put_call"], how="outer", suffixes=("", "_p"))
    m["name"] = m["name"].fillna(m["name_p"])
    for c in ("shares", "value", "shares_p", "value_p"):
        m[c] = m[c].fillna(0.0)
    price = (m["value"] / m["shares"]).where(m["shares"] > 0, m["value_p"] / m["shares_p"])
    m["flow"] = (m["shares"] - m["shares_p"]) * price.fillna(0)
    m["chg_pct"] = ((m["shares"] / m["shares_p"] - 1) * 100).where(m["shares_p"] > 0)

    def tag(r):
        if r.shares_p == 0 and r.shares > 0:
            return "新进"
        if r.shares == 0 and r.shares_p > 0:
            return "清仓"
        return "加仓" if r.shares > r.shares_p else ("减持" if r.shares < r.shares_p else "不变")

    m["tag"] = m.apply(tag, axis=1)
    m["label"] = m["name"].str.title().str.slice(0, 22) + m["put_call"].map(lambda x: f" ({x})" if x else "")
    return m[["cusip", "put_call", "label", "tag", "shares_p", "shares", "value_p", "value", "flow", "chg_pct"]]


def fund_13f(cik: int) -> dict | None:
    fl = latest_13f_filings(cik, 2)
    if len(fl) < 2:
        return None
    curr = parse_info_table(_info_table_xml(cik, fl[0]["acc"]))
    prev = parse_info_table(_info_table_xml(cik, fl[1]["acc"]))
    return {"curr_meta": fl[0], "prev_meta": fl[1], "diff": diff_13f(curr, prev),
            "aum": curr["value"].sum(), "n_pos": len(curr),
            "url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}&type=13F-HR"}


def today() -> str:
    return date.today().isoformat()
