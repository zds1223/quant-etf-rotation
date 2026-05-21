"""
实时盯盘 — 掘金Tick/快照监控决杀标的
每5秒刷新，含五档盘口 + K线 + 浮盈浮亏
"""
import os, time, yaml
import pandas as pd
from datetime import datetime

LOG = "data/monitor_live.txt"
SIGNAL_FILE = "signal_20260521.csv"

def w(msg="", mode="a"):
    with open(LOG, mode, encoding="utf-8") as f:
        f.write(msg + "\n")

# 初始化
with open("config.yaml", "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
from gm.api import set_token, history, current
set_token(cfg["goldminer"]["token"])

# 读取信号
sig = pd.read_csv(SIGNAL_FILE)
symbols = []
buy_prices = {}
names = {}

for _, row in sig.iterrows():
    ts_code = row["ts_code"]
    code = ts_code.split(".")[0]
    market = "SHSE" if ts_code.endswith(".SH") else "SZSE"
    gm_sym = f"{market}.{code}"
    symbols.append(gm_sym)
    buy_prices[gm_sym] = float(row["buy_price"])
    names[gm_sym] = str(row["name"])[:6]

today_str = datetime.now().strftime("%Y-%m-%d")

# 初始写入
w("  监控启动中...", "w")

cycle = 0
while True:
    now = datetime.now()
    now_str = now.strftime("%H:%M:%S")

    if now_str >= "15:01:00":
        w(f"\n  15:00 收盘，监控结束", "a")
        break

    # 覆盖写入（每次刷新最新状态）
    w("", "w")
    w(f"╔{'═'*66}╗")
    w(f"║  📊 实时盯盘 — {now.strftime('%Y-%m-%d %H:%M:%S')}  刷新#{cycle+1}       ║")
    w(f"╚{'═'*66}╝")

    total_pnl = 0
    stock_count = 0

    for gm_sym in symbols:
        buy_p = buy_prices[gm_sym]
        name = names[gm_sym]
        ts_code = gm_sym.replace("SHSE.", "").replace("SZSE.", "")
        ts_code = ts_code + (".SH" if "SHSE" in gm_sym else ".SZ")

        w()
        w(f"  ┌─ {ts_code} {name} ───────────────────────────────────┐")

        # === 实时快照 ===
        try:
            snap = current(symbols=gm_sym)
            if snap and len(snap) > 0:
                s = snap[0]
                cur_price = float(s['price'])
                cur_open = float(s['open'])
                cur_high = float(s['high'])
                cur_low = float(s['low'])
                cum_vol = float(s['cum_volume'])
                cum_amt = float(s['cum_amount'])
                quotes = s['quotes']  # 五档盘口

                pnl = (cur_price - buy_p) / buy_p * 100
                total_pnl += pnl
                stock_count += 1

                # 涨跌幅（相对昨收）
                if cum_vol > 0:
                    avg_price = cum_amt / cum_vol
                else:
                    avg_price = cur_price

                if pnl > 3:
                    emoji = "🟢"
                elif pnl > 0:
                    emoji = "🟢"
                elif pnl > -3:
                    emoji = "🟡"
                else:
                    emoji = "🔴"

                w(f"  │  当前价: {cur_price:.2f}  买入价: {buy_p:.2f}  {emoji} 浮盈: {pnl:+.2f}%")
                w(f"  │  今开: {cur_open:.2f}  最高: {cur_high:.2f}  最低: {cur_low:.2f}  均价: {avg_price:.2f}")
                w(f"  │  累计成交: {cum_vol/10000:.1f}万股  金额: {cum_amt/100000000:.2f}亿")
                w(f"  │")

                # 五档盘口
                if quotes and len(quotes) >= 5:
                    w(f"  │  ── 五档盘口 ──")
                    for i in range(4, -1, -1):
                        q = quotes[i]
                        w(f"  │    卖{i+1}: {q['ask_p']:.2f}  {q['ask_v']:>6}")
                    w(f"  │    ─────────────")
                    for i in range(5):
                        q = quotes[i]
                        w(f"  │    买{i+1}: {q['bid_p']:.2f}  {q['bid_v']:>6}")
                w(f"  │")

                # 风控
                if pnl <= -7:
                    w(f"  │  🚨🚨 触发止损！浮亏 {pnl:.2f}% ≥ 7%，立即止损！")
                elif pnl <= -3:
                    w(f"  │  ⚠️ 浮亏 {pnl:.2f}%，接近止损线")
                elif pnl >= 9:
                    w(f"  │  🔥🔥 接近涨停！盈利 {pnl:.2f}%")
                elif pnl >= 5:
                    w(f"  │  💰 盈利 {pnl:.2f}%，可考虑部分锁利")
            else:
                w(f"  │  实时快照为空")
        except Exception as e:
            w(f"  │  快照异常: {str(e)[:50]}")

        # === 最近K线 ===
        try:
            bars = history(
                symbol=gm_sym, frequency='60s',
                start_time=f"{today_str} 09:30:00",
                end_time=now.strftime("%Y-%m-%d %H:%M:%S"),
                df=True
            )
            if bars is not None and not bars.empty:
                recent = bars.tail(5)
                w(f"  │")
                w(f"  │  最近{len(recent)}根分钟线 (共{len(bars)}根):")
                w(f"  │  {'时间':>8} {'开':>7} {'高':>7} {'低':>7} {'收':>7} {'量(万)':>7}")
                for _, b in recent.iterrows():
                    # 时间提取
                    if 'eob' in b.index:
                        t_str = str(b['eob'])
                    else:
                        t_str = str(b.get('bob', ''))
                    # 提取HH:MM
                    try:
                        t_show = t_str[11:16] if len(t_str) > 16 else t_str[-8:-3]
                    except:
                        t_show = t_str[:5]

                    bo, bh, bl, bc = float(b['open']), float(b['high']), float(b['low']), float(b['close'])
                    bv = float(b['volume']) / 10000
                    icon = "▲" if bc >= bo else "▼"
                    w(f"  │  {t_show:>8} {bo:>7.2f} {bh:>7.2f} {bl:>7.2f} {bc:>7.2f} {bv:>6.1f} {icon}")
        except Exception as e:
            w(f"  │  K线异常: {str(e)[:40]}")

        w(f"  └────────────────────────────────────────────────────┘")

    # 汇总
    w()
    if stock_count > 0:
        avg_pnl = total_pnl / stock_count
        pnl_icon = "🟢" if avg_pnl > 0 else "🔴"
        w(f"  {pnl_icon} 组合平均浮盈: {avg_pnl:+.2f}%")
    w(f"  📋 策略: T+2 (05-23) 收盘卖出 | 止损 -7%")
    w(f"  🔄 每5秒自动刷新 | 查看: data/monitor_live.txt")

    cycle += 1
    time.sleep(5)
