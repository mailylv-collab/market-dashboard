# 财经看板 + 新闻推送（第一版）

A 股为主，美股其次，加上美国宏观。全部数据源免费，不用付费 API。**仅供研究，不构成投资建议。**

## 三个命令

用的 Python 是 `C:\Users\yuanl\python-3.15.0rc2-embed-amd64\python.exe`（下文简写为 `python`）。

| 命令 | 做什么 | 建议频率 |
|---|---|---|
| `python run.py dashboard` | 拉数据，生成图卡和 `output/dashboard.html` | 随时 |
| `python run.py news` | 抓一轮快讯，去重入库，打 P0/P1/P2 分级；加 `--telegram` 时推送新出现的 P0 | 每 10 分钟 |
| `python run.py daily` | 收盘日报：在 dashboard 基础上多抓巨潮公告和新闻联播 | A 股收盘后 |

`dashboard` 和 `daily` 加 `--telegram` 会把每张图卡做成一条 sendPhoto 消息（图在上、中文要点在下），再发一条"今日要闻"摘要。

## 看板内容：一条从宏观到个股的逻辑链

每一节回答一个问题，配一句由数据按固定规则生成的结论和一个判断标签（逻辑在 `mdash/story.py`）。

| # | 板块 | 回答的问题 | 内容 | 数据源（全部免费） |
|---|---|---|---|---|
| 00 | 今日定调 | 市场冷还是热？ | 风险偏好温度计：11 个指标各自在近一年区间里的位置，等权合成 0–100 的温度；四条要点 | 下列各源 |
| 01 | 外部环境 | 海外是顺风还是逆风？ | 标普、纳指、VIX、美债 10Y、美元指数、人民币中间价、中美 10 年利差、原油 | FRED、中国银行、中国债券信息网 |
| 02 | 资金面 | 钱从哪来？ | 美联储净流动性 → Shibor 隔夜 → 融资余额（由外到内）；可展开美联储资产负债表拆解 | FRED / H.4.1、外汇交易中心、上交所 |
| 03 | A 股盘面 | 市场怎么走？ | 8 个指数、涨跌家数、连板梯队与封板率 | 新浪、乐咕乐股、东方财富涨停池/炸板池 |
| 04 | 板块结构 | 钱去了哪？轮动到哪了？ | **轮动图**：申万 31 行业按 20 日 × 5 日超额收益分成领先/改善/转弱/落后，附风格超额、轮动速度、拥挤度和「为什么轮动到这里」的相关新闻；下面是当日行业四象限（涨跌幅 × 主力净流入）和涨停集中行业 | 申万宏源、同花顺、东方财富 |
| 05 | 事件驱动 | 为什么动？ | 新闻分六类：宏观政策、监管与托底资金、中美与地缘、美联储与海外数据、产业与科技催化、公司事件；**按本期新闻强度排序**，不预设哪类最重要；某类 24 小时内没有就显示近 7 天 | 财联社、东方财富、巨潮、新闻联播、美联储、联邦公报 |
| 06 | 聪明钱 | 长线资金在做什么？ | 13F 季度持仓变化 | SEC EDGAR |

配色：A 股按国内习惯红涨绿跌；温度计和美元流动性用蓝表示冷或抽水，红表示热或注入。所有数字都带 +/− 号，不只靠颜色区分。

## 设置（全部可选）

最简单的办法：把 `.env.example` 复制一份改名为 `.env`，填上真实值。`.env` 已写进 `.gitignore`，不会上传到 GitHub；云端运行改读仓库 Secrets 里的同名项。

也可以设成 Windows 用户环境变量（环境变量优先于 `.env`）：

```powershell
[Environment]::SetEnvironmentVariable("TELEGRAM_BOT_TOKEN", "<BotFather 给的 token>", "User")
[Environment]::SetEnvironmentVariable("TELEGRAM_CHAT_ID",   "<你的 chat id>", "User")
[Environment]::SetEnvironmentVariable("SEC_USER_AGENT",     "<名字> <邮箱>", "User")   # 13F 需要，SEC 规定
```

设置后要重开 PowerShell 才生效。没设置 `SEC_USER_AGENT` 时会自动跳过 13F 板块。

- **建 Telegram bot**：在 Telegram 里找 @BotFather，发 `/newbot` 拿到 token。然后给你的 bot 发一句话，打开 `https://api.telegram.org/bot<token>/getUpdates`，在返回内容里找到 `chat.id`。
- **自选股**：在 `mdash/config.py` 的 `WATCHLIST` 里填名称或代码。新闻提到这些股票时会自动提级。
- **13F 关注机构**：改 `mdash/config.py` 的 `FUNDS_13F`（SEC CIK 号）。
- **分级规则**：改 `mdash/news.py` 的 `RULES`，格式是 `(正则, 分值, 标签)`。累计 ≥8 分为 P0，≥4 分为 P1。

## 自动运行

```powershell
powershell -ExecutionPolicy Bypass -File .\install_tasks.ps1
```

会注册 3 个 Windows 计划任务：每 10 分钟抓一轮快讯；北京时间工作日 15:45 跑 A 股收盘日报；纽约时间工作日 16:30 在美股收盘后刷新看板。时间会自动换算成本机时区（你的电脑在 UTC−6，所以分别是本地 01:45 和 15:30）。日志写在 `data/task.log`。程序内部判断"今天"和新闻时效一律用北京时间。电脑要开机并登录才会运行；需要 24 小时运行时可以迁到云服务器（GCP 免费的 e2-micro 就够）。

## 在线访问与云端运行（不用开电脑）

**网址：https://mailylv-collab.github.io/market-dashboard/** （公开，手机电脑都能打开）

`.github/workflows/update.yml` 用 GitHub Actions 自动运行：

| 时间 | 做什么 |
|---|---|
| 每 10 分钟 | 抓新闻，推送新 P0；重新生成看板并发布到网址 |
| 北京时间工作日 15:45 | A 股收盘日报（含公告、新闻联播），图卡推送到 Telegram |
| 纽约时间 16:30 左右 | 美股收盘后刷新，图卡推送到 Telegram |
| 代码推送到 main 时 | 立即重新发布网页 |

在 Actions 页面可以随时点 "Run workflow" 手动运行。公开仓库的 Actions 不限时长；若 60 天没有提交，GitHub 会暂停定时任务，到 Actions 页面点一下即可恢复。

在仓库的 Settings → Secrets and variables → Actions 里添加以下 Secret（不加也能跑，只是不推送、没有 13F）：
`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`、`SEC_USER_AGENT`

## 文件

```
run.py              入口
mdash/config.py     所有可调参数（指数、机构、自选股、配色）
mdash/cn.py         A 股数据
mdash/fetch.py      FRED 和 SEC 13F
mdash/news.py       新闻抓取、分级、SQLite 去重（data/news.db）
mdash/story.py      叙事层：汇总数据、计算温度、生成每节结论
mdash/page.py       看板页面与 Telegram 文案
mdash/charts.py     matplotlib 图卡（同一张 PNG 用于看板和 Telegram）
mdash/build.py      生成看板、推送
tests/              单元测试：python -m pytest -q tests
```

## 已知限制

- 东方财富 push2 行情接口容易限流，所以 A 股行情改用新浪和同花顺。行业数据是当日实时值，收盘后运行才是收盘数。
- 北向资金自 2024 年起不再公布每日净买额，所以没有做北向板块。
- 新闻分级是关键词规则版，没有接大模型，不做真正的摘要。接大模型 API 后可以生成中文要点、影响标的和更准确的分级。
- 13F 有最多 45 天延迟，只含美股多头。金额按"股数变化 × 季末估算价"计算。
