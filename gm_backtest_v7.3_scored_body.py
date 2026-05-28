# coding=utf-8
from __future__ import print_function, absolute_import
from gm.api import *
import pandas as pd
import numpy as np

'''
1进2首板接力 — V7.3 评分排序 + 实体过滤版
基于V7.2, 叠加T-1涨停K线实体过滤(小于3.7%视为烂板过滤)
评分排序: 同优先级按Premium+AR评分降序, 消除API顺序依赖
实体过滤: T字板/烂板(实体<3.7%)的涨停质量差, 次日大跌概率高
'''

# 策略参数
TURNOVER_MIN, TURNOVER_MAX = 5.0, 20.0
CIRC_MV_MIN, CIRC_MV_MAX = 20e8, 400e8  # 流通市值(元): 20亿~400亿
POSITION_RATIO = 1.0 / 3  # 每只1/3仓位
MAX_POSITIONS = 3
HOLD_DAYS = 2
TAKE_PROFIT = 0.12    # +12% 止盈
STOP_LOSS = -0.07     # -7% 止损
MIN_BODY_RATIO = 0.037  # 涨停日K线最小实体比例(3.7%), 低于此视为烂板过滤


def classify_weak(premium, ar):
    if premium >= 0.06:
        return ("极端高开淘汰", False)
    if premium >= 0.03:
        if 0.08 <= ar < 0.15:
            return ("谨慎信号", True)
        return ("强势高开+AR不匹配", False)
    if 0.04 <= ar < 0.08:
        return ("最优信号", True)
    elif 0.08 <= ar < 0.15:
        return ("优质信号", True)
    return ("AR超出4%-15%", False)


def classify_strong(premium, ar):
    if premium < 0:
        return ("强板水下淘汰", False)
    if premium >= 0.06:
        return ("强板极端高开淘汰", False)
    if 0.04 <= ar < 0.08:
        return ("强更强备用", True)
    if ar >= 0.08:
        return ("强板爆量陷阱", False)
    return ("AR不足", False)


def is_main_board(symbol):
    code = symbol.split('.')[1] if '.' in symbol else symbol
    return code.startswith('00') or code.startswith('60')


def init(context):
    print("=" * 50)
    print("  1进2首板接力V7.3 — 评分排序+实体过滤版")
    print("  评分排序消除API顺序 + 实体<3.7%过滤烂板")
    print("=" * 50)
    context.pool = []
    context.holdings = {}
    context.trade_log = []
    context.sold_today = set()
    context.pending_swap_buy = None
    schedule(schedule_func=algo_position_sync,    date_rule='1d', time_rule='09:25:00')
    schedule(schedule_func=algo_select,           date_rule='1d', time_rule='14:50:00')
    schedule(schedule_func=algo_buy,              date_rule='1d', time_rule='09:31:00')
    schedule(schedule_func=algo_swap_buy,          date_rule='1d', time_rule='09:32:00')
    schedule(schedule_func=algo_forced_sell,       date_rule='1d', time_rule='09:35:00')
    schedule(schedule_func=algo_sell,              date_rule='1d', time_rule='14:55:00')


# ═══════════════════════════════════════════════════════════════
# 09:25 持仓同步 — 确保context.holdings与掘金实仓一致
# ═══════════════════════════════════════════════════════════════
def algo_position_sync(context):
    """每日开盘前同步: 防止context.holdings与掘金实际持仓脱节"""
    context.sold_today = set()  # 新一天重置
    try:
        positions = context.account().positions()
        real_syms = set()
        for pos in positions:
            if pos['volume'] > 0:
                real_syms.add(pos['symbol'])

        # 清理 context.holdings 中已不存在的仓位(卖出成功但遗留)
        ghost = [s for s in context.holdings if s not in real_syms]
        for s in ghost:
            print(f'  [SYNC] 清理幽灵持仓: {s}')
            del context.holdings[s]

        # 检测掘金有仓但我们没跟踪的(异常残留)
        for s in real_syms:
            if s not in context.holdings:
                print(f'  [SYNC] 发现未跟踪仓位: {s}, 强制清仓')
                order_target_percent(symbol=s, percent=0,
                                   order_type=OrderType_Market,
                                   position_side=PositionSide_Long)
    except Exception as e:
        print(f'  [SYNC] 同步异常: {e}')


# ═══════════════════════════════════════════════════════════════
# 14:50 选股
# ═══════════════════════════════════════════════════════════════
def algo_select(context):
    now_str = context.now.strftime('%Y-%m-%d')
    context.pool = []

    # 获取前一交易日
    last_day = get_previous_n_trading_dates(exchange='SHSE', date=now_str, n=1)[0]

    # ① 获取全市场主板股(自动过滤ST+停牌)
    all_info = get_symbols(sec_type1=1010, trade_date=now_str,
                           skip_suspended=True, skip_st=True)
    main_syms = [s['symbol'] for s in all_info if is_main_board(s['symbol'])]

    if not main_syms:
        return

    # ② 批量获取今日+昨日日线, 找涨停股
    candidates = []
    batch_sz = 300

    for i in range(0, len(main_syms), batch_sz):
        batch = main_syms[i:i+batch_sz]
        try:
            # 今日bar
            today_bars = history(symbol=batch, frequency='1d',
                               start_time=now_str, end_time=now_str,
                               fields='symbol,open,close,volume',
                               adjust=ADJUST_PREV,
                               adjust_end_time=context.backtest_end_time,
                               df=False)
            # 昨日bar (pre_close)
            prev_bars = history(symbol=batch, frequency='1d',
                               start_time=last_day, end_time=last_day,
                               fields='symbol,close',
                               adjust=ADJUST_PREV,
                               adjust_end_time=context.backtest_end_time,
                               df=False)
            if not today_bars or not prev_bars:
                continue

            prev_map = {b['symbol']: float(b['close']) for b in prev_bars}

            for bar in today_bars:
                sym = bar['symbol']
                close = float(bar['close'])
                open_p = float(bar['open'])
                vol = float(bar['volume'])
                pre_close = prev_map.get(sym, 0)
                if pre_close <= 0:
                    continue

                upper = round(pre_close * 1.1, 2)
                if close < upper * 0.998:
                    continue
                if open_p >= upper * 0.998:
                    continue

                candidates.append({
                    'symbol': sym, 'close': close, 'open': open_p,
                    'volume': vol, 'pre_close': pre_close, 'upper': upper
                })
        except Exception as e:
            print(f"  batch{i} err: {e}")

    if not candidates:
        return

    # ②b 获取股票名称, 二次ST过滤 (防止回测期间新被ST的漏网之鱼)
    name_map = {}
    try:
        cand_sym_list = [c['symbol'] for c in candidates]
        infos = get_instrumentinfos(symbols=cand_sym_list)
        if infos:
            name_map = {i['symbol']: i.get('sec_name', '') for i in infos}
    except:
        pass

    clean_candidates = []
    for c in candidates:
        sname = name_map.get(c['symbol'], '')
        c['name'] = sname
        if 'ST' in sname.upper():
            print(f'    [ST过滤] 踢出 {c["symbol"]} {sname}')
            continue
        clean_candidates.append(c)
    candidates = clean_candidates

    if not candidates:
        return

    # ③ 排连板: 检查近5个交易日内是否有过涨停(防止妖股回抽被误判为首板)
    LOOKBACK_DAYS = 5  # 往回看5个交易日
    first_board = candidates
    try:
        # 获取最近N+1个交易日(需要N+1天来计算N天的涨跌幅)
        prev_dates = get_previous_n_trading_dates(
            exchange='SHSE', date=now_str, n=LOOKBACK_DAYS + 1)
        start_date = prev_dates[-1]  # 最早的日期
        cand_syms = [c['symbol'] for c in candidates]

        # 批量获取近N+1天日线
        hist_bars = history(symbol=cand_syms, frequency='1d',
                           start_time=start_date, end_time=last_day,
                           fields='symbol,close,bob',
                           adjust=ADJUST_PREV,
                           adjust_end_time=context.backtest_end_time,
                           df=False)

        # 按股票分组, 按日期排序
        from collections import defaultdict
        sym_hist = defaultdict(list)
        if hist_bars:
            for b in hist_bars:
                sym_hist[b['symbol']].append(float(b['close']))

        first_board = []
        for c in candidates:
            sym = c['symbol']
            closes = sym_hist.get(sym, [])
            if len(closes) < 2:
                first_board.append(c)
                continue

            # 检查近N天内是否有任何一天涨停
            has_recent_limit = False
            for i in range(1, len(closes)):
                prev_c = closes[i - 1]
                curr_c = closes[i]
                if prev_c > 0:
                    upper = round(prev_c * 1.1, 2)
                    if curr_c >= upper * 0.998:
                        has_recent_limit = True
                        break

            if has_recent_limit:
                print(f'    [连板过滤] 踢出 {sym} {c.get("name","")} '
                      f'(近{LOOKBACK_DAYS}日内有涨停)')
                continue
            first_board.append(c)
    except Exception as e:
        print(f'    [WARN] 连板过滤异常: {e}')
        first_board = candidates

    if not first_board:
        return

    # ④ 市值+换手率 (官方批量API)
    fb_syms = [c['symbol'] for c in first_board]
    filtered = []

    mv_map = {}
    tr_map = {}
    try:
        mv_df = stk_get_daily_mktvalue_pt(symbols=fb_syms,
                                          fields='a_mv',
                                          trade_date=now_str, df=True)
        if mv_df is not None and not mv_df.empty:
            mv_map = dict(zip(mv_df['symbol'], mv_df['a_mv']))
            first_sym = list(mv_map.keys())[0] if mv_map else ''
            if first_sym:
                print(f'    [DEBUG] {first_sym} a_mv={mv_map[first_sym]:.0f}元')
    except Exception as e:
        print(f'    [WARN] 市值获取失败: {e}')

    try:
        basic_df = stk_get_daily_basic_pt(symbols=fb_syms,
                                          fields='turnrate',
                                          trade_date=now_str, df=True)
        if basic_df is not None and not basic_df.empty:
            tr_map = dict(zip(basic_df['symbol'], basic_df['turnrate']))
            first_sym = list(tr_map.keys())[0] if tr_map else ''
            if first_sym:
                print(f'    [DEBUG] {first_sym} turnrate={tr_map[first_sym]}')
    except Exception as e:
        print(f'    [WARN] 换手率获取失败: {e}')

    for c in first_board:
        sym = c['symbol']
        mv = mv_map.get(sym, 0)
        tr = tr_map.get(sym, 0)
        # 无数据的直接跳过, 不再放行!
        if not mv or not tr:
            continue
        # a_mv 单位是元, 直接与CIRC_MV比较(也是元)
        if mv < CIRC_MV_MIN or mv > CIRC_MV_MAX:
            continue
        # turnrate 单位是% (5.0=5%)
        if tr < TURNOVER_MIN or tr > TURNOVER_MAX:
            continue
        c['circ_mv'] = mv
        c['turnover'] = tr

        # ⑤b 涨停日K线实体过滤: 用不复权价计算(前复权会因分红失真)
        try:
            raw_bar = history_n(symbol=sym, frequency='1d', count=1,
                               end_time=now_str, fields='open,close',
                               adjust=ADJUST_NONE, df=False)
            if raw_bar:
                raw_o = float(raw_bar[0]['open'])
                raw_c = float(raw_bar[0]['close'])
                body_ratio = (raw_c - raw_o) / raw_o if raw_o > 0 else 0
                if body_ratio < MIN_BODY_RATIO:
                    print(f'    [实体过滤] 踢出 {sym} {c.get("name","")} '
                          f'实体={body_ratio*100:.1f}% (<{MIN_BODY_RATIO*100:.1f}%)')
                    continue
        except:
            pass  # 获取失败则不过滤,放行

        filtered.append(c)

    # ⑤ 形态打标 (分钟线)
    pool = []
    for c in filtered:
        sym = c['symbol']
        try:
            mbars = history_n(symbol=sym, frequency='60s', count=240,
                             end_time=f"{now_str} 15:00:00",
                             fields='eob,close',
                             adjust=ADJUST_PREV,
                             adjust_end_time=context.backtest_end_time,
                             df=True)
            if mbars is None or mbars.empty:
                continue
            mbars = mbars.sort_values('eob').reset_index(drop=True)
            upper = c['upper']
            first_t, last_t, ot, was = None, None, 0, False
            for _, m in mbars.iterrows():
                at = float(m['close']) >= upper * 0.998
                if at and not was:
                    t = str(m['eob'])[11:16]
                    if first_t is None: first_t = t
                    last_t = t
                elif not at and was:
                    ot += 1
                was = at
            if first_t is None:
                continue
            if ot == 0 and first_t < "10:30":
                board = "Strong"
            elif ot >= 1:
                board = "Weak"
            elif last_t and last_t >= "14:30":
                board = "Weak"
            else:
                continue

            c['board_type'] = board
            c['T_close'] = c['close']
            c['T_vol'] = c['volume']
            c['Limit_Up_Price'] = round(c['close'] * 1.095, 2)
            pool.append(c)
        except:
            pass

    context.pool = pool
    if pool:
        w = sum(1 for p in pool if p['board_type'] == 'Weak')
        s = len(pool) - w
        print(f'[{now_str}] 选股: 涨停{len(candidates)}→首板{len(first_board)}'
              f'→过滤{len(filtered)}→入池{len(pool)}(W={w},S={s})')


# ═══════════════════════════════════════════════════════════════
# 信号评分函数 — 基于164笔历史交易的因子分析
# ═══════════════════════════════════════════════════════════════
def calc_signal_score(sig):
    """计算信号质量评分(越高越好)
    基于Premium(开盘溢价)和AR(量比)两个因子
    数据支撑: P在-2~0%且AR在4-7%的信号止盈率29%, 均PnL+3.2%
    """
    score = 0
    p = sig.get('premium', 0) * 100   # 转为百分比
    ar = sig.get('ar', 0) * 100       # 转为百分比

    # === Premium得分 ===
    # -2%~0%(小幅低开): 29%止盈率, 最优区间
    if -2 <= p < 0:
        score += 3
    # -5%~-2%(中幅低开): 次优
    elif -5 <= p < -2:
        score += 2
    # <-5%(大幅低开): 有机会但风险高
    elif p < -5:
        score += 1
    # 0%~1%(平开): 一般
    elif 0 <= p < 1:
        score += 1
    # >1%(高开): 不利
    else:
        score += 0

    # === AR得分 ===
    # 4-6%(温和放量): 止盈率24%, 止损仅6%, 黄金区间
    if 4 <= ar < 6:
        score += 3
    # 6-7%: 次优
    elif 6 <= ar < 7:
        score += 2
    # 7-8%: 一般
    elif 7 <= ar < 8:
        score += 1
    # 8-10%: 毒药区间! 19笔零止盈, 止损26%
    elif 8 <= ar < 10:
        score -= 2
    # 10-15%: 中性
    else:
        score += 0

    return score


# ═══════════════════════════════════════════════════════════════
# 09:31 买入
# ═══════════════════════════════════════════════════════════════
def algo_buy(context):
    if not context.pool:
        return
    now_str = context.now.strftime('%Y-%m-%d')

    # 先收集所有通过决策树的信号
    signals = []
    for stock in context.pool:
        sym = stock['symbol']
        if sym in context.holdings:
            continue
        # 防止刚卖出又买回 (同日换仓后再入池)
        if sym in context.sold_today:
            continue
        # 二次ST检查 (防止get_symbols遗漏)
        name = stock.get('name', '')
        if 'ST' in str(name).upper():
            continue
        try:
            bar = history_n(symbol=sym, frequency='60s', count=1,
                           end_time=f'{now_str} 09:31:00',
                           fields='open,close,volume',
                           adjust=ADJUST_PREV,
                           adjust_end_time=context.backtest_end_time,
                           df=False)
            if not bar:
                continue
            b = bar[0]
            bo, bc, bv = float(b['open']), float(b['close']), float(b['volume'])
            tc, tv, lu = stock['T_close'], stock['T_vol'], stock['Limit_Up_Price']
            bt = stock['board_type']

            if bo >= lu or bc < bo:
                continue
            premium = (bo - tc) / tc if tc > 0 else 0
            ar = bv / tv if tv > 0 else 0

            if bt == 'Weak':
                rating, passed = classify_weak(premium, ar)
            else:
                rating, passed = classify_strong(premium, ar)
            if not passed:
                continue

            # 信号优先级: 最优=1, 优质=2, 谨慎=3, 强更强=4
            if '最优' in rating:
                priority = 1
            elif '优质' in rating:
                priority = 2
            elif '谨慎' in rating:
                priority = 3
            else:
                priority = 4

            signals.append({
                'symbol': sym, 'price': bc, 'rating': rating,
                'board_type': bt, 'premium': premium, 'ar': ar,
                'priority': priority, 'name': name,
                'circ_mv': stock.get('circ_mv', 0),
                'turnover': stock.get('turnover', 0),
            })
        except:
            pass

    if not signals:
        return

    # 按优先级排序, 同级内按评分降序, 再按symbol保证确定性
    for sig in signals:
        sig['score'] = calc_signal_score(sig)
    signals.sort(key=lambda x: (x['priority'], -x['score'], x['symbol']))

    avail = MAX_POSITIONS - len(context.holdings)

    if avail > 0:
        to_buy = signals[:avail]
        for sig in to_buy:
            _exec_buy(context, sig, now_str)

    elif signals[0]['priority'] <= 2:
        # 满仓但有最优/优质新信号: 优胜劣汰
        best_new = signals[0]
        worst_sym, worst_pri = None, 0
        for sym, info in context.holdings.items():
            hp = _rating_priority(info['rating'])
            if hp > worst_pri:
                worst_pri = hp
                worst_sym = sym
        if worst_sym and best_new['priority'] < worst_pri:
            worst_info = context.holdings[worst_sym]
            try:
                sp_bar = history_n(symbol=worst_sym, frequency='60s', count=1,
                                  end_time=f'{now_str} 09:31:00',
                                  fields='close',
                                  adjust=ADJUST_PREV,
                                  adjust_end_time=context.backtest_end_time,
                                  df=False)
                sp = float(sp_bar[0]['close']) if sp_bar else worst_info['buy_price']
            except:
                sp = worst_info['buy_price']
            _exec_sell(context, worst_sym, worst_info, sp, '换仓')
            context.sold_today.add(worst_sym)
            del context.holdings[worst_sym]
            context.pending_swap_buy = best_new
            print(f'  [换仓] 卖出{worst_sym}, 新信号{best_new["symbol"]}暂存->09:32买入')


def _rating_priority(rating):
    """评级→优先级数字 (越小越好)"""
    if '最优' in rating: return 1
    if '优质' in rating: return 2
    if '谨慎' in rating: return 3
    return 4


def _exec_buy(context, sig, now_str):
    """执行买入"""
    sym = sig['symbol']
    pct = POSITION_RATIO  # 1/3

    order_target_percent(symbol=sym, percent=pct,
                       order_type=OrderType_Limit,
                       position_side=PositionSide_Long,
                       price=sig['price'] * 1.01)

    context.holdings[sym] = {
        'buy_date': now_str, 'buy_price': sig['price'], 'hold_days': 0,
        'rating': sig['rating'], 'board_type': sig['board_type'],
        'name': sig['name'],
        'premium': sig.get('premium', 0), 'ar': sig.get('ar', 0),
        'circ_mv': sig.get('circ_mv', 0),
    }
    print(f'  买: {sym} {sig["name"]} [{sig["board_type"]}] '
          f'P={sig["premium"]*100:+.1f}% AR={sig["ar"]*100:.1f}% '
          f'S={sig.get("score",0)} {sig["rating"]} @{sig["price"]:.2f}')

# ═══════════════════════════════════════════════════════════════
# 09:32 换仓买入
# ═══════════════════════════════════════════════════════════════
def algo_swap_buy(context):
    if context.pending_swap_buy is None:
        return
    sig = context.pending_swap_buy
    context.pending_swap_buy = None
    sym = sig['symbol']
    now_str = context.now.strftime('%Y-%m-%d')
    try:
        bar = history_n(symbol=sym, frequency='60s', count=1,
                       end_time=f'{now_str} 09:32:00',
                       fields='close',
                       adjust=ADJUST_PREV,
                       adjust_end_time=context.backtest_end_time,
                       df=False)
        if bar:
            sig['price'] = float(bar[0]['close'])
    except:
        pass
    _exec_buy(context, sig, now_str)
    print(f'  [换仓买入] {sym} @{sig["price"]:.2f} (09:32延迟成交)')


# ═══════════════════════════════════════════════════════════════
# 09:35 T+0止损标记→强制卖出
# ═══════════════════════════════════════════════════════════════
def algo_forced_sell(context):
    """T+1开盘: 卖出昨天买入当天就触发止损的票"""
    now_str = context.now.strftime('%Y-%m-%d')
    to_del = []
    for sym, info in context.holdings.items():
        if not info.get('force_sell_open'):
            continue
        try:
            bar = history_n(symbol=sym, frequency='60s', count=1,
                           end_time=f'{now_str} 09:35:00',
                           fields='open',
                           adjust=ADJUST_PREV,
                           adjust_end_time=context.backtest_end_time,
                           df=False)
            sp = float(bar[0]['open']) if bar else info['buy_price']
        except:
            sp = info['buy_price']

        _exec_sell(context, sym, info, sp, '强制止损(昨日触发)')
        to_del.append(sym)
    for s in to_del:
        del context.holdings[s]


# ═══════════════════════════════════════════════════════════════
# 14:55 统一结算 — 用日线High/Low判断止盈止损
# 逻辑:
#   T+0 买入当天: 检查日低是否触发止损线 → 标记次日开盘强卖
#   T+1 可卖日:  High>=止盈价? → 以止盈价记录
#                Low<=止损价?  → 以止损价记录
#                都没触发?     → 以收盘价记录
# ═══════════════════════════════════════════════════════════════
def algo_sell(context):
    now_str = context.now.strftime('%Y-%m-%d')
    to_del = []
    for sym, info in context.holdings.items():
        info['hold_days'] += 1

        if info['hold_days'] >= HOLD_DAYS:
            # ═══ T+1(或更久): 到期结算 ═══
            try:
                day_bar = history_n(symbol=sym, frequency='1d', count=1,
                                  end_time=now_str,
                                  fields='open,high,low,close',
                                  adjust=ADJUST_PREV,
                                  adjust_end_time=context.backtest_end_time,
                                  df=False)
                if not day_bar:
                    _exec_sell(context, sym, info, info['buy_price'], 'T+1无数据')
                    to_del.append(sym)
                    continue
                day_high = float(day_bar[0]['high'])
                day_low = float(day_bar[0]['low'])
                day_close = float(day_bar[0]['close'])
            except:
                _exec_sell(context, sym, info, info['buy_price'], 'T+1异常')
                to_del.append(sym)
                continue

            tp_price = round(info['buy_price'] * (1 + TAKE_PROFIT), 2)
            sl_price = round(info['buy_price'] * (1 + STOP_LOSS), 2)

            sl_hit = day_low <= sl_price
            tp_hit = day_high >= tp_price

            if sl_hit:
                # 止损优先: 盘中最低价到过止损价, 按止损价计算
                _exec_sell(context, sym, info, sl_price,
                          f'止损{STOP_LOSS*100:.0f}%(低{day_low:.2f}<={sl_price:.2f})')
            elif tp_hit:
                # 盘中最高价到过止盈价, 按止盈价计算
                _exec_sell(context, sym, info, tp_price,
                          f'止盈+{TAKE_PROFIT*100:.0f}%(高{day_high:.2f}>={tp_price:.2f})')
            else:
                # 盘中未触发任何条件单, 按收盘价计算
                _exec_sell(context, sym, info, day_close, 'T+1收盘(未触发)')
            to_del.append(sym)

        elif info['hold_days'] == 1:
            # ═══ T+0 买入当天: 检查是否触发止损线(当天不能卖) ═══
            try:
                day_bar = history_n(symbol=sym, frequency='1d', count=1,
                                   end_time=now_str, fields='low',
                                   adjust=ADJUST_PREV,
                                   adjust_end_time=context.backtest_end_time,
                                   df=False)
                if day_bar:
                    day_low = float(day_bar[0]['low'])
                    pnl_low = (day_low - info['buy_price']) / info['buy_price']
                    if pnl_low <= STOP_LOSS:
                        info['force_sell_open'] = True
                        print(f'  [T+0 SL] {sym} '
                              f'buy{info["buy_price"]:.2f} low{day_low:.2f} '
                              f'{pnl_low*100:.1f}% -> sell at T+1 open')
            except:
                pass

    for s in to_del:
        del context.holdings[s]


def _exec_sell(context, sym, info, sell_price, reason):
    """统一卖出执行 — 市价单清仓, 盈亏按sell_price计算"""
    order_target_percent(symbol=sym, percent=0,
                       order_type=OrderType_Market,
                       position_side=PositionSide_Long)
    context.sold_today.add(sym)
    pnl = (sell_price - info['buy_price']) / info['buy_price']
    sell_date = context.now.strftime('%Y-%m-%d')
    context.trade_log.append({
        'buy_date': info.get('buy_date', ''),
        'sell_date': sell_date,
        'symbol': sym, 'name': info.get('name', ''),
        'board_type': info['board_type'],
        'rating': info['rating'],
        'premium': info.get('premium', 0), 'ar': info.get('ar', 0),
        'circ_mv': info.get('circ_mv', 0),
        'buy_price': info['buy_price'], 'sell_price': sell_price,
        'pnl': pnl, 'win': pnl > 0.003, 'exit_reason': reason,
    })
    ic = "+" if pnl > 0 else "-"
    print(f'  {ic}卖[{reason}]: {sym} {info["buy_price"]:.2f}→{sell_price:.2f} '
          f'{pnl*100:+.2f}%')


def on_backtest_finished(context, indicator):
    print()
    print('*' * 60)
    print('  掘金引擎统计 (基于市价单成交, 仅供参考)')
    print('*' * 60)
    print(f"  累计:{indicator.get('pnl_ratio',0)*100:.2f}% "
          f"年化:{indicator.get('pnl_ratio_annual',0)*100:.2f}% "
          f"回撤:{indicator.get('max_drawdown',0)*100:.2f}% "
          f"夏普:{indicator.get('sharp_ratio',0):.2f}")

    log = context.trade_log
    if not log:
        print('  无交易记录')
        print('*' * 60)
        return

    df = pd.DataFrame(log)
    t = len(df)
    w = int(df['win'].sum())

    print()
    print('=' * 60)
    print('  策略真实统计 (基于止盈止损理论价, 这才是真实结果)')
    print('=' * 60)
    print(f"  总交易: {t} 笔")
    print(f"  胜率:   {w}/{t} = {w/t*100:.1f}%")
    print(f"  均盈:   {df['pnl'].mean()*100:+.2f}%")
    print(f"  中位:   {df['pnl'].median()*100:+.2f}%")

    # 模拟资金曲线 (每笔按1/3仓位, 复利)
    capital = 1.0
    peak = 1.0
    max_dd = 0.0
    for _, row in df.iterrows():
        capital *= (1 + row['pnl'] * POSITION_RATIO)
        peak = max(peak, capital)
        dd = (capital - peak) / peak
        max_dd = min(max_dd, dd)

    print(f"  模拟累计: {(capital-1)*100:+.2f}%")
    print(f"  模拟回撤: {max_dd*100:.2f}%")

    # 按退出原因分组统计
    print()
    print('  --- 按退出方式分组 ---')
    for reason_key in ['止盈', '止损', '收盘', '换仓', '强制止损']:
        group = df[df['exit_reason'].str.contains(reason_key, na=False)]
        if len(group) > 0:
            gw = (group['pnl'] > 0.003).sum()
            print(f"  {reason_key:6s}: {len(group):3d}笔 "
                  f"胜{gw}/{len(group)}={gw/len(group)*100:4.0f}% "
                  f"均{group['pnl'].mean()*100:+.2f}%")

    # 盈亏比
    profits = df[df['pnl'] > 0.003]['pnl']
    losses = df[df['pnl'] < -0.003]['pnl']
    if len(profits) > 0 and len(losses) > 0:
        ratio = profits.mean() / abs(losses.mean())
        print(f"\n  盈亏比: {ratio:.2f}")

    try:
        fname = 'backtest_trades_v7.3_scored_body.csv'
        df.to_csv(fname, index=False, encoding='utf-8-sig')
        print(f"\n  交易明细已保存: {fname}")
    except:
        pass
    print('=' * 60)


if __name__ == '__main__':
    run(strategy_id='e3ab20a5-5466-11f1-8bf7-047c167f2759',
        filename='main.py',
        mode=MODE_BACKTEST,
        token='53a63b86e78d1001947b6f3bc89487fc01a7b998',
        backtest_start_time='2025-11-20 08:00:00',
        backtest_end_time='2026-05-25 16:00:00',
        backtest_adjust=ADJUST_PREV,
        backtest_initial_cash=200000,
        backtest_commission_ratio=0.0001,
        backtest_slippage_ratio=0.0001,
        backtest_match_mode=1)
# V7.3: 评分排序 + 实体过滤, 消除API顺序依赖 + 过滤烂板涨停
