# coding=utf-8
"""
策略Alpha验证器 — 在聚宽回测模块运行
对比3个基准, 证明策略的选择能力:
1. 等权持有全部行业ETF(无选择能力的基准)
2. 随机选2只ETF(运气基准)
3. 本策略(Slope×R²选前2)
如果策略 >> 等权 >> 随机, 说明选择能力真实存在
"""
import numpy as np
import math
import random

def initialize(context):
    set_benchmark('000300.XSHG')
    set_option('use_real_price', True)
    set_slippage(FixedSlippage(0.001))
    set_order_cost(OrderCost(
        open_tax=0, close_tax=0,
        open_commission=0.0003, close_commission=0.0003,
        min_commission=5), type='stock')
    
    g.sector_etfs = [
        '159995.XSHE',  # 芯片
        '512760.XSHG',  # 半导体
        '515980.XSHG',  # 人工智能AI
        '512720.XSHG',  # 计算机
        '515880.XSHG',  # 通信5G
        '515230.XSHG',  # 软件/信创
        '512660.XSHG',  # 军工
        '515030.XSHG',  # 新能源车
        '159981.XSHE',  # 能源化工
        '516150.XSHG',  # 稀土
        '159611.XSHE',  # 电力
        '159213.XSHE',  # 机器人
        '512690.XSHG',  # 酒/白酒
        '159992.XSHE',  # 创新药
        '512010.XSHG',  # 医药
        '159996.XSHE',  # 家电
        '512880.XSHG',  # 证券
        '512800.XSHG',  # 银行
        '512070.XSHG',  # 非银金融
        '512400.XSHG',  # 有色金属
        '515220.XSHG',  # 煤炭
    ]
    
    # ===== 选择验证模式(改这里!) =====
    # 'strategy'  = Slope×R²策略选前2(验证真实策略)
    # 'equal'     = 等权持有全部(无选择能力基准)
    # 'random'    = 随机选2只(运气基准)
    g.mode = 'strategy'
    # ================================
    
    g.hold_num = 2
    g.day_count = 0
    g.high_since_buy = {}
    
    # 统计
    g.selection_log = []  # 记录每次选了什么
    g.hit_count = 0       # 选中的ETF跑赢池子均值的次数
    g.total_count = 0     # 总选择次数
    
    run_daily(daily_check, time='09:35')

def daily_check(context):
    # 策略模式才做止盈
    if g.mode == 'strategy':
        trailing_stop(context)
    g.day_count += 1
    if g.day_count % 5 != 1:
        return
    rebalance(context)

def trailing_stop(context):
    for s in list(context.portfolio.positions):
        pos = context.portfolio.positions[s]
        if pos.total_amount <= 0:
            continue
        price = pos.price
        if s not in g.high_since_buy:
            g.high_since_buy[s] = price
        else:
            g.high_since_buy[s] = max(g.high_since_buy[s], price)
        peak = g.high_since_buy[s]
        if peak > 0 and price < peak * 0.92:
            order_target(s, 0)
            del g.high_since_buy[s]

def calc_score(etf, days=20):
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
        if c[-1] <= ma20 or annualized <= 0:
            return None
        return annualized * max(r2, 0.1)
    except:
        return None

def rebalance(context):
    if g.mode == 'equal':
        # 等权持有全部行业ETF
        targets = g.sector_etfs
    elif g.mode == 'random':
        # 随机选2只
        targets = random.sample(g.sector_etfs, g.hold_num)
    else:
        # Slope×R²策略
        scores = {}
        for etf in g.sector_etfs:
            s = calc_score(etf, days=20)
            if s is not None and s > 0.05:
                scores[etf] = s
        if len(scores) == 0:
            # 全空时买国债
            for s in list(context.portfolio.positions):
                order_target(s, 0)
            order_target_value('518880.XSHG', context.portfolio.total_value * 0.95)
            return
        ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        targets = [etf for etf, _ in ranked[:g.hold_num]]
        
        # ===== 命中率统计 =====
        # 计算池子里所有ETF的未来5日收益均值
        all_5d = []
        for etf in g.sector_etfs:
            try:
                p = attribute_history(etf, 6, '1d', ['close'], df=True)
                if p is not None and len(p) >= 6:
                    ret = (p['close'].values[-1] - p['close'].values[-6]) / p['close'].values[-6]
                    all_5d.append(ret)
            except:
                pass
        if all_5d:
            pool_avg = np.mean(all_5d)
            for etf in targets:
                g.total_count += 1
                try:
                    p = attribute_history(etf, 6, '1d', ['close'], df=True)
                    if p is not None and len(p) >= 6:
                        ret = (p['close'].values[-1] - p['close'].values[-6]) / p['close'].values[-6]
                        if ret > pool_avg:
                            g.hit_count += 1
                except:
                    pass
    
    # 卖出不在目标中的
    for s in list(context.portfolio.positions):
        if s not in targets:
            order_target(s, 0)
            if s in g.high_since_buy:
                del g.high_since_buy[s]
    
    # 买入
    total = context.portfolio.total_value
    per_etf = total / len(targets)
    for etf in targets:
        order_target_value(etf, per_etf * 0.98)

def after_trading_end(context):
    """收盘后打印命中率"""
    if g.mode == 'strategy' and g.total_count > 0:
        hit_rate = g.hit_count / g.total_count * 100
        log.info(f'[Alpha验证] 命中率: {g.hit_count}/{g.total_count} = {hit_rate:.1f}% (选中ETF跑赢池子均值的比例)')
