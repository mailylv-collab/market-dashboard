"""叙事层：把各数据源汇总成一份"市场快照"，计算风险偏好温度，并用固定规则生成每一节的结论句。

看板的阅读顺序（每一节回答一个问题）：
  0 今日定调   市场冷还是热？         → 风险偏好温度计（10 个指标在各自近一年区间里的位置）
  1 外部环境   海外是顺风还是逆风？   → 美股、波动率、美债、美元、人民币、中美利差、原油
  2 资金面     钱从哪来？             → 美联储净流动性、国内资金利率、融资余额
  3 A 股盘面   市场怎么走？           → 指数、涨跌家数、涨停与连板梯队
  4 板块结构   钱去了哪？             → 轮动图（申万 31 行业 20 日 × 5 日超额）、风格、今日行业四象限
  5 事件驱动   为什么动？             → 新闻按主题归类，并标注它影响哪一节
  6 聪明钱     长线资金在做什么？     → 13F 季度持仓变化

结论句全部由数据按规则生成，不是预测。仅供研究，不构成投资建议。
"""
from __future__ import annotations

import traceback
from dataclasses import dataclass, field

import pandas as pd

from . import cn, fetch
from .config import CN_INDICES, H41


# ------------------------------------------------------------------ 工具
def pct_rank(s: pd.Series, days: int = 365) -> float:
    """最新值在近 N 天里的分位（0-100）。"""
    s = s.dropna()
    s = s[s.index >= s.index[-1] - pd.Timedelta(days=days)]
    if len(s) < 5:
        return float("nan")
    return float((s < s.iloc[-1]).mean() * 100)


def chg(s: pd.Series, days: int = 30, mode: str = "pct") -> float:
    """较约 N 天前的变化：pct=百分比，abs=绝对值。"""
    s = s.dropna()
    ref = s[s.index <= s.index[-1] - pd.Timedelta(days=days)]
    base = ref.iloc[-1] if len(ref) else s.iloc[0]
    return float((s.iloc[-1] / base - 1) * 100) if mode == "pct" else float(s.iloc[-1] - base)


def level_word(t: float) -> str:
    return "过热" if t >= 75 else "偏暖" if t >= 58 else "中性" if t >= 42 else "偏冷" if t >= 25 else "冰点"


@dataclass
class Snapshot:
    series: dict = field(default_factory=dict)     # 名称 -> pd.Series（日频/周频）
    indices: list = field(default_factory=list)    # [(名称, df)]
    breadth: dict = field(default_factory=dict)
    zt: pd.DataFrame = field(default_factory=pd.DataFrame)
    zb: pd.DataFrame = field(default_factory=pd.DataFrame)
    industries: pd.DataFrame = field(default_factory=pd.DataFrame)
    h41: pd.DataFrame | None = None
    rotation: dict | None = None                   # 板块轮动（见 rotation.py）
    errors: list = field(default_factory=list)
    gauges: list = field(default_factory=list)     # 温度计行
    temperature: float = float("nan")
    takeaways: dict = field(default_factory=dict)  # 节 -> 一句话结论
    verdicts: dict = field(default_factory=dict)   # 节 -> 顺风/逆风等短标签
    asof: str = ""


def _try(snap: Snapshot, name: str, fn):
    try:
        return fn()
    except Exception as e:
        snap.errors.append(f"{name}：{type(e).__name__} {str(e)[:140]}")
        traceback.print_exc()
        return None


# ------------------------------------------------------------------ 取数
def gather() -> Snapshot:
    snap = Snapshot()
    S = snap.series
    for sid, key in [("SP500", "标普500"), ("NASDAQCOM", "纳斯达克"), ("VIXCLS", "VIX"), ("DGS10", "美债10Y"),
                     ("DTWEXBGS", "美元指数"), ("DCOILWTICO", "WTI原油"), ("BAMLH0A0HYM2", "高收益利差")]:
        v = _try(snap, key, lambda sid=sid: fetch.fred_series(sid))
        if v is not None:
            S[key] = v
    b = _try(snap, "中美国债收益率", cn.bond_yields)
    if b is not None:
        S["中国10Y"] = b["cn10"].dropna()
        both = b[["cn10", "us10"]].dropna()
        S["中美利差"] = (both["cn10"] - both["us10"]) * 100  # bp，负数 = 中国低于美国
    for key, fn in [("人民币中间价", cn.usdcny_mid), ("Shibor隔夜", cn.shibor_overnight), ("融资余额", cn.margin_sse)]:
        v = _try(snap, key, fn)
        if v is not None:
            S[key] = v
    h = _try(snap, "美联储H.4.1", lambda: fetch.h41_frame(H41))
    if h is not None:
        snap.h41 = h
        S["美联储净流动性"] = h["net_liq"]

    for code, name in CN_INDICES:
        df = _try(snap, f"指数{name}", lambda code=code: cn.index_daily(code))
        if df is not None:
            snap.indices.append((name, df))
    snap.breadth = _try(snap, "涨跌家数", cn.market_breadth) or {}
    pools = _try(snap, "涨停池", cn.limit_pools)
    if pools:
        snap.zt, snap.zb, _ = pools
    ind = _try(snap, "行业板块", cn.industries)
    if ind is not None:
        snap.industries = ind
    sw = _try(snap, "申万行业", cn.sw_industry_daily)
    if sw is not None:
        from . import rotation
        snap.rotation = _try(snap, "板块轮动", lambda: rotation.analyze(sw))
    if snap.indices:
        snap.asof = max(df.index[-1] for _, df in snap.indices).strftime("%Y-%m-%d")
    analyze(snap)
    return snap


# ------------------------------------------------------------------ 温度计
# (分组, 名称, 取值函数 -> (0-100 的"热度", 原始值文字), 说明)
def _gauges(snap: Snapshot) -> list[dict]:
    S, out = snap.series, []

    def add(group, name, fn, note):
        try:
            heat, raw = fn()
            if heat == heat:  # 非 NaN
                out.append({"group": group, "name": name, "heat": max(0.0, min(100.0, heat)), "raw": raw, "note": note})
        except Exception:
            pass

    add("外部", "美股趋势", lambda: (pct_rank(S["标普500"]), f"标普 {S['标普500'].iloc[-1]:,.0f}"), "标普 500 在近一年区间的位置")
    add("外部", "美股波动", lambda: (100 - pct_rank(S["VIX"]), f"VIX {S['VIX'].iloc[-1]:.1f}"), "VIX 越低越热")
    add("外部", "信用风险", lambda: (100 - pct_rank(S["高收益利差"]), f"{S['高收益利差'].iloc[-1]:.2f}%"), "美国高收益债利差越低越热")
    add("外部", "美元压力", lambda: (100 - pct_rank(S["美元指数"]), f"{S['美元指数'].iloc[-1]:.1f}"), "美元越弱对新兴市场越友好")
    add("外部", "人民币", lambda: (100 - pct_rank(S["人民币中间价"]), f"{S['人民币中间价'].iloc[-1]:.4f}"), "人民币越强越热")
    add("资金", "美元流动性", lambda: (pct_rank(S["美联储净流动性"]), f"${S['美联储净流动性'].iloc[-1] / 1e6:.2f}T"), "美联储净流动性")
    add("资金", "国内资金", lambda: (100 - pct_rank(S["Shibor隔夜"]), f"{S['Shibor隔夜'].iloc[-1]:.3f}%"), "Shibor 隔夜越低越宽松")
    add("资金", "杠杆资金", lambda: (pct_rank(S["融资余额"]), f"{S['融资余额'].iloc[-1] / 1e12:.3f} 万亿"), "上交所融资余额")
    idx = dict(snap.indices)
    if "沪深300" in idx:
        add("A股", "大盘位置", lambda: (pct_rank(idx["沪深300"]["close"]), f"沪深300 {idx['沪深300']['close'].iloc[-1]:,.0f}"),
            "沪深 300 在近一年区间的位置")
    b = snap.breadth
    if b.get("上涨") is not None and b.get("下跌") is not None:
        add("A股", "赚钱效应", lambda: (b["上涨"] / max(1, b["上涨"] + b["下跌"]) * 100, f"涨 {b['上涨']:.0f} / 跌 {b['下跌']:.0f}"),
            "上涨家数占比（当日）")
    if len(snap.zt):
        nz, nb = len(snap.zt), len(snap.zb)
        dt = b.get("跌停", 0)
        add("A股", "短线情绪", lambda: (
            0.5 * nz / max(1, nz + dt) * 100 + 0.5 * nz / max(1, nz + nb) * 100,
            f"涨停 {nz} / 炸板 {nb} / 跌停 {dt:.0f}"), "涨停对跌停、封板率各占一半")
    return out


# ------------------------------------------------------------------ 结论句
def analyze(snap: Snapshot) -> None:
    S, T, V = snap.series, snap.takeaways, snap.verdicts
    snap.gauges = _gauges(snap)
    if snap.gauges:
        snap.temperature = sum(g["heat"] for g in snap.gauges) / len(snap.gauges)

    # 1 外部
    try:
        head = 0
        parts = []
        if "标普500" in S:
            c = chg(S["标普500"])
            parts.append(f"标普 500 近一月 {c:+.1f}%")
            head += -1 if c < -3 else (1 if c > 3 else 0)
        if "VIX" in S:
            v = S["VIX"].iloc[-1]
            parts.append(f"VIX {v:.1f}")
            head += -1 if v > 22 else (1 if v < 15 else 0)
        if "美元指数" in S:
            c = chg(S["美元指数"])
            parts.append(f"美元指数一月 {c:+.1f}%")
            head += -1 if c > 1 else (1 if c < -1 else 0)
        if "人民币中间价" in S:
            c = chg(S["人民币中间价"], mode="abs") * 10000
            parts.append(f"人民币中间价 {S['人民币中间价'].iloc[-1]:.4f}（一月{'贬' if c > 0 else '升'} {abs(c):.0f} 点）")
            head += -1 if c > 150 else (1 if c < -150 else 0)
        if "中美利差" in S:
            sp = S["中美利差"].iloc[-1]
            parts.append(f"中美 10 年利差 {sp:+.0f}bp")
        V["外部"] = "顺风" if head >= 2 else "逆风" if head <= -2 else "中性"
        T["外部"] = "，".join(parts) + f"。综合看海外对 A 股{V['外部']}。"
    except Exception:
        pass

    # 2 资金面
    try:
        parts, score = [], 0
        if snap.h41 is not None:
            d = snap.h41["net_liq"].iloc[-1] - snap.h41["net_liq"].iloc[-2]
            parts.append(f"美联储净流动性本周{'注入' if d >= 0 else '抽水'} {abs(d) / 1e3:.0f} 亿美元")
            score += 1 if d > 20e3 else (-1 if d < -20e3 else 0)
        if "Shibor隔夜" in S:
            c = chg(S["Shibor隔夜"], mode="abs") * 100
            parts.append(f"Shibor 隔夜 {S['Shibor隔夜'].iloc[-1]:.3f}%（一月 {int(round(c)):+d}bp）")
            score += 1 if c < -10 else (-1 if c > 10 else 0)
        if "融资余额" in S:
            m = S["融资余额"]
            c5 = (m.iloc[-1] - m.iloc[-6]) / 1e8 if len(m) > 6 else 0
            parts.append(f"上交所融资余额近 5 日 {c5:+.0f} 亿")
            score += 1 if c5 > 100 else (-1 if c5 < -100 else 0)
        V["资金"] = "宽松" if score >= 2 else "收紧" if score <= -2 else "平稳"
        T["资金"] = "，".join(parts) + f"。资金面整体{V['资金']}。"
    except Exception:
        pass

    # 3 盘面
    try:
        rows = [(n, (df["close"].iloc[-1] / df["close"].iloc[-2] - 1) * 100) for n, df in snap.indices if n != "恒生指数"]
        best, worst = max(rows, key=lambda r: r[1]), min(rows, key=lambda r: r[1])
        b = snap.breadth
        up, dn = b.get("上涨", 0), b.get("下跌", 0)
        style = "大盘强于小盘" if dict(rows).get("沪深300", 0) > dict(rows).get("中证1000", 0) else "小盘强于大盘"
        top = int(snap.zt["连板数"].max()) if len(snap.zt) else 0
        seal = len(snap.zt) / max(1, len(snap.zt) + len(snap.zb)) * 100
        V["盘面"] = "普涨" if up > dn * 2 else "普跌" if dn > up * 2 else ("涨多跌少" if up >= dn else "跌多涨少")
        T["盘面"] = (f"{V['盘面']}：上涨 {up:.0f} 家、下跌 {dn:.0f} 家；{best[0]} 最强 {best[1]:+.2f}%，{worst[0]} 最弱 "
                    f"{worst[1]:+.2f}%，{style}。涨停 {len(snap.zt)} 家，封板率 {seal:.0f}%，最高 {top} 连板。")
    except Exception:
        pass

    # 4 结构
    try:
        ind = snap.industries.dropna(subset=["涨跌幅", "净流入"])
        attack = ind[(ind["涨跌幅"] > 0) & (ind["净流入"] > 0)].nlargest(3, "净流入")["板块"].tolist()
        flee = ind[(ind["涨跌幅"] < 0) & (ind["净流入"] < 0)].nsmallest(3, "净流入")["板块"].tolist()
        zt_ind = snap.zt["所属行业"].value_counts().head(3) if len(snap.zt) and "所属行业" in snap.zt else pd.Series()
        n_up = int((ind["涨跌幅"] > 0).sum())
        T["结构"] = (f"{len(ind)} 个行业中 {n_up} 个上涨。资金进攻：{'、'.join(attack) or '无'}；"
                    f"资金出逃：{'、'.join(flee) or '无'}"
                    + (f"；涨停最集中：{'、'.join(f'{k}({v})' for k, v in zt_ind.items())}" if len(zt_ind) else "") + "。")
        V["结构"] = "轮动" if 0.3 < n_up / max(1, len(ind)) < 0.7 else ("普涨" if n_up > len(ind) * 0.7 else "普跌")
    except Exception:
        pass
    # 轮动判断优先：它回答"钱正在往哪转"，比单日涨跌更有信息量
    if snap.rotation:
        if "结构" in T:
            T["结构今日"] = "今日：" + T["结构"]
        T["结构"] = snap.rotation["text"]
        V["结构"] = snap.rotation["verdict"]
