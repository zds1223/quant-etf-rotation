"""
中国软件(600536) — 主力动向 + 上涨概率深度分析
拉取近5日分钟线 + 今日逐笔盘口，多维度判断主力是否离场
"""
import yaml, time
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

LOG = "data/600536_deep.txt"

def w(msg=""):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")

with open(LOG, "w", encoding="utf-8") as f:
    f.write("")

with open("config.yaml", "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
from gm.api import set_token, history, current
set_token(cfg["goldminer"]["token"])

gm_sym = "SHSE.600536"
today = datetime.now().strftime("%Y-%m-%d")

w(f"{'═'*70}")
w(f"  🔬 中国软件(600536.SH) 主力动向深度分析")
w(f"  时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
w(f"{'═'*70}")

# ===== 1. 近期日线走势 =====
w(f"\n{'─'*70}")
w(f"  【一】近期日线走势 (近20日)")
w(f"{'─'*70}")

try:
    daily = history(symbol=gm_sym, frequency='1d',
                    start_time='2026-04-25', end_time=today, df=True)
    if daily is not None and not daily.empty:
        daily = daily.sort_values('eob').reset_index(drop=True)
        n_d = len(daily)

        w(f"\n  {'日期':>12} {'开盘':>8} {'最高':>8} {'最低':>8} {'收盘':>8} {'成交(亿)':>8} {'涨跌%':>7}")
        w(f"  {'─'*65}")

        prev_c = None
        for _, d in daily.iterrows():
            dt = str(d['eob'])[:10]
            do, dh, dl, dc = float(d['open']), float(d['high']), float(d['low']), float(d['close'])
            dv = float(d['amount']) / 100000000
            chg = (dc - prev_c) / prev_c * 100 if prev_c else 0
            icon = "▲" if chg > 0 else ("▼" if chg < 0 else "─")
            w(f"  {dt:>12} {do:>8.2f} {dh:>8.2f} {dl:>8.2f} {dc:>8.2f} {dv:>7.2f} {icon}{chg:+.2f}%")
            prev_c = dc

        # 量价趋势分析
        closes = daily['close'].values
        amounts = daily['amount'].values
        volumes = daily['volume'].values

        # 近5日 vs 前5日成交量对比
        if n_d >= 10:
            vol_recent5 = np.mean(volumes[-5:])
            vol_prev5 = np.mean(volumes[-10:-5])
            vol_ratio = vol_recent5 / vol_prev5 if vol_prev5 > 0 else 1

            amt_recent5 = np.mean(amounts[-5:]) / 100000000
            amt_prev5 = np.mean(amounts[-10:-5]) / 100000000

            w(f"\n  近5日均量: {vol_recent5/10000:.0f}万股 ({amt_recent5:.2f}亿)")
            w(f"  前5日均量: {vol_prev5/10000:.0f}万股 ({amt_prev5:.2f}亿)")
            w(f"  量比: {vol_ratio:.2f}x")

            if vol_ratio > 1.5:
                w(f"  → 🔥 近期大幅放量，资金活跃度提升")
            elif vol_ratio > 1.0:
                w(f"  → 🟢 温和放量")
            elif vol_ratio > 0.7:
                w(f"  → 🟡 缩量，交投清淡")
            else:
                w(f"  → 🔴 大幅缩量，资金参与度下降")

        # 近期价格趋势
        if n_d >= 5:
            slope5 = (closes[-1] - closes[-5]) / closes[-5] * 100
            slope10 = (closes[-1] - closes[-10]) / closes[-10] * 100 if n_d >= 10 else 0
            high_20 = max(closes)
            low_20 = min(closes)
            pos_20 = (closes[-1] - low_20) / (high_20 - low_20) * 100 if high_20 > low_20 else 50

            w(f"\n  5日涨跌: {slope5:+.2f}%  10日涨跌: {slope10:+.2f}%")
            w(f"  20日区间: {low_20:.2f} ~ {high_20:.2f}")
            w(f"  当前位置: {pos_20:.0f}% (0=最低, 100=最高)")

except Exception as e:
    w(f"  日线异常: {e}")

# ===== 2. 今日分钟线详细分析 =====
w(f"\n{'─'*70}")
w(f"  【二】今日分钟线分析")
w(f"{'─'*70}")

try:
    bars = history(symbol=gm_sym, frequency='60s',
                   start_time=f"{today} 09:30:00",
                   end_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                   df=True)

    if bars is not None and not bars.empty:
        bars = bars.sort_values('eob').reset_index(drop=True)
        n = len(bars)
        closes = bars['close'].values
        opens = bars['open'].values
        volumes = bars['volume'].values
        amounts = bars['amount'].values
        highs = bars['high'].values
        lows = bars['low'].values

        # 分段分析 (每10分钟一段)
        seg_size = 10
        n_segs = n // seg_size
        if n_segs > 0:
            w(f"\n  分段成交分析 (每{seg_size}分钟):")
            w(f"  {'时段':<14} {'成交(万股)':>10} {'成交(万元)':>12} {'均价':>7} {'涨跌%':>7} {'方向'}")
            w(f"  {'─'*60}")

            for si in range(n_segs + (1 if n % seg_size > 0 else 0)):
                start = si * seg_size
                end = min(start + seg_size, n)
                seg_vol = sum(volumes[start:end]) / 10000
                seg_amt = sum(amounts[start:end]) / 10000
                seg_avg = seg_amt * 10000 / sum(volumes[start:end]) if sum(volumes[start:end]) > 0 else 0
                seg_chg = (closes[end-1] - opens[start]) / opens[start] * 100

                t_start = str(bars.iloc[start]['eob'])[11:16]
                t_end = str(bars.iloc[end-1]['eob'])[11:16]
                icon = "📈买入" if seg_chg > 0.3 else ("📉卖出" if seg_chg < -0.3 else "➖横盘")

                w(f"  {t_start}~{t_end} {seg_vol:>10.1f} {seg_amt:>12.0f} {seg_avg:>7.2f} {seg_chg:>+6.2f}% {icon}")

        # 大单检测（成交量超过平均2倍的分钟线）
        avg_vol = np.mean(volumes)
        big_bars = [(i, bars.iloc[i]) for i in range(n) if volumes[i] > avg_vol * 2]

        w(f"\n  大单分钟线 (成交量>{avg_vol/10000:.1f}万×2倍):")
        if big_bars:
            buy_big = 0  # 大单买入金额
            sell_big = 0  # 大单卖出金额
            for idx, b in big_bars:
                t_show = str(b['eob'])[11:16]
                bo, bc = float(b['open']), float(b['close'])
                bv = float(b['volume']) / 10000
                ba = float(b['amount']) / 10000
                chg = (bc - bo) / bo * 100

                if bc > bo:
                    buy_big += ba
                    label = "🟢 主动买"
                elif bc < bo:
                    sell_big += ba
                    label = "🔴 主动卖"
                else:
                    label = "⚪ 换手"

                w(f"  {t_show} 量:{bv:.1f}万股 额:{ba:.0f}万 涨跌:{chg:+.2f}% {label}")

            w(f"\n  大单统计:")
            w(f"  主动买入金额: {buy_big:.0f}万")
            w(f"  主动卖出金额: {sell_big:.0f}万")
            net = buy_big - sell_big
            w(f"  净流入: {net:+.0f}万")
            if net > 0:
                w(f"  → 🟢 大单净流入，主力在加仓")
            else:
                w(f"  → 🔴 大单净流出，主力在减仓")
        else:
            w(f"  无明显大单出现")

        # 均价线分析
        cum_amt = np.cumsum(amounts)
        cum_vol = np.cumsum(volumes)
        vwap = cum_amt / cum_vol  # 分时均价线

        w(f"\n  当前价 vs 均价线:")
        w(f"  当前价: {closes[-1]:.2f}  VWAP: {vwap[-1]:.2f}")
        if closes[-1] > vwap[-1]:
            w(f"  → 🟢 价格在均价线上方 (+{(closes[-1]-vwap[-1])/vwap[-1]*100:.2f}%), 多头占优")
        else:
            w(f"  → 🔴 价格在均价线下方 ({(closes[-1]-vwap[-1])/vwap[-1]*100:.2f}%), 空头占优")

        # 价格在均价线上方的时间占比
        above_vwap = sum(1 for i in range(n) if closes[i] >= vwap[i])
        w(f"  均价线上方时间: {above_vwap}/{n} ({above_vwap/n*100:.0f}%)")

except Exception as e:
    w(f"  今日分钟异常: {e}")

# ===== 3. 近5日分钟线对比 =====
w(f"\n{'─'*70}")
w(f"  【三】近5日盘中资金流向对比")
w(f"{'─'*70}")

# 拉近5个交易日
try:
    bars5d = history(symbol=gm_sym, frequency='60s',
                     start_time='2026-05-15',
                     end_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                     df=True)

    if bars5d is not None and not bars5d.empty:
        bars5d['date'] = bars5d['eob'].apply(lambda x: str(x)[:10])
        dates = sorted(bars5d['date'].unique())

        w(f"\n  {'日期':>12} {'成交(亿)':>8} {'大单买(万)':>10} {'大单卖(万)':>10} {'净流入(万)':>10} {'方向'}")
        w(f"  {'─'*65}")

        for dt in dates:
            day_bars = bars5d[bars5d['date'] == dt].sort_values('eob')
            if len(day_bars) < 5:
                continue

            day_amt = day_bars['amount'].sum() / 100000000
            day_vols = day_bars['volume'].values
            day_opens = day_bars['open'].values
            day_closes = day_bars['close'].values
            day_amounts = day_bars['amount'].values

            avg_v = np.mean(day_vols)
            buy_big = 0
            sell_big = 0
            for i in range(len(day_bars)):
                if day_vols[i] > avg_v * 2:
                    if day_closes[i] > day_opens[i]:
                        buy_big += day_amounts[i] / 10000
                    elif day_closes[i] < day_opens[i]:
                        sell_big += day_amounts[i] / 10000

            net = buy_big - sell_big
            icon = "🟢流入" if net > 0 else "🔴流出"
            w(f"  {dt:>12} {day_amt:>8.2f} {buy_big:>10.0f} {sell_big:>10.0f} {net:>+10.0f} {icon}")

except Exception as e:
    w(f"  5日数据异常: {e}")

# ===== 4. 实时盘口快照 =====
w(f"\n{'─'*70}")
w(f"  【四】实时盘口")
w(f"{'─'*70}")

try:
    snap = current(symbols=gm_sym)
    s = snap[0]
    cur_price = float(s['price'])
    quotes = s['quotes']

    if quotes and len(quotes) >= 5:
        total_bid = sum(q['bid_v'] for q in quotes)
        total_ask = sum(q['ask_v'] for q in quotes)

        w(f"\n  {'档位':<6} {'价格':>8} {'挂单(手)':>10}")
        w(f"  {'─'*30}")
        for i in range(4, -1, -1):
            q = quotes[i]
            w(f"  卖{i+1}    {q['ask_p']:>8.2f} {q['ask_v']//100:>10}")
        w(f"  {'─'*30}")
        for i in range(5):
            q = quotes[i]
            w(f"  买{i+1}    {q['bid_p']:>8.2f} {q['bid_v']//100:>10}")
        w(f"\n  买盘: {total_bid//100}手  卖盘: {total_ask//100}手  比: {total_bid/total_ask:.2f}" if total_ask > 0 else "")

except Exception as e:
    w(f"  盘口异常: {e}")

# ===== 5. 综合结论 =====
w(f"\n{'═'*70}")
w(f"  【综合判断】")
w(f"{'═'*70}")

# 收集所有信号
signals_bull = []
signals_bear = []

# 从日线判断
try:
    if 'vol_ratio' in dir() or 'vol_ratio' in locals():
        if vol_ratio > 1.2:
            signals_bull.append(f"近期放量(量比{vol_ratio:.2f}x)")
        elif vol_ratio < 0.7:
            signals_bear.append(f"近期缩量(量比{vol_ratio:.2f}x)")

    if 'slope5' in dir() or 'slope5' in locals():
        if slope5 > 2:
            signals_bull.append(f"5日涨{slope5:.1f}%，趋势向上")
        elif slope5 < -2:
            signals_bear.append(f"5日跌{slope5:.1f}%，趋势向下")

    if 'pos_20' in dir() or 'pos_20' in locals():
        if pos_20 > 70:
            signals_bull.append(f"处于20日高位{pos_20:.0f}%")
        elif pos_20 < 30:
            signals_bear.append(f"处于20日低位{pos_20:.0f}%")
except:
    pass

# 从分钟线判断
try:
    if 'net' in dir() or 'net' in locals():
        if net > 100:
            signals_bull.append(f"今日大单净流入{net:.0f}万")
        elif net < -100:
            signals_bear.append(f"今日大单净流出{abs(net):.0f}万")
except:
    pass

w(f"\n  看多信号:")
if signals_bull:
    for s in signals_bull:
        w(f"    ✅ {s}")
else:
    w(f"    (无明显看多信号)")

w(f"\n  看空信号:")
if signals_bear:
    for s in signals_bear:
        w(f"    ⚠️ {s}")
else:
    w(f"    (无明显看空信号)")

# 主力判断
w(f"\n  ── 主力是否离场 ──")
w(f"  (基于大单流向、量能变化、价格位置综合判断)")

bull_score = len(signals_bull)
bear_score = len(signals_bear)

if bear_score > bull_score + 1:
    w(f"  🔴 主力大概率已减仓/离场")
    w(f"  依据: 看空信号({bear_score})远多于看多({bull_score})")
elif bear_score > bull_score:
    w(f"  🟡 主力可能部分减仓，仍有残留筹码")
elif bull_score > bear_score:
    w(f"  🟢 主力仍在场内，有增仓迹象")
else:
    w(f"  🟡 主力态度不明，观望为主")

# 上涨概率
w(f"\n  ── 上涨概率评估 ──")
total_signals = bull_score + bear_score
if total_signals > 0:
    prob = bull_score / total_signals * 100
else:
    prob = 50

if prob >= 70:
    w(f"  🟢 上涨概率: {prob:.0f}% (偏多)")
elif prob >= 40:
    w(f"  🟡 上涨概率: {prob:.0f}% (中性偏弱)")
else:
    w(f"  🔴 上涨概率: {prob:.0f}% (偏空)")

w(f"\n{'═'*70}")
w(f"  分析完成 {datetime.now().strftime('%H:%M:%S')}")
w(f"{'═'*70}")
