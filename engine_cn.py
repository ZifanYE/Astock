# engine_cn.py
import streamlit as st
import akshare as ak
import pandas as pd
import datetime
import calendar
import os
import json
import time
import altair as alt
import trade_test as trade  # 请确保你的 trade_test.py 文件在同级目录

UNIVERSE = ["沪深300 ETF", "创成长 ETF", "中证2000 ETF", "黄金 ETF", "纳指 ETF"]
# =============================================================================
# 1. 用户管理系统
# =============================================================================

def load_all_users():
    """读取所有用户信息"""
    db_path = "user_data.json"
    if not os.path.exists(db_path) or os.path.getsize(db_path) == 0:
        return {}
    try:
        with open(db_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {}

def save_all_users(all_users):
    """保存所有用户字典"""
    with open("user_data.json", "w", encoding="utf-8") as f:
        json.dump(all_users, f, indent=4, ensure_ascii=False)

def get_default_profile(nickname):
    return {
        "nickname": nickname,
        "color": "#FF4B4B",
        "balance": 100000.0,
        "holdings": {},
        "history": [],    # 记录买卖明细
        "asset_log": [],  # 记录每日总资产 [日期, 金额]
        "avatar": "👩‍💻"
    }

# =============================================================================
# 2. 核心行情函数 (解决 IP 被 Ban 的平替方案)
# =============================================================================

@st.cache_data(ttl=3600)
def get_stock_data(symbol, start_date, end_date):
    """
    稳定版行情获取函数
    解决：
    1. 日期变成1970
    2. 数据不足无法回测
    3. 东方财富IP封锁
    """

    start = pd.to_datetime(start_date)
    end = pd.to_datetime(end_date)

    # 回测需要更长历史
    start_buffer = (start - pd.Timedelta(days=120)).strftime("%Y%m%d")

    df = None

    # ------------------------------------------------
    # 方案1：东方财富接口
    # ------------------------------------------------
    try:
        df = ak.stock_zh_a_hist(
            symbol=symbol,
            period="daily",
            start_date=start_buffer,
            end_date=end_date,
            adjust="qfq"
        )

        if df is not None and not df.empty:

            df = df[['日期', '收盘']].copy()
            df['日期'] = pd.to_datetime(df['日期'], errors="coerce")

            df = df.dropna(subset=['日期'])
            df = df[df['日期'] > pd.Timestamp("1990-01-01")]

            df = df.sort_values('日期').reset_index(drop=True)

            return df

    except Exception as e:
        print("EM接口失败:", e)

    # ------------------------------------------------
    # 方案2：新浪接口（稳定备用）
    # ------------------------------------------------
    try:

        prefix = "sh" if symbol.startswith(("6","5")) else "sz"
        full_symbol = prefix + symbol

        df = ak.stock_zh_a_daily(symbol=full_symbol)

        if df is not None and not df.empty:

            df = df.reset_index()

            df = df.rename(columns={
                "date": "日期",
                "close": "收盘"
            })

            df['日期'] = pd.to_datetime(df['日期'], errors="coerce")

            df = df.dropna(subset=['日期'])

            df = df[df['日期'] > pd.Timestamp("1990-01-01")]

            df = df[['日期','收盘']]

            df = df.sort_values('日期').reset_index(drop=True)

            # 按用户请求区间截取
            df = df[(df['日期'] >= start) & (df['日期'] <= end)]

            return df

    except Exception as e:
        print("Sina接口失败:", e)

    return None

import random


@st.cache_data(ttl=3600)
def get_monitor_data():
    """全家共享的‘懒加载’函数：数据存在 data/ 文件夹，缺几天补几天"""
    assets = {"510300": "hs300_etf", "159967": "czcz_etf", "563000": "zz2000_etf", "518880": "gold_etf", "513100": "nasdaq_etf"}
    display_names = {"510300": "沪深300 ETF", "159967": "创成长 ETF", "563000": "中证2000 ETF", "518880": "黄金 ETF", "513100": "纳指 ETF"}
    
    # 确保 data 文件夹存在
    if not os.path.exists("data"):
        os.makedirs("data")
        
    # 统一使用北京时间判定，避免云端服务器时区坑
    now_bj = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    today = now_bj.date()
    current_hour = now_bj.hour
    results = []

    for code, file_name in assets.items():
        csv_path = f"data/{file_name}.csv"
        df = pd.DataFrame()
        need_update = False
        
        # 1. 检查本地 CSV 状态
        if os.path.exists(csv_path):
            try:
                df = pd.read_csv(csv_path)
                df['date'] = pd.to_datetime(df['date']).dt.date # 统一为 date 类型
                last_date = df['date'].max()
                
                # 逻辑优化：
                # A: 如果最后日期落后今天超过 1 天（如周一查上周五），直接补课
                # B: 如果最后日期是昨天，且今天已经收盘（16点后），触发补课
                if (today - last_date).days > 1:
                    need_update = True
                elif last_date < today and current_hour >= 16:
                    need_update = True
            except:
                need_update = True 
        else:
            need_update = True 

        # 2. 执行“补课”爬虫
        if need_update:
            try:
                full_code = f"sh{code}" if code.startswith('5') else f"sz{code}"
                new_data = ak.fund_etf_hist_sina(symbol=full_code)
                if new_data is not None and not new_data.empty:
                    new_data['date'] = pd.to_datetime(new_data['date']).dt.date
                    # 合并、去重、排序
                    df = pd.concat([df, new_data]).drop_duplicates(subset=['date']).sort_values('date')
                    df.to_csv(csv_path, index=False)
                time.sleep(random.uniform(1.5, 2.5))
            except Exception as e:
                st.sidebar.error(f"数据同步失败({code}): {e}")

        # 3. 提取展示数据
        if not df.empty:
            df = df.sort_values('date').reset_index(drop=True)
            
            # 计算 ROC20（N=20日涨幅，M无意义不计算）
            df['roc20'] = df['close'].pct_change(20) * 100

            curr_price = float(df['close'].iloc[-1])
            curr_roc20 = float(df['roc20'].iloc[-1]) if not pd.isna(df['roc20'].iloc[-1]) else 0.0

            # 这里的 full_df 建议转换回 datetime 方便绘图组件识别
            plot_df = df[['date', 'close', 'roc20']].copy()
            plot_df['name'] = display_names[code]

            results.append({
                "name": display_names[code],
                "curr": curr_price,
                "roc20_val": curr_roc20,
                "full_df": plot_df
            })

    return results
def get_rotation_signal(raw_data: list) -> dict:
    """
    从 get_monitor_data() 的返回值计算轮动信号。

    返回：
        {
            "target":    str,    # 选中品种名（空仓时为 None）
            "roc20":     float,  # 选中品种的20日ROC
            "action":    str,    # "BUY" | "CASH"
            "roc_table": list,   # [{"name", "curr", "roc20_val"}, ...]，按ROC降序
        }
    """
    rows = []
    for item in raw_data:
        if item["name"] in UNIVERSE:
            rows.append({
                "name":     item["name"],
                "curr":     item["curr"],
                "roc20":    item["roc20_val"],
            })

    if not rows:
        return None

    # 按20日ROC降序排列
    rows.sort(key=lambda x: x["roc20"], reverse=True)
    best = rows[0]

    if best["roc20"] > 0:
        action = "BUY"
    else:
        action = "CASH"

    return {
        "target":    best["name"] if action == "BUY" else None,
        "roc20":     best["roc20"],
        "action":    action,
        "roc_table": rows,
    }

def render_mainstream_monitor():
    # --- 1. 数据同步按钮逻辑 ---
    if st.sidebar.button("🔄 强制同步最新数据"):
        # 第一步：清除所有 @st.cache_data 装饰的函数缓存
        st.cache_data.clear()
        
        # 第二步：显示加载动画并执行更新
        with st.spinner("正在获取最新行情并更新本地 CSV..."):
            # 由于缓存已清，此处调用会触发函数内部的 need_update 逻辑
            get_monitor_data()
            st.sidebar.success("同步完成！")
        
        # 第三步：立即刷新页面，使 get_monitor_data() 重新运行并读取更新后的 CSV
        st.rerun()

    # --- 2. 正常获取数据 ---
    # 无论是否点击按钮，页面加载时都会走这一步
    raw_data = get_monitor_data()

    # --- 3. 截断处理 ---
    if not raw_data:
        st.warning("尚未获取到数据，请点击上方按钮同步。")
        st.stop() # 替代原来的 return，在 streamlit 中更安全
    #

    signal = get_rotation_signal(raw_data)
    if signal is None:
        st.error("轮动池品种在数据中均未匹配，请检查 engine_cn 的 display_names 配置。")
        return
    
        # ── 数据截至日期
    try:
        last_date = raw_data[0]["full_df"]["date"].iloc[-1]
        st.caption(f"数据截至：{last_date}")
    except Exception:
        pass

    # ── 操作信号横幅 ──────────────────────────────────────────
    if signal["action"] == "BUY":
        st.success(
            f"**【今日信号：买入 / 持有】** &nbsp;▶&nbsp; **{signal['target']}**"
            f"　　20日ROC = **{signal['roc20']:+.2f}%**",
            icon="✅",
        )
    else:
        st.warning(
            f"**【今日信号：空仓】** &nbsp;▶&nbsp; 最强品种20日ROC = **{signal['roc20']:+.2f}%** ≤ 0，清仓观望",
            icon="⚠️",
        )

    st.markdown("---")


    # --- 新增/修改：定义 ETF 名称与颜色的映射关系 ---
    # 确保这里的名称与 get_monitor_data 传出的 display_names 一致
    domain_names = ["沪深300 ETF", "创成长 ETF", "中证2000 ETF", "黄金 ETF", "纳指 ETF"]
    # 对应颜色：蓝色(沪深)、绿色(创成长)、红色(中证)、金色(黄金)、橙色(纳指)
    range_colors = ["#1E90FF", "#32CD32", "#FF4500", "#FFD700", "#FF8C00"]

    cols = st.columns(5)
    plot_list = []
    days_option = st.select_slider("📅 选择趋势跨度", options=[20, 50, 100, 250, "全部"], value=50)
    for i, item in enumerate(raw_data):
        cols[i].metric(label=item["name"], value=f"{item['curr']:.3f}", delta=f"{item['roc20_val']:.2f}%")

        df_p = item["full_df"].tail(int(days_option)) if days_option != "全部" else item["full_df"]
        plot_list.append(df_p)

    if plot_list:
        combined_df = pd.concat(plot_list).dropna()
        st.markdown("---")

        chart = alt.Chart(combined_df).mark_line().encode(
            x=alt.X('date:T', title='日期', axis=alt.Axis(format='%Y-%m-%d', labelAngle=-45)),
            y=alt.Y('roc20:Q', title='20日动量 (ROC %)', scale=alt.Scale(zero=True)),

            # --- 核心修改：在 color 中加入 scale 参数 ---
            color=alt.Color('name:N',
                title='资产',
                legend=alt.Legend(orient='top'),
                # 新加入 scale 属性，手动绑定名称与颜色
                scale=alt.Scale(domain=domain_names, range=range_colors)
            ),

            tooltip=[
                alt.Tooltip('date:T', title='日期', format='%Y-%m-%d'),
                alt.Tooltip('name:N', title='资产'),
                alt.Tooltip('roc20:Q', title='ROC20', format='.2f')
            ]
        ).properties(height=400, title="🚀 五大 ETF 20日动量对比图").interactive()

        st.altair_chart(chart, use_container_width=True)

# =============================================================================
# 3. 辅助计算逻辑
# =============================================================================

def get_nearest_price_info(target_date, df):
    if df is None or df.empty:
        return None, None, ""
    nearest_idx = (df['日期'] - target_date).abs().idxmin()
    actual_date = df.loc[nearest_idx, '日期']
    price = df.loc[nearest_idx, '收盘']
    diff_days = (actual_date - target_date).days
    note = "当日"
    if diff_days > 0: note = f"延后{diff_days}天"
    elif diff_days < 0: note = f"提前{abs(diff_days)}天"
    return actual_date, price, note

def get_futures_delivery(year, month):
    """先物交割日：第3金曜日"""
    c = calendar.monthcalendar(year, month)
    fridays = [week[4] for week in c if week[4] != 0]
    return datetime.datetime(year, month, fridays[2]) if len(fridays) >= 3 else None

def get_option_delivery(year, month):
    """期权交割日：第4水曜日"""
    c = calendar.monthcalendar(year, month)
    wednesdays = [week[2] for week in c if week[2] != 0]
    return datetime.datetime(year, month, wednesdays[3]) if len(wednesdays) >= 4 else None

def get_month_end(year, month):
    _, last_day = calendar.monthrange(year, month)
    return datetime.datetime(year, month, last_day)

def get_mid_month(year, month):
    return datetime.datetime(year, month, 15)

# =============================================================================
# 4. メインUI渲染逻辑
# =============================================================================

def render_cn_ui():
    st.markdown("#### 🚀 主流今日监测 (ROC 20D)")
    monitor_placeholder = st.empty()
    with monitor_placeholder.container():
        render_mainstream_monitor()

    # 512040 国信价值ETF · BIAS200
    render_bias200_monitor()

    # 562660 · 15 分钟 BIAS320 交易系统
    render_bias_min_monitor()

    st.markdown("### 📈 A股量化分析工具箱")
    tab1, tab2, tab3, tab4 = st.tabs(["💼 模拟交易", "🔍 基础查询 (特定日期股价)", "📊 策略回测 (波段 vs 长持)", "🏆 排行榜"])

    # ----------------------------------------------------------------
    # Tab 1: 模拟交易
    # ----------------------------------------------------------------
    with tab1:
        render_trade_ui()

    # ----------------------------------------------------------------
    # Tab 2: 基础查询
    # ----------------------------------------------------------------
    with tab2:
        col1_input, col1_result = st.columns([1, 3], gap="large")
        with col1_input:
            with st.container(border=True):
                st.caption("查询设置")
                t1_code = st.text_input("股票代码", value="600519", key="t1_code")
                cur_year = datetime.datetime.now().year
                t1_year = st.number_input("年份", min_value=2000, max_value=cur_year, value=cur_year, key="t1_year")
                t1_mode_sel = st.radio("日期模式", ("A: 月中(15日) & 月底", "B: 期货(第3周五) & 期权(第4周三)"), key="t1_mode")
                t1_run = st.button("查询股价", type="primary", use_container_width=True, key="t1_btn")

        with col1_result:
            if t1_run and t1_code:
                with st.spinner('正在获取数据...'):
                    df = get_stock_data(t1_code, f"{t1_year}0101", f"{t1_year}1231")
                    if df is not None:
                        target_list = []
                        mode = "A" if "A:" in t1_mode_sel else "B"
                        for m in range(1, 13):
                            today = datetime.datetime.now()
                            dates_to_check = []
                            if mode == "A":
                                dates_to_check = [("月中", get_mid_month(t1_year, m)), ("月底", get_month_end(t1_year, m))]
                            else:
                                f_day, o_day = get_futures_delivery(t1_year, m), get_option_delivery(t1_year, m)
                                if f_day: dates_to_check.append(("期货交割日", f_day))
                                if o_day: dates_to_check.append(("期权交割日", o_day))
                            for type_name, dt in dates_to_check:
                                if dt <= today:
                                    act_date, price, note = get_nearest_price_info(dt, df)
                                    if price is not None:
                                        target_list.append({
                                            "月份": f"{dt.strftime('%m')}月", "类型": type_name, "目标日期": dt.strftime("%Y-%m-%d"),
                                            "实际交易日": act_date.strftime("%Y-%m-%d"), "收盘价": f"{price:.2f}", "说明": note
                                        })
                        if target_list:
                            res_df = pd.DataFrame(target_list)
                            st.dataframe(res_df, use_container_width=True)
                            st.download_button("📥 导出CSV", res_df.to_csv(index=False).encode('utf-8-sig'), f"{t1_code}_股价.csv", "text/csv")
                        else: st.info("没有符合日期的历史数据。")
                    else: st.error("数据获取失败，请尝试更换代码或稍后再试。")

    # ----------------------------------------------------------------
    # Tab 3: 策略回测
    # ----------------------------------------------------------------
    with tab3:
        col2_input, col2_result = st.columns([1, 3], gap="large")
        with col2_input:
            with st.container(border=True):
                st.caption("回测参数")
                t2_code = st.text_input("股票代码", value="600519", key="t2_code")
                cur_y = datetime.datetime.now().year
                t2_year = st.number_input("回测年份", min_value=2010, max_value=cur_y, value=cur_y-1, key="t2_year")
                st.divider()
                buy_rule = st.selectbox("🔵 买入点", ["本月期货交割日(第3周五)", "本月期权交割日(第4周三)", "本月最后交易日"], key="buy_rule")
                sell_rule = st.selectbox("🔴 卖出点", ["下月第1个交易日", "下月15日(或最近交易日)"], key="sell_rule")
                t2_run = st.button("开始回测", type="primary", use_container_width=True, key="t2_btn")

        with col2_result:
            if t2_run and t2_code:
                with st.spinner('正在计算策略收益...'):
                    df = get_stock_data(t2_code, f"{t2_year}0101", f"{t2_year+1}0301")
                    if df is not None:
                        trades = []
                        df['Year'] = df['日期'].dt.year
                        df['Month'] = df['日期'].dt.month
                        for m in range(1, 13):
                            b_date, b_price, s_date, s_price = None, None, None, None
                            curr_month_df = df[(df['Year'] == t2_year) & (df['Month'] == m)]
                            if not curr_month_df.empty:
                                if "最后交易日" in buy_rule:
                                    row = curr_month_df.iloc[-1]
                                    b_date, b_price = row['日期'], row['收盘']
                                else:
                                    target_buy = get_futures_delivery(t2_year, m) if "期货" in buy_rule else get_option_delivery(t2_year, m)
                                    if target_buy:
                                        nearest_idx = (curr_month_df['日期'] - target_buy).abs().idxmin()
                                        b_date, b_price = curr_month_df.loc[nearest_idx, '日期'], curr_month_df.loc[nearest_idx, '收盘']
                            if b_date: 
                                n_y, n_m = (t2_year, m + 1) if m < 12 else (t2_year + 1, 1)
                                next_month_df = df[(df['Year'] == n_y) & (df['Month'] == n_m)]
                                if not next_month_df.empty:
                                    if "第1个" in sell_rule:
                                        row = next_month_df.iloc[0]
                                        s_date, s_price = row['日期'], row['收盘']
                                    else:
                                        target_sell = datetime.datetime(n_y, n_m, 15)
                                        nearest_idx = (next_month_df['日期'] - target_sell).abs().idxmin()
                                        s_date, s_price = next_month_df.loc[nearest_idx, '日期'], next_month_df.loc[nearest_idx, '收盘']
                                if s_date and s_price and s_date > b_date:
                                    trades.append({"月份": f"{m}月", "买入日期": b_date.strftime("%Y-%m-%d"), "买入价": b_price, "卖出日期": s_date.strftime("%Y-%m-%d"), "卖出价": s_price, "收益": s_price - b_price})
                        if trades:
                            t_df = pd.DataFrame(trades)
                            first_buy, last_sell, total_profit = t_df.iloc[0]['买入价'], t_df.iloc[-1]['卖出价'], t_df['收益'].sum()
                            st.success(f"回测完成：{t2_code}")
                            k1, k2, k3 = st.columns(3)
                            k1.metric("初始买入价", f"{first_buy:.2f}")
                            k2.metric("波段策略收益率", f"{(total_profit/first_buy)*100:.2f}%", delta=f"{total_profit:.2f}")
                            k3.metric("年度持有收益率", f"{(last_sell/first_buy-1)*100:.2f}%", delta=f"{last_sell-first_buy:.2f}")
                            st.dataframe(t_df, use_container_width=True, hide_index=True)
                        else: st.warning("该年份数据不足以回测。")

    # ----------------------------------------------------------------
    # Tab 4: 排行榜
    # ----------------------------------------------------------------
    with tab4:
        st.info("💡 说明：此页面仅展示本地已生成的扫描文件。")
        col3_left, col3_right = st.columns([1, 4])
        with col3_left:
            dataset = st.radio("📊 选择数据集", ["上证50 (SSE50)", "沪深300 (CSI300)"])
            scan_year = st.number_input("扫描年份", 2020, 2026, 2024, step=1)
            target_file = f"{'SSE50' if '50' in dataset else 'CSI300'}_Scan_{scan_year}.csv"
        with col3_right:
            if os.path.exists(target_file):
                try:
                    df_rank = pd.read_csv(target_file)
                    st.success(f"✅ 成功读取 {len(df_rank)} 只股票数据。")
                    st.dataframe(df_rank.head(15), use_container_width=True)
                except Exception as e: st.error(f"读取出错: {e}")
            else: st.warning(f"⚠️ 未找到文件 `{target_file}`。")


# =============================================================================
# 512040 国信价值ETF · BIAS200（200日乖离率）—— 按上一交易日收盘计算
# 说明：把本段两个函数粘到 engine_cn.py（与其它函数同级，比如放在
#       get_rotation_signal 之后即可）；再在 render_cn_ui() 里、
#       `st.markdown("### 📈 A股量化分析工具箱")` 之前加一行：
#           render_bias200_monitor()
# 依赖：已 import 的 akshare(ak) / pandas(pd) / altair(alt) / streamlit(st)
# =============================================================================
def _compute_bias(df, n=200):
    """df 需含 date, close；返回加了 ma / bias 列、按日期升序的 df。"""
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["close"] = pd.to_numeric(df["close"], errors="coerce")
    df = df.dropna(subset=["date", "close"]).sort_values("date").reset_index(drop=True)
    df["ma"] = df["close"].rolling(n).mean()
    df["bias"] = (df["close"] - df["ma"]) / df["ma"] * 100
    return df


@st.cache_data(ttl=86400)   # 一天更新一次（BIAS200 按日线，一天变一次即可）
def get_bias_data(code="512040", n=200):
    """拉 ETF 日线（前复权），算 BIAS(n)。东财优先、新浪兜底；取不到返回 None。"""
    df = None
    try:
        raw = ak.fund_etf_hist_em(symbol=code, period="daily", adjust="qfq")
        if raw is not None and not raw.empty:
            df = raw.rename(columns={"日期": "date", "收盘": "close"})[["date", "close"]]
    except Exception as e:
        print("ETF EM 接口失败:", e)
    if df is None or df.empty:
        try:
            full = f"sh{code}" if code.startswith(("5", "6")) else f"sz{code}"
            raw = ak.fund_etf_hist_sina(symbol=full)
            if raw is not None and not raw.empty:
                df = raw.rename(columns={"date": "date", "close": "close"})[["date", "close"]]
        except Exception as e:
            print("ETF Sina 接口失败:", e)
    if df is None or df.empty:
        return None
    return _compute_bias(df, n)


def render_bias200_monitor(code="512040", name="国信价值ETF",
                           n=200, low=-3.0, high=6.0):
    with st.container(border=True):
        st.markdown(f"#### 📉 {code} {name} · BIAS{n}（{n}日乖离率）")
        df = get_bias_data(code, n)
        valid = df.dropna(subset=["bias"]) if df is not None else None
        if valid is None or valid.empty:
            st.warning(f"暂时无法获取 {code} 足够的历史数据来计算 BIAS{n}"
                       f"（需至少 {n} 个交易日）。请稍后重试或点侧栏同步。")
            return

        last = valid.iloc[-1]
        bias, close, ma = float(last["bias"]), float(last["close"]), float(last["ma"])
        dt = last["date"].date()

                # ── 操作信号横幅（BIAS200 ≤ low 买入 / ≥ high 卖出）──────────────
        if bias <= low:
            st.success(
                f"**【今日信号：买入】** &nbsp;▶&nbsp; **{name}（{code}）**"
                f"　　BIAS{n} = **{bias:+.2f}%** ≤ {low:g}%，触及低估买入线",
                icon="✅",
            )
        elif bias >= high:
            st.error(
                f"**【今日信号：卖出】** &nbsp;▶&nbsp; **{name}（{code}）**"
                f"　　BIAS{n} = **{bias:+.2f}%** ≥ {high:g}%，触及高估卖出线",
                icon="🔴",
            )
        else:
            st.info(
                f"**【今日信号：持有 / 观望】** &nbsp;▶&nbsp; "
                f"BIAS{n} = **{bias:+.2f}%**，在 {low:g}% ~ {high:g}% 之间",
                icon="⏸️",
            )

        if bias <= low:
            zone = f"🟢 低估区（收盘低于{n}日均线 {abs(bias):.1f}%）"
        elif bias >= high:
            zone = f"🔴 高估区（收盘高于{n}日均线 {bias:.1f}%）"
        else:
            zone = "⚪ 正常区间"

        c1, c2, c3 = st.columns(3)
        c1.metric(f"BIAS{n}（{dt} 收盘）", f"{bias:+.2f}%")
        c2.metric("收盘价", f"{close:.3f}")
        c3.metric(f"{n}日均价", f"{ma:.3f}")
        st.caption(f"{zone}　·　阈值：低估 ≤ {low:g}% / 高估 ≥ {high:g}%"
                   f"（可按个人策略调整）　·　数据截至 {dt}　·　仅供参考，非投资建议")

        plot = valid.tail(250)
        line = alt.Chart(plot).mark_line(color="#1E90FF").encode(
            x=alt.X("date:T", title="日期",
                    axis=alt.Axis(format="%Y-%m-%d", labelAngle=-45)),
            y=alt.Y("bias:Q", title=f"BIAS{n} (%)",
                    scale=alt.Scale(domain=[low, high], clamp=True),
                    axis=alt.Axis(values=[low, 0, high], format="+.0f")),
            tooltip=[alt.Tooltip("date:T", title="日期", format="%Y-%m-%d"),
                     alt.Tooltip("bias:Q", title=f"BIAS{n}", format="+.2f")],
        )
        rules = pd.DataFrame({"y": [low, 0.0, high]})
        rule = alt.Chart(rules).mark_rule(strokeDash=[4, 4], color="#888").encode(y="y:Q")
        st.altair_chart(
            (line + rule).properties(
                height=320, title=f"{name} BIAS{n} 走势（近 250 交易日）").interactive(),
            use_container_width=True)
# =============================================================================
# 562660 · 15 分钟 BIAS320 交易系统
#   BIAS = (收盘 - 320 根 15 分钟K线均价) / 均价 × 100（三个参数都设 320，只剩一条线）
#   空仓时：BIAS ≥ 1.5 满仓买入（趋势）；BIAS ≤ -17 满仓抄底
#   持仓时：BIAS 从 1 以上回落到 ≤ 1 卖出（抄底买入后同样等这个卖出信号，中间的买入信号忽略）
#   按每根 15 分钟K线收盘判断；状态从能取到的最早数据开始推演
# =============================================================================
BIAS_MIN_BUY, BIAS_MIN_SELL, BIAS_MIN_DIP = 1.5, 1.0, -17.0


@st.cache_data(ttl=600)   # 15 分钟级别，10 分钟刷新一次
def get_min_bias_data(code="562660", period="15", n=320):
    """拉 ETF 分钟线，算 BIAS(n)。东财优先、新浪兜底；取不到返回 None。"""
    df = None
    try:
        raw = ak.fund_etf_hist_min_em(symbol=code, period=period, adjust="qfq")
        if raw is not None and not raw.empty:
            df = raw.rename(columns={"时间": "date", "收盘": "close"})[["date", "close"]]
    except Exception as e:
        print("ETF 分钟线 EM 接口失败:", e)
    if df is None or df.empty:
        full = f"sh{code}" if code.startswith(("5", "6")) else f"sz{code}"
        for fn_name in ("stock_zh_a_hist_min_sina", "stock_zh_a_minute"):   # 新旧版本 akshare 名字不同
            fn = getattr(ak, fn_name, None)
            if fn is None:
                continue
            try:
                raw = fn(symbol=full, period=period, adjust="")
                if raw is not None and not raw.empty:
                    df = raw.rename(columns={"day": "date"})[["date", "close"]]
                    break
            except Exception as e:
                print(f"ETF 分钟线 Sina({fn_name}) 接口失败:", e)
    if df is None or df.empty:
        return None
    return _compute_bias(df, n)


def bias_min_system(df, buy=BIAS_MIN_BUY, sell=BIAS_MIN_SELL, dip=BIAS_MIN_DIP):
    """
    逐根K线推演持仓状态。返回 (带 pos 列的 df, 成交列表)。
    pos：1 = 满仓，0 = 空仓（当根K线收盘后的状态）。
    """
    d = df.dropna(subset=["bias"]).reset_index(drop=True).copy()
    pos, prev, entry = 0, None, None
    states, trades = [], []
    for r in d.itertuples(index=False):
        b = float(r.bias)
        if pos == 0:
            if b >= buy or b <= dip:
                pos = 1
                entry = {"time": r.date, "price": float(r.close), "bias": b,
                         "kind": "趋势买入" if b >= buy else "抄底买入"}
                trades.append({"时间": r.date, "动作": entry["kind"], "价格": float(r.close),
                               "BIAS320": round(b, 2), "收益": None})
        elif prev is not None and prev > sell and b <= sell:
            pos = 0
            ret = float(r.close) / entry["price"] - 1
            trades.append({"时间": r.date, "动作": "卖出", "价格": float(r.close),
                           "BIAS320": round(b, 2), "收益": ret})
            entry = None
        states.append(pos)
        prev = b
    d["pos"] = states
    return d, trades, entry


def render_bias_min_monitor(code="562660", period="15", n=320):
    with st.container(border=True):
        st.markdown(f"#### 📊 {code} · {period} 分钟 BIAS{n} 交易系统")
        df = get_min_bias_data(code, period, n)
        valid = df.dropna(subset=["bias"]) if df is not None else None
        if valid is None or valid.empty:
            st.warning(f"暂时无法获取 {code} 足够的 {period} 分钟数据来计算 BIAS{n}"
                       f"（需至少 {n} 根K线，约 {n // 16} 个交易日）。请稍后重试。")
            return

        d, trades, entry = bias_min_system(df)
        last = d.iloc[-1]
        bias, close, ma = float(last["bias"]), float(last["close"]), float(last["ma"])
        t = pd.Timestamp(last["date"]).strftime("%Y-%m-%d %H:%M")
        just = trades[-1] if trades and pd.Timestamp(trades[-1]["时间"]) == pd.Timestamp(last["date"]) else None

        # ── 状态横幅 ─────────────────────────────────────────────
        if just and just["动作"] != "卖出":
            st.success(f"**【最新信号：{just['动作']}】** ▶ 满仓买入 **{code}**　"
                       f"BIAS{n} = **{bias:+.2f}%**　价格 {close:.3f}", icon="✅")
        elif just:
            st.error(f"**【最新信号：卖出】** ▶ 清仓 **{code}**　BIAS{n} = **{bias:+.2f}%** "
                     f"回落到 ≤ {BIAS_MIN_SELL:g}%　本笔 {just['收益']:+.2%}", icon="🔴")
        elif entry:
            ret = close / entry["price"] - 1
            st.info(f"**【持仓中：{entry['kind']}】** {pd.Timestamp(entry['time']):%m-%d %H:%M} "
                    f"买入价 {entry['price']:.3f}，当前 {close:.3f}（{ret:+.2%}）　"
                    f"等 BIAS{n} 回落到 ≤ {BIAS_MIN_SELL:g}% 卖出", icon="📈")
        else:
            st.info(f"**【空仓观望】** BIAS{n} = **{bias:+.2f}%**　"
                    f"等 ≥ {BIAS_MIN_BUY:g}% 趋势买入，或 ≤ {BIAS_MIN_DIP:g}% 抄底", icon="⏸️")

        c1, c2, c3 = st.columns(3)
        c1.metric(f"BIAS{n}（{t}）", f"{bias:+.2f}%")
        c2.metric("最新价", f"{close:.3f}")
        c3.metric(f"{n} 根均价", f"{ma:.3f}")

        # ── 走势图：BIAS + 阈值线 + 买卖点 ─────────────────────────
        plot = d.tail(16 * 40).copy()                 # 近 40 个交易日
        plot["date"] = pd.to_datetime(plot["date"])
        plot["i"] = range(len(plot))                  # 按K线序号画，跳过午休和隔夜空档
        line = alt.Chart(plot).mark_line(color="#1E90FF").encode(
            x=alt.X("i:Q", title=None, axis=None),
            y=alt.Y("bias:Q", title=f"BIAS{n} (%)", scale=alt.Scale(zero=False)),
            tooltip=[alt.Tooltip("date:T", title="时间", format="%m-%d %H:%M"),
                     alt.Tooltip("bias:Q", title=f"BIAS{n}", format="+.2f"),
                     alt.Tooltip("close:Q", title="价格", format=".3f")])
        lo, hi = float(plot["bias"].min()), float(plot["bias"].max())
        levels = [v for v in (BIAS_MIN_BUY, BIAS_MIN_SELL, BIAS_MIN_DIP) if lo - 1 <= v <= hi + 1]
        layers = [line]
        if levels:
            layers.append(alt.Chart(pd.DataFrame({"y": levels})).mark_rule(
                strokeDash=[4, 4], color="#888").encode(y="y:Q"))
        tr = pd.DataFrame(trades)
        if len(tr):
            tr["时间"] = pd.to_datetime(tr["时间"])
            tr = tr.merge(plot[["date", "i"]], left_on="时间", right_on="date")
            if len(tr):
                tr["side"] = tr["动作"].map(lambda a: "卖出" if a == "卖出" else "买入")
                layers.append(alt.Chart(tr).mark_point(size=90, filled=True).encode(
                    x="i:Q", y="BIAS320:Q",
                    color=alt.Color("side:N", scale=alt.Scale(domain=["买入", "卖出"],
                                                              range=["#d62728", "#2ca02c"]),
                                    legend=alt.Legend(title=None, orient="top")),
                    shape=alt.Shape("side:N", scale=alt.Scale(domain=["买入", "卖出"],
                                                              range=["triangle-up", "triangle-down"]),
                                    legend=None),
                    tooltip=[alt.Tooltip("时间:T", format="%m-%d %H:%M"), "动作", "价格",
                             alt.Tooltip("BIAS320:Q", format="+.2f")]))
        st.altair_chart(alt.layer(*layers).properties(
            height=300, title=f"{code} BIAS{n} 走势（近 40 个交易日，{period} 分钟K线）"),
            width="stretch")

        # ── 历史信号 + 简单回测 ─────────────────────────────────────
        start = pd.Timestamp(d["date"].iloc[0]).strftime("%Y-%m-%d")
        sells = [x for x in trades if x["收益"] is not None]
        strat = 1.0
        for x in sells:
            strat *= 1 + x["收益"]
        if entry:
            strat *= close / entry["price"]
        hold = close / float(d["close"].iloc[0])
        st.caption(f"规则：空仓时 BIAS{n} ≥ {BIAS_MIN_BUY:g}% 满仓买入，≤ {BIAS_MIN_DIP:g}% 满仓抄底；"
                   f"持仓时 BIAS{n} 回落到 ≤ {BIAS_MIN_SELL:g}% 卖出。"
                   f"按每根 {period} 分钟K线收盘判断，最新一根可能还没走完。"
                   f"　·　数据 {start} 起（接口能取到的范围），这段时间系统 {strat - 1:+.2%}，"
                   f"一直持有 {hold - 1:+.2%}，不含交易费用　·　仅供参考，非投资建议")
        if trades:
            with st.expander(f"🕒 历史信号（{len(trades)} 次）"):
                show = pd.DataFrame(trades[::-1])
                show["时间"] = pd.to_datetime(show["时间"]).dt.strftime("%Y-%m-%d %H:%M")
                show["收益"] = show["收益"].map(lambda v: "" if v is None or pd.isna(v) else f"{v:+.2%}")
                st.dataframe(show, width="stretch", hide_index=True)


# =============================================================================
# 5. 模拟交易界面逻辑 (由 Tab 1 调用)
# =============================================================================

def render_trade_ui():
    if "current_user" not in st.session_state:
        st.session_state.current_user = None
    all_users = load_all_users()

    if st.session_state.current_user is None:
        st.markdown("#### 👤 登录量化账户")
        login_name = st.text_input("请输入您的昵称", placeholder="例如: Zifan_Quant")
        if st.button("进入账户", type="primary"):
            if login_name:
                if login_name not in all_users:
                    all_users[login_name] = get_default_profile(login_name)
                    save_all_users(all_users)
                st.session_state.current_user = login_name
                st.rerun()
        return

    curr_name = st.session_state.current_user
    user = all_users[curr_name]
    user = trade.update_asset_log(user) 
    all_users[curr_name] = user
    save_all_users(all_users)

    # 重新定义四列布局 [头像, 信息, 曲线, 退出]
    col_p1, col_p2, col_p3, col_p4 = st.columns([0.6, 2, 4, 1], vertical_alignment="center")
    with col_p1: st.markdown(f"<h1 style='text-align: center; margin:0;'>{user['avatar']}</h1>", unsafe_allow_html=True)
    with col_p2:
        st.markdown(f"**{user['nickname']}**", unsafe_allow_html=True)
        st.write(f"💰 ¥{user['balance']:,.2f}")
    with col_p3:
        if user.get('asset_log') and len(user['asset_log']) > 1:
            df_log = pd.DataFrame(user['asset_log'])
            chart_color = [user.get('color', '#FF4B4B')]
            chart = alt.Chart(df_log).mark_area(
                line={'color': chart_color[0]},
                color=alt.Gradient(gradient='linear', stops=[
                    alt.GradientStop(color=chart_color[0], offset=1),
                    alt.GradientStop(color='white', offset=0)], x1=1, x2=1, y1=1, y2=0)
            ).encode(
                x=alt.X('time:N', axis=alt.Axis(labels=False, ticks=False, title=None)),
                y=alt.Y('total:Q', scale=alt.Scale(zero=False), title=None),
                tooltip=['time', 'total']
            ).properties(height=100)
            st.altair_chart(chart, use_container_width=True)
        else: st.progress(0.1)
    with col_p4:
        if st.button("退出", use_container_width=True, key="logout_btn"):
            st.session_state.current_user = None
            st.rerun()
    st.divider()

    # 交易区
    c1, c2, c3 = st.columns(3)
    t_code = c1.text_input("标的代码", value="510300")
    t_qty = c2.number_input("交易数量", min_value=100, step=100)
    op_c1, op_c2 = c3.columns(2)
    if op_c1.button("买入", type="primary", use_container_width=True):
        with st.status("正在撮合交易...") as status:
            success, msg, u = trade.process_buy(user, t_code, t_qty)
            if success:
                all_users[curr_name] = trade.update_asset_log(u)
                save_all_users(all_users); status.update(label="✅ 成功", state="complete"); st.rerun()
            else: status.update(label="❌ 失败", state="error"); st.error(msg)
    if op_c2.button("卖出", type="primary", use_container_width=True):
        with st.status("正在撮合交易...") as status:
            success, msg, u = trade.process_sell(user, t_code, t_qty)
            if success:
                all_users[curr_name] = trade.update_asset_log(u)
                save_all_users(all_users); status.update(label="✅ 成功", state="complete"); st.rerun()
            else: status.update(label="❌ 失败", state="error"); st.error(msg)

    st.subheader("📦 当前持仓明细")
    if user['holdings']:
        st.dataframe(pd.DataFrame([{"代码": k, "数量": v} for k, v in user['holdings'].items()]), use_container_width=True, hide_index=True)
    else: st.caption("暂无持仓")
    with st.expander("🕒 查看交易历史记录"):
        if user['history']: st.dataframe(pd.DataFrame(user['history']).iloc[::-1], use_container_width=True, hide_index=True)
        else: st.write("暂无成交记录")