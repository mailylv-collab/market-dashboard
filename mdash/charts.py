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


# ================================================================== v2：叙事版图卡
def _mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def heat_color(h: float) -> str:
    """0 冷（蓝）→ 50 中性（灰）→ 100 热（红）。发散色：两端两种色相，中点灰。"""
    return _mix(T["pos"], T["muted"], h / 50) if h < 50 else _mix(T["muted"], T["neg"], (h - 50) / 50)


def temperature_card(temp: float, word: str, gauges: list, verdicts: dict, asof: str, out_path):
    fig = plt.figure(figsize=(10, 6.4), dpi=DPI)
    _header(fig, "今日定调", "A 股风险偏好温度计",
            f"交易日 {asof} ｜ 每个指标在自己近一年区间里的位置（0 = 一年最冷，100 = 一年最热），温度为等权平均")
    # 左：温度主数
    fig.patches.append(FancyBboxPatch((0.025, 0.08), 0.235, 0.77, boxstyle="round,pad=0,rounding_size=0.012",
                                      transform=fig.transFigure, fc=T["panel"], ec=T["panel_edge"], lw=1, zorder=-1))
    fig.text(0.1425, 0.79, "综合温度", ha="center", fontsize=10, color=T["text2"])
    fig.text(0.1425, 0.62, f"{temp:.0f}", ha="center", va="center", fontsize=60, weight="bold", color=heat_color(temp))
    fig.text(0.1425, 0.50, word, ha="center", fontsize=16, weight="bold", color=heat_color(temp))
    # 温度条
    ax0 = fig.add_axes([0.05, 0.43, 0.185, 0.025], zorder=5)
    import numpy as np
    ax0.imshow(np.linspace(0, 100, 200)[None, :], aspect="auto", extent=(0, 100, 0, 1),
               cmap=matplotlib.colors.LinearSegmentedColormap.from_list("h", [T["pos"], T["muted"], T["neg"]]))
    ax0.plot([temp, temp], [-0.4, 1.4], color=T["text"], lw=2, clip_on=False)
    ax0.set_axis_off()
    fig.text(0.05, 0.40, "冷", fontsize=8, color=T["muted"])
    fig.text(0.235, 0.40, "热", fontsize=8, color=T["muted"], ha="right")
    # 分节判断
    y = 0.32
    for k, lab in (("外部", "外部环境"), ("资金", "资金面"), ("盘面", "A 股盘面"), ("结构", "板块结构")):
        if k in verdicts:
            fig.text(0.05, y, lab, fontsize=9.5, color=T["text2"])
            fig.text(0.235, y, verdicts[k], fontsize=10.5, weight="bold", ha="right")
            y -= 0.055

    # 右：指标轨道
    groups = []
    for g in gauges:
        if not groups or groups[-1][0] != g["group"]:
            groups.append((g["group"], []))
        groups[-1][1].append(g)
    n_rows = len(gauges) + len(groups) * 0.6
    ax = fig.add_axes([0.375, 0.08, 0.40, 0.77])
    ax.set_xlim(0, 100)
    ax.set_ylim(n_rows, -0.4)
    ax.set_axis_off()
    yy = 0
    for gname, items in groups:
        ax.text(-4, yy + 0.1, {"外部": "外部环境", "资金": "资金面", "A股": "A 股"}[gname], fontsize=9, color=T["accent"],
                weight="bold", va="center", ha="right")
        yy += 0.6
        for g in items:
            ax.plot([0, 100], [yy, yy], color=T["grid"], lw=5, solid_capstyle="round", zorder=1)
            ax.plot([50, 50], [yy - 0.25, yy + 0.25], color=T["muted"], lw=0.8, zorder=1)
            ax.scatter([g["heat"]], [yy], s=110, color=heat_color(g["heat"]), edgecolor=T["bg"], linewidth=2, zorder=3)
            ax.text(-4, yy, g["name"], ha="right", va="center", fontsize=9.5, color=T["text"])
            ax.text(104, yy, f"{g['heat']:.0f}", ha="left", va="center", fontsize=9.5, weight="bold",
                    color=heat_color(g["heat"]))
            ax.text(114, yy, g["raw"], ha="left", va="center", fontsize=8, color=T["text2"])
            yy += 1
    ax.text(0, n_rows + 0.05, "冷 ←", fontsize=8, color=T["muted"], va="top")
    ax.text(100, n_rows + 0.05, "→ 热", fontsize=8, color=T["muted"], va="top", ha="right")
    _footer(fig, "FRED、中国银行、中国外汇交易中心、上交所、乐咕乐股、东方财富（经 akshare）；规则合成，非预测")
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)


def small_multiples(items: list, out_path, tag: str, title: str, sub: str, source: str, grid=(2, 4), height=5.4):
    """items：[{s, name, value, change, days, color?, zero?}]。每格一条线，单一色相，无双轴。"""
    r, c = grid
    fig, axes = plt.subplots(r, c, figsize=(10, height), dpi=DPI, squeeze=False)
    top = 1 - 1.15 / height
    fig.subplots_adjust(left=0.045, right=0.975, top=top, bottom=0.55 / height, hspace=0.75, wspace=0.3)
    _header(fig, tag, title, sub)
    import matplotlib.dates as mdates
    for ax, it in zip(axes.flat, items):
        s = it["s"].dropna()
        s = s[s.index >= s.index[-1] - pd.Timedelta(days=it.get("days", 365))]
        col = it.get("color", T["line"])
        ax.plot(s.index, s.values, color=col, lw=1.6)
        ax.scatter([s.index[-1]], [s.values[-1]], s=22, color=col, edgecolor=T["panel"], linewidth=1.5, zorder=3)
        if it.get("zero"):
            ax.axhline(0, color=T["text2"], lw=0.7)
        ax.set_title(it["name"], fontsize=9, color=T["text2"], loc="left", pad=22)
        ax.annotate(it["value"], (0, 1), xycoords="axes fraction", xytext=(0, 4), textcoords="offset points",
                    fontsize=11.5, weight="bold", va="bottom")
        ax.annotate(it["change"], (1, 1), xycoords="axes fraction", xytext=(0, 4), textcoords="offset points",
                    fontsize=8.5, va="bottom", ha="right", color=T["text2"])
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%y-%m"))
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.tick_params(labelsize=7)
        ax.grid(axis="y", color=T["grid"], lw=0.5)
    for ax in list(axes.flat)[len(items):]:
        ax.set_axis_off()
    _footer(fig, source)
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)


def cn_board_card(indices: list, breadth: dict, zt: pd.DataFrame, zb: pd.DataFrame, asof: str, takeaway: str, out_path):
    fig = plt.figure(figsize=(10, 6.4), dpi=DPI)
    _header(fig, "A股盘面", "指数、涨跌家数与短线情绪", f"交易日 {asof} ｜ 红涨绿跌")
    w, h, gap = 0.228, 0.105, 0.0107
    for i, (name, df) in enumerate(indices[:8]):
        close, prev = df["close"].iloc[-1], df["close"].iloc[-2]
        r, c = divmod(i, 4)
        _small_tile(fig, 0.025 + c * (w + gap), 0.745 - r * (h + 0.015), w, h, name, close, (close / prev - 1) * 100)

    # 左下：涨跌家数
    ax = fig.add_axes([0.07, 0.11, 0.37, 0.4])
    up, dn = breadth.get("上涨", 0), breadth.get("下跌", 0)
    cats = [("涨停", breadth.get("涨停", 0), T["up"]), ("上涨", up, T["up"]), ("平盘", breadth.get("平盘", 0), T["muted"]),
            ("下跌", dn, T["down"]), ("跌停", breadth.get("跌停", 0), T["down"])]
    ax.bar([c[0] for c in cats], [c[1] for c in cats], color=[c[2] for c in cats], width=0.6, edgecolor=T["panel"], lw=2)
    for i, (_, v, _) in enumerate(cats):
        ax.text(i, v, f"{v:.0f}", ha="center", va="bottom", fontsize=9)
    ax.set_ylim(0, max(c[1] for c in cats) * 1.18 or 1)
    ax.set_title(f"涨跌家数：上涨占比 {up / max(1, up + dn) * 100:.0f}%", fontsize=9.5, color=T["text2"], loc="left")
    _style_ax(ax)
    ax.grid(axis="x", visible=False)
    ax.grid(axis="y", color=T["grid"], lw=0.6)
    ax.tick_params(axis="x", labelsize=9, colors=T["text"])

    # 右下：连板梯队
    ax2 = fig.add_axes([0.6, 0.11, 0.375, 0.4])
    if len(zt):
        vc = zt["连板数"].clip(upper=5).value_counts().reindex([1, 2, 3, 4, 5], fill_value=0)
        labels = ["首板", "2 板", "3 板", "4 板", "5 板+"]
        ax2.barh(labels[::-1], vc.values[::-1], color=T["up"], height=0.6, edgecolor=T["panel"], lw=2)
        mx = max(vc.max(), 1)
        for i, v in enumerate(vc.values[::-1]):
            ax2.text(v + mx * 0.03, i, f"{v}", va="center", fontsize=9)
        # 每档最高的一只
        tops = zt.sort_values("连板数", ascending=False).groupby(zt["连板数"].clip(upper=5)).head(1)
        for _, r in tops.iterrows():
            lv = int(min(r["连板数"], 5))
            if lv >= 2:
                ax2.text(mx * 1.22, 5 - lv, str(r["名称"]), va="center", fontsize=8, color=T["text2"])
        ax2.set_xlim(0, mx * 1.6)
        seal = len(zt) / max(1, len(zt) + len(zb)) * 100
        ax2.set_title(f"连板梯队：涨停 {len(zt)}，炸板 {len(zb)}，封板率 {seal:.0f}%", fontsize=9.5, color=T["text2"], loc="left")
    _style_ax(ax2)
    ax2.tick_params(axis="y", labelsize=9, colors=T["text"])
    _footer(fig, "新浪财经指数、乐咕乐股、东方财富涨停池与炸板池（经 akshare）")
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)


def sector_quadrant_card(ind: pd.DataFrame, zt: pd.DataFrame, out_path):
    """行业四象限：横轴涨跌幅，纵轴主力净流入。右侧：涨停最集中的行业。"""
    ind = ind.dropna(subset=["涨跌幅", "净流入"]).copy()
    fig = plt.figure(figsize=(10, 6.4), dpi=DPI)
    n_up = int((ind["涨跌幅"] > 0).sum())
    _header(fig, "板块结构", "钱去了哪：行业四象限",
            f"{len(ind)} 个同花顺行业，{n_up} 个上涨 ｜ 横轴当日涨跌幅，纵轴主力净流入（亿元）")
    ax = fig.add_axes([0.07, 0.1, 0.6, 0.74])
    x, y = ind["涨跌幅"], ind["净流入"]
    q = (x > 0) & (y > 0)
    f = (x < 0) & (y < 0)
    col = [T["up"] if a else T["down"] if b else T["muted"] for a, b in zip(q, f)]
    ax.scatter(x, y, s=34, c=col, edgecolor=T["panel"], linewidth=1.2, zorder=3, alpha=0.95)
    ax.axhline(0, color=T["text2"], lw=0.8)
    ax.axvline(0, color=T["text2"], lw=0.8)
    def lims(v):
        lo, hi = min(v.min(), 0), max(v.max(), 0)
        span = hi - lo or 1
        lo, hi = min(lo, -span * 0.18), max(hi, span * 0.18)  # 两侧至少各留 18%，四个象限都看得见
        return lo - span * 0.08, hi + span * 0.08
    ax.set_xlim(*lims(x))
    ax.set_ylim(*lims(y))
    xl = ax.get_xlim()[1] - ax.get_xlim()[0]
    yl = ax.get_ylim()[1] - ax.get_ylim()[0]
    for tx, ty, t, ha, va in ((0.98, 0.97, "资金进攻\n涨 + 净流入", "right", "top"),
                              (0.02, 0.03, "资金出逃\n跌 + 净流出", "left", "bottom"),
                              (0.98, 0.03, "上涨但流出\n警惕拉高出货", "right", "bottom"),
                              (0.02, 0.97, "下跌但流入\n逆势承接", "left", "top")):
        ax.text(tx, ty, t, transform=ax.transAxes, ha=ha, va=va, fontsize=8, color=T["muted"], linespacing=1.4)
    # 只标注最显著的行业，避免一片文字
    pick = set(ind.nlargest(3, "涨跌幅").index) | set(ind.nsmallest(3, "涨跌幅").index)         | set(ind.nlargest(3, "净流入").index) | set(ind.nsmallest(4, "净流入").index)
    lab = ind.loc[sorted(pick)]
    placed = []
    for _, r in lab.sort_values("净流入").iterrows():
        px, py = r["涨跌幅"], r["净流入"]
        dy = 0
        for qx, qy in placed:
            if abs(qx - px) < xl * 0.11 and abs(qy - (py + dy)) < yl * 0.035:
                dy += yl * 0.035
        placed.append((px, py + dy))
        right = px > ax.get_xlim()[0] + xl * 0.75
        ax.annotate(r["板块"], (px, py), xytext=(px + (-1 if right else 1) * xl * 0.015, py + dy), fontsize=8,
                    color=T["text"], ha="right" if right else "left",
                    va="center", arrowprops=dict(arrowstyle="-", color=T["grid"], lw=0.6) if dy else None)
    ax.set_xlabel("当日涨跌幅（%）", fontsize=8.5)
    ax.set_ylabel("主力净流入（亿元）", fontsize=8.5)
    _style_ax(ax)
    ax.grid(axis="y", color=T["grid"], lw=0.6)

    # 右：涨停最集中的行业
    ax2 = fig.add_axes([0.80, 0.1, 0.175, 0.74])
    if len(zt) and "所属行业" in zt:
        vc = zt["所属行业"].value_counts().head(10)[::-1]
        ax2.barh(vc.index, vc.values, color=T["up"], height=0.6, edgecolor=T["panel"], lw=2)
        for i, v in enumerate(vc.values):
            ax2.text(v + 0.2, i, str(v), va="center", fontsize=8.5)
        ax2.set_xlim(0, vc.max() * 1.35)
    ax2.set_title("涨停最集中的行业", fontsize=9.5, color=T["text2"], loc="left")
    _style_ax(ax2)
    ax2.set_xticks([])
    ax2.spines["bottom"].set_visible(False)
    ax2.tick_params(axis="y", labelsize=8.5, colors=T["text"])
    _footer(fig, "同花顺行业板块、东方财富涨停池（经 akshare）；涨停池行业分类与同花顺不完全一致")
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)


# ------------------------------------------------------------------ 板块轮动
QUAD_COL = {"领先": T["up"], "改善": T["accent"], "转弱": "#8a93a3", "落后": T["down"]}


def rotation_card(rot: dict, out_path):
    """左：相对轮动图（横轴 20 日超额、纵轴 5 日超额，尾巴 = 5 个交易日前的位置）。右：六大风格的超额收益。"""
    t = rot["table"]
    fig = plt.figure(figsize=(10, 6.6), dpi=DPI)
    _header(fig, "板块轮动", f"轮动到哪了：{rot['verdict']}",
            f"申万一级 31 个行业，截至 {rot['asof']} ｜ 超额 = 行业涨幅 − 31 行业等权平均 ｜ 灰线尾巴 = 5 个交易日前的位置")
    ax = fig.add_axes([0.07, 0.1, 0.6, 0.74])
    x, y = t["ex20"], t["ex5"]
    allx = pd.concat([x, t["ex20_prev"]])
    ally = pd.concat([y, t["ex5_prev"]])

    def lims(v):
        a = max(abs(v.min()), abs(v.max()), 1) * 1.12
        return -a, a
    ax.set_xlim(*lims(allx))
    ax.set_ylim(*lims(ally))
    for i, r in t.iterrows():
        ax.plot([r.ex20_prev, r.ex20], [r.ex5_prev, r.ex5], color=T["grid"], lw=0.8, alpha=0.6, zorder=2)
    ax.scatter(x, y, s=40, c=[QUAD_COL[q] for q in t["quad"]], edgecolor=T["panel"], linewidth=1.4, zorder=3)
    ax.axhline(0, color=T["text2"], lw=0.8)
    ax.axvline(0, color=T["text2"], lw=0.8)
    for tx, ty, txt, ha, va, q in ((0.98, 0.97, "领先 · 主线", "right", "top", "领先"),
                                   (0.02, 0.97, "改善 · 新轮动方向", "left", "top", "改善"),
                                   (0.98, 0.03, "转弱 · 退潮", "right", "bottom", "转弱"),
                                   (0.02, 0.03, "落后 · 冷门", "left", "bottom", "落后")):
        ax.text(tx, ty, txt, transform=ax.transAxes, ha=ha, va=va, fontsize=9, color=QUAD_COL[q], weight="bold")
    xl = ax.get_xlim()[1] - ax.get_xlim()[0]
    yl = ax.get_ylim()[1] - ax.get_ylim()[0]
    # 只标结论里提到的行业（主线/新方向/退潮各前几名 + 最弱两个），其余看数据表
    pick = list(dict.fromkeys(rot["lead"][:4] + rot["improve"][:4] + rot["fade"][:3] + rot["turned"][:3]
                              + t.nsmallest(2, "ex5").index.tolist()))
    # 已占用的框（数据坐标）：先放所有点，标签不压点
    boxes = [(px - xl * 0.008, py - yl * 0.012, xl * 0.016, yl * 0.024) for px, py in zip(x, y)]

    def free(x0, y0, w, h):
        return all(x0 + w < a or x0 > a + aw or y0 + h < b or y0 > b + bh for a, b, aw, bh in boxes)
    for name in sorted(pick, key=lambda n: -abs(t.loc[n, "ex5"])):
        px, py = t.loc[name, "ex20"], t.loc[name, "ex5"]
        w, h = len(name) * xl * 0.019 + xl * 0.01, yl * 0.036
        for dx, dy in ((1, 0), (-1, 0), (1, 1), (-1, 1), (1, -1), (-1, -1), (1, 2), (-1, 2), (1, -2), (-1, -2)):
            x0 = px + xl * 0.012 if dx > 0 else px - xl * 0.012 - w
            y0 = py - h / 2 + dy * h
            if free(x0, y0, w, h):
                break
        boxes.append((x0, y0, w, h))
        ax.annotate(name, (px, py), xytext=(x0 if dx > 0 else x0 + w, y0 + h / 2), fontsize=8, color=T["text"],
                    va="center", ha="left" if dx > 0 else "right", zorder=4,
                    arrowprops=dict(arrowstyle="-", color=T["text2"], lw=0.5, alpha=0.7) if dy else None)
    ax.set_xlabel("近 20 个交易日超额收益（%）→ 中期强弱", fontsize=8.5)
    ax.set_ylabel("近 5 个交易日超额收益（%）→ 短期动量", fontsize=8.5)
    _style_ax(ax)
    ax.grid(axis="y", color=T["grid"], lw=0.6)

    # 右：风格（行业簇）超额
    c = rot["clusters"][::-1]
    ax2 = fig.add_axes([0.80, 0.34, 0.175, 0.50])
    yy = range(len(c))
    ax2.barh([i + 0.2 for i in yy], c["ex5"], height=0.38, color=T["accent"], edgecolor=T["panel"], lw=1.5, label="近 5 日")
    ax2.barh([i - 0.2 for i in yy], c["ex20"], height=0.38, color="#8a93a3", edgecolor=T["panel"], lw=1.5, label="近 20 日")
    ax2.set_yticks(list(yy))
    ax2.set_yticklabels(c.index)
    ax2.axvline(0, color=T["text2"], lw=0.8)
    ax2.set_title("风格超额收益（%）", fontsize=9.5, color=T["text2"], loc="left")
    ax2.legend(fontsize=7.5, frameon=False, loc="upper left", labelcolor=T["text2"], bbox_to_anchor=(-0.05, -0.07), ncol=2,
               handlelength=1.2, columnspacing=1)
    _style_ax(ax2)
    ax2.tick_params(axis="y", labelsize=8.5, colors=T["text"])
    sp = rot["speed"]
    fig.text(0.80, 0.205, "轮动速度", fontsize=9, color=T["text2"])
    fig.text(0.80, 0.135, f"{sp:+.2f}", fontsize=17, weight="bold")
    fig.text(0.875, 0.145, "近 4 周相邻两周\n行业排名相关性", fontsize=7, color=T["muted"], va="center", linespacing=1.3)
    fig.text(0.80, 0.09, "≥0.3 主线延续 ｜ ≤0 高低切换", fontsize=7, color=T["muted"])
    _footer(fig, "申万宏源研究 申万一级行业指数（经 akshare）")
    fig.savefig(out_path, dpi=DPI)
    plt.close(fig)
