import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mdash import fetch, news  # noqa: E402

XML = b"""<?xml version="1.0"?><informationTable xmlns="http://www.sec.gov/edgar/document/thirteenf/informationtable">
<infoTable><nameOfIssuer>ACME CORP</nameOfIssuer><titleOfClass>COM</titleOfClass><cusip>000000001</cusip>
<value>2000</value><shrsOrPrnAmt><sshPrnamt>100</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt></infoTable>
<infoTable><nameOfIssuer>ACME CORP</nameOfIssuer><titleOfClass>COM</titleOfClass><cusip>000000001</cusip>
<value>1000</value><shrsOrPrnAmt><sshPrnamt>50</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt></infoTable>
<infoTable><nameOfIssuer>ACME CORP</nameOfIssuer><titleOfClass>CALL</titleOfClass><cusip>000000001</cusip>
<value>500</value><shrsOrPrnAmt><sshPrnamt>10</sshPrnamt><sshPrnamtType>SH</sshPrnamtType></shrsOrPrnAmt><putCall>Call</putCall></infoTable>
</informationTable>"""


def test_parse_merges_same_cusip_and_keeps_options_separate():
    df = fetch.parse_info_table(XML)
    stock = df[df.put_call == ""].iloc[0]
    assert stock.shares == 150 and stock.value == 3000
    assert (df.put_call == "CALL").sum() == 1


def test_diff_tags_and_flow():
    curr = pd.DataFrame([{"cusip": "A", "put_call": "", "name": "NEW CO", "cls": "", "shares": 10, "value": 100},
                         {"cusip": "B", "put_call": "", "name": "MORE CO", "cls": "", "shares": 20, "value": 200}])
    prev = pd.DataFrame([{"cusip": "B", "put_call": "", "name": "MORE CO", "cls": "", "shares": 10, "value": 90},
                         {"cusip": "C", "put_call": "", "name": "GONE CO", "cls": "", "shares": 5, "value": 50}])
    d = fetch.diff_13f(curr, prev).set_index("cusip")
    assert d.loc["A", "tag"] == "新进" and d.loc["A", "flow"] == 100
    assert d.loc["B", "tag"] == "加仓" and d.loc["B", "flow"] == 100  # 10 股 × 本季价 10
    assert d.loc["C", "tag"] == "清仓" and d.loc["C", "flow"] == -50


def test_classify_levels():
    assert news.classify("央行宣布降准0.5个百分点")[0] == "P0"
    assert news.classify("某公司收到证监会立案调查通知书")[0] == "P1"
    assert news.classify("某地举办文化节")[0] == "P2"
    # 英文里的 "maintain" 不应被当成 AI
    assert "科技" not in news.classify("Board will maintain the current stance")[2]


def test_net_liquidity(monkeypatch):
    idx = pd.to_datetime(["2026-11-18", "2026-11-25"])
    data = {"WALCL": [100, 110], "WDTGAL": [10, 30], "WLRRAL": [5, 5], "WRBWFRBL": [50, 50]}
    monkeypatch.setattr(fetch, "fred_series", lambda sid: pd.Series(data[sid], index=idx, name=sid))
    df = fetch.h41_frame({"assets": ("WALCL", ""), "reserves": ("WRBWFRBL", ""), "tga": ("WDTGAL", ""), "rrp": ("WLRRAL", "")})
    assert list(df["net_liq"]) == [85, 75]
