"""
四票追踪 + 强势分析（自动获取昨收价）
"""
import yaml, time
import pandas as pd
import numpy as np
from datetime import datetime

LOG = "data/tick_analysis.txt"

def w(msg=""):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")

with open(LOG, "w", encoding="utf-8") as f:
    f.write("")

with open("config.yaml", "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
from gm.api import set_token, history, current
set_token(cfg["goldminer"]["token"])

today = datetime.now().strftime("%Y-%m-%d")

# 先获取昨日收盘价
def get_prev_close(gm_sym):
    try:
        df = history(symbol=gm_sym, frequency='1d',
                     start_time='2026-05-19', end_time='2026-05-20', df=True)
        if df is not None and not df.empty:
            return float(df.iloc[-1]['close'])
    except:
        pass
    return 0

targets = [
    {"gm": "SHSE.603090", "name": "宏盛股份", "buy": 73.02, "pct_limit": 10},
    {"gm": "SHSE.603353", "name": "和顺石油", "buy": 54.30, "pct_limit": 10},
    {"gm": "SZSE.000716", "name": "黑芝麻",   "buy": 5.50,  "pct_limit": 10},
    {"gm": "SZSE.300803", "name": "指南针",   "buy": 0,     "pct_limit": 20},
    {"gm": "SHSE.600536", "name": "中国软件", "buy": 0,     "pct_limit": 10},
]

# 获取昨收
for t in targets:
    t["t_close"] = get_prev_close(t["gm"])
    if t["t_close"] > 0:
        t["limit_up"] = round(t["t_close"] * (1 + t["pct_limit"]/100), 2)
        t["limit_down"] = round(t["t_close"] * (1 - t["pct_limit"]/100), 2)
    else:
        t["limit_up"] = 0
        t["limit_down"] = 0
    time.sleep(0.1)

w(f"{'═'*70}")
w(f"  📈 四票追踪 — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
w(f"{'═'*70}")

for t in targets:
    gm_sym = t["gm"]
    name = t["name"]
    buy_p = t["buy"]
    t_close = t["t_close"]
    limit_up = t["limit_up"]
    ts_code = gm_sym.replace("SHSE.", "").replace("SZSE.", "")
    ts_code += ".SH" if "SHSE" in gm_sym else ".SZ"

    w(f"\n{'─'*70}")
    w(f"  ■ {ts_code} {name}")
    w(f"  昨收: {t_close:.2f}  涨停: {limit_up:.2f}  跌停: {t.get('limit_down',0):.2f}" + 
      (f"  买入: {buy_p:.2f}" if buy_p > 0 else "  (观察)"))
    w(f"{'─'*70}")

    # 实时快照
    try:
        snap = current(symbols=gm_sym)
        s = snap[0]
        cur_price = float(s['price'])
        cur_open = float(s['open'])
        cur_high = float(s['high'])
        cur_low = float(s['low'])
        cum_vol = float(s['cum_volume'])
        cum_amt = float(s['cum_amount'])
        quotes = s['quotes']

        pct_chg = (cur_price - t_close) / t_close * 100 if t_close > 0 else 0
        dist_limit = (limit_up - cur_price) / cur_price * 100 if cur_price > 0 and limit_up > 0 else 0

        w(f"\n  【实时】")
        w(f"  当前: {cur_price:.2f} ({pct_chg:+.2f}%)  距涨停: {dist_limit:.2f}%")
        if buy_p > 0:
            pnl = (cur_price - buy_p) / buy_p * 100
            emoji = "🟢" if pnl > 0 else ("🔴" if pnl < -3 else "🟡")
            w(f"  {emoji} 浮盈: {pnl:+.2f}%")
        w(f"  今开: {cur_open:.2f}  最高: {cur_high:.2f}  最低: {cur_low:.2f}")
        w(f"  成交: {cum_vol/10000:.1f}万股  {cum_amt/100000000:.2f}亿")

        # 盘口
        if quotes and len(quotes) >= 5:
            total_bid = sum(q['bid_v'] for q in quotes)
            total_ask = sum(q['ask_v'] for q in quotes)
            ratio = total_bid / total_ask if total_ask > 0 else 999

            w(f"\n  【盘口】 买:{total_bid} 卖:{total_ask} 比:{ratio:.2f}")
            if ratio > 2:
                w(f"  → 🔥 极强买盘({ratio:.1f}倍)")
            elif ratio > 1.2:
                w(f"  → 🟢 买盘占优")
            elif ratio > 0.8:
                w(f"  → 🟡 多空均衡")
            else:
                w(f"  → 🔴 卖压偏重")

    except Exception as e:
        w(f"  快照异常: {e}")
        cur_price = 0

    # 分钟线分析
    try:
        bars = history(
            symbol=gm_sym, frequency='60s',
            start_time=f"{today} 09:30:00",
            end_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            df=True
        )
        if bars is not None and not bars.empty:
            bars = bars.sort_values('eob').reset_index(drop=True)
            n = len(bars)
            closes = bars['close'].values
            opens = bars['open'].values
            volumes = bars['volume'].values
            highs = bars['high'].values
            lows = bars['low'].values

            up_bars = sum(1 for i in range(n) if closes[i] >= opens[i])
            down_bars = n - up_bars

            # 量能趋势
            mid = n // 2
            vol_first = np.mean(volumes[:mid]) if mid > 0 else 1
            vol_second = np.mean(volumes[mid:]) if mid > 0 else 1
            vol_trend = vol_second / vol_first if vol_first > 0 else 1

            # 动量
            recent_n = min(5, n)
            recent_closes = closes[-recent_n:]
            slope = (recent_closes[-1] - recent_closes[0]) / recent_closes[0] * 100 if len(recent_closes) > 1 else 0

            # 连涨/跌
            streak_up = 0
            for i in range(n-1, 0, -1):
                if closes[i] >= closes[i-1]:
                    streak_up += 1
                else:
                    break
            streak_down = 0
            for i in range(n-1, 0, -1):
                if closes[i] < closes[i-1]:
                    streak_down += 1
                else:
                    break

            new_highs = 0
            rh = 0
            for i in range(n):
                if highs[i] > rh:
                    new_highs += 1
                    rh = highs[i]

            w(f"\n  【K线】 {n}根 红{up_bars}:绿{down_bars}")
            w(f"  近5根: {slope:+.2f}%  连涨:{streak_up} 连跌:{streak_down}")
            w(f"  量能: {'🔥放大' if vol_trend>1.3 else '🟢温和' if vol_trend>0.9 else '⚠️萎缩'}{vol_trend:.2f}x  新高:{new_highs}/{n}")

            # 最近5根K线
            w(f"\n  {'时间':>6} {'收盘':>7} {'量(万)':>7} {'走势'}")
            for _, b in bars.tail(5).iterrows():
                t_show = str(b['eob'])[11:16]
                bc, bo = float(b['close']), float(b['open'])
                bv = float(b['volume']) / 10000
                w(f"  {t_show:>6} {bc:>7.2f} {bv:>6.1f}  {'▲' if bc>=bo else '▼'}")

            # 涨停评分
            score = 0
            if cur_price > 0 and limit_up > 0:
                dist = (limit_up - cur_price) / cur_price * 100
                if dist <= 1: score += 30
                elif dist <= 3: score += 20
                elif dist <= 5: score += 10

            if vol_trend > 1.5 and slope > 0: score += 20
            elif vol_trend > 1.0 and slope > 0: score += 10
            elif vol_trend < 0.7 and slope > 0: score -= 5

            if streak_up >= 5: score += 15
            elif streak_up >= 3: score += 10

            if 'ratio' in locals() and ratio > 2: score += 15
            elif 'ratio' in locals() and ratio > 1.3: score += 5
            elif 'ratio' in locals() and ratio < 0.5: score -= 10

            if new_highs / n > 0.5: score += 10
            if up_bars / max(down_bars, 1) > 2: score += 5

            if cur_price > 0 and cur_high > cur_low:
                pos = (cur_price - cur_low) / (cur_high - cur_low)
                if pos > 0.9: score += 10
                elif pos < 0.3: score -= 10

            score = max(0, min(100, score))

            if score >= 70: label = "🔥🔥 高"
            elif score >= 50: label = "🟢 中"
            elif score >= 30: label = "🟡 低"
            else: label = "🔴 极低"

            w(f"\n  ★ 涨停概率: {score}分 {label}")

            # 持续性
            sus = []
            if vol_trend > 1.0: sus.append("✅量能放大")
            else: sus.append("⚠️量缩")
            if slope > 0.5: sus.append("✅上攻锐利")
            elif slope > 0: sus.append("🟡缓涨")
            else: sus.append("⚠️走弱")
            if streak_up >= 3: sus.append(f"✅连涨{streak_up}")
            if new_highs/n > 0.4: sus.append("✅持续新高")

            w(f"  ★ 持续性: {' | '.join(sus)}")

    except Exception as e:
        w(f"  K线异常: {e}")

w(f"\n{'═'*70}")
w(f"  完成 {datetime.now().strftime('%H:%M:%S')}")
w(f"{'═'*70}")
