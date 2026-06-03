# coding=utf-8
"""
ETF全天候轮动策略 — 细分行业版
改进:
1. 用细分主题ETF替代粗行业ETF(如 芯片→半导体设备, 医药→创新药)
2. 行业+防守同池竞争, 不人为判断牛熊
3. 持有2只(更集中), 回撤降低用移动止盈
"""
import numpy as np
import math

def initialize(context):
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    set_slippage(FixedSlippage(0.001))
    set_order_cost(OrderCost(
        open_tax=0, close_tax=0,
        open_commission=0.0003, close_commission=0.0003,
        min_commission=5), type='stock')
    
    # 精选25只ETF + 防守ETF
    g.all_etfs = [
        # === 科技 ===
        '159995.XSHE',  # 芯片
        '512760.XSHG',  # 半导体
        '515980.XSHG',  # 人工智能AI
        '512720.XSHG',  # 计算机
        '515880.XSHG',  # 通信5G
        '515230.XSHG',  # 软件/信创
        # === 高端制造 ===
        '512660.XSHG',  # 军工
        '515030.XSHG',  # 新能源车
        '159981.XSHE',  # 能源化工
        '516150.XSHG',  # 稀土
        '159611.XSHE',  # 电力
        '159213.XSHE',  # 机器人
        # === 大消费 ===
        '512690.XSHG',  # 酒/白酒
        '159992.XSHE',  # 创新药
        '512010.XSHG',  # 医药
        '159996.XSHE',  # 家电
        # === 周期+金融 ===
        '512880.XSHG',  # 证券
        '512800.XSHG',  # 银行
        '512070.XSHG',  # 非银金融
        '512400.XSHG',  # 有色金属
        '515220.XSHG',  # 煤炭
        # === 防守资产 ===
        '518880.XSHG',  # 黄金ETF
        '511010.XSHG',  # 国债ETF
        '510880.XSHG',  # 红利ETF
    ]
    
    g.defense_set = {'518880.XSHG', '511010.XSHG', '510880.XSHG'}
    g.hold_num = 2  # 持有2只(集中火力)
    g.day_count = 0
    g.high_since_buy = {}
    
    run_daily(daily_check, time='09:35')

def daily_check(context):
    trailing_stop(context)
    g.day_count += 1
    if g.day_count % 5 != 1:
        return
    rebalance(context)

def trailing_stop(context):
    """行业ETF从最高点回落8%就卖(更严格), 防守资产不动"""
    for s in list(context.portfolio.positions):
        if s in g.defense_set:
            continue
        pos = context.portfolio.positions[s]
        if pos.total_amount <= 0:
            continue
        price = pos.price
        if s not in g.high_since_buy:
            g.high_since_buy[s] = price
        else:
            g.high_since_buy[s] = max(g.high_since_buy[s], price)
        peak = g.high_since_buy[s]
        if peak > 0 and price < peak * 0.92:  # 8%止盈(比10%更紧)
            order_target(s, 0)
            del g.high_since_buy[s]

def calc_score(etf, days=20):
    """Slope×R²评分, 不排除暴涨板块"""
    try:
        prices = attribute_history(etf, days + 5, '1d', ['close'], df=True)
        if prices is None or len(prices) < days:
            return None
        
        c = prices['close'].values[-days:]
        y = np.log(c)
        x = np.arange(len(y))
        
        slope, intercept = np.polyfit(x, y, 1)
        
        y_pred = slope * x + intercept
        ss_res = np.sum((y - y_pred) ** 2)
        ss_tot = np.sum((y - np.mean(y)) ** 2)
        r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0
        r2 = max(r2, 0)
        
        annualized = math.pow(math.exp(slope), 250) - 1
        
        ma20 = np.mean(c)
        if c[-1] <= ma20:
            return None
        
        if annualized <= 0:
            return None
        
        return annualized * max(r2, 0.1)
    except:
        return None

def rebalance(context):
    """22个ETF统一评分, 选前2名, 不够用防守补"""
    scores = {}
    for etf in g.all_etfs:
        s = calc_score(etf, days=20)
        if s is not None and s > 0.05:  # 最低评分门槛: 过滤极弱信号
            scores[etf] = s
    
    if len(scores) == 0:
        for s in list(context.portfolio.positions):
            order_target(s, 0)
        order_target_value('518880.XSHG', context.portfolio.total_value * 0.95)  # 默认黄金
        return
    
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    targets = [etf for etf, _ in ranked[:g.hold_num]]
    
    # 如果合格的不够2只, 用黄金补位
    if len(targets) < g.hold_num:
        if '518880.XSHG' not in targets:
            targets.append('518880.XSHG')
        elif '511010.XSHG' not in targets:
            targets.append('511010.XSHG')
    
    for s in list(context.portfolio.positions):
        if s not in targets:
            order_target(s, 0)
            if s in g.high_since_buy:
                del g.high_since_buy[s]
    
    total = context.portfolio.total_value
    per_etf = total / len(targets)
    for etf in targets:
        order_target_value(etf, per_etf * 0.98)
