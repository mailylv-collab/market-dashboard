"""v2 看板页面：按"定调 → 外部 → 资金 → 盘面 → 结构 → 事件 → 聪明钱"的逻辑链组织。"""
from __future__ import annotations

import html
import json
import os
from datetime import datetime, timedelta

from . import charts, fetch, news, story
from .config import DISCLAIMER, FUNDS_13F, OUTPUT_DIR, THEME as T, TOP_N_13F

e = html.escape

# 新闻主题 → 传导到哪一节。这里的顺序只决定一条新闻命中多个主题时归哪个；页面上按"本期新闻强度"动态排序。
# 按传导路径分：宏观政策和监管托底主要影响大盘水位；产业催化决定板块轮动；外部与美联储经汇率、风险偏好传导。
THEMES = [
    ("宏观政策", {"货币政策", "财政政策", "顶层政策"}, "资金面、大盘", "s2"),
    ("监管与托底资金", {"监管", "托市资金", "资本市场制度", "市场异动"}, "盘面情绪", "s3"),
    ("中美与地缘", {"中美与出口管制", "贸易与制裁", "地缘", "汇率"}, "外部环境", "s1"),
    ("美联储与海外数据", {"美联储", "利率决议", "宏观数据"}, "外部环境、资金面", "s1"),
    ("产业与科技催化", {"产业政策", "科技", "行业景气"}, "板块轮动", "s4"),  # 放在中美之后：出口管制类归中美
    ("公司事件", {"个股风险", "并购重组", "业绩", "回购增持", "减持"}, "个股", "s4"),
]

SECTIONS = [  # id, 编号, 标题, 要回答的问题, 判断键
    ("s0", "00", "今日定调", "市场现在是冷还是热？", None),
    ("s1", "01", "外部环境", "海外给 A 股的是顺风还是逆风？", "外部"),
    ("s2", "02", "资金面", "钱从哪里来，松还是紧？", "资金"),
    ("s3", "03", "A 股盘面", "市场今天怎么走的？", "盘面"),
    ("s4", "04", "板块结构", "钱去了哪里？", "结构"),
    ("s5", "05", "事件驱动", "为什么会这样动？", None),
    ("s6", "06", "聪明钱", "长线资金在买什么、卖什么？", None),
]


def _pct_str(s, mode="pct", days=30, unit=""):
    c = story.chg(s, days, "pct" if mode == "pct" else "abs")
    if mode == "pct":
        return f"一月 {c:+.1f}%"
    if mode == "bp":
        return f"一月 {int(round(c * 100)):+d}bp"
    if mode == "bp_raw":
        return f"一月 {int(round(c)):+d}bp"
    return f"一月 {c:+.2f}{unit}"


def _table(headers, rows) -> str:
    th = "".join(f"<th>{e(h)}</th>" for h in headers)
    tr = "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


# ------------------------------------------------------------------ 图卡
def render(snap: story.Snapshot, do_13f: bool) -> dict:
    """生成全部 PNG，返回 {节: {"imgs": [...], "table": html, "extra": [(标题, png)]}}。"""
    S, out = snap.series, {k[0]: {"imgs": [], "table": "", "extra": []} for k in SECTIONS}
    O = OUTPUT_DIR

    def run(name, fn):
        try:
            fn()
        except Exception as ex:
            snap.errors.append(f"{name}图卡：{type(ex).__name__} {str(ex)[:140]}")
            import traceback
            traceback.print_exc()

    # 00 温度计
    def t0():
        charts.temperature_card(snap.temperature, story.level_word(snap.temperature), snap.gauges, snap.verdicts,
                                snap.asof, O / "temperature.png")
        out["s0"]["imgs"].append("temperature.png")
        out["s0"]["table"] = _table(["分组", "指标", "热度(0-100)", "当前值", "说明"],
                                    [[g["group"], g["name"], f"{g['heat']:.0f}", g["raw"], g["note"]] for g in snap.gauges])
    if snap.gauges:
        run("温度计", t0)

    # 01 外部
    def t1():
        spec = [("标普500", "标普 500", lambda v: f"{v:,.0f}", "pct"), ("纳斯达克", "纳斯达克综合", lambda v: f"{v:,.0f}", "pct"),
                ("VIX", "VIX 波动率", lambda v: f"{v:.1f}", "abs"), ("美债10Y", "美国 10 年国债", lambda v: f"{v:.2f}%", "bp"),
                ("美元指数", "美元广义指数", lambda v: f"{v:.1f}", "pct"),
                ("人民币中间价", "人民币中间价（1 美元）", lambda v: f"{v:.4f}", "pips"),
                ("中美利差", "中美 10 年利差（中−美）", lambda v: f"{v:+.0f}bp", "bp_raw"),
                ("WTI原油", "WTI 原油", lambda v: f"${v:.1f}", "pct")]
        items, rows = [], []
        for k, name, fmt, mode in spec:
            if k not in S:
                continue
            s = S[k]
            ch = (f"一月 {story.chg(s, mode='abs') * 10000:+.0f} 点" if mode == "pips" else _pct_str(s, mode))
            items.append({"s": s, "name": name, "value": fmt(s.iloc[-1]), "change": ch, "zero": k == "中美利差"})
            rows.append([name, s.index[-1].strftime("%Y-%m-%d"), fmt(s.iloc[-1]), ch, f"{story.pct_rank(s):.0f}"])
        charts.small_multiples(items, O / "external.png", "外部环境", "海外市场、美元与人民币（近一年）",
                               "单位各不相同，每格独立纵轴；右上角为较一个月前的变化",
                               "FRED（S&P、Nasdaq、CBOE、美国财政部、美联储、EIA）、中国银行、中国债券信息网（经 akshare）")
        out["s1"]["imgs"].append("external.png")
        out["s1"]["table"] = _table(["指标", "日期", "最新", "较一月前", "近一年分位"], rows)
    run("外部环境", t1)

    # 02 资金面
    def t2():
        items, rows = [], []
        if "美联储净流动性" in S:
            s = S["美联储净流动性"] / 1e6
            items.append({"s": s, "name": "美联储净流动性（万亿美元）", "value": f"${s.iloc[-1]:.2f}T",
                          "change": f"本周 {(s.iloc[-1] - s.iloc[-2]) * 1000:+.0f}B", "days": 730})
            rows.append(["美联储净流动性", s.index[-1].strftime("%Y-%m-%d"), f"${s.iloc[-1]:.2f}T", items[-1]["change"]])
        if "Shibor隔夜" in S:
            s = S["Shibor隔夜"]
            items.append({"s": s, "name": "Shibor 隔夜（%）", "value": f"{s.iloc[-1]:.3f}%", "change": _pct_str(s, "bp")})
            rows.append(["Shibor 隔夜", s.index[-1].strftime("%Y-%m-%d"), f"{s.iloc[-1]:.3f}%", items[-1]["change"]])
        if "融资余额" in S:
            s = S["融资余额"] / 1e12
            c5 = (s.iloc[-1] - s.iloc[-6]) * 1e4 if len(s) > 6 else 0
            items.append({"s": s, "name": "上交所融资余额（万亿元）", "value": f"{s.iloc[-1]:.3f}",
                          "change": f"5 日 {c5:+.0f} 亿"})
            rows.append(["上交所融资余额", s.index[-1].strftime("%Y-%m-%d"), f"{s.iloc[-1]:.3f} 万亿", items[-1]["change"]])
        charts.small_multiples(items, O / "liquidity.png", "资金面", "全球美元流动性 → 国内资金利率 → 杠杆资金",
                               "从外到内三层：美联储净流动性 = 总资产 − TGA − 逆回购", "FRED / 美联储 H.4.1、中国外汇交易中心、上交所（经 akshare）",
                               grid=(1, 3), height=5.0)
        out["s2"]["imgs"].append("liquidity.png")
        out["s2"]["table"] = _table(["指标", "日期", "最新", "变化"], rows)
        if snap.h41 is not None:
            charts.fed_liquidity_card(snap.h41, O / "fed_h41.png")
            out["s2"]["extra"].append(("美联储资产负债表拆解（周度）", "fed_h41.png"))
    run("资金面", t2)

    # 03 盘面
    def t3():
        charts.cn_board_card(snap.indices, snap.breadth, snap.zt, snap.zb, snap.asof, snap.takeaways.get("盘面", ""),
                             O / "cn_board.png")
        out["s3"]["imgs"].append("cn_board.png")
        rows = [[n, df.index[-1].strftime("%Y-%m-%d"), f"{df['close'].iloc[-1]:,.2f}",
                 f"{(df['close'].iloc[-1] / df['close'].iloc[-2] - 1) * 100:+.2f}%", f"{story.pct_rank(df['close']):.0f}"]
                for n, df in snap.indices]
        out["s3"]["table"] = _table(["指数", "日期", "收盘", "涨跌幅", "近一年分位"], rows)
    if snap.indices:
        run("A股盘面", t3)

    # 04 结构：先看轮动（多日），再看今天
    def t4r():
        charts.rotation_card(snap.rotation, O / "rotation.png")
        out["s4"]["imgs"].append("rotation.png")
    if snap.rotation:
        run("板块轮动", t4r)

    def t4():
        charts.sector_quadrant_card(snap.industries, snap.zt, O / "sectors.png")
        out["s4"]["imgs"].append("sectors.png")
        if snap.rotation:
            t = snap.rotation["table"].sort_values("ex5", ascending=False)
            out["s4"]["table"] = _table(["申万行业", "风格", "象限", "一周前", "20日超额", "5日超额", "今日", "拥挤度"],
                                        [[i, r.cluster, r.quad, r.quad_prev, f"{r.ex20:+.1f}%", f"{r.ex5:+.1f}%",
                                          f"{r.r1:+.2f}%", f"{r.crowd:.2f}"] for i, r in t.iterrows()])
        else:
            ind = snap.industries.sort_values("涨跌幅", ascending=False)
            out["s4"]["table"] = _table(["行业", "涨跌幅", "净流入(亿)", "领涨股"],
                                        [[r.板块, f"{r.涨跌幅:+.2f}%", f"{r.净流入:+.2f}", r.领涨股] for r in ind.itertuples()])
    if len(snap.industries):
        run("板块结构", t4)

    # 06 13F
    if do_13f:
        for cik, name in FUNDS_13F:
            def t6(cik=cik, name=name):
                res = fetch.fund_13f(cik)
                if not res:
                    return
                fn = f"13f_{cik}.png"
                charts.f13_card(name, res, TOP_N_13F, O / fn)
                (out["s6"]["imgs"] if not out["s6"]["imgs"] else out["s6"]["extra"]).append(
                    fn if not out["s6"]["imgs"] else (f"13F：{name}（{res['curr_meta']['period'][:7]}）", fn))
            run(f"13F {name}", t6)
    return out


# ------------------------------------------------------------------ 事件
def _dedupe(items: list[dict]) -> list[dict]:
    """同一事件常被财联社、东方财富各发一次：按去掉来源前缀后的标题前 14 个字去重。"""
    import re
    seen, out = set(), []
    for it in items:
        k = re.sub(r"^财联社\d+月\d+日电[，,]?", "", it["title"])
        k = re.sub(r"\W", "", k)[:14]
        if k not in seen:
            seen.add(k)
            out.append(it)
    return out


def _li(it: dict) -> str:
    title = (f"<a href='{e(it['url'])}' target=_blank rel=noopener>{e(it['title'])}</a>" if it["url"] else e(it["title"]))
    return (f"<li><span class='lv {it['level']}'>{it['level']}</span><div><div class=nt>{title}</div>"
            f"<div class=nm>{e(it['source'])} · {e(it['ts'][5:16])}</div></div></li>")


def events_html(items7: list[dict]) -> tuple[str, str]:
    """items7：近 7 天所有带主题标签、分数 ≥2 的新闻。每个主题先看 24 小时，没有就退到 7 天。
    主题按强度（24 小时内前 3 条分数之和；空则用 7 天的打五折）排序，不预设哪类最重要。"""
    items7 = _dedupe(items7)
    cut = news._fmt(news.bj_now() - timedelta(hours=24))
    groups, used = [], set()
    for name, tags, impact, sid in THEMES:
        sel = [it for it in items7 if it["id"] not in used and tags & set(it["tags"].split(","))]
        used |= {it["id"] for it in sel}  # 每条新闻只归入第一个匹配的主题
        d1 = [it for it in sel if it["ts"] >= cut]
        strength = sum(it["score"] for it in d1[:3]) if d1 else 0.5 * sum(it["score"] for it in sel[:3])
        groups.append((strength, name, impact, sid, d1, sel))
    groups.sort(key=lambda g: -g[0])
    cols, hot, quiet = [], [], []
    for strength, name, impact, sid, d1, sel in groups:
        if d1:
            body, win = "".join(_li(it) for it in d1[:8]), f"近 24 小时 {len(d1)} 条"
            hot.append(f"{name} {len(d1)}")
        elif sel:
            body = "<li class=empty>近 24 小时无，以下为近 7 天</li>" + "".join(_li(it) for it in sel[:6])
            win = f"近 7 天 {len(sel)} 条"
            quiet.append(name)
        else:
            body, win = "<li class=empty>近 7 天无</li>", "近 7 天 0 条"
            quiet.append(name)
        cols.append(f"<div class=evcol><div class=evh><b>{e(name)}</b><span class=win>{win}</span>"
                    f"<a href='#{sid}' class=imp>→ 影响{e(impact)}</a></div><ul>{body}</ul></div>")
    top = groups[0][1] if groups and groups[0][0] > 0 else "无"
    lead = (f"本期新闻最集中的是「{top}」。近 24 小时：{'，'.join(hot) or '各主题均无重要新闻'}"
            + (f"；{'、'.join(quiet)}近 24 小时无新消息，显示近 7 天。" if quiet else "。")
            + "主题按本期新闻强度排序，不预设哪一类最重要。")
    return f"<div class=evgrid>{''.join(cols)}</div>", lead


def rotation_why_html(rot: dict, items7: list[dict]) -> str:
    """"为什么轮动到这里"：新轮动方向和主线行业，各配近 7 天相关新闻。"""
    from . import rotation
    rows = []
    pool = news.recent(hours=24 * 7, levels=("P0", "P1", "P2"))  # 行业新闻多是 P2，这里用全部
    for ind, q, hits in rotation.why(rot, _dedupe(pool)):
        news_html = "".join(f"<div class=nt>· {e(it['title'][:70])} <span class=nm>{e(it['source'])} {e(it['ts'][5:10])}</span></div>"
                            for it in hits) or "<div class=nm>近 7 天新闻里没找到直接相关的消息（可能是资金面或补涨驱动）</div>"
        rows.append(f"<li><span class='qd {q}'>{q}</span><b>{e(ind)}</b><div>{news_html}</div></li>")
    if not rows:
        return ""
    return f"<div class=why><div class=evh><b>为什么轮动到这里</b><span class=win>近 7 天相关新闻（关键词匹配）</span></div><ul>{''.join(rows)}</ul></div>"


# ------------------------------------------------------------------ 页面
def write(snap: story.Snapshot, parts: dict, items: list[dict], items7: list[dict]) -> None:
    now = news.bj_now().strftime("%Y-%m-%d %H:%M")
    ts = int(datetime.now().timestamp())
    temp = snap.temperature
    word = story.level_word(temp) if temp == temp else "—"
    tcol = charts.heat_color(temp) if temp == temp else T["muted"]
    ev_html, ev_lead = events_html(items7)
    leads = dict(snap.takeaways)
    leads["事件"] = ev_lead

    # 定调区：每节一句结论 + 判断标签，点击跳到对应章节
    points = "".join(
        f"<li><a href='#{sid}'>{e(t)}</a><span class=vd>{e(snap.verdicts.get(k, ''))}</span><p>{e(leads[k])}</p></li>"
        for sid, _, t, _, k in SECTIONS if k and k in leads and k != "事件")
    p0 = [it for it in items if it["level"] == "P0"][:2]
    points += "".join(f"<li><a href='#s5'>突发事件</a><span class='vd hot'>P0</span><p>{e(it['title'])}</p></li>" for it in p0)
    hero = f"<ul class=pts>{points}</ul>"

    secs, nav = [], []
    for sid, num, title, q, k in SECTIONS:
        p = parts.get(sid, {})
        if sid == "s0":
            content = hero + "".join(f"<img src='{f}?v={ts}' alt='{e(title)}' loading=lazy>" for f in p.get("imgs", []))
            lead = f"温度由 {len(snap.gauges)} 个指标合成：每个指标看它在自己近一年区间里的位置，再等权平均。下面每一节解释温度为什么是这个数。"
        elif sid == "s5":
            content, lead = ev_html, leads.get("事件", "")
        else:
            imgs = p.get("imgs", [])
            if not imgs and sid == "s6":
                content = "<p class=note>未设置 SEC_USER_AGENT，13F 暂未启用。</p>"
            else:
                content = "".join(f"<img src='{f}?v={ts}' alt='{e(title)}' loading=lazy>" for f in imgs)
            if sid == "s4" and snap.rotation:
                pos = content.find("<img", 5)  # 轮动图之后、今日四象限之前插入"为什么"和今日一句话
                mid = rotation_why_html(snap.rotation, items7) + (
                    f"<p class=lead>{e(snap.takeaways['结构今日'])}</p>" if "结构今日" in snap.takeaways else "")
                content = content[:pos] + mid + content[pos:] if pos > 0 else content + mid
            lead = leads.get(k, "") if k else ("13F 为季度数据，最多延迟 45 天，只含美股多头；用来观察长线资金方向，不适合短线。"
                                              if sid == "s6" else "")
        extra = "".join(f"<details><summary>展开：{e(t)}</summary><img src='{f}?v={ts}' alt='{e(t)}' loading=lazy></details>"
                        for t, f in p.get("extra", []))
        table = f"<details><summary>查看数据表</summary>{p['table']}</details>" if p.get("table") else ""
        verdict = f"<span class=vd>{e(snap.verdicts[k])}</span>" if k and k in snap.verdicts else ""
        secs.append(f"<section id={sid}><div class=sh><span class=num>{num}</span><div><h2>{e(title)}{verdict}</h2>"
                    f"<div class=q>{e(q)}</div></div></div>{f'<p class=lead>{e(lead)}</p>' if lead else ''}"
                    f"{content}{extra}{table}</section>")
        nav.append(f"<a href='#{sid}'><i>{num}</i>{e(title)}</a>")

    err = "".join(f"<li>{e(x)}</li>" for x in snap.errors)
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>财经看板 · 温度 {temp:.0f} {word} · {now}</title>
<style>
:root{{color-scheme:dark}}
*{{box-sizing:border-box}}
body{{margin:0;background:{T['bg']};color:{T['text']};font:15px/1.65 "Microsoft YaHei","PingFang SC","Noto Sans CJK SC",system-ui,sans-serif}}
header{{position:sticky;top:0;z-index:5;background:{T['bg']}ee;backdrop-filter:blur(8px);border-bottom:1px solid {T['panel_edge']}}}
.hb{{max-width:1120px;margin:0 auto;padding:10px 24px;display:flex;align-items:center;gap:18px;flex-wrap:wrap}}
.hb b{{font-size:17px}} .hb .t{{color:{T['muted']};font-size:12.5px}}
nav{{display:flex;gap:4px;flex-wrap:wrap}}
nav a{{color:{T['text2']};text-decoration:none;font-size:13px;padding:3px 9px;border-radius:6px}}
nav a i{{font-style:normal;color:{T['accent']};margin-right:5px;font-variant-numeric:tabular-nums}}
nav a:hover{{background:{T['panel']};color:{T['text']}}}
main{{max-width:1120px;margin:0 auto;padding:8px 24px 56px}}
section{{padding:30px 0 8px;scroll-margin-top:60px;border-bottom:1px solid {T['panel_edge']}}}
.sh{{display:flex;gap:14px;align-items:flex-start;margin-bottom:6px}}
.num{{font-size:26px;font-weight:bold;color:{T['accent']};line-height:1;font-variant-numeric:tabular-nums;padding-top:2px}}
h2{{font-size:19px;margin:0;line-height:1.3}} .q{{color:{T['muted']};font-size:13.5px}}
.vd{{display:inline-block;margin-left:10px;font-size:12.5px;font-weight:bold;padding:1px 9px;border-radius:10px;background:{T['panel_edge']};color:{T['text']};vertical-align:middle}}
.lead{{font-size:15.5px;color:{T['text']};margin:10px 0 14px;max-width:62em}}
img{{width:100%;display:block;border-radius:10px;border:1px solid {T['panel_edge']};margin:10px 0}}
details{{margin:8px 0;color:{T['text2']}}} summary{{cursor:pointer;font-size:13.5px}}
table{{border-collapse:collapse;width:100%;font-size:13px;margin-top:8px;font-variant-numeric:tabular-nums}}
th,td{{border-bottom:1px solid {T['panel_edge']};padding:6px 8px;text-align:right}} th:first-child,td:first-child{{text-align:left}}
th{{color:{T['muted']};font-weight:normal}} a{{color:#86b6ef}} .note{{font-size:12.5px;color:{T['muted']}}}
.htemp{{border:1.5px solid;border-radius:14px;padding:1px 10px;font-size:13px;font-weight:bold;text-decoration:none}}
.pts{{list-style:none;margin:12px 0 4px;padding:6px 18px;background:{T['panel']};border:1px solid {T['panel_edge']};border-radius:12px}}
.pts li{{display:grid;grid-template-columns:6.5em 4.2em 1fr;align-items:baseline;gap:8px;padding:9px 0;border-bottom:1px dashed {T['panel_edge']}}}
.pts li:last-child{{border:0}}
.pts li a{{color:{T['accent']};text-decoration:none;font-weight:bold}}
.pts li p{{margin:0;font-size:14.5px}}
.pts .vd{{margin:0;text-align:center}}
.vd.hot{{background:{T['neg']};color:#14161a}}
.evgrid{{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}}
.evcol{{background:{T['panel']};border:1px solid {T['panel_edge']};border-radius:10px;padding:12px 14px}}
.evh{{display:flex;justify-content:space-between;align-items:baseline;border-bottom:1px solid {T['panel_edge']};padding-bottom:6px}}
.imp{{font-size:12px;text-decoration:none}} .win{{font-size:11.5px;color:{T['muted']};margin-left:auto;margin-right:10px}}
.why{{background:{T['panel']};border:1px solid {T['panel_edge']};border-radius:10px;padding:12px 14px;margin:6px 0 10px}}
.why ul{{list-style:none;margin:0;padding:0}} .why li{{display:grid;grid-template-columns:3.4em 5.5em 1fr;gap:8px;align-items:baseline;padding:7px 0;border-bottom:1px solid {T['panel_edge']}}}
.why li:last-child{{border:0}} .qd{{font-size:11.5px;font-weight:bold;border-radius:4px;padding:0 6px;color:#14161a;text-align:center}}
.qd.领先{{background:{T['up']}}} .qd.改善{{background:{T['accent']}}}
.evcol ul{{list-style:none;margin:0;padding:0;max-height:330px;overflow:auto}}
.evcol li{{display:flex;gap:10px;padding:7px 0;border-bottom:1px solid {T['panel_edge']}}} .evcol li:last-child{{border:0}}
.evcol li.empty{{color:{T['muted']};font-size:13px}}
.lv{{flex:none;font-size:11.5px;font-weight:bold;border-radius:4px;padding:0 6px;height:19px;line-height:19px;margin-top:2px}}
.lv.P0{{background:{T['neg']};color:#14161a}} .lv.P1{{background:{T['accent']};color:#14161a}}
.nt{{font-size:14px}} .nt a{{color:{T['text']};text-decoration:none}} .nt a:hover{{text-decoration:underline}} .nm{{color:{T['muted']};font-size:12px}}
.err{{background:{T['panel']};border:1px solid {T['panel_edge']};border-radius:8px;padding:8px 16px 8px 32px;font-size:12.5px;color:{T['text2']}}}
footer{{color:{T['muted']};font-size:12px;text-align:center;padding:24px;max-width:1120px;margin:0 auto}}
@media (max-width:760px){{.evgrid{{grid-template-columns:1fr}} .pts li{{grid-template-columns:auto 1fr;}} .pts .vd{{justify-self:start}} .pts li p{{grid-column:1/-1}} .hb{{padding:8px 14px}} main{{padding:4px 14px 40px}}}}
</style></head><body>
<header><div class=hb><b>财经看板</b><a href='#s0' class=htemp style='border-color:{tcol};color:{tcol}'>温度 {temp:.0f} · {e(word)}</a><span class=t>更新于 {now} 北京时间</span><nav>{''.join(nav)}</nav></div></header>
<main>{''.join(secs)}{f"<details><summary>数据提示（{len(snap.errors)}）</summary><ul class=err>{err}</ul></details>" if err else ""}</main>
<footer>{DISCLAIMER}。结论句由数据按固定规则生成，不是预测。<br>数据：新浪财经、同花顺、乐咕乐股、东方财富、上交所、中国银行、中国外汇交易中心、财联社、巨潮资讯（经 akshare）；FRED、美联储、SEC EDGAR、联邦公报。</footer>
</body></html>"""
    (OUTPUT_DIR / "dashboard.html").write_text(page, encoding="utf-8")
    (OUTPUT_DIR / "index.html").write_text(page, encoding="utf-8")


# ------------------------------------------------------------------ Telegram 文字
def captions(snap: story.Snapshot) -> list[tuple[str, str]]:
    t = snap.temperature
    tk, V = snap.takeaways, snap.verdicts
    head = (f"🌡 <b>[今日定调] {snap.asof} 风险偏好温度 {t:.0f}（{story.level_word(t)}）</b>\n"
            + "\n".join(f"• <b>{k}</b>（{V.get(k, '')}）：{e(tk[k])}" for k in ("外部", "资金", "盘面", "结构") if k in tk)
            + f"\n<i>{DISCLAIMER}</i>")
    out = [("temperature.png", head)]
    for png, k, tag in (("cn_board.png", "盘面", "🇨🇳 A 股盘面"), ("sectors.png", "结构", "📊 板块结构"),
                        ("external.png", "外部", "🌍 外部环境"), ("liquidity.png", "资金", "💧 资金面")):
        if k in tk:
            out.append((png, f"<b>{tag}｜{e(V.get(k, ''))}</b>\n{e(tk[k])}\n<i>{DISCLAIMER}</i>"))
    return [(p, c) for p, c in out if (OUTPUT_DIR / p).exists()]


def build(do_13f: bool = True, telegram: bool = False, slow_news: bool = False) -> int:
    from .build import digest_text, tg_photo, tg_text
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    snap = story.gather()
    if do_13f and not os.environ.get("SEC_USER_AGENT"):
        do_13f = False
    parts = render(snap, do_13f)
    _, nerr = news.collect(slow=slow_news)
    snap.errors += [f"新闻源 {x}" for x in nerr]
    items = news.recent(hours=24)
    items7 = [it for it in news.recent(hours=24 * 7, levels=("P0", "P1", "P2")) if it["tags"] and it["score"] >= 2]
    write(snap, parts, items, items7)
    caps = captions(snap)
    (OUTPUT_DIR / "telegram_captions.json").write_text(
        json.dumps([{"png": p, "caption": c} for p, c in caps], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成 {OUTPUT_DIR / 'index.html'}：温度 {snap.temperature:.0f}，{len(items)} 条要闻，{len(snap.errors)} 条提示")
    for x in snap.errors:
        print("  提示：", x)
    if telegram:
        for png, cap in caps:
            tg_photo(OUTPUT_DIR / png, cap)
        if items:
            tg_text(digest_text(items))
        print(f"  已推送 Telegram：{len(caps)} 张图卡 + 要闻摘要")
    return 0 if snap.indices or snap.series else 1
