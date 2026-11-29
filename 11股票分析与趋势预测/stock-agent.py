# -*- coding: utf-8 -*-
"""股票趋势分析与预测智能体（第 11 章教程版）。

链路（固定线性图，与教材一致）：
    START → get_data → preprocess → calc_indicators → generate_chart
          → analyze → predict → advice → integrate → END

三种 CLI 形态，与第 07–10 章保持一致：
    默认       启动 Gradio 界面（plotly 图嵌在页面里）
    --selftest 不启界面，用固定代码 + 固定日期区间跑通整条链路
    --mock     完全离线：内置样本 OHLC，不调 akshare、不调大模型

⚠️ 本脚本只做教学演示：预测用的是「收盘价对交易日序号做一元线性回归」，
   不是投资建议，也不代表任何真实市场判断。
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import sys
from datetime import date, datetime, timedelta
from typing import Any, Optional, TypedDict

# ============================================================
# 1. 依赖与配置（惰性导入，缺包不崩）
# ============================================================
MISSING_HINTS = {
    "akshare": "pip install akshare",
    "plotly": "pip install plotly",
    "sklearn": "pip install scikit-learn",
}

# 可选依赖：pandas 是所有路径都要用的；akshare（行情源）、plotly（画图）、
# scikit-learn（回归）只在真跑/真画图/真预测时需要，缺了就走降级或 mock。
try:
    import pandas as pd
except ImportError:  # pragma: no cover - pandas 是本仓库基础依赖
    print("⚠️  缺少 pandas，无法运行：pip install pandas")
    raise SystemExit(0)

def _optional_import(module: str):
    """尝试导入可选依赖，失败返回 None（真正的提示在 main() 里统一打印）。"""
    try:
        return __import__(module)
    except ImportError:
        return None


def _optional_import_submodule(dotted_path: str):
    """导入 a.b 这种子模块；用 importlib 拿子模块对象，而不是顶层的 a。"""
    try:
        return importlib.import_module(dotted_path)
    except ImportError:
        return None

# ============================================================
# 2. 业务常量
# ============================================================
# 默认股票与日期区间：--selftest / mock 用它，保证输出可复现
DEFAULT_STOCK_CODE = "600519"            # 贵州茅台（教材示例里常用的样本股）
DEFAULT_START = "2025-11-01"             # 固定起点，避免「同一天跑两次结果不同」
DEFAULT_END = "2025-12-31"               # 固定终点
FUTURE_DAYS = 3                          # 线性回归外推 3 个交易日
MIN_ROWS = 25                            # 少于 25 行算不出 MA20，直接判「样本不足」
MAX_ROWS = 250                           # 超过 250 行截断，避免单次请求过大
MA_WINDOWS = (5, 10, 20)                 # 均线窗口：短期/中期/月线
RSI_WINDOW = 14                          # RSI 周期，常见默认值
ADVICE_TREND_THRESHOLD = 0.01            # 日均斜率相对价格超过 1% 才算「明显趋势」

# 大模型走统一 OpenAI 兼容网关（第 01–10 章同一套约定）
LLM_API_KEY = os.getenv("LLM_API_KEY") or os.getenv("deepseek_API_KEY")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://tokenrhythm.studio/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-v4.1-flash-1017")

_STOCK_CODE_PATTERN = re.compile(r"^\d{6}$")

# ============================================================
# 3. 内置样本数据（--mock 专用，完全离线）
# ============================================================
# 这是一份**手工构造的样本**，不是真实行情：以 2025-11-03 起按交易日推进，
# 价格围绕 1500 元做缓慢上行 + 回撤，最高/最低/开盘都在收盘价附近小幅偏移。
# 目的只有一个：让 --mock 与 --selftest 的输出可以逐字复现。
MOCK_OHLC_ROWS = [
    # (日期, 开盘, 最高, 最低, 收盘, 成交量(手))
    ("2025-11-03", 1502.00, 1521.40, 1495.10, 1516.80, 32150),
    ("2025-11-04", 1517.20, 1528.90, 1508.60, 1510.30, 29870),
    ("2025-11-05", 1509.50, 1532.70, 1502.40, 1529.60, 35410),
    ("2025-11-06", 1530.80, 1544.20, 1518.30, 1522.10, 33260),
    ("2025-11-07", 1521.40, 1537.60, 1512.80, 1534.50, 30980),
    ("2025-11-10", 1535.90, 1552.30, 1527.60, 1547.20, 34890),
    ("2025-11-11", 1546.10, 1558.40, 1533.50, 1539.70, 32140),
    ("2025-11-12", 1538.20, 1549.80, 1521.90, 1526.40, 30570),
    ("2025-11-13", 1525.60, 1541.30, 1515.20, 1537.90, 29430),
    ("2025-11-14", 1538.40, 1561.70, 1531.80, 1556.30, 38620),
    ("2025-11-17", 1557.10, 1570.50, 1544.90, 1550.80, 34270),
    ("2025-11-18", 1549.60, 1563.20, 1536.40, 1543.10, 31980),
    ("2025-11-19", 1542.70, 1559.60, 1528.30, 1555.40, 33210),
    ("2025-11-20", 1556.20, 1574.80, 1548.10, 1569.20, 37540),
    ("2025-11-21", 1568.50, 1581.30, 1554.60, 1558.70, 34160),
    ("2025-11-24", 1557.30, 1572.90, 1541.80, 1548.20, 32890),
    ("2025-11-25", 1547.60, 1565.40, 1536.70, 1561.80, 31570),
    ("2025-11-26", 1562.40, 1580.10, 1553.20, 1573.60, 36240),
    ("2025-11-27", 1574.80, 1588.50, 1561.30, 1566.90, 33810),
    ("2025-11-28", 1566.20, 1579.40, 1552.80, 1558.30, 31260),
    ("2025-12-01", 1557.90, 1575.60, 1544.20, 1571.40, 34580),
    ("2025-12-02", 1572.60, 1591.20, 1563.50, 1584.30, 37920),
    ("2025-12-03", 1585.10, 1597.80, 1571.40, 1576.60, 33470),
    ("2025-12-04", 1575.80, 1592.30, 1562.90, 1588.70, 31840),
    ("2025-12-05", 1589.60, 1603.50, 1578.20, 1596.10, 35210),
    ("2025-12-08", 1595.30, 1611.70, 1584.60, 1605.40, 36780),
    ("2025-12-09", 1606.80, 1620.40, 1592.30, 1598.20, 34120),
    ("2025-12-10", 1597.50, 1613.60, 1585.70, 1608.90, 32960),
    ("2025-12-11", 1609.70, 1625.10, 1597.40, 1618.50, 35470),
    ("2025-12-12", 1619.20, 1634.80, 1606.10, 1627.30, 38150),
]


def load_mock_dataframe() -> "pd.DataFrame":
    """把内置样本转成与 akshare 同列的 DataFrame（离线路径唯一数据源）。"""
    rows = [
        {
            "日期": row[0],
            "开盘": row[1],
            "最高": row[2],
            "最低": row[3],
            "收盘": row[4],
            "成交量": row[5],
        }
        for row in MOCK_OHLC_ROWS
    ]
    return pd.DataFrame(rows)


# ============================================================
# 4. 状态定义
# ============================================================
class AgentState(TypedDict, total=False):
    """图的共享状态：每个节点只返回自己写的那几个字段（增量更新）。"""

    stock_code: str                    # 股票代码（6 位）
    start_date: str                    # 起始日期 YYYY-MM-DD
    end_date: str                      # 结束日期 YYYY-MM-DD
    mock: bool                         # 是否离线样本
    stock_data: Optional[Any]          # 原始行情 DataFrame
    processed_data: Optional[Any]      # 清洗后（列名英文化、按日期排序）的 DataFrame
    technical_indicators: dict         # 最新一根 K 线的技术指标
    analysis_report: str               # 技术面文字分析
    trend_chart: Optional[Any]         # plotly Figure（离线无 plotly 时为 None）
    trend_prediction: dict             # 预测结果：方向 + 置信度 + 未来 3 日价格
    investment_advice: str             # 风险提示 + 建议
    final_report: str                  # 汇总报告（Markdown）
    error: str                         # 非空表示链路中止，后续节点直接透传


# ============================================================
# 5. 工具函数：校验、取数、指标、画图
# ============================================================
def validate_stock_code(code: str) -> str:
    """校验并规范化股票代码：只接受 6 位数字，兼容 600519.SH 这种写法。"""
    raw = (code or "").strip().upper()
    stripped = raw.split(".")[0]  # 去掉 .SH / .SZ 后缀，akshare 只需要 6 位数字
    if not _STOCK_CODE_PATTERN.match(stripped):
        raise ValueError(f"股票代码必须是 6 位数字，收到：{code!r}")
    return stripped


def validate_date_range(start: str, end: str) -> tuple[str, str]:
    """校验日期区间：YYYY-MM-DD、起点不晚于终点、区间不超过 MAX_ROWS 个自然日。"""
    try:
        start_dt = datetime.strptime(start, "%Y-%m-%d").date()
        end_dt = datetime.strptime(end, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"日期格式必须是 YYYY-MM-DD：{exc}") from exc
    if start_dt > end_dt:
        raise ValueError(f"起始日期 {start} 晚于结束日期 {end}")
    if (end_dt - start_dt).days > 400:
        raise ValueError("日期区间超过 400 天，请缩小范围（单次最多分析一年）")
    return start_dt.isoformat(), end_dt.isoformat()


def fetch_stock_data(code: str, start: str, end: str, mock: bool) -> "pd.DataFrame":
    """取日线行情：mock 走内置样本，否则用 akshare 真源（东财接口）。"""
    if mock:
        df = load_mock_dataframe()
        # 样本数据也按用户给的区间过滤，保证「改区间后结果跟着变」
        dates = pd.to_datetime(df["日期"]).dt.date
        mask = (dates >= date.fromisoformat(start)) & (dates <= date.fromisoformat(end))
        return df[mask].reset_index(drop=True)

    akshare = _optional_import("akshare")
    if akshare is None:
        raise RuntimeError("未安装 akshare，无法获取真实行情；可改用 --mock 走离线样本")
    # akshare 1.20.46 起把 stock_zh_a_hist 改名为 stock_zh_a_hist_em，旧名会直接抛错
    fetch = getattr(akshare, "stock_zh_a_hist_em", None) or getattr(akshare, "stock_zh_a_hist", None)
    if fetch is None:  # pragma: no cover - 极端版本差异
        raise RuntimeError("当前 akshare 版本没有 stock_zh_a_hist_em 接口，请升级 akshare")
    try:
        df = fetch(
            symbol=code,
            period="daily",
            start_date=start.replace("-", ""),
            end_date=end.replace("-", ""),
            adjust="qfq",  # 前复权：剔除分红送股造成的价格跳空
        )
    except Exception as exc:  # 网络/接口变动都归到这里，统一转成中文提示
        raise RuntimeError(f"akshare 取数失败（网络或接口变动）：{type(exc).__name__}: {exc}") from exc
    if df is None or len(df) == 0:
        raise RuntimeError(f"{code} 在 {start}~{end} 区间没有行情数据（非交易日或代码无效）")
    return df.tail(MAX_ROWS).reset_index(drop=True)


def preprocess(df: "pd.DataFrame") -> "pd.DataFrame":
    """中文列名换成英文、日期转 datetime、按日期升序、丢空值。"""
    renamed = df.rename(
        columns={
            "日期": "date",
            "开盘": "open",
            "最高": "high",
            "最低": "low",
            "收盘": "close",
            "成交量": "volume",
        }
    )
    need = ["date", "open", "high", "low", "close", "volume"]
    missing = [col for col in need if col not in renamed.columns]
    if missing:
        raise ValueError(f"行情数据缺少列：{missing}")
    out = renamed[need].copy()
    out["date"] = pd.to_datetime(out["date"])
    out = out.dropna().sort_values("date").reset_index(drop=True)
    if len(out) < MIN_ROWS:
        raise ValueError(f"有效行情只有 {len(out)} 行，少于 {MIN_ROWS} 行无法计算 MA20")
    return out


def calc_indicators(df: "pd.DataFrame") -> tuple["pd.DataFrame", dict]:
    """计算 MA5/MA10/MA20、RSI14、日涨跌幅，返回带指标列的 DataFrame 与最新一行的摘要。"""
    data = df.copy()
    for window in MA_WINDOWS:
        data[f"ma{window}"] = data["close"].rolling(window=window).mean()

    delta = data["close"].diff()
    gain = delta.clip(lower=0).rolling(window=RSI_WINDOW).mean()
    loss = (-delta.clip(upper=0)).rolling(window=RSI_WINDOW).mean()
    # 连续下跌时 loss=0，RS 用无穷大表示；全零时给 0 让 RSI=0 而不是 NaN
    rs = gain / loss.replace(0, float("nan"))
    data["rsi"] = 100 - (100 / (1 + rs))
    data["pct_change"] = data["close"].pct_change() * 100

    latest = data.iloc[-1]
    indicators = {
        "最新价": round(float(latest["close"]), 2),
        "涨跌幅(%)": 0.0 if pd.isna(latest["pct_change"]) else round(float(latest["pct_change"]), 2),
        "MA5": None if pd.isna(latest["ma5"]) else round(float(latest["ma5"]), 2),
        "MA10": None if pd.isna(latest["ma10"]) else round(float(latest["ma10"]), 2),
        "MA20": None if pd.isna(latest["ma20"]) else round(float(latest["ma20"]), 2),
        "RSI14": None if pd.isna(latest["rsi"]) else round(float(latest["rsi"]), 2),
        "近5日累计涨跌幅(%)": round(float(data["pct_change"].tail(5).sum()), 2),
        "样本行数": int(len(data)),
    }
    return data, indicators


def build_chart(data: "pd.DataFrame", title: str):
    """用 plotly 画 K 线 + 均线 + 成交量；没有 plotly 时返回 None（不影响文字报告）。"""
    # plotly 的顶层包不自动带出 graph_objects，必须显式 import 子模块
    plotly_go = _optional_import_submodule("plotly.graph_objects")
    if plotly_go is None:
        return None
    fig = plotly_go.Figure()
    fig.add_trace(
        plotly_go.Candlestick(
            x=data["date"], open=data["open"], high=data["high"], low=data["low"], close=data["close"], name="K线"
        )
    )
    for window, color in ((5, "#1f77b4"), (10, "#ff7f0e"), (20, "#2ca02c")):
        column = f"ma{window}"
        if column in data and not data[column].isna().all():
            fig.add_trace(plotly_go.Scatter(x=data["date"], y=data[column], mode="lines", name=f"MA{window}",
                                            line=dict(color=color, width=1)))
    fig.add_trace(
        plotly_go.Bar(
            x=data["date"],
            y=data["volume"] / 10000,  # akshare 成交量单位是「手」，除以一万显示为万手
            name="成交量(万手)",
            yaxis="y2",
            marker=dict(color="#888888"),
            opacity=0.45,
        )
    )
    fig.update_layout(
        title=title,
        xaxis_rangeslider_visible=False,
        yaxis=dict(title="价格(元)", domain=[0.25, 1]),
        yaxis2=dict(title="成交量(万手)", overlaying="y", side="right", anchor="x", domain=[0, 0.2]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
        template="plotly_white",
    )
    return fig


# ============================================================
# 6. 线性回归预测（教学演示，不是投资建议）
# ============================================================
def fit_trend(data: "pd.DataFrame") -> dict:
    """用一元线性回归拟合「收盘价 ~ 交易日序号」，外推未来 FUTURE_DAYS 个交易日。

    模型：close = a + b * t，t 为 0..n-1 的序号（不是真实日历，跳过周末与节假日）。
    指标：
        - 斜率 b：每个交易日平均涨跌金额，再除以均价得到「日均斜率(%)」
        - R²：线性拟合能解释的价格方差比例，用来衡量「这条直线靠不靠谱」
        - 置信度：把 R² 与样本量（MIN_ROWS..MAX_ROWS）做加权，落在 0..1
    这不是投资模型：真实股价受基本面、情绪、政策影响，一条直线解释不了。
    """
    # sklearn 顶层包不暴露 LinearRegression，必须从 sklearn.linear_model 里拿
    sklearn_linear = _optional_import_submodule("sklearn.linear_model")
    if sklearn_linear is None or not hasattr(sklearn_linear, "LinearRegression"):
        raise RuntimeError("未安装 scikit-learn，无法做回归预测；pip install scikit-learn")
    numpy = _optional_import("numpy")
    if numpy is None:  # pragma: no cover - numpy 随 pandas 一起装
        raise RuntimeError("未安装 numpy，无法做回归预测")

    y = data["close"].to_numpy(dtype=float)
    x = numpy.arange(len(y)).reshape(-1, 1)
    model = sklearn_linear.LinearRegression().fit(x, y)
    future_x = numpy.array([len(y) + i for i in range(FUTURE_DAYS)]).reshape(-1, 1)
    future_pred = model.predict(future_x)
    r2 = float(model.score(x, y))
    slope = float(model.coef_[0])
    mean_price = float(y.mean())
    slope_pct = slope / mean_price if mean_price else 0.0
    if slope_pct > ADVICE_TREND_THRESHOLD:
        direction = "看涨"
    elif slope_pct < -ADVICE_TREND_THRESHOLD:
        direction = "看跌"
    else:
        direction = "震荡"
    # 置信度 = R² × 样本充分度（样本越接近 MAX_ROWS 越接近 1），再夹到 0..1
    sample_factor = min(1.0, len(y) / MAX_ROWS + 0.5)
    confidence = max(0.0, min(1.0, r2 * sample_factor))
    return {
        "direction": direction,
        "daily_slope": round(slope, 4),
        "daily_slope_pct": round(slope_pct * 100, 3),
        "r2": round(r2, 4),
        "confidence": round(confidence, 3),
        "future_prices": [round(float(value), 2) for value in future_pred],
        "sample_rows": int(len(y)),
        "window_days": FUTURE_DAYS,
    }


def build_prediction_text(code: str, prediction: dict) -> str:
    """把预测结果写成一段中文说明（--mock 与网关不可用时都用它）。"""
    prices = "、".join(f"{value:.2f}" for value in prediction["future_prices"])
    return (
        f"线性回归（样本 {prediction['sample_rows']} 行，外推 {prediction['window_days']} 个交易日）："
        f"日均斜率 {prediction['daily_slope_pct']:.3f}%，R²={prediction['r2']:.4f}，"
        f"方向判为「{prediction['direction']}」，置信度 {prediction['confidence']:.3f}，"
        f"未来 {prediction['window_days']} 日参考价 {prices} 元。"
        f"（教学演示，不是投资建议）"
    )


# ============================================================
# 7. 大模型（可选）：风格化解读，失败不影响主链路
# ============================================================
def call_llm(prompt: str) -> str:
    """调统一网关做文字润色；无 key / 网络失败都返回空串，由调用方走模板。"""
    if not LLM_API_KEY:
        return ""
    try:
        from langchain_openai import ChatOpenAI
    except ImportError:  # pragma: no cover
        return ""
    try:
        llm = ChatOpenAI(model=LLM_MODEL, base_url=LLM_BASE_URL, api_key=LLM_API_KEY, temperature=0.3, timeout=45)
        response = llm.invoke(prompt)
        text = getattr(response, "content", "") or ""
        return text.strip() if isinstance(text, str) else ""
    except Exception:  # 网关异常一律降级到模板，不中断链路
        return ""


def make_analysis_text(code: str, indicators: dict, df: "pd.DataFrame", use_llm: bool) -> str:
    """技术面白话解读：先用规则给结论，再（可选）让模型润色一段。"""
    close = indicators["最新价"]
    ma5, ma10, ma20 = indicators["MA5"], indicators["MA10"], indicators["MA20"]
    rsi = indicators["RSI14"]
    facts = [f"{code} 最新收盘 {close:.2f} 元，近 5 日累计 {indicators['近5日累计涨跌幅(%)']:+.2f}%。"]
    if ma5 and ma20:
        facts.append(f"MA5 {ma5:.2f} {'站上' if close >= ma5 else '跌破'} MA5，"
                     f"MA20 {ma20:.2f}，{'短期强于中期' if ma5 >= ma20 else '短期弱于中期'}。")
    if rsi is not None:
        zone = "超买区" if rsi >= 70 else ("超卖区" if rsi <= 30 else "中性区")
        facts.append(f"RSI14 为 {rsi:.2f}，处于{zone}。")
    rule_text = " ".join(facts)
    if not use_llm:
        return rule_text
    prompt = (
        f"请用三句话解读下面这段股票技术面数据，只做客观描述，不要给买卖建议，"
        f"不要出现「必涨」「稳赚」这类词：\n{rule_text}"
    )
    polished = call_llm(prompt)
    return f"{polished}\n\n（规则版：{rule_text}）" if polished else rule_text


def make_advice_text(code: str, prediction: dict, indicators: dict, use_llm: bool) -> str:
    """投资建议：固定保守模板 + 风险提示，模型只做措辞润色。"""
    direction = prediction["direction"]
    confidence = prediction["confidence"]
    template = (
        f"适合人群：能承受波动、且只把这套分析当学习材料的读者。\n"
        f"参考结论：模型判为「{direction}」，置信度 {confidence:.3f}；"
        f"RSI14 为 {indicators['RSI14'] if indicators['RSI14'] is not None else '不可用'}。\n"
        f"风险提示：本结论来自线性回归的机械外推，未考虑公司基本面、消息面与政策变化；"
        f"股市有风险，投资需谨慎，本报告不构成任何投资建议。"
    )
    if not use_llm:
        return template
    polished = call_llm(
        f"把下面这段投资建议改写得更易读，保持同样的保守口径与风险提示，不要新增任何预测数字：\n{template}"
    )
    return f"{polished}\n\n（模板版：{template}）" if polished else template


# ============================================================
# 8. 图节点（每个节点只返回自己改的字段 + 错误透传）
# ============================================================
def _halted(state: AgentState) -> Optional[dict]:
    """上游已出错时，后续节点原样透传错误，不再做计算。"""
    if state.get("error"):
        return {"error": state["error"]}
    return None


def get_data_node(state: AgentState) -> dict:
    """节点 1：校验参数并取行情（mock 走样本，否则走 akshare）。"""
    try:
        code = validate_stock_code(state.get("stock_code", ""))
        start, end = validate_date_range(state.get("start_date", ""), state.get("end_date", ""))
        df = fetch_stock_data(code, start, end, bool(state.get("mock")))
        return {"stock_code": code, "start_date": start, "end_date": end, "stock_data": df}
    except (ValueError, RuntimeError) as exc:
        return {"error": f"取数失败：{exc}"}


def preprocess_node(state: AgentState) -> dict:
    """节点 2：清洗行情（列名英文化、排序、去空、样本量检查）。"""
    halted = _halted(state)
    if halted:
        return halted
    try:
        return {"processed_data": preprocess(state["stock_data"])}
    except (ValueError, KeyError) as exc:
        return {"error": f"预处理失败：{exc}"}


def calc_indicators_node(state: AgentState) -> dict:
    """节点 3：算 MA/RSI/涨跌幅，写回带指标列的 DataFrame 与摘要。"""
    halted = _halted(state)
    if halted:
        return halted
    try:
        data, indicators = calc_indicators(state["processed_data"])
        return {"processed_data": data, "technical_indicators": indicators}
    except (ValueError, KeyError) as exc:
        return {"error": f"指标计算失败：{exc}"}


def generate_chart_node(state: AgentState) -> dict:
    """节点 4：画 K 线图；没有 plotly 时返回 None，链路继续走文字报告。"""
    halted = _halted(state)
    if halted:
        return halted
    fig = build_chart(state["processed_data"], f"{state['stock_code']} 日线 K 线 + 均线")
    return {"trend_chart": fig}


def analyze_node(state: AgentState) -> dict:
    """节点 5：技术面文字分析（模型可选，失败降级到规则版）。"""
    halted = _halted(state)
    if halted:
        return halted
    try:
        text = make_analysis_text(
            state["stock_code"], state["technical_indicators"], state["processed_data"],
            use_llm=not state.get("mock"),
        )
        return {"analysis_report": text}
    except (ValueError, KeyError) as exc:
        return {"error": f"技术分析失败：{exc}"}


def predict_node(state: AgentState) -> dict:
    """节点 6：线性回归外推 3 个交易日（教学演示，不是投资建议）。"""
    halted = _halted(state)
    if halted:
        return halted
    try:
        prediction = fit_trend(state["processed_data"])
        return {"trend_prediction": prediction}
    except (ValueError, RuntimeError) as exc:
        return {"error": f"趋势预测失败：{exc}"}


def advice_node(state: AgentState) -> dict:
    """节点 7：生成保守的口头建议 + 风险提示。"""
    halted = _halted(state)
    if halted:
        return halted
    try:
        text = make_advice_text(
            state["stock_code"], state["trend_prediction"], state["technical_indicators"],
            use_llm=not state.get("mock"),
        )
        return {"investment_advice": text}
    except (ValueError, KeyError) as exc:
        return {"error": f"投资建议生成失败：{exc}"}


def integrate_node(state: AgentState) -> dict:
    """节点 8：汇总成 Markdown 报告。"""
    halted = _halted(state)
    if halted:
        return halted
    indicators_json = json.dumps(state["technical_indicators"], ensure_ascii=False, indent=2)
    prediction_text = build_prediction_text(state["stock_code"], state["trend_prediction"])
    report = (
        f"# {state['stock_code']} 股票分析预测报告\n\n"
        f"**区间**：{state['start_date']} ~ {state['end_date']}"
        f"（{'离线样本数据' if state.get('mock') else 'akshare 实时行情'}）\n\n"
        f"## 一、核心指标\n```json\n{indicators_json}\n```\n\n"
        f"## 二、技术面分析\n{state['analysis_report']}\n\n"
        f"## 三、走势预测\n{prediction_text}\n\n"
        f"## 四、投资建议\n{state['investment_advice']}\n\n"
        f"---\n⚠️ 风险提示：本报告由历史数据与线性回归教学模型生成，"
        f"不构成任何投资决策依据，股市有风险，投资需谨慎。"
    )
    return {"final_report": report}


# ============================================================
# 9. 建图（惰性：调用时才建，import 不产生副作用）
# ============================================================
def build_agent():
    """构建并编译线性工作流：取数 → 清洗 → 指标 → 画图 → 分析 → 预测 → 建议 → 汇总。"""
    from langgraph.graph import END, START, StateGraph

    graph = StateGraph(AgentState)
    graph.add_node("get_data", get_data_node)
    graph.add_node("preprocess", preprocess_node)
    graph.add_node("calc_indicators", calc_indicators_node)
    graph.add_node("generate_chart", generate_chart_node)
    graph.add_node("analyze", analyze_node)
    graph.add_node("predict", predict_node)
    graph.add_node("advice", advice_node)
    graph.add_node("integrate", integrate_node)

    graph.add_edge(START, "get_data")
    graph.add_edge("get_data", "preprocess")
    graph.add_edge("preprocess", "calc_indicators")
    graph.add_edge("calc_indicators", "generate_chart")
    graph.add_edge("generate_chart", "analyze")
    graph.add_edge("analyze", "predict")
    graph.add_edge("predict", "advice")
    graph.add_edge("advice", "integrate")
    graph.add_edge("integrate", END)
    return graph.compile()


_AGENT = None


def get_agent():
    """进程内复用同一个编译后的图（惰性单例）。"""
    global _AGENT
    if _AGENT is None:
        _AGENT = build_agent()
    return _AGENT


def run_analysis(code: str, start: str = DEFAULT_START, end: str = DEFAULT_END, mock: bool = False) -> dict:
    """跑一次完整分析，返回最终状态；出错时 error 字段非空。"""
    state: AgentState = {
        "stock_code": code,
        "start_date": start,
        "end_date": end,
        "mock": mock,
    }
    return get_agent().invoke(state)


# ============================================================
# 10. 三种 CLI 形态
# ============================================================
SELFTEST_CASES = [
    ("600519", "2025-11-01", "2025-12-31"),
]


def _first_line(text: str) -> str:
    """取报告里第一行非空、非标题的内容，用于自测输出。"""
    for line in (text or "").splitlines():
        cleaned = line.strip().lstrip("#").strip()
        if cleaned and not cleaned.startswith("---"):
            return cleaned
    return "（空）"


def run_selftest(mock: bool) -> int:
    """--selftest：固定代码 + 固定区间跑通整条链路，打印四个关键字段。"""
    mode = "离线 mock" if mock else "akshare 实时行情"
    print(f"股票分析｜模式：{mode}")
    failures = 0
    for code, start, end in SELFTEST_CASES:
        try:
            result = run_analysis(code, start, end, mock=mock)
        except Exception as exc:  # 自测要看到真错误，不能被吞掉
            print(f"[{code}] 运行异常：{type(exc).__name__}: {exc}")
            failures += 1
            continue
        if result.get("error"):
            print(f"[{code}] 失败：{result['error']}")
            failures += 1
            continue
        rows = len(result["processed_data"])
        indicators = result["technical_indicators"]
        prediction = result["trend_prediction"]
        print(f"[{code}] 取到 {rows} 行数据 → 指标 MA5={indicators['MA5']} MA20={indicators['MA20']} "
              f"RSI14={indicators['RSI14']} → 预测 {prediction['direction']}"
              f"（置信度 {prediction['confidence']:.3f}）")
        print(f"    报告首行：{_first_line(result['final_report'])}")
        if not result.get("final_report"):
            failures += 1
    if failures:
        print(f"❌ 自测失败：{failures} 条用例未通过")
        return 1
    print(f"✅ 自测完成：{len(SELFTEST_CASES)} 条用例全部通过。")
    return 0


def launch_ui(port: int, mock: bool) -> int:
    """默认形态：启动 Gradio 界面；缺 gradio 时给出安装提示并正常退出。"""
    try:
        import gradio as gr
    except ImportError:
        print('⚠️  未安装 gradio，无法启动界面。请先执行：pip install "gradio>=5.0,<6.0"')
        print("    也可以用 --selftest 无界面验证整条链路：python stock-agent.py --mock --selftest")
        return 0

    def analyze_ui(code: str, start: str, end: str):
        """界面回调：返回 (报告 Markdown, plotly 图)；参数错误直接回显中文提示。"""
        try:
            result = run_analysis((code or "").strip(), (start or "").strip(), (end or "").strip(), mock=mock)
        except (ValueError, RuntimeError) as exc:
            return f"❌ 参数有误：{exc}", None
        if result.get("error"):
            return f"❌ {result['error']}", None
        return result["final_report"], result["trend_chart"]

    with gr.Blocks(title="股票趋势分析（教学演示）") as demo:
        gr.Markdown("# 📈 股票趋势分析与预测（教学演示）\n"
                    "基于 LangGraph + akshare + 线性回归。**仅为教学演示，不构成投资建议。**")
        with gr.Row():
            code_box = gr.Textbox(label="股票代码（6 位数字）", value=DEFAULT_STOCK_CODE)
            start_box = gr.Textbox(label="开始日期", value=DEFAULT_START)
            end_box = gr.Textbox(label="结束日期", value=DEFAULT_END)
        run_btn = gr.Button("开始分析", variant="primary")
        with gr.Row():
            report_box = gr.Markdown(label="分析报告")
            chart_box = gr.Plot(label="K 线图")
        run_btn.click(analyze_ui, inputs=[code_box, start_box, end_box], outputs=[report_box, chart_box])

    demo.launch(server_name="127.0.0.1", server_port=port, share=False)
    return 0


def check_dependencies() -> list[str]:
    """返回缺失的顶层依赖名（供主流程决定是否降级）。"""
    missing = []
    for module in ("akshare", "plotly", "sklearn"):
        if _optional_import(module) is None:
            missing.append(module)
    return missing


def main(argv: Optional[list[str]] = None) -> int:
    """CLI 入口：默认界面，--selftest 自测，--mock 离线。"""
    parser = argparse.ArgumentParser(description="股票趋势分析与预测智能体（教学演示）")
    parser.add_argument("--selftest", action="store_true", help="不启界面，跑固定用例")
    parser.add_argument("--mock", action="store_true", help="完全离线：内置样本 + 不调模型")
    parser.add_argument("--port", type=int, default=7860, help="界面端口，默认 7860")
    args = parser.parse_args(argv)

    if args.mock:
        print("ℹ️  离线 mock 模式：使用内置样本行情，不调 akshare、不调大模型。")
    else:
        missing = check_dependencies()
        if missing:
            hints = "；".join(f"{name}：{MISSING_HINTS[name]}" for name in missing)
            print(f"⚠️  缺少依赖 {', '.join(missing)}，无法获取真实行情。{hints}")
            print("    也可以直接用离线样本跑：python stock-agent.py --mock --selftest")
            return 0

    if args.selftest:
        return run_selftest(mock=args.mock)
    return launch_ui(args.port, mock=args.mock)


if __name__ == "__main__":
    sys.exit(main())
