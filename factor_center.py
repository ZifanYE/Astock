# -*- coding: utf-8 -*-
"""
factor_center.py —— 因子研究（量化交易页里的一个 tab）
=====================================================
数据来源：STOCK_alarm 的 quant-daily workflow 每天跑 `python -m quant factors`，
把 reports/platform/factors.json 推到本仓库 data/platform/。本页只读展示。

回答的问题：每个因子（近5日涨幅、波动率、MACD 柱……）今天打分高的票，之后是不是真的涨得多。
"""
import os
import json

import altair as alt
import pandas as pd
import streamlit as st

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "platform", "factors.json")
PCT = st.column_config.NumberColumn(format="%.1f%%")
IC = st.column_config.NumberColumn(format="%+.3f")

HOWTO = """
- **IC**：每天把股票按因子排名、再按之后的收益排名，两个排名的相关系数，取所有交易日的平均。
  **> 0 = 分高的之后涨得多（动量）；< 0 = 分低的之后涨得多（反转）**。|IC| ≥ 0.03 算有用，≥ 0.05 算强。
  IC1/IC5/IC20 分别是持有 1/5/20 个交易日。
- **ICIR**：IC 均值 ÷ IC 波动，越大越稳定，|ICIR| > 0.3 比较可靠。**t 值** |t| > 2 才不太像运气。
- **验证 IC5 + 方向一致**：研究期得出的结论，到验证期（2024 年）还成立吗？✗ 的因子要警惕。
- **最好组超额**：把股票按因子分 5 组、每 5 天换一次仓，方向对的那组相对全市场平均的年化超额，
  **已扣掉换手带来的交易成本**。A 股不好做空，这是「只做多」实际能拿到的。
- **测试期（2025 年起）默认锁住**：所有挑选和调参都只看研究期 + 验证期，最后定稿才打开一次，防止过拟合。
- 收益口径：t 日收盘出分，t+1 开盘买（开盘涨停买不到的剔除），持有 h 天后开盘卖，再减去当天全市场平均。
"""


def _load():
    if not os.path.exists(PATH):
        return None
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)


def _get(d, *ks):
    for k in ks:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _pct(v):
    return None if v is None else v * 100


def _table(res):
    h = str(res["main_horizon"])
    rows = []
    for f in res["factors"]:
        r5 = _get(f, "ic", h, "research") or {}
        v5 = _get(f, "ic", h, "validate", "mean")
        same = None
        if v5 is not None and r5.get("mean") is not None:
            same = "✓" if (v5 >= 0) == (r5["mean"] >= 0) else "✗"
        rows.append({
            "key": f["key"],
            "因子": f["title"],
            "类别": f["group"],
            "IC1": _get(f, "ic", "1", "research", "mean"),
            "IC5": r5.get("mean"),
            "IC20": _get(f, "ic", "20", "research", "mean"),
            "ICIR5": r5.get("ir"),
            "t值": r5.get("t"),
            "验证 IC5": v5,
            "方向一致": same,
            "最好组超额(研究)": _pct(_get(f, "quintile", "research", "best_net")),
            "最好组超额(验证)": _pct(_get(f, "quintile", "validate", "best_net")),
            "换手": _pct(_get(f, "quintile", "research", "turnover")),
        })
    df = pd.DataFrame(rows)
    df["_s"] = df["ICIR5"].abs()
    return df.sort_values("_s", ascending=False).drop(columns="_s")


def _detail(res, f):
    st.caption(f"{f['desc']}　·　研究期方向："
               f"{'分高的涨得多（动量）' if f['sign'] > 0 else '分低的涨得多（反转）'}")
    c1, c2 = st.columns(2)

    with c1:
        st.markdown("**每月平均 IC（5 日）**")
        m = pd.DataFrame({"月份": list(f["monthly"]), "IC": list(f["monthly"].values())})
        if not m.empty:
            m["月份"] = pd.to_datetime(m["月份"])
            val_start = _get(res, "periods", "validate", "start")
            ch = alt.Chart(m).mark_bar().encode(
                x=alt.X("月份:T", title=None),
                y=alt.Y("IC:Q", title=None),
                color=alt.condition("datum.IC >= 0", alt.value("#dc2626"), alt.value("#16a34a")),
                tooltip=[alt.Tooltip("月份:T", format="%Y-%m"), alt.Tooltip("IC:Q", format="+.3f")])
            if val_start:
                rule = alt.Chart(pd.DataFrame({"x": [pd.to_datetime(val_start)]})).mark_rule(
                    strokeDash=[4, 4], color="#6b7280").encode(x="x:T")
                ch = ch + rule
            st.altair_chart(ch.properties(height=260), width="stretch")
            st.caption("虚线右边是验证期。红 = 当月分高的涨得多，绿 = 分低的涨得多。")

    with c2:
        st.markdown("**五分组年化超额（每 5 天调仓，未扣成本）**")
        rows = []
        for p in ("research", "validate", "test"):
            q = _get(f, "quintile", p)
            if not q:
                continue
            name = res["periods"][p]["name"]
            for i, v in enumerate(q["groups"], 1):
                rows.append({"组": f"第{i}组", "时期": name, "年化超额": v * 100})
        if rows:
            g = pd.DataFrame(rows)
            ch = alt.Chart(g).mark_bar().encode(
                x=alt.X("组:N", title="因子从低到高 →", axis=alt.Axis(labelAngle=0)),
                xOffset="时期:N",
                y=alt.Y("年化超额:Q", title="%"),
                color=alt.Color("时期:N", scale=alt.Scale(range=["#2563eb", "#d97706", "#7c3aed"]),
                                legend=alt.Legend(orient="top", title=None)),
                tooltip=["时期", "组", alt.Tooltip("年化超额:Q", format="+.1f")])
            st.altair_chart(ch.properties(height=260), width="stretch")
            q = _get(f, "quintile", "research") or {}
            if q:
                st.caption(f"研究期：最好的是第 {q['best_group']} 组，扣成本后年化超额 "
                           f"{q['best_net'] * 100:+.1f}%，每次调仓换掉 {q['turnover'] * 100:.0f}% 的票，"
                           f"组间单调性 {q['monotonic']:+.2f}（1 = 完全按顺序）。")

    y = f.get("yearly") or {}
    if y:
        st.markdown("**逐年平均 IC（5 日）**　" + "　".join(f"{k}：`{v:+.3f}`" for k, v in y.items()))


def _corr(res):
    c = res.get("corr") or {}
    if not c.get("matrix"):
        return
    titles = {f["key"]: f["title"] for f in res["factors"]}
    keys = c["keys"]
    rows = [{"a": titles.get(a, a), "b": titles.get(b, b), "r": c["matrix"][i][j]}
            for i, a in enumerate(keys) for j, b in enumerate(keys)]
    df = pd.DataFrame(rows)
    order = [titles.get(k, k) for k in keys]
    base = alt.Chart(df).encode(
        x=alt.X("a:N", sort=order, title=None, axis=alt.Axis(labelAngle=-45, labelOverlap=False)),
        y=alt.Y("b:N", sort=order, title=None, axis=alt.Axis(labelOverlap=False)))
    heat = base.mark_rect().encode(
        color=alt.Color("r:Q", scale=alt.Scale(scheme="redblue", domain=[-1, 1], reverse=True),
                        legend=alt.Legend(title="相关")),
        tooltip=["a", "b", alt.Tooltip("r:Q", format="+.2f")])
    text = base.mark_text(fontSize=9).encode(
        text=alt.Text("r:Q", format=".1f"),
        color=alt.condition("abs(datum.r) > 0.6", alt.value("white"), alt.value("#374151")))
    st.altair_chart((heat + text).properties(height=560), width="stretch")
    st.caption("研究期里各因子截面排名的平均相关。|相关| > 0.6 的两个因子说的基本是同一件事，组合时只留一个。")


def render_factor_ui():
    res = _load()
    if not res:
        st.info("还没有因子数据。STOCK_alarm 的 quant-daily workflow 每天收盘后会自动上传。")
        return

    per = res["periods"]
    test = "🔒 锁定" if per["test"]["locked"] else f"{per['test']['start']} 起"
    pool = ("历史成分股（每天只用当天的沪深300 名单，无幸存者偏差）" if res.get("point_in_time")
            else "当前沪深300 成分股（有幸存者偏差，结果偏乐观）")
    st.caption(f"行情截至 {res['data_as_of']} · 股票池：{pool}，最新 {res['universe']} 只 · "
               f"研究期 {per['research']['start']} ~ {per['research']['end']} · "
               f"验证期 {per['validate']['start']} ~ {per['validate']['end']} · 测试期 {test} · "
               f"生成于 {res['generated_at']}")
    with st.expander("怎么看这张表"):
        st.markdown(HOWTO)

    st.subheader("因子体检")
    df = _table(res)
    st.dataframe(df.drop(columns="key"), hide_index=True, width="stretch",
                 height=38 + 35 * len(df), column_config={
        "IC1": IC, "IC5": IC, "IC20": IC, "验证 IC5": IC,
        "ICIR5": st.column_config.NumberColumn(format="%+.2f"),
        "t值": st.column_config.NumberColumn(format="%+.1f"),
        "最好组超额(研究)": PCT, "最好组超额(验证)": PCT,
        "换手": st.column_config.NumberColumn(format="%.0f%%"),
    })

    st.subheader("单个因子")
    by_key = {f["key"]: f for f in res["factors"]}
    k = st.selectbox("因子", list(df["key"]), format_func=lambda k: by_key[k]["title"])
    _detail(res, by_key[k])

    st.subheader("因子相关性")
    _corr(res)
