"""看板配置：数据序列、机构清单、配色。改这里即可，不用动其他代码。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / "data"          # 原始数据缓存（可删，下次运行重新拉）
OUTPUT_DIR = ROOT / "output"       # 生成的 PNG 和 dashboard.html

# ---- 美联储 H.4.1（周三时点值，单位：百万美元），FRED 免费 CSV，无需 key ----
H41 = {
    "assets":   ("WALCL",    "美联储总资产"),
    "reserves": ("WRBWFRBL", "银行准备金"),
    "tga":      ("WDTGAL",   "财政部账户 TGA"),
    "rrp":      ("WLRRAL",   "逆回购 RRP"),
}

# ---- 宏观/市场小图（FRED 免费 CSV）----
# (FRED 序列, 中文名, 单位后缀, 变化显示方式: "pct" 百分比 / "bp" 基点 / "abs" 绝对值)
MACRO = [
    ("SP500",        "标普 500",          "",   "pct"),
    ("NASDAQCOM",    "纳斯达克综合",       "",   "pct"),
    ("VIXCLS",       "VIX 波动率",        "",   "abs"),
    ("DGS10",        "10 年美债收益率",    "%",  "bp"),
    ("T10Y2Y",       "10Y-2Y 利差",       "%",  "bp"),
    ("BAMLH0A0HYM2", "高收益债利差 OAS",   "%",  "bp"),
    ("DTWEXBGS",     "美元广义指数",       "",   "pct"),
    ("DCOILWTICO",   "WTI 原油",          "$",  "pct"),
]

# ---- 13F 关注机构（SEC CIK）。增删机构只改这里 ----
FUNDS_13F = [
    (2045724, "Situational Awareness LP"),
    (1067983, "Berkshire Hathaway"),
    (1649339, "Scion Asset Management"),
    (1336528, "Pershing Square"),
]
TOP_N_13F = 8  # 每侧显示几条

# ---- A 股：主要指数（新浪日线代码, 名称）----
CN_INDICES = [
    ("sh000001", "上证指数"), ("sz399001", "深证成指"), ("sz399006", "创业板指"),
    ("sh000300", "沪深300"), ("sh000688", "科创50"), ("sh000852", "中证1000"),
    ("bj899050", "北证50"), ("hk:HSI", "恒生指数"),
]
CN_TOP_N_SECTORS = 10  # 行业涨跌各显示几个

# 自选股：新闻里提到这些名称/代码会自动提级。例：["贵州茅台", "600519", "宁德时代", "NVDA"]
WATCHLIST: list[str] = []

# ---- 配色（暗色终端风；取自 dataviz 参考调色板的暗色档，已过色盲校验）----
THEME = {
    "bg":        "#14161a",
    "panel":     "#1e2127",
    "panel_edge": "#2c3038",
    "grid":      "#2c3038",
    "text":      "#f0efec",
    "text2":     "#c3c2b7",
    "muted":     "#8c8b84",
    "accent":    "#fab219",   # 顶部橙黄标签条
    "pos":       "#3987e5",   # 流动性注入 / 加仓（蓝）
    "neg":       "#e66767",   # 流动性抽水 / 减持（红）
    "line":      "#3987e5",
    # A 股按国内习惯：红涨绿跌（数字始终带 +/− 号，不只靠颜色区分）
    "up":        "#e66767",
    "down":      "#199e70",
}

DISCLAIMER = "仅供研究，不构成投资建议"
