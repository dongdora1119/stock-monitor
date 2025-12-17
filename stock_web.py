import streamlit as st
import akshare as ak
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime
import concurrent.futures  # 引入多线程库，这是加速的核心

# --- 1. 页面基础配置 ---
st.set_page_config(page_title="A股全景监控台 Turbo", layout="wide", page_icon="🐲")

# --- CSS 样式优化 (隐藏干扰元素，优化移动端字体) ---
st.markdown("""
<style>
    :root { --up-color: #d62728; --down-color: #2ca02c; }
    /* 增大 Tab 标题字体，方便手指点击 */
    .stTabs [data-baseweb="tab-list"] button [data-testid="stMarkdownContainer"] p {
        font-size: 1.1rem; font-weight: bold;
    }
    /* 隐藏 Plotly 图表的工具栏，保持界面整洁 */
    .js-plotly-plot .plotly .modebar { display: none !important; }
    /* 调整 Expander 的样式 */
    .streamlit-expanderHeader { font-weight: bold; font-size: 1rem; }
</style>
""", unsafe_allow_html=True)

# --- 2. 侧边栏控制 ---
st.sidebar.title("⚡ Turbo 控制台")
lookback_days = st.sidebar.select_slider("趋势回溯天数", options=[5, 10, 20, 30, 60], value=10)

if st.sidebar.button('🔄 强制刷新 (清空缓存)'):
    st.cache_data.clear()

# --- 3. 核心数据获取函数 (带缓存 & 异常处理) ---

@st.cache_data(ttl=300) # 缓存 5 分钟，避免频繁请求被封IP
def get_market_spot():
    """获取全市场实时行情"""
    try:
        df = ak.stock_zh_a_spot_em()
        rename_map = {'代码':'Code', '名称':'Name', '最新价':'Price', '涨跌幅':'Change', '成交量':'Volume', '成交额':'Amount'}
        # 只要需要的列，减少内存占用
        df = df[list(rename_map.keys())].rename(columns=rename_map)
        df = df.dropna(subset=['Price'])
        return df
    except Exception as e:
        return pd.DataFrame()

@st.cache_data(ttl=300)
def get_sector_spot():
    """获取板块实时涨跌幅"""
    try:
        df = ak.stock_board_industry_name_em()
        target_cols = ['板块名称', '板块代码', '涨跌幅', '总市值', '领涨股票']
        final_cols = [c for c in target_cols if c in df.columns]
        return df[final_cols]
    except Exception as e:
        return pd.DataFrame()

@st.cache_data(ttl=3600) # 大盘历史很久才变一次，缓存 1 小时
def get_index_history(days):
    """获取上证指数历史走势"""
    try:
        df = ak.stock_zh_index_daily(symbol="sh000001") 
        return df.tail(days + 10) # 多取几天防备假期
    except: return pd.DataFrame()

def get_sector_trend(sector_name, days):
    """获取特定板块历史走势 (不缓存，因为板块太多)"""
    try:
        df = ak.stock_board_industry_hist_em(symbol=sector_name, start_date="20240101", end_date="20991231", period="日k")
        return df.tail(days + 5)
    except: return pd.DataFrame()

def get_sector_constituents(sector_name, is_rising=True):
    """获取板块内成分股"""
    try:
        df = ak.stock_board_industry_cons_em(symbol=sector_name)
        rename_map = {'代码':'Code', '名称':'Name', '最新价':'Price', '涨跌幅':'Change'}
        existing = [c for c in rename_map.keys() if c in df.columns]
        df = df[existing].rename(columns=rename_map)
        if 'Change' in df.columns:
            # 这里的逻辑：如果是涨幅榜，取涨得最好的前10；跌幅榜取跌得最狠的前10
            return df.sort_values(by='Change', ascending=not is_rising).head(10)
        return df.head(10)
    except: return pd.DataFrame()

# --- 4. 可视化绘图组件 ---

def plot_gauge(value):
    """绘制市场情绪仪表盘"""
    bar_color = "#d62728" if value >= 80 else "#ffcccb" if value >= 50 else "#90ee90" if value >= 20 else "#2ca02c"
    fig = go.Figure(go.Indicator(
        mode = "gauge+number", value = value,
        domain = {'x': [0, 1], 'y': [0, 1]},
        title = {'text': "市场情绪 (0-100)", 'font': {'size': 14}},
        gauge = {
            'axis': {'range': [0, 100]}, 
            'bar': {'color': bar_color}, 
            'bgcolor': "white",
            'steps': [
                {'range': [0, 20], 'color': '#e0f2f1'},
                {'range': [20, 50], 'color': '#e8f5e9'},
                {'range': [50, 80], 'color': '#ffebee'},
                {'range': [80, 100], 'color': '#ffcdd2'}]
        }
    ))
    fig.update_layout(height=220, margin=dict(l=30, r=30, t=30, b=20))
    return fig

def plot_trend_overlay(sector_df, index_df, sector_name, days):
    """绘制 [板块 vs 大盘] 叠加对比图"""
    if sector_df.empty or index_df.empty: return None
    
    # 数据对齐
    s_data = sector_df.tail(days).reset_index(drop=True)
    i_data = index_df.tail(days).reset_index(drop=True)
    
    if len(s_data) > 0 and len(i_data) > 0:
        # 归一化计算
        s_base = s_data['收盘'].iloc[0]
        i_base = i_data['close'].iloc[0]
        s_pct = ((s_data['收盘'] - s_base) / s_base) * 100
        i_pct = ((i_data['close'] - i_base) / i_base) * 100
        
        fig = go.Figure()
        # 板块线：根据最后涨跌变色
        line_color = '#d62728' if s_pct.iloc[-1] > 0 else '#2ca02c'
        fig.add_trace(go.Scatter(x=s_data['日期'], y=s_pct, mode='lines', name=sector_name, line=dict(color=line_color, width=3)))
        # 指数线：灰色虚线作为基准
        fig.add_trace(go.Scatter(x=s_data['日期'], y=i_pct, mode='lines', name='上证指数', line=dict(color='gray', width=1, dash='dot')))
        
        fig.update_layout(
            margin=dict(l=0, r=0, t=30, b=0), height=180, showlegend=True, 
            legend=dict(x=0, y=1, bgcolor='rgba(255,255,255,0.5)'), 
            yaxis=dict(ticksuffix='%'),
            title=dict(text=f"vs 上证指数 (近{days}天)", font=dict(size=12))
        )
        return fig
    return None

def plot_stock_treemap(df):
    """绘制个股热力图"""
    if df.empty: return None
    df['Size'] = 1  # 等大显示
    df['Label'] = df['Name'] + "<br>" + df['Change'].apply(lambda x: f"{x:+.2f}%")
    
    fig = px.treemap(
        df, path=['Label'], values='Size', color='Change', 
        # 颜色映射：绿-白-红
        color_continuous_scale=['#2ca02c', '#f0f0f0', '#d62728'], 
        color_continuous_midpoint=0
    )
    fig.update_layout(margin=dict(t=0, l=0, r=0, b=0), height=180, coloraxis_showscale=False)
    fig.update_traces(textinfo="label", textfont=dict(size=14, color='black'))
    return fig

# --- 5. 主程序逻辑 (Turbo 核心) ---

st.title("⚡ A股全景监控台 Turbo")
st.caption(f"上次更新: {datetime.now().strftime('%H:%M:%S')} (并行加速已开启)")

# === 核心优化：多线程并发获取数据 ===
# 以前是：此路不通等一等 -> 下一路
# 现在是：三路大军同时出发
with st.spinner('🚀 正在全速拉取数据 (Multi-threading)...'):
    try:
        with concurrent.futures.ThreadPoolExecutor() as executor:
            # 提交三个任务
            future_market = executor.submit(get_market_spot)
            future_sector = executor.submit(get_sector_spot)
            future_index = executor.submit(get_index_history, lookback_days + 10)
            
            # 获取结果 (会等待最慢的一个完成)
            df_market = future_market.result()
            df_sector = future_sector.result()
            df_index = future_index.result()
    except Exception as e:
        st.error(f"数据拉取失败: {e}")
        df_market, df_sector, df_index = pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

# 只有数据都拿到了才渲染页面
if not df_market.empty and not df_sector.empty:
    
    # === Part 1: 市场全貌 ===
    st.header("1. 🌍 市场全貌")
    c1, c2, c3 = st.columns([1, 1, 1.5])
    
    up = len(df_market[df_market['Change'] > 0])
    down = len(df_market[df_market['Change'] < 0])
    total = len(df_market)
    temp = int((up/total)*100) if total>0 else 0
    
    c1.metric("🔴 上涨家数", up, f"{up/total*100:.0f}%")
    c2.metric("💚 下跌家数", down, f"{down/total*100:.0f}%")
    c3.plotly_chart(plot_gauge(temp), use_container_width=True)
    
    # --- Top 50 榜单 (Expander 折叠) ---
    st.markdown("##### 🏆 全市场个股风云榜 (Top 50)")
    t1, t2 = st.columns(2)
    
    with t1:
        with st.expander("🚀 涨幅榜 Top 50 (点击展开)", expanded=False):
            # 使用 nlargest 优化排序速度
            top_up = df_market.nlargest(50, 'Change')
            st.dataframe(
                top_up[['Code', 'Name', 'Price', 'Change']], 
                column_config={"Change": st.column_config.NumberColumn(format="%.2f%%")},
                use_container_width=True, hide_index=True
            )
            
    with t2:
        with st.expander("💰 成交量榜 Top 50 (点击展开)", expanded=False):
            top_vol = df_market.nlargest(50, 'Volume')
            st.dataframe(
                top_vol[['Code', 'Name', 'Price', 'Change', 'Volume']], 
                column_config={
                    "Change": st.column_config.NumberColumn(format="%.2f%%"),
                    "Volume": st.column_config.NumberColumn("成交量", format="%d")
                },
                use_container_width=True, hide_index=True
            )

    st.divider()

    # === Part 2: 板块龙虎榜 (柱状图) ===
    st.header("2. 🏔️ 板块龙虎榜")
    col_up, col_down = st.columns(2)
    if '涨跌幅' in df_sector.columns:
        # 获取前10和后10
        top10_up = df_sector.sort_values(by='涨跌幅', ascending=False).head(10)
        top10_down = df_sector.sort_values(by='涨跌幅', ascending=True).head(10)
        
        with col_up:
            fig_up = px.bar(top10_up, y='板块名称', x='涨跌幅', orientation='h', text='涨跌幅', 
                            title="🔥 涨幅 Top 10", color='涨跌幅', color_continuous_scale=['#ffcccc', '#ff0000'])
            fig_up.update_layout(yaxis={'categoryorder':'total ascending'}, height=350, margin=dict(l=0,r=0,t=40,b=0))
            st.plotly_chart(fig_up, use_container_width=True)
            
        with col_down:
            fig_down = px.bar(top10_down, y='板块名称', x='涨跌幅', orientation='h', text='涨跌幅', 
                              title="🛡️ 跌幅 Top 10", color='涨跌幅', color_continuous_scale=['#006400', '#90ee90'])
            fig_down.update_layout(yaxis={'categoryorder':'total descending'}, height=350, margin=dict(l=0,r=0,t=40,b=0))
            st.plotly_chart(fig_down, use_container_width=True)

    # === Part 3: 深度透视 (趋势图 + 热力图) ===
    st.header(f"3. 🔍 深度透视")
    st.caption("👈 左侧：**板块 vs 大盘** 叠加走势 | 👉 右侧：板块内 **Top10 龙头热力图**")
    
    tab1, tab2 = st.tabs(["🔥 领涨详情", "💚 领跌详情"])
    
    def render_sector_details(sector_list, is_rising):
        # 遍历板块列表生成 Expander
        for i, row in sector_list.iterrows():
            sec_name = row['板块名称']
            change = row['涨跌幅']
            icon = "🔥" if is_rising else "💚"
            
            with st.expander(f"{icon} {sec_name} ({change}%)"):
                # 只有当代码运行到这里时，才会尝试布局
                c_chart, c_map = st.columns([1.5, 2])
                
                with c_chart:
                    # 获取该板块的历史趋势
                    trend_df = get_sector_trend(sec_name, lookback_days)
                    if not trend_df.empty:
                        # 画叠加图
                        fig = plot_trend_overlay(trend_df, df_index, sec_name, lookback_days)
                        st.plotly_chart(fig, use_container_width=True)
                        
                        # 计算 Alpha
                        try:
                            s_ret = (trend_df.iloc[-1]['收盘'] - trend_df.iloc[0]['收盘']) / trend_df.iloc[0]['收盘']
                            i_ret = (df_index.iloc[-1]['close'] - df_index.iloc[0]['close']) / df_index.iloc[0]['close']
                            alpha = (s_ret - i_ret) * 100
                            color = "red" if alpha > 0 else "green"
                            st.markdown(f"**Alpha (超额收益):** <span style='color:{color}'>{alpha:+.2f}%</span>", unsafe_allow_html=True)
                        except: pass
                    else:
                        st.warning("数据加载超时")

                with c_map:
                    # 获取该板块的成分股
                    sub_df = get_sector_constituents(sec_name, is_rising)
                    if not sub_df.empty:
                        # 画热力图
                        fig = plot_stock_treemap(sub_df)
                        st.plotly_chart(fig, use_container_width=True)
                    else:
                        st.info("暂无成分股")

    with tab1: render_sector_details(top10_up, True)
    with tab2: render_sector_details(top10_down, False)

else:
    st.error("网络连接超时 (Timeout)。请检查以下情况：\n1. Streamlit Cloud 连接国内数据源受阻。\n2. Akshare 数据接口响应缓慢。\n\n**建议方案**：使用电脑本地运行 `streamlit run stock_web.py` 速度最快。")