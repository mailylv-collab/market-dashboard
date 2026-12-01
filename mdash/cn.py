"""A 股数据（akshare，免费）。刻意避开东方财富 push2 行情接口（容易限流），改用新浪 / 同花顺 / 乐咕 / 上交所。"""
from __future__ import annotations

import time
import warnings
from datetime import date, datetime, timedelta, timezone

import pandas as pd

warnings.filterwarnings("ignore")


def _retry(fn, tries=3, wait=2.0):
    last = None
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # akshare 抛各种异常，统一重试
            last = e
            time.sleep(wait * (i + 1))
    raise RuntimeError(f"{getattr(fn, '__name__', 'akshare')} 失败：{last}")


def ak_fn(*names):
    """akshare 会给接口改名：按顺序返回第一个存在的函数（新名在前，旧名兜底）。"""
    import akshare as ak
    for n in names:
        f = getattr(ak, n, None)
        if f is not None:
            return f
    raise AttributeError(f"akshare 里找不到：{names}")


def index_daily(code: str) -> pd.DataFrame:
    """指数日线。code 例：sh000001 / sz399006 / bj899050；HSI 等港股指数用 hk: 前缀。"""
    import akshare as ak
    if code.startswith("hk:"):
        f = ak_fn("index_hk_daily_sina", "stock_hk_index_daily_sina")
        df = _retry(lambda: f(symbol=code[3:]))
    else:
        f = ak_fn("index_zh_daily_sina", "stock_zh_index_daily")
        df = _retry(lambda: f(symbol=code))
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")[["open", "high", "low", "close", "volume"]].astype(float)


def market_breadth() -> dict:
    """乐咕：上涨/下跌/涨停/跌停家数等。"""
    import akshare as ak
    df = _retry(ak.stock_market_activity_legu)
    d = dict(zip(df["item"], df["value"]))
    out = {k: float(d[k]) for k in ("上涨", "下跌", "平盘", "涨停", "跌停", "真实涨停", "真实跌停") if k in d}
    out["活跃度"] = str(d.get("活跃度", ""))
    out["统计日期"] = str(d.get("统计日期", ""))
    return out


def limit_up_pool(day: date | None = None) -> pd.DataFrame:
    """涨停池：用于统计连板高度。非交易日向前找最多 7 天。"""
    import akshare as ak
    day = day or datetime.now(timezone(timedelta(hours=8))).date()  # 北京日期
    for i in range(8):
        d = (day - timedelta(days=i)).strftime("%Y%m%d")
        try:
            df = ak.stock_zt_pool_em(date=d)
            if df is not None and len(df):
                df.attrs["date"] = d
                return df
        except Exception:
            continue
    return pd.DataFrame()


def industries() -> pd.DataFrame:
    """同花顺行业板块：板块、涨跌幅、净流入（亿元）、领涨股。"""
    import akshare as ak
    df = _retry(ak.stock_board_industry_summary_ths)
    for c in ("涨跌幅", "净流入", "总成交额"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def margin_sse(days: int = 400) -> pd.Series:
    """上交所融资余额（元），日频。"""
    import akshare as ak
    end = date.today()
    start = end - timedelta(days=days)
    df = _retry(lambda: ak.stock_margin_sse(start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d")))
    s = pd.Series(pd.to_numeric(df["融资余额"], errors="coerce").values,
                  index=pd.to_datetime(df["信用交易日期"].astype(str)), name="融资余额").sort_index()
    return s.dropna()
