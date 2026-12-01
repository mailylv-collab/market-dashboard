"""板块轮动：申万一级 31 个行业，判断"主线在哪、钱正在往哪转、谁在退潮"。

方法（相对轮动图 RRG 的简化版，全部基于收盘价，规则固定）：
  基准     = 31 个行业等权平均（代表"全市场平均的行业"）
  横轴     = 近 20 个交易日超额收益（行业涨幅 − 基准涨幅）→ 中期强弱
  纵轴     = 近 5 个交易日超额收益                         → 短期动量
  四象限   领先（中强 + 短强）主线
           转弱（中强 + 短弱）退潮
           落后（中弱 + 短弱）冷门
           改善（中弱 + 短强）新轮动方向
  轮动速度 = 最近一周与前一周行业涨幅排名的相关系数（Spearman），连看 4 周取平均：
           高 → 强者恒强、主线延续；接近 0 或为负 → 高低切换、热点持续性差
  拥挤度   = 近 5 日成交额占比 ÷ 近 60 日平均成交额占比

仅供研究，不构成投资建议。
"""
from __future__ import annotations

import re

import pandas as pd

CLUSTERS = {
    "科技成长": ["电子", "计算机", "通信", "传媒", "国防军工"],
    "高端制造": ["电力设备", "机械设备", "汽车"],
    "周期资源": ["有色金属", "煤炭", "石油石化", "基础化工", "钢铁", "建筑材料"],
    "消费医药": ["食品饮料", "家用电器", "美容护理", "商贸零售", "社会服务", "纺织服饰", "轻工制造", "农林牧渔", "医药生物"],
    "金融地产": ["银行", "非银金融", "房地产"],
    "稳定红利": ["公用事业", "交通运输", "建筑装饰", "环保", "综合"],
}
CLUSTER_OF = {i: c for c, lst in CLUSTERS.items() for i in lst}

# 行业 → 新闻标题关键词，用来回答"为什么轮动到这里"
KEYWORDS = {
    "农林牧渔": "生猪|猪价|养殖|种业|粮食|农业", "基础化工": "化工|化肥|农药|氟化工|磷化工|钛白粉|涂料",
    "钢铁": "钢铁|钢材|铁矿", "有色金属": "有色|铜价|铝|黄金|金价|锂|稀土|钴|镍|白银",
    "电子": "半导体|芯片|晶圆|存储|面板|消费电子|PCB|光刻", "家用电器": "家电|空调|冰箱|以旧换新",
    "食品饮料": "白酒|茅台|食品|饮料|乳业|啤酒", "纺织服饰": "纺织|服装|服饰", "轻工制造": "造纸|家居|包装",
    "医药生物": "医药|创新药|医疗|器械|疫苗|集采|生物药", "公用事业": "电力|电价|水电|核电|燃气|绿电",
    "交通运输": "航运|港口|航空|物流|快递|铁路|运价", "房地产": "房地产|楼市|房价|地产|保交楼|住房|收储",
    "商贸零售": "零售|消费券|免税|电商", "社会服务": "旅游|酒店|景区|教育|餐饮|入境",
    "银行": "银行|存款利率|贷款|息差", "非银金融": "券商|保险|证券公司|期货|并购重组",
    "建筑材料": "水泥|玻璃|建材|防水", "建筑装饰": "基建|建筑|工程|一带一路",
    "电力设备": "光伏|储能|锂电|电池|风电|电网|特高压|固态电池", "机械设备": "机器人|机床|工程机械|人形|设备更新",
    "国防军工": "军工|国防|航天|卫星|无人机|低空|大飞机", "汽车": "汽车|新能源车|智驾|自动驾驶|车企",
    "计算机": "软件|算力|人工智能|大模型|数据要素|信创|云计算|(?<![A-Za-z])AI(?![A-Za-z])",
    "传媒": "游戏|影视|传媒|短剧|出版|AIGC", "通信": "通信|5G|6G|光模块|运营商|CPO|卫星互联网",
    "煤炭": "煤炭|煤价|焦煤|动力煤", "石油石化": "原油|油价|石油|天然气|炼化|OPEC", "环保": "环保|固废|水务|碳排放",
    "美容护理": "化妆品|医美|美妆",
}

QUAD_ORDER = ["领先", "改善", "转弱", "落后"]


def _quad(x: float, y: float) -> str:
    if x >= 0:
        return "领先" if y >= 0 else "转弱"
    return "改善" if y >= 0 else "落后"


def _excess(close: pd.DataFrame, n: int, end: int = 0) -> pd.Series:
    """截至倒数第 end 个交易日、近 n 日的超额收益（%）。"""
    c = close.iloc[: len(close) - end] if end else close
    r = (c.iloc[-1] / c.iloc[-1 - n] - 1) * 100
    return r - r.mean()


def analyze(sw: pd.DataFrame) -> dict:
    close = sw.pivot_table(index="发布日期", columns="指数名称", values="收盘指数").sort_index().dropna(axis=1)
    share = sw.pivot_table(index="发布日期", columns="指数名称", values="成交额占比").sort_index()
    if len(close) < 31:
        raise ValueError(f"申万行业历史太短：{len(close)} 天")
    t = pd.DataFrame({
        "ex20": _excess(close, 20), "ex5": _excess(close, 5),
        "ex20_prev": _excess(close, 20, 5), "ex5_prev": _excess(close, 5, 5),
        "r1": (close.iloc[-1] / close.iloc[-2] - 1) * 100,
    })
    t["quad"] = [_quad(x, y) for x, y in zip(t.ex20, t.ex5)]
    t["quad_prev"] = [_quad(x, y) for x, y in zip(t.ex20_prev, t.ex5_prev)]
    t["cluster"] = [CLUSTER_OF.get(i, "其他") for i in t.index]
    sh = share.reindex(columns=t.index)
    t["share"] = sh.iloc[-5:].mean()
    t["crowd"] = sh.iloc[-5:].mean() / sh.iloc[-60:].mean()

    # 轮动速度：相邻两周涨幅排名的相关性，看最近 4 组
    wk = [(close.iloc[-1 - 5 * k] / close.iloc[-1 - 5 * (k + 1)] - 1) for k in range(5)]
    cors = [wk[k].rank().corr(wk[k + 1].rank()) for k in range(4)]
    speed = float(pd.Series(cors).mean())

    clusters = t.groupby("cluster")[["ex5", "ex20"]].mean().sort_values("ex5", ascending=False)

    lead = t[t.quad == "领先"].sort_values("ex20", ascending=False)
    improve = t[t.quad == "改善"].sort_values("ex5", ascending=False)
    fade = t[t.quad == "转弱"].sort_values("ex5")
    # 本周新进入领先/改善的行业 = 正在发生的轮动
    turned = t[(t.quad.isin(["领先", "改善"])) & (t.quad_prev.isin(["落后", "转弱"]))].sort_values("ex5", ascending=False)

    if speed >= 0.3:
        verdict, sp = "主线延续", "强者恒强，主线延续"
    elif speed <= 0:
        verdict, sp = "高低切换", "强弱频繁互换，热点持续性差"
    else:
        verdict, sp = "温和轮动", "有轮动但不剧烈"
    names = lambda d, n=3: "、".join(d.index[:n]) or "无"
    crowded = t[(t.crowd >= 1.5) & (t.quad == "领先")].index.tolist()
    best, worst = clusters.index[0], clusters.index[-1]
    text = (f"主线（中期强、仍在走强）：{names(lead)}；新轮动方向（中期弱、近一周转强）：{names(improve)}；"
            f"退潮（中期强、近一周转弱）：{names(fade)}。风格上{best}近 5 日最强（超额 {clusters.ex5.iloc[0]:+.1f}%），"
            f"{worst}最弱（{clusters.ex5.iloc[-1]:+.1f}%）。轮动速度 {speed:+.2f}：{sp}。"
            + (f"{'、'.join(crowded[:3])}成交占比已是 60 日均值的 1.5 倍以上，交易偏拥挤。" if crowded else ""))
    return {"table": t, "clusters": clusters, "speed": speed, "cors": cors, "verdict": verdict, "text": text,
            "lead": lead.index.tolist(), "improve": improve.index.tolist(), "fade": fade.index.tolist(),
            "turned": turned.index.tolist(), "asof": close.index[-1].strftime("%Y-%m-%d")}


def why(rot: dict, news_items: list[dict], per: int = 2) -> list[tuple[str, str, list[dict]]]:
    """给"新轮动方向"和"主线"各找近 7 天相关新闻：[(行业, 象限, [新闻])]。"""
    out = []
    picks = [(i, "改善") for i in rot["improve"][:3]] + [(i, "领先") for i in rot["lead"][:3]]
    for ind, q in picks:
        pat = KEYWORDS.get(ind)
        if not pat:
            continue
        hits = [it for it in news_items if re.search(pat, it["title"])]
        hits.sort(key=lambda it: it["ts"], reverse=True)       # 新的在前
        hits.sort(key=lambda it: it["score"], reverse=True)    # 再按重要度（稳定排序）
        out.append((ind, q, hits[:per]))
    return out
