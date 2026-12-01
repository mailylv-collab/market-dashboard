"""命令入口。

  python run.py dashboard [--telegram] [--no-13f]  生成看板 output/dashboard.html（可选把图卡推到 Telegram）
  python run.py news [--telegram]                  抓一轮快讯，新出现的 P0 即时推送（建议每 5-10 分钟跑一次）
  python run.py daily [--telegram]                 收盘日报：含巨潮公告/新闻联播，生成看板并推送图卡 + 要闻摘要

环境变量（都可选）：
  TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID  推送用
  SEC_USER_AGENT                         13F 用，格式 "名字 邮箱"（SEC 要求声明联系方式）
"""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
import traceback
from datetime import datetime

import requests

from . import charts, cn, fetch, news
from .config import (CN_INDICES, CN_TOP_N_SECTORS, DISCLAIMER, FUNDS_13F, H41, MACRO, OUTPUT_DIR,
                     THEME as T, TOP_N_13F)


# ================================================================ Telegram
def _tg(method: str, data: dict, files=None):
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        raise RuntimeError("未设置 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID，无法推送")
    r = requests.post(f"https://api.telegram.org/bot{token}/{method}", data={"chat_id": chat, **data},
                      files=files, timeout=60)
    if not r.ok:
        raise RuntimeError(f"Telegram {method} 失败：{r.status_code} {r.text[:200]}")


def tg_text(text_html: str):
    _tg("sendMessage", {"text": text_html[:4096], "parse_mode": "HTML", "disable_web_page_preview": "true"})


def tg_photo(png_path, caption_html: str):
    with open(png_path, "rb") as fh:
        _tg("sendPhoto", {"caption": caption_html[:1024], "parse_mode": "HTML"}, files={"photo": fh})


# ================================================================ 文字卡片
e = html.escape


def cap_fed(s: dict) -> str:
    d, l = s["delta"], s["last"]
    f, m = charts._fmt_delta_m, charts._fmt_money_m
    sig = "注入" if d["net_liq"] >= 0 else "抽水"
    return (f"🏦 <b>[宏观流动性] 美联储 H.4.1（{s['asof']}）</b>\n"
            f"总资产 {m(l['assets'])}（{f(d['assets'])}），准备金 {m(l['reserves'])}（{f(d['reserves'])}），"
            f"TGA {m(l['tga'])}（{f(d['tga'])}），逆回购 {m(l['rrp'])}（{f(d['rrp'])}）。\n"
            f"净流动性本周{sig} <b>{f(d['net_liq'])}</b>，至 {m(l['net_liq'])}。\n"
            f"#美联储 #流动性 ｜ <a href=\"https://www.federalreserve.gov/releases/h41/\">官方原件</a>\n<i>{DISCLAIMER}</i>")


def cap_13f(name: str, res: dict, top: dict) -> str:
    b = "、".join(f"{r.label}({r.tag})" for r in top["buys"].head(3).itertuples()) or "无"
    s = "、".join(f"{r.label}({r.tag})" for r in top["sells"].head(3).itertuples()) or "无"
    return (f"🐋 <b>[13F 异动] {e(name)} {res['curr_meta']['period'][:7]} 季报</b>（{res['curr_meta']['filed']} 申报）\n"
            f"申报市值 ${res['aum'] / 1e9:.2f}B，{res['n_pos']} 只持仓。\n加仓前三：{e(b)}\n减持前三：{e(s)}\n"
            f"#13F ｜ <a href=\"{res['url']}\">SEC 原件</a>\n<i>{DISCLAIMER}</i>")


def cap_cn(s: dict) -> str:
    idx = "，".join(f"{r['name']} {r['close']:,.0f}（{r['pct']:+.2f}%）" for r in s["indices"][:4])
    b = s["breadth"]
    mb = f"，最高 {s['max_board']} 连板" if s["max_board"] else ""
    return (f"🇨🇳 <b>[A股收盘] {s['asof']} 市场情绪：{s['mood']}</b>\n{idx}。\n"
            f"上涨 {b.get('上涨', 0):.0f} / 下跌 {b.get('下跌', 0):.0f}，涨停 {b.get('涨停', 0):.0f} / 跌停 {b.get('跌停', 0):.0f}{mb}。\n"
            f"#A股 #收盘 ｜ <i>{DISCLAIMER}</i>")


def cap_sector(s: dict) -> str:
    up = "、".join(f"{r.板块}({r.涨跌幅:+.1f}%)" for r in s["top"].head(3).itertuples())
    dn = "、".join(f"{r.板块}({r.涨跌幅:+.1f}%)" for r in s["bot"].head(3).itertuples())
    return (f"📊 <b>[A股行业] {s['n']} 个行业 {s['n_up']} 个上涨</b>\n领涨：{e(up)}\n领跌：{e(dn)}\n"
            f"#行业轮动 ｜ <i>{DISCLAIMER}</i>")


def digest_text(items: list[dict], limit: int = 12) -> str:
    lines = [f"📰 <b>今日要闻 Top {min(limit, len(items))}</b>（P0/P1，按重要度）"]
    for it in items[:limit]:
        link = f' <a href="{e(it["url"])}">原文</a>' if it["url"] else ""
        lines.append(f"• [{it['level']}] {e(it['title'][:60])}（{e(it['source'])}）{link}")
    lines.append(f"<i>{DISCLAIMER}</i>")
    return "\n".join(lines)


# ================================================================ HTML
def _table(headers, rows) -> str:
    th = "".join(f"<th>{e(h)}</th>" for h in headers)
    tr = "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>"


def _news_html(items: list[dict]) -> str:
    if not items:
        return "<p class=note>暂无 P0/P1 要闻（先运行 <code>python run.py news</code> 抓取）。</p>"
    lis = []
    for it in items[:80]:
        tags = "".join(f"<span class=tag>{e(t)}</span>" for t in it["tags"].split(",") if t)
        title = f"<a href='{e(it['url'])}' target=_blank rel=noopener>{e(it['title'])}</a>" if it["url"] else e(it["title"])
        body = it["content"]
        body = body[body.find("】") + 1:] if body.startswith("【") else body
        lis.append(f"<li data-level='{it['level']}' data-market='{it['market']}'><span class='lv {it['level']}'>{it['level']}</span>"
                   f"<div><div class=nt>{title}</div><div class=nb>{e(body[:160])}</div>"
                   f"<div class=nm>{e(it['source'])} · {e(it['ts'])} {tags}</div></div></li>")
    btn = "".join(f"<button data-f='{k}'>{v}</button>" for k, v in
                  (("all", "全部"), ("P0", "只看 P0"), ("CN", "国内"), ("US", "美国")))
    return (f"<div class=filters>{btn}</div><p id=nempty class=note style='display:none'>当前筛选下近 24 小时没有条目。</p>"
            f"<ul class=news>{''.join(lis)}</ul>")


def write_html(sections, news_items, errors):
    now = news.bj_now().strftime("%Y-%m-%d %H:%M") + " 北京时间"
    ts = int(datetime.now().timestamp())
    all_secs = sections[:2] + [("今日要闻", None, _news_html(news_items))] + sections[2:]
    nav = "".join(f"<a href='#s{i}'>{e(t)}</a>" for i, (t, _, _) in enumerate(all_secs))
    body = []
    for i, (t, fn, extra) in enumerate(all_secs):
        if fn:
            body.append(f"<section id='s{i}'><h2>{e(t)}</h2><img src='{fn}?v={ts}' alt='{e(t)} 图卡' loading=lazy>"
                        f"<details><summary>查看数据表</summary>{extra}</details></section>")
        else:
            body.append(f"<section id='s{i}'><h2>{e(t)}</h2>{extra}</section>")
    err = "".join(f"<li>{e(x)}</li>" for x in errors)
    page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>财经看板 · {now}</title>
<style>
:root{{color-scheme:dark}}
body{{margin:0;background:{T['bg']};color:{T['text']};font:15px/1.6 "Microsoft YaHei","Noto Sans CJK SC",system-ui,sans-serif}}
header{{position:sticky;top:0;background:{T['bg']}f0;backdrop-filter:blur(6px);border-bottom:1px solid {T['panel_edge']};padding:10px 24px;display:flex;gap:18px;align-items:center;flex-wrap:wrap;z-index:2}}
header b{{font-size:18px}} header .t{{color:{T['muted']};font-size:13px}}
nav a{{color:{T['text2']};margin-right:14px;text-decoration:none;font-size:14px}} nav a:hover{{color:{T['accent']}}}
main{{max-width:1120px;margin:0 auto;padding:12px 24px 48px}}
section{{margin:26px 0;scroll-margin-top:64px}} h2{{font-size:17px;margin:0 0 10px;border-left:4px solid {T['accent']};padding-left:10px}}
img{{width:100%;border-radius:10px;border:1px solid {T['panel_edge']};display:block}}
details{{margin-top:8px;color:{T['text2']}}} summary{{cursor:pointer;font-size:14px}}
table{{border-collapse:collapse;width:100%;font-size:13px;margin-top:8px;font-variant-numeric:tabular-nums}}
th,td{{border-bottom:1px solid {T['panel_edge']};padding:6px 8px;text-align:right}} th:first-child,td:first-child{{text-align:left}}
th{{color:{T['muted']};font-weight:normal}} a{{color:#86b6ef}} .note{{font-size:12px;color:{T['muted']}}}
.err{{background:{T['panel']};border:1px solid {T['panel_edge']};border-radius:8px;padding:8px 16px 8px 32px;font-size:13px;color:{T['text2']}}}
.filters button{{background:{T['panel']};color:{T['text2']};border:1px solid {T['panel_edge']};border-radius:6px;padding:4px 12px;margin:0 6px 10px 0;cursor:pointer;font:inherit;font-size:13px}}
.filters button.on{{border-color:{T['accent']};color:{T['text']}}}
ul.news{{list-style:none;margin:0;padding:0;background:{T['panel']};border:1px solid {T['panel_edge']};border-radius:10px;max-height:720px;overflow:auto}}
ul.news li{{display:flex;gap:12px;padding:10px 14px;border-bottom:1px solid {T['panel_edge']}}}
.lv{{flex:none;font-size:12px;font-weight:bold;border-radius:4px;padding:1px 6px;height:20px;line-height:20px}}
.lv.P0{{background:{T['neg']};color:#14161a}} .lv.P1{{background:{T['accent']};color:#14161a}} .lv.P2{{background:{T['panel_edge']}}}
.nt{{font-weight:bold}} .nt a{{color:{T['text']};text-decoration:none}} .nt a:hover{{text-decoration:underline}}
.nb{{color:{T['text2']};font-size:13px}} .nm{{color:{T['muted']};font-size:12px}}
.tag{{display:inline-block;border:1px solid {T['panel_edge']};border-radius:4px;padding:0 5px;margin-left:6px}}
footer{{color:{T['muted']};font-size:12px;text-align:center;padding:24px}}
</style></head><body>
<header><b>财经看板</b><span class=t>更新于 {now}</span><nav>{nav}</nav></header>
<main>{f"<ul class=err>{err}</ul>" if err else ""}{''.join(body)}</main>
<footer>{DISCLAIMER} ｜ 数据：新浪财经 / 同花顺 / 乐咕乐股 / 上交所 / 财联社 / 东方财富 / 巨潮资讯（经 akshare）、FRED、SEC EDGAR、美联储、联邦公报</footer>
<script>
document.querySelectorAll('.filters button').forEach(b=>b.onclick=()=>{{
  document.querySelectorAll('.filters button').forEach(x=>x.classList.toggle('on',x===b));
  const f=b.dataset.f;
  document.querySelectorAll('ul.news li').forEach(li=>{{
    li.style.display=(f==='all'||li.dataset.level===f||li.dataset.market===f)?'':'none';}});
  const n=[...document.querySelectorAll('ul.news li')].filter(li=>li.style.display!=='none').length;
  document.getElementById('nempty').style.display=n?'none':'';
}});
document.querySelector('.filters button')?.classList.add('on');
</script>
</body></html>"""
    (OUTPUT_DIR / "dashboard.html").write_text(page, encoding="utf-8")
    (OUTPUT_DIR / "index.html").write_text(page, encoding="utf-8")  # GitHub Pages 首页


# ================================================================ 主流程
def build_dashboard(do_13f=True, telegram=False, slow_news=False) -> int:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    sections, errors, pushes = [], [], []

    def step(name, fn):
        try:
            fn()
        except Exception as ex:
            errors.append(f"{name}失败：{type(ex).__name__} {str(ex)[:160]}")
            traceback.print_exc()

    # ---- A 股
    def a_overview():
        idx = []
        for code, name in CN_INDICES:
            try:
                idx.append((name, cn.index_daily(code)))
            except Exception as ex:
                errors.append(f"指数 {name} 失败：{ex}")
        breadth = cn.market_breadth()
        try:
            margin = cn.margin_sse()
        except Exception as ex:
            margin = None
            errors.append(f"两融失败：{ex}")
        zt = cn.limit_up_pool()
        mb = int(zt["连板数"].max()) if len(zt) and "连板数" in zt else None
        s = charts.cn_overview_card(idx, breadth, margin, mb, OUTPUT_DIR / "cn_overview.png")
        sections.append(("A股总览", "cn_overview.png",
                         _table(["指数", "日期", "收盘", "涨跌幅"],
                                [[r["name"], r["date"], f"{r['close']:,.2f}", f"{r['pct']:+.2f}%"] for r in s["indices"]])))
        pushes.append(("cn_overview.png", cap_cn(s)))

    def a_sector():
        ind = cn.industries()
        s = charts.cn_sector_card(ind, CN_TOP_N_SECTORS, OUTPUT_DIR / "cn_sectors.png")
        rows = [[r.板块, f"{r.涨跌幅:+.2f}%", f"{r.净流入:+.2f}", r.领涨股, f"{r.领涨股_涨跌幅:+.2f}%" if hasattr(r, "领涨股_涨跌幅") else ""]
                for r in ind.rename(columns={"领涨股-涨跌幅": "领涨股_涨跌幅"}).sort_values("涨跌幅", ascending=False).itertuples()]
        sections.append(("A股行业", "cn_sectors.png", _table(["行业", "涨跌幅", "净流入(亿)", "领涨股", "领涨股涨幅"], rows)))
        pushes.append(("cn_sectors.png", cap_sector(s)))

    step("A股总览", a_overview)
    step("A股行业", a_sector)

    # ---- 美股 / 美国宏观
    def us_macro():
        series = [(fetch.fred_series(sid), name, unit, mode) for sid, name, unit, mode in MACRO]
        rows = charts.macro_card(series, OUTPUT_DIR / "macro.png")
        sections.append(("美股与美国宏观", "macro.png",
                         _table(["指标", "FRED 序列", "日期", "最新值", "较 1 个月前"],
                                [[r["name"], r["sid"], r["asof"], r["value"], r["chg_1m"]] for r in rows])))

    def fed():
        df = fetch.h41_frame(H41)
        s = charts.fed_liquidity_card(df, OUTPUT_DIR / "fed_h41.png")
        tail = df.tail(8).iloc[::-1]
        rows = [[i.strftime("%Y-%m-%d")] + [f"{r[k] / 1e3:,.0f}" for k in ("assets", "reserves", "tga", "rrp", "net_liq")]
                for i, r in tail.iterrows()]
        sections.append(("美联储流动性", "fed_h41.png",
                         _table(["周三", "总资产", "准备金", "TGA", "逆回购", "净流动性"], rows) + "<p class=note>单位：十亿美元。</p>"))
        pushes.append(("fed_h41.png", cap_fed(s)))

    step("美股宏观", us_macro)
    step("美联储 H.4.1", fed)

    if do_13f and not os.environ.get("SEC_USER_AGENT"):
        errors.append("13F 已跳过：未设置环境变量 SEC_USER_AGENT（格式：\"名字 邮箱\"）")
        do_13f = False
    if do_13f:
        for cik, name in FUNDS_13F:
            def one(cik=cik, name=name):
                res = fetch.fund_13f(cik)
                if not res:
                    errors.append(f"{name}：不足两期 13F，跳过")
                    return
                fn = f"13f_{cik}.png"
                top = charts.f13_card(name, res, TOP_N_13F, OUTPUT_DIR / fn)
                rows = [[r.label, r.tag, f"{r.shares_p:,.0f}", f"{r.shares:,.0f}", f"{r.flow / 1e6:,.1f}"]
                        for r in res["diff"].sort_values("flow", key=abs, ascending=False).head(20).itertuples()]
                sections.append((f"13F：{name}", fn,
                                 _table(["持仓", "动作", "上季股数", "本季股数", "金额(百万美元)"], rows)
                                 + f"<p class=note><a href='{res['url']}'>SEC 原始申报</a></p>"))
                pushes.append((fn, cap_13f(name, res, top)))
            step(f"13F {name}", one)

    # ---- 新闻
    _, nerr = news.collect(slow=slow_news)
    errors += [f"新闻源 {x}" for x in nerr]
    items = news.recent(hours=24)

    write_html(sections, items, errors)
    (OUTPUT_DIR / "telegram_captions.json").write_text(
        json.dumps([{"png": p, "caption": c} for p, c in pushes], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成 {OUTPUT_DIR / 'dashboard.html'}（{len(sections)} 个图卡板块，{len(items)} 条要闻）")
    for x in errors:
        print("  提示：", x)

    if telegram:
        for png, cap in pushes:
            tg_photo(OUTPUT_DIR / png, cap)
        if items:
            tg_text(digest_text(items))
        print(f"  已推送 Telegram：{len(pushes)} 张图卡 + 要闻摘要")
    return 0 if sections else 1


def run_news(telegram=False) -> int:
    new, errors = news.collect(slow=False)
    for x in errors:
        print("  信源失败：", x)
    p0 = news.unpushed_p0()
    print(f"新增 {len(new)} 条，其中待推送 P0 {len(p0)} 条")
    for it in p0:
        print(f"  [P0 {it['score']}] {it['source']} {it['title']}")
    if telegram and p0:
        sent = []
        for it in p0[:10]:  # 单轮最多推 10 条，防刷屏
            tg_text(news.format_alert(it))
            sent.append(it["id"])
        news.mark_pushed([it["id"] for it in p0])  # 超出 10 条的也标记，避免下轮堆积
        print(f"  已推送 {len(sent)} 条")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="财经看板 / 新闻推送")
    sub = ap.add_subparsers(dest="cmd")
    for name in ("dashboard", "daily", "news"):
        p = sub.add_parser(name)
        p.add_argument("--telegram", action="store_true")
        if name != "news":
            p.add_argument("--no-13f", action="store_true")
    a = ap.parse_args(argv)
    cmd = a.cmd or "dashboard"
    if cmd == "news":
        return run_news(telegram=a.telegram)
    return build_dashboard(do_13f=not getattr(a, "no_13f", False), telegram=getattr(a, "telegram", False),
                           slow_news=(cmd == "daily"))


if __name__ == "__main__":
    sys.exit(main())
