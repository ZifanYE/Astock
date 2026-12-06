# -*- coding: utf-8 -*-
"""
strategy_center.py —— 策略中心（量化交易页里的一个 tab）
=========================================================
数据来源：STOCK_alarm 的 quant-daily workflow 每天跑完模拟盘和回测后，
把 reports/platform/*.json 推到本仓库 data/platform/。本页只读展示。

  summary.json   各策略回测指标 + 模拟盘现状
  backtest.json  回测净值曲线（含等权基准）+ 最近成交
  paper.json     模拟盘净值、持仓、成交、明日目标
"""
import os
import json

import pandas as pd
import streamlit as st

PLATFORM_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "platform")

PCT = st.column_config.NumberColumn(format="%.1f%%")


def _load(name):
    path = os.path.join(PLATFORM_DIR, f"{name}.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _pct(v):
    return None if v is None else v * 100


def _compare_table(summary):
    rows = []
    for s in summary["strategies"]:
        b, p = s["backtest"], s.get("paper") or {}
        rows.append({
            "策略": s["title"],
            "回测总收益": _pct(b.get("total_return")),
            "年化": _pct(b.get("annual_return")),
            "超额(vs 等权)": _pct(b.get("excess_return")),
            "最大回撤": _pct(b.get("max_drawdown")),
            "夏普": b.get("sharpe"),
            "交易笔数": b.get("trades"),
            "胜率": _pct(b.get("win_rate")),
            "平均每笔": _pct(b.get("avg_trade_return")),
            "模拟盘收益": _pct(p.get("return")),
            "模拟盘起始": p.get("start_date") or "未开始",
        })
    df = pd.DataFrame(rows)
    st.dataframe(df, hide_index=True, width="stretch", column_config={
        c: PCT for c in ["回测总收益", "年化", "超额(vs 等权)", "最大回撤", "胜率", "平均每笔", "模拟盘收益"]
    } | {"夏普": st.column_config.NumberColumn(format="%.2f")})


def _backtest_section(summary, bt):
    titles = {s["key"]: s["title"] for s in summary["strategies"]}
    keys = list(bt["strategies"])
    chosen = st.multiselect("对比的策略", keys, default=keys,
                            format_func=lambda k: titles.get(k, k))
    nav = pd.DataFrame({"等权基准": bt["bench"]}, index=pd.to_datetime(bt["dates"]))
    for k in chosen:
        nav[titles.get(k, k)] = bt["strategies"][k]["nav"]
    # 基准固定灰色，策略用彩色，一眼分开
    palette = ["#2563eb", "#16a34a", "#dc2626", "#d97706", "#7c3aed", "#0891b2", "#db2777"]
    st.line_chart(nav, height=380, color=["#9ca3af"] + palette[:len(chosen)])

    with st.expander("回测最近成交"):
        k = st.selectbox("策略", keys, format_func=lambda k: titles.get(k, k), key="bt_trades")
        trades = pd.DataFrame(bt["strategies"][k]["trades"])
        if trades.empty:
            st.caption("没有成交")
        else:
            st.dataframe(_trade_frame(trades), hide_index=True, width="stretch",
                         column_config={"收益": PCT})


def _trade_frame(trades):
    t = trades.copy()
    t["方向"] = t["side"].map({"buy": "买入", "sell": "卖出"})
    t["收益"] = t["ret"] * 100 if "ret" in t else None
    cols = {"date": "日期", "方向": "方向", "code": "代码", "name": "名称", "shares": "股数",
            "price": "成交价", "fee": "费用", "收益": "收益", "hold_days": "持有天数"}
    t = t[[c for c in cols if c in t]].rename(columns=cols)
    return t.iloc[::-1]


def _paper_section(summary, paper):
    if not paper:
        st.info("模拟盘还没开始。quant-daily 第一次运行后会为每个策略开一个 100 万的虚拟账户。")
        return
    titles = {s["key"]: s["title"] for s in summary["strategies"]}
    k = st.selectbox("模拟盘账户", list(paper), format_func=lambda k: titles.get(k, k))
    p = paper[k]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("总资产", f"{p['equity']:,.0f}", f"{(p['equity'] / p['capital'] - 1) * 100:+.2f}%")
    c2.metric("现金", f"{p['cash']:,.0f}")
    c3.metric("持仓", f"{len(p['positions'])} 只")
    c4.metric("运行", f"{p['start_date']} 起")

    hist = pd.DataFrame(p["history"])
    if len(hist) >= 2:
        st.line_chart(hist.set_index(pd.to_datetime(hist["date"]))["equity"], height=260)

    st.markdown("**当前持仓**")
    pos = pd.DataFrame(p["positions"])
    if pos.empty:
        st.caption("空仓")
    else:
        pos["ret"] = pos["ret"] * 100
        st.dataframe(pos.rename(columns={"code": "代码", "name": "名称", "shares": "股数",
                                         "entry_date": "买入日", "entry_price": "买入价",
                                         "last": "最新价", "ret": "浮盈", "value": "市值"}),
                     hide_index=True, width="stretch", column_config={"浮盈": PCT})

    st.markdown(f"**下一交易日目标**（{p['last_date']} 收盘后生成，开盘成交）")
    pend = pd.DataFrame(p["pending"])
    if pend.empty:
        st.caption("无")
    else:
        pend["weight"] = pend["weight"] * 100
        st.dataframe(pend.rename(columns={"code": "代码", "name": "名称", "weight": "目标仓位"}),
                     hide_index=True, width="stretch", column_config={"目标仓位": PCT})

    st.markdown("**最近成交**")
    trades = pd.DataFrame(p["trades"])
    if trades.empty:
        st.caption("还没有成交")
    else:
        st.dataframe(_trade_frame(trades), hide_index=True, width="stretch",
                     column_config={"收益": PCT})


def render_strategy_ui():
    summary, bt, paper = _load("summary"), _load("backtest"), _load("paper")
    if not summary or not bt:
        st.info("还没有策略数据。STOCK_alarm 的 quant-daily workflow 每天收盘后会自动上传。")
        return

    st.caption(f"行情截至 {summary['data_as_of']} · 股票池 {summary['universe']} 只 · "
               f"生成于 {summary['generated_at']}")

    st.subheader("策略对比")
    _compare_table(summary)
    with st.expander("说明"):
        for n in summary["notes"]:
            st.markdown(f"- {n}")
        for s in summary["strategies"]:
            st.markdown(f"- **{s['title']}**：{s['description']}　`{s['params']}`")

    st.subheader("回测净值")
    _backtest_section(summary, bt)

    st.subheader("模拟盘")
    _paper_section(summary, paper)
