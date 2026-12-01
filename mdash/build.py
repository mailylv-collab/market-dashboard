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
import os
import sys

import requests

from . import news
from .config import DISCLAIMER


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


def digest_text(items: list[dict], limit: int = 12) -> str:
    lines = [f"📰 <b>今日要闻 Top {min(limit, len(items))}</b>（P0/P1，按重要度）"]
    for it in items[:limit]:
        link = f' <a href="{e(it["url"])}">原文</a>' if it["url"] else ""
        lines.append(f"• [{it['level']}] {e(it['title'][:60])}（{e(it['source'])}）{link}")
    lines.append(f"<i>{DISCLAIMER}</i>")
    return "\n".join(lines)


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
    from .page import build
    return build(do_13f=not getattr(a, "no_13f", False), telegram=getattr(a, "telegram", False),
                 slow_news=(cmd == "daily"))


if __name__ == "__main__":
    sys.exit(main())
