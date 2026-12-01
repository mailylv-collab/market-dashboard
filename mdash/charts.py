"""matplotlib 无头渲染（Agg）。同一张 PNG 同时用于 Telegram sendPhoto、Google Doc 插图和 HTML 看板。"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402
import pandas as pd  # noqa: E402

from .config import DISCLAIMER, THEME as T  # noqa: E402

# 中文字体：Windows 用微软雅黑；Linux（GitHub Actions）用文泉驿微米黑或 Noto Sans CJK
_CJK = ["Microsoft YaHei", "Noto Sans CJK SC", "WenQuanYi Micro Hei", "Noto Sans SC", "Source Han Sans SC", "SimHei", "PingFang SC"]
_have = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": [f for f in _CJK if f in _have] + ["DejaVu Sans"],
    "axes.unicode_minus": False,
    "figure.facecolor": T["bg"],
    "axes.facecolor": T["panel"],
    "axes.edgecolor": T["panel_edge"],
    "axes.labelcolor": T["text2"],
    "xtick.color": T["muted"],
    "ytick.color": T["muted"],
    "text.color": T["text"],
    "savefig.facecolor": T["bg"],
})
DPI = 200


def _fmt_money_m(v_m: float) -> str:
    """百万美元 → $6.73T / $923B。"""
    a = abs(v_m)
    s = "-" if v_m < 0 else ""
    if a >= 1e6:
        return f"{s}${a / 1e6:.2f}T"
    if a >= 1e3:
        return f"{s}${a / 1e3:.0f}B"
    return f"{s}${a:.0f}M"


def _fmt_delta_m(v_m: float) -> str:
    sign = "+" if v_m >= 0 else "−"
    a = abs(v_m)
    return f"{sign}${a / 1e3:.1f}B" if a >= 1e3 else f"{sign}${a:.0f}M"


def _header(fig, tag: str, title: str, sub: str):
    fig.patches.append(FancyBboxPatch((0.025, 0.925), 0.15, 0.045, boxstyle="round,pad=0,rounding_size=0.008",
                                      transform=fig.transFigure, fc=T["accent"], ec="none"))
    fig.text(0.1, 0.9475, tag, ha="center", va="center", fontsize=10, color="#14161a", weight="bold")
    fig.text(0.19, 0.9475, title, ha="left", va="center", fontsize=15, weight="bold")
    fig.text(0.025, 0.895, sub, ha="left", va="center", fontsize=9, color=T["text2"])


def _footer(fig, source: str):
    fig.text(0.025, 0.02, f"数据来源：{source}", fontsize=7.5, color=T["muted"])
    fig.text(0.975, 0.02, DISCLAIMER, fontsize=7.5, color=T["muted"], ha="right")


def _kpi(fig, x, y, w, h, label, value, delta, delta_good: bool | None, note=""):
    fig.patches.append(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.01",
                                      transform=fig.transFigure, fc=T["panel"], ec=T["panel_edge"], lw=1))
    fig.text(x + 0.012, y + h - 0.03, label, fontsize=8.5, color=T["text2"])
    fig.text(x + 0.012, y + h * 0.42, value, fontsize=17, weight="bold")
    col = T["muted"] if delta_good is None else (T["pos"] if delta_good else T["neg"])
    fig.text(x + 0.012, y + 0.022, delta, fontsize=8.5, color=col, weight="bold")
    if note:
        fig.text(x + w - 0.012, y + 0.022, note, fontsize=7, color=T["muted"], ha="right")


def _style_ax(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color(T["grid"])
    ax.spines["bottom"].set_color(T["grid"])
    ax.tick_params(labelsize=8)
    ax.grid(axis="x", color=T["grid"], lw=0.6)
    ax.set_axisbelow(True)


# ------------------------------------------------------------------ 1. H.4.1
def fed_liquidity_card(df: pd.DataFrame, out_path) -> dict:
    """df：h41_frame 输出（百万美元，周频）。返回摘要 dict 供文字卡片使用。"""
    last, prev = df.iloc[-1], df.iloc[-2]
    d = last - prev
    asof = df.index[-1].strftime("%Y-%m-%d")

    fig = plt.figure(figsize=(10, 6.4), dpi=DPI)
    sig = "注入" if d["net_liq"] >= 0 else "抽水"
    _header(fig, "宏观流动性", "美联储 H.4.1 资产负债表与流动性监控",
            f"报告周：{asof}（周三时点值）｜ 本周净流动性{sig} {_fmt_delta_m(d['net_liq'])}"
            f"（净流动性 = 总资产 − TGA − 逆回购）")

    # KPI 行：资产增加=注入；TGA/RRP 增加=抽水；准备金增加=宽松
    tiles = [
        ("美联储总资产", "assets", True), ("银行准备金", "reserves", True),
        ("财政部账户 TGA", "tga", False), ("逆回购 RRP", "rrp", False), ("净流动性", "net_liq", True),
    ]
    w, gap, x0 = 0.178, 0.0125, 0.025
    for i, (lab, k, up_good) in enumerate(tiles):
        good = None if d[k] == 0 else ((d[k] > 0) == up_good)
        _kpi(fig, x0 + i * (w + gap), 0.70, w, 0.165, lab, _fmt_money_m(last[k]), f"{_fmt_delta_m(d[k])} 周环比", good)

    # 左：本周流动性贡献拆解（对净流动性的影响方向）
    ax1 = fig.add_axes([0.2, 0.12, 0.33, 0.5])
    comp = [("总资产变动", d["assets"]), ("TGA 变动（反向）", -d["tga"]),
            ("逆回购变动（反向）", -d["rrp"]), ("净流动性合计", d["net_liq"])]
    labels = [c[0] for c in comp][::-1]
    vals = [c[1] / 1e3 for c in comp][::-1]  # 十亿美元
    colors = [T["pos"] if v >= 0 else T["neg"] for v in vals]
    ax1.barh(labels, vals, color=colors, height=0.55, edgecolor=T["panel"], linewidth=2)
    ax1.axvline(0, color=T["text2"], lw=0.8)
    lim = max(abs(v) for v in vals) * 1.75 or 1
    ax1.set_xlim(-lim, lim)
    for yi, v in enumerate(vals):
        ax1.text(v + (lim * 0.03 if v >= 0 else -lim * 0.03), yi, f"{'+' if v >= 0 else '−'}${abs(v):.1f}B",
                 va="center", ha="left" if v >= 0 else "right", fontsize=8.5, color=T["text"])
    ax1.set_title("本周对净流动性的贡献（蓝=注入，红=抽水，十亿美元）", fontsize=9.5, color=T["text2"], loc="left")
    _style_ax(ax1)
    ax1.tick_params(axis="y", labelsize=8.5, colors=T["text"])

    # 右：净流动性近两年走势
    ax2 = fig.add_axes([0.6, 0.12, 0.375, 0.5])
    s = df["net_liq"][df.index >= df.index[-1] - pd.Timedelta(days=730)] / 1e6
    ax2.plot(s.index, s.values, color=T["line"], lw=2)
    ax2.scatter([s.index[-1]], [s.values[-1]], s=40, color=T["line"], edgecolor=T["panel"], linewidth=2, zorder=3)
    ax2.annotate(f"${s.values[-1]:.2f}T", (s.index[-1], s.values[-1]), xytext=(-8, 10),
                 textcoords="offset points", ha="right", fontsize=8.5)
    ax2.set_title("净流动性近两年（万亿美元）", fontsize=9.5, color=T["text2"], loc="left")
    _style_ax(ax2)
    ax2.grid(axis="y", color=T["grid"], lw=0.6)
    ax2.grid(axis="x", visible=False)
    import matplotlib.dates as mdates
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%y-%m"))

    _footer(fig, "FRED / 美联储 H.4.1（WALCL, WRBWFRBL, WDTGAL, WLRRAL）")
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    return {"asof": asof, "last": last.to_dict(), "delta": d.to_dict()}


# ------------------------------------------------------------------ 2. 13F
def f13_card(fund_name: str, res: dict, top_n: int, out_path) -> dict:
    diff = res["diff"]
    buys = diff[diff["flow"] > 0].nlargest(top_n, "flow")
    sells = diff[diff["flow"] < 0].nsmallest(top_n, "flow")
    cm, pm = res["curr_meta"], res["prev_meta"]

    fig = plt.figure(figsize=(10, 6.4), dpi=DPI)
    _header(fig, "13F 持仓异动", f"{fund_name}（{cm['period'][:7]} 季报）",
            f"申报日 {cm['filed']} ｜ 对比上季 {pm['period']} ｜ 13F 申报市值 ${res['aum'] / 1e9:.2f}B，"
            f"{res['n_pos']} 只持仓 ｜ 金额 = 股数变化 × 季末估算价")

    def side(ax, rows, color, title, right):
        rows = rows.iloc[::-1]
        vals = rows["flow"].abs() / 1e6
        ax.barh(range(len(rows)), vals, color=color, height=0.6, edgecolor=T["panel"], linewidth=2)
        ax.set_yticks(range(len(rows)))
        ax.set_yticklabels([f"{l}  [{t}]" for l, t in zip(rows["label"], rows["tag"])], fontsize=8, color=T["text"])
        mx = vals.max() if len(vals) else 1
        ax.set_xlim(0, mx * 1.5)
        for i, (v, p) in enumerate(zip(vals, rows["chg_pct"])):
            pct = "" if pd.isna(p) else f" ({p:+.0f}%)"
            ax.text(v + mx * 0.03, i, f"${v:,.0f}M{pct}", va="center", fontsize=7.5, color=T["text2"])
        if right:
            ax.yaxis.tick_right()
        ax.set_title(title, fontsize=10, color=T["text2"], loc="left")
        _style_ax(ax)
        ax.spines["left"].set_visible(False)
        if len(rows) == 0:
            ax.text(0.5, 0.5, "本季无", transform=ax.transAxes, ha="center", color=T["muted"])

    side(fig.add_axes([0.25, 0.1, 0.235, 0.7]), buys, T["pos"], "▲ 新进 / 加仓 Top（百万美元）", False)
    side(fig.add_axes([0.735, 0.1, 0.235, 0.7]), sells, T["neg"], "▼ 清仓 / 减持 Top（百万美元）", False)
    _footer(fig, "SEC EDGAR 13F-HR 持仓表（季末时点，延迟最多 45 天；不含空头和非美股持仓）")
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    return {"buys": buys, "sells": sells}


# ------------------------------------------------------------------ 3. 宏观小图
def macro_card(series: list[tuple], out_path) -> list[dict]:
    """series：[(Series, 中文名, 单位, 变化方式)]。每格一条线，近一年。"""
    fig, axes = plt.subplots(2, 4, figsize=(10, 5.4), dpi=DPI)
    fig.subplots_adjust(left=0.035, right=0.975, top=0.80, bottom=0.08, hspace=0.62, wspace=0.28)
    _header(fig, "市场总览", "美股与宏观关键指标（近一年）",
            "日频收盘；变化 = 较约 1 个月前（21 个交易日）")
    rows = []
    for ax, (s, name, unit, mode) in zip(axes.flat, series):
        s = s[s.index >= s.index[-1] - pd.Timedelta(days=365)]
        last = s.iloc[-1]
        ref = s.iloc[-22] if len(s) > 22 else s.iloc[0]
        if mode == "pct":
            chg = (last / ref - 1) * 100
            chg_s = f"{chg:+.1f}%"
        elif mode == "bp":
            chg = (last - ref) * 100
            chg_s = f"{chg:+.0f}bp"
        else:
            chg = last - ref
            chg_s = f"{chg:+.2f}"
        val_s = f"{unit if unit == '$' else ''}{last:,.2f}{unit if unit == '%' else ''}"
        ax.plot(s.index, s.values, color=T["line"], lw=1.6)
        ax.set_title(name, fontsize=9, color=T["text2"], loc="left", pad=20)
        ax.text(0, 1.04, val_s, transform=ax.transAxes, fontsize=11, weight="bold", va="bottom")
        ax.text(1, 1.04, chg_s, transform=ax.transAxes, fontsize=8.5, va="bottom", ha="right", color=T["text2"])
        ax.set_xticks([])
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.tick_params(labelsize=7)
        ax.grid(axis="y", color=T["grid"], lw=0.5)
        rows.append({"name": name, "sid": s.name, "asof": s.index[-1].strftime("%Y-%m-%d"),
                     "value": val_s, "chg_1m": chg_s})
    _footer(fig, "FRED（S&P Dow Jones, Nasdaq, CBOE, 美国财政部, ICE BofA, 美联储, EIA）")
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    return rows


# ------------------------------------------------------------------ 4. A 股总览
def _small_tile(fig, x, y, w, h, name, close, pct):
    col = T["up"] if pct > 0 else (T["down"] if pct < 0 else T["muted"])
    fig.patches.append(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.01",
                                      transform=fig.transFigure, fc=T["panel"], ec=T["panel_edge"], lw=1))
    fig.patches.append(FancyBboxPatch((x, y + 0.012), 0.004, h - 0.024, boxstyle="square,pad=0",
                                      transform=fig.transFigure, fc=col, ec="none"))
    fig.text(x + 0.016, y + h - 0.028, name, fontsize=8.5, color=T["text2"])
    fig.text(x + 0.016, y + 0.022, f"{close:,.2f}", fontsize=13.5, weight="bold")
    fig.text(x + w - 0.012, y + 0.024, f"{pct:+.2f}%", fontsize=10, weight="bold", color=col, ha="right")


def cn_overview_card(indices: list, breadth: dict, margin: pd.Series | None, max_board: int | None, out_path) -> dict:
    """indices：[(名称, 日线 df)]；breadth：market_breadth()；margin：上交所融资余额序列（元）。"""
    asof = max(df.index[-1] for _, df in indices).strftime("%Y-%m-%d")
    fig = plt.figure(figsize=(10, 6.4), dpi=DPI)
    up, dn = breadth.get("上涨", 0), breadth.get("下跌", 0)
    mood = "普涨" if up > dn * 2 else ("普跌" if dn > up * 2 else ("涨多跌少" if up >= dn else "跌多涨少"))
    _header(fig, "A股收盘", "A 股市场总览",
            f"交易日 {asof} ｜ 市场情绪：{mood}（上涨 {up:.0f} / 下跌 {dn:.0f}）｜ 活跃度 {breadth.get('活跃度', '-')}")
    rows = []
    w, h, gap = 0.228, 0.105, 0.0107
    for i, (name, df) in enumerate(indices[:8]):
        close, prev = df["close"].iloc[-1], df["close"].iloc[-2]
        pct = (close / prev - 1) * 100
        r, c = divmod(i, 4)
        _small_tile(fig, 0.025 + c * (w + gap), 0.745 - r * (h + 0.015), w, h, name, close, pct)
        rows.append({"name": name, "date": df.index[-1].strftime("%Y-%m-%d"), "close": close, "pct": pct})

    # 左下：涨跌家数
    ax = fig.add_axes([0.08, 0.13, 0.36, 0.38])
    cats = [("涨停", breadth.get("涨停", 0), T["up"]), ("上涨", up, T["up"]), ("平盘", breadth.get("平盘", 0), T["muted"]),
            ("下跌", dn, T["down"]), ("跌停", breadth.get("跌停", 0), T["down"])]
    ax.bar([c[0] for c in cats], [c[1] for c in cats], color=[c[2] for c in cats], width=0.6,
           edgecolor=T["panel"], linewidth=2)
    for i, (_, v, _) in enumerate(cats):
        ax.text(i, v, f"{v:.0f}", ha="center", va="bottom", fontsize=9, color=T["text"])
    ax.set_ylim(0, max(c[1] for c in cats) * 1.18 or 1)
    extra = f"｜最高连板 {max_board} 板" if max_board else ""
    ax.set_title(f"涨跌家数（红涨绿跌）{extra}", fontsize=9.5, color=T["text2"], loc="left")
    _style_ax(ax)
    ax.grid(axis="x", visible=False)
    ax.grid(axis="y", color=T["grid"], lw=0.6)
    ax.tick_params(axis="x", labelsize=9, colors=T["text"])

    # 右下：融资余额
    if margin is not None and len(margin):
        ax2 = fig.add_axes([0.54, 0.13, 0.435, 0.38])
        s = margin / 1e12
        ax2.plot(s.index, s.values, color=T["line"], lw=2)
        chg = (margin.iloc[-1] - margin.iloc[-2]) / 1e8 if len(margin) > 1 else 0
        ax2.scatter([s.index[-1]], [s.values[-1]], s=40, color=T["line"], edgecolor=T["panel"], linewidth=2, zorder=3)
        ax2.set_title(f"上交所融资余额（万亿元）最新 {s.values[-1]:.3f}，日变动 {chg:+.0f} 亿",
                      fontsize=9.5, color=T["text2"], loc="left")
        _style_ax(ax2)
        ax2.grid(axis="x", visible=False)
        ax2.grid(axis="y", color=T["grid"], lw=0.6)
        import matplotlib.dates as mdates
        ax2.xaxis.set_major_formatter(mdates.DateFormatter("%y-%m"))
    _footer(fig, "新浪财经指数日线、乐咕乐股市场情绪、东方财富涨停池、上交所两融（经 akshare）")
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    return {"asof": asof, "mood": mood, "indices": rows, "breadth": breadth, "max_board": max_board}


# ------------------------------------------------------------------ 5. A 股行业
def cn_sector_card(ind: pd.DataFrame, top_n: int, out_path) -> dict:
    ind = ind.dropna(subset=["涨跌幅"])
    top = ind.nlargest(top_n, "涨跌幅")
    bot = ind.nsmallest(top_n, "涨跌幅")
    fig = plt.figure(figsize=(10, 6.4), dpi=DPI)
    n_up = int((ind["涨跌幅"] > 0).sum())
    _header(fig, "A股行业", "行业板块涨跌榜（同花顺行业）",
            f"{len(ind)} 个行业中 {n_up} 个上涨 ｜ 括号内为主力净流入（亿元）与领涨股")

    def side(ax, rows, color, title):
        rows = rows.iloc[::-1]
        vals = rows["涨跌幅"].abs()
        ax.barh(range(len(rows)), vals, color=color, height=0.6, edgecolor=T["panel"], linewidth=2)
        ax.set_yticks(range(len(rows)))
        ax.set_yticklabels(rows["板块"], fontsize=9, color=T["text"])
        mx = vals.max() if len(vals) else 1
        ax.set_xlim(0, mx * 2.1)
        for i, r in enumerate(rows.itertuples()):
            ax.text(abs(r.涨跌幅) + mx * 0.04, i, f"{r.涨跌幅:+.2f}%  ({r.净流入:+.1f}亿, {r.领涨股})",
                    va="center", fontsize=7.8, color=T["text2"])
        ax.set_title(title, fontsize=10, color=T["text2"], loc="left")
        _style_ax(ax)
        ax.spines["left"].set_visible(False)

    side(fig.add_axes([0.11, 0.1, 0.36, 0.72]), top, T["up"], "▲ 涨幅前列（%）")
    side(fig.add_axes([0.61, 0.1, 0.36, 0.72]), bot, T["down"], "▼ 跌幅前列（%）")
    _footer(fig, "同花顺行业板块（经 akshare）")
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
    return {"top": top, "bot": bot, "n_up": n_up, "n": len(ind)}
