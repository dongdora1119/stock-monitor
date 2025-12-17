import streamlit as st
import akshare as ak
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime

# --- 页面配置 ---
st.set_page_config(page_title="A股全景监控台 Ultimate V3", layout="wide", page_icon="🐲")

# --- CSS 样式优化 ---
st.markdown("""
<style>
    :root { --up-color: #d62728; --down-color: #2ca02c; }
    /* 调整 Tab 的字体大小 */
    .stTabs [data-baseweb="tab-list"] button [data-testid="stMarkdownContainer"] p {
        font-size: 1.1rem; font-weight: bold;
    }
    /* 调整 Plotly 图表的背景 */
    .js-plotly-plot .plotly .modebar { display: none !important; }
</style>
""", unsafe_allow_html=True)

# --- 侧边栏 ---
st.sidebar.title("🐲 监控台控制")
lookback_days = st.sidebar.select_slider("趋势回溯天数 (Trend Days)", options=[5, 10, 20, 30, 60], value=10)
if st.sidebar.button('🔄 刷新全场数据'):
    st.cache_data.clear()

# --- 核心数据函数 ---

@st.cache_data(ttl=60)
def get_market_spot():
    try:
        df = ak.stock_zh_a_spot_em()
        rename_map = {'代码':'Code', '名称':'Name', '最新价':'Price', '涨跌幅':'Change', '成交量':'Volume', '成交额':'Amount'}
        df = df[list(rename_map.keys())].rename(columns=rename_map)
        df = df.dropna(subset=['Price'])
        return df
    except: return pd.DataFrame()

@st.cache_data(ttl=300)
def get_sector_spot():
    try:
        df = ak.stock_board_industry_name_em()
        target_cols = ['板块名称', '板块代码', '涨跌幅', '总市值', '领涨股票']
        final_cols = [c for c in target_cols if c in df.columns]
        return df[final_cols]
    except: return pd.DataFrame()

@st.cache_data(ttl=3600)
def get_index_history(days):
    """获取上证指数历史数据，用于做基准对比"""
    try:
        df = ak.stock_zh_index_daily(symbol="sh000001") 
        return df.tail(days + 5) 
    except: return pd.DataFrame()

def get_sector_trend(sector_name, days):
    """获取板块历史走势"""
    try:
        df = ak.stock_board_industry_hist_em(symbol=sector_name, start_date="20240101", end_date="20991231", period="日k")
        return df.tail(days + 5)
    except: return pd.DataFrame()

def get_sector_constituents(sector_name, is_rising=True):
    try:
        df = ak.stock_board_industry_cons_em(symbol=sector_name)
        rename_map = {'代码':'Code', '名称':'Name', '最新价':'Price', '涨跌幅':'Change'}
        existing = [c for c in rename_map.keys() if c in df.columns]
        df = df[existing].rename(columns=rename_map)
        if 'Change' in df.columns:
            return df.sort_values(by='Change', ascending=not is_rising).head(10)
        return df.head(10)
    except: return pd.DataFrame()

# --- 绘图组件 ---

def plot_gauge(value):
    """绘制市场温度计 (复活版)"""
    # 根据温度变色
    bar_color = "#d62728" if value >= 80 else "#ffcccb" if value >= 50 else "#90ee90" if value >= 20 else "#2ca02c"
    
    fig = go.Figure(go.Indicator(
        mode = "gauge+number",
        value = value,
        domain = {'x': [0, 1], 'y': [0, 1]},
        title = {'text': "市场情绪温度 (0-100)", 'font': {'size': 14}},
        gauge = {
            'axis': {'range': [0, 100], 'tickwidth': 1},
            'bar': {'color': bar_color},
            'bgcolor': "white",
            'borderwidth': 2,
            'bordercolor': "gray",
            'steps': [
                {'range': [0, 20], 'color': '#e0f2f1'},
                {'range': [20, 50], 'color': '#e8f5e9'},
                {'range': [50, 80], 'color': '#ffebee'},
                {'range': [80, 100], 'color': '#ffcdd2'}],
        }
    ))
    fig.update_layout(height=220, margin=dict(l=30, r=30, t=50, b=20))
    return fig

def plot_trend_overlay(sector_df, index_df, sector_name, days):
    """板块 vs 大盘 叠加走势图"""
    if sector_df.empty or index_df.empty: return None
    s_data = sector_df.tail(days).reset_index(drop=True)
    i_data = index_df.tail(days).reset_index(drop=True)
    
    if len(s_data) > 0 and len(i_data) > 0:
        s_base = s_data['收盘'].iloc[0]
        i_base = i_data['close'].iloc[0]
        s_pct = ((s_data['收盘'] - s_base) / s_base) * 100
        i_pct = ((i_data['close'] - i_base) / i_base) * 100
        dates = s_data['日期']

        fig = go.Figure()
        line_color = '#d62728' if s_pct.iloc[-1] > 0 else '#2ca02c'
        fig.add_trace(go.Scatter(x=dates, y=s_pct, mode='lines', name=sector_name, line=dict(color=line_color, width=3)))
        fig.add_trace(go.Scatter(x=dates, y=i_pct, mode='lines', name='上证指数', line=dict(color='gray', width=1, dash='dot')))

        fig.update_layout(
            title=dict(text=f"vs 上证指数 (近{days}天)", font=dict(size=12)),
            margin=dict(l=0, r=0, t=30, b=0), height=180, showlegend=True,
            legend=dict(x=0, y=1, bgcolor='rgba(255,255,255,0.5)'),
            xaxis=dict(showgrid=False, tickfont=dict(size=10)),
            yaxis=dict(showgrid=True, gridcolor='rgba(0,0,0,0.1)', ticksuffix='%')
        )
        return fig
    return None

def plot_stock_treemap(df):
    """个股热力图"""
    if df.empty: return None
    df['Size'] = 1 
    df['Label'] = df['Name'] + "<br>" + df['Change'].apply(lambda x: f"{x:+.2f}%")
    fig = px.treemap(
        df, path=['Label'], values='Size', color='Change',
        color_continuous_scale=['#2ca02c', '#f0f0f0', '#d62728'],
        color_continuous_midpoint=0
    )
    fig.update_layout(margin=dict(t=0, l=0, r=0, b=0), height=180, coloraxis_showscale=False)
    fig.update_traces(textinfo="label", textfont=dict(size=14, color='black'))
    return fig

# --- 主程序逻辑 ---

st.title("🐲 A股全景监控台 Ultimate V3")
st.markdown(f"数据更新: **{datetime.now().strftime('%H:%M:%S')}**")

with st.spinner('正在进行多维数据计算...'):
    df_market = get_market_spot()
    df_sector = get_sector_spot()
    df_index = get_index_history(lookback_days + 10)

if not df_market.empty and not df_sector.empty:
    
    # === Part 1: 市场全貌 (升级版) ===
    st.header("1. 🌍 市场全貌")
    
    # 1.1 核心指标与温度计
    c1, c2, c3 = st.columns([1, 1, 1.5]) # 调整比例给仪表盘腾地方
    
    up = len(df_market[df_market['Change'] > 0])
    down = len(df_market[df_market['Change'] < 0])
    total = len(df_market)
    temp = int((up/total)*100) if total>0 else 0
    
    with c1:
        st.metric("🔴 上涨家数", up, f"{up/total*100:.0f}%")
        st.caption("普涨行情" if temp > 80 else "结构性行情" if temp > 50 else "普跌行情")
        
    with c2:
        st.metric("💚 下跌家数", down, f"{down/total*100:.0f}%")
        st.caption("市场中位数: " + f"{df_market['Change'].median():.2f}%")

    with c3:
        # 复活的仪表盘
        st.plotly_chart(plot_gauge(temp), use_container_width=True)
    
    # 1.2 新增：个股 Top 50 榜单 (放在折叠框里，保持页面整洁)
    st.markdown("##### 🏆 全市场个股风云榜 (Top 50)")
    t1, t2 = st.columns(2)
    
    with t1:
        with st.expander("🚀 涨幅榜 Top 50 (点击展开)", expanded=False):
            # 按涨幅降序
            top50_up = df_market.sort_values(by='Change', ascending=False).head(50)
            st.dataframe(
                top50_up[['Code', 'Name', 'Price', 'Change', 'Volume']],
                column_config={
                    "Price": st.column_config.NumberColumn(format="%.2f"),
                    "Change": st.column_config.NumberColumn(format="%.2f%%"),
                    "Volume": st.column_config.NumberColumn("成交量(手)"),
                },
                hide_index=True, use_container_width=True
            )

    with t2:
        with st.expander("💰 成交量榜 Top 50 (点击展开)", expanded=False):
            # 按成交量降序
            top50_vol = df_market.sort_values(by='Volume', ascending=False).head(50)
            st.dataframe(
                top50_vol[['Code', 'Name', 'Price', 'Change', 'Volume']],
                column_config={
                    "Price": st.column_config.NumberColumn(format="%.2f"),
                    "Change": st.column_config.NumberColumn(format="%.2f%%"),
                    "Volume": st.column_config.NumberColumn("成交量(手)"),
                },
                hide_index=True, use_container_width=True
            )

    st.divider()

    # === Part 2: 龙虎榜 (保持 V2 原样) ===
    st.header("2. 🏔️ 板块龙虎榜")
    col_up, col_down = st.columns(2)
    
    if '涨跌幅' in df_sector.columns:
        top10_up = df_sector.sort_values(by='涨跌幅', ascending=False).head(10)
        top10_down = df_sector.sort_values(by='涨跌幅', ascending=True).head(10)
        
        with col_up:
            fig_up = px.bar(top10_up, y='板块名称', x='涨跌幅', orientation='h', text='涨跌幅', title="🔥 涨幅 Top 10",
                            color='涨跌幅', color_continuous_scale=['#ffcccc', '#ff0000'])
            fig_up.update_layout(yaxis={'categoryorder':'total ascending'}, height=350, margin=dict(l=0,r=0,t=40,b=0))
            st.plotly_chart(fig_up, use_container_width=True)

        with col_down:
            fig_down = px.bar(top10_down, y='板块名称', x='涨跌幅', orientation='h', text='涨跌幅', title="🛡️ 跌幅 Top 10",
                              color='涨跌幅', color_continuous_scale=['#006400', '#90ee90'])
            fig_down.update_layout(yaxis={'categoryorder':'total descending'}, height=350, margin=dict(l=0,r=0,t=40,b=0))
            st.plotly_chart(fig_down, use_container_width=True)

    # === Part 3: 深度透视 (保持 V2 原样) ===
    st.header(f"3. 🔍 深度透视 (大盘对比 + 个股热力)")
    st.caption("👈 左侧：**板块(实线) vs 上证指数(虚线)** 归一化走势 | 👉 右侧：板块内 **Top10 个股热力图**")
    
    tab1, tab2 = st.tabs(["🔥 谁在托举 (详细)", "💚 谁在砸盘 (详细)"])
    
    def render_sector_details(sector_list, is_rising):
        for i, row in sector_list.iterrows():
            sec_name = row['板块名称']
            change = row['涨跌幅']
            icon = "🔥" if is_rising else "💚"
            
            with st.expander(f"{icon} {sec_name} ({change}%)"):
                col_chart, col_map = st.columns([1.5, 2])
                with col_chart:
                    trend_df = get_sector_trend(sec_name, lookback_days)
                    if not trend_df.empty:
                        fig_trend = plot_trend_overlay(trend_df, df_index, sec_name, lookback_days)
                        st.plotly_chart(fig_trend, use_container_width=True)
                        try:
                            sec_ret = (trend_df.iloc[-1]['收盘'] - trend_df.iloc[0]['收盘']) / trend_df.iloc[0]['收盘']
                            idx_ret = (df_index.iloc[-1]['close'] - df_index.iloc[0]['close']) / df_index.iloc[0]['close']
                            alpha = (sec_ret - idx_ret) * 100
                            color = "red" if alpha > 0 else "green"
                            st.markdown(f"**Alpha (超额收益):** <span style='color:{color}'>{alpha:+.2f}%</span>", unsafe_allow_html=True)
                        except: pass
                    else: st.warning("趋势数据不足")

                with col_map:
                    sub_df = get_sector_constituents(sec_name, is_rising=is_rising)
                    if not sub_df.empty:
                        fig_map = plot_stock_treemap(sub_df)
                        st.plotly_chart(fig_map, use_container_width=True)
                    else: st.info("暂无成分股数据")

    with tab1: render_sector_details(top10_up, is_rising=True)
    with tab2: render_sector_details(top10_down, is_rising=False)

else:
    st.error("无法连接到行情服务器，请检查网络或稍后重试。")