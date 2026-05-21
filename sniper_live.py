"""紧急狙击 - 纯文件输出，完全绕过gm SDK的stdout劫持"""
import os, time, yaml
import pandas as pd
from datetime import datetime

LOG = "data/sniper_0521_result.txt"

def w(msg=""):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")

# 清空日志
with open(LOG, "w", encoding="utf-8") as f:
    f.write("")

w("=" * 70)
w(f"  🎯 实时狙击 — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
w("=" * 70)

pool = pd.read_csv("target_pool.csv")
w(f"\n  猎物池: {len(pool)} 只")
weak_n = len(pool[pool["Board_Type"] == "Weak"])
strong_n = len(pool[pool["Board_Type"] == "Strong"])
w(f"  Weak={weak_n}, Strong={strong_n}")

# 连接掘金
try:
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    from gm.api import set_token, history
    set_token(cfg["goldminer"]["token"])
    w("  [OK] 掘金已连接")
except Exception as e:
    w(f"  [FAIL] 掘金连接失败: {e}")
    exit(1)

# 等待09:31
now = datetime.now()
target = now.replace(hour=9, minute=31, second=2, microsecond=0)

if now < target:
    wait_sec = int((target - now).total_seconds())
    w(f"\n  ⏳ 当前 {now.strftime('%H:%M:%S')}，等待 09:31:02... (倒计时 {wait_sec}s)")
    while datetime.now() < target:
        time.sleep(1)
    w(f"  ⚡ {datetime.now().strftime('%H:%M:%S')} — 触发！")
else:
    w(f"\n  ⚡ 已过09:31，直接扫描")

# 扫描
w(f"\n  {'─' * 65}")
w(f"  🔍 逐只扫描 ({len(pool)} 只)")
w(f"  {'─' * 65}")

today_str = datetime.now().strftime("%Y-%m-%d")
signals = []

for idx, row in pool.iterrows():
    gm_sym = row["gm_symbol"]
    ts_code = row["ts_code"]
    name = str(row.get("name", ""))[:6]
    t_close = float(row["T_close"])
    t_vol = float(row["T_vol"])
    limit_up = float(row.get("Limit_Up_Price", t_close * 1.095))
    board_type = str(row.get("Board_Type", "Weak"))

    try:
        bar_df = history(
            symbol=gm_sym, frequency='60s',
            start_time=f"{today_str} 09:30:00",
            end_time=f"{today_str} 09:31:00",
            df=True
        )

        if bar_df is None or bar_df.empty:
            w(f"  ✗ {ts_code} {name} [{board_type}] → 首分钟数据为空")
            continue

        bar = bar_df.iloc[0]
        bar_open = float(bar["open"])
        bar_close = float(bar["close"])
        bar_vol = float(bar["volume"])

        premium = (bar_open - t_close) / t_close if t_close > 0 else 0
        ar = bar_vol / t_vol if t_vol > 0 else 0

        # ① 一字板
        if bar_open >= limit_up:
            w(f"  ✗ {ts_code} {name} [{board_type}] → 一字板 O={bar_open:.2f}>={limit_up:.2f}")
            continue
        # ② 首分钟收红
        if bar_close < bar_open:
            w(f"  ✗ {ts_code} {name} [{board_type}] → 收绿 O={bar_open:.2f} C={bar_close:.2f}")
            continue

        # ③ 决策树
        if board_type == "Weak":
            if premium >= 0.06:
                rating, passed = "❌极端高开", False
            elif premium >= 0.03:
                if 0.08 <= ar < 0.15:
                    rating, passed = "⚠️谨慎", True
                else:
                    rating, passed = "❌强势+AR不匹配", False
            else:
                if 0.04 <= ar < 0.08:
                    rating, passed = "🌟🌟最优", True
                elif 0.08 <= ar < 0.15:
                    rating, passed = "🌟优质", True
                else:
                    rating, passed = f"❌AR={ar*100:.1f}%超范围", False
        elif board_type == "Strong":
            if premium < 0:
                rating, passed = "❌强板水下", False
            elif premium >= 0.06:
                rating, passed = "❌强板极端高开", False
            elif 0.04 <= ar < 0.08:
                rating, passed = "🥉强更强", True
            elif ar >= 0.08:
                rating, passed = "❌强板爆量陷阱", False
            else:
                rating, passed = f"❌AR={ar*100:.1f}%不足", False
        else:
            rating, passed = "❌未知", False

        if not passed:
            w(f"  ✗ {ts_code} {name} [{board_type}] P={premium*100:+.2f}% AR={ar*100:.1f}% → {rating}")
            continue

        # 通关
        buy_price = bar_close
        signals.append({
            "ts_code": ts_code, "name": name, "buy_price": buy_price,
            "premium": premium, "ar": ar, "rating": rating,
            "board_type": board_type,
        })
        w("")
        w(f"  ╔{'═'*58}╗")
        w(f"  ║  🚨 决杀信号！{ts_code} {name:<6} [{board_type}]         ║")
        w(f"  ║  买入价: {buy_price:.2f}  溢价: {premium*100:+.2f}%  AR: {ar*100:.1f}%      ║")
        w(f"  ║  评级: {rating:<20}                       ║")
        w(f"  ╚{'═'*58}╝")
        w("")

        time.sleep(0.1)

    except Exception as e:
        w(f"  ✗ {ts_code} {name} [{board_type}] → 异常: {str(e)[:60]}")

# 汇总
w(f"\n  {'═' * 65}")
if not signals:
    w(f"  📊 今日无决杀信号，空仓等待")
else:
    w(f"  📊 决杀信号: {len(signals)} 只")
    w(f"\n  {'#':<3} {'代码':<12} {'名称':<8} {'形态':<6} {'买入':>7} {'溢价%':>7} {'AR%':>6} {'评级'}")
    w(f"  {'─' * 65}")
    for i, s in enumerate(signals):
        w(f"  {i+1:<3} {s['ts_code']:<12} {s['name']:<8} {s['board_type']:<6} "
          f"{s['buy_price']:>7.2f} {s['premium']*100:>+6.2f}% {s['ar']*100:>5.1f}% {s['rating']}")

    sig_df = pd.DataFrame(signals)
    sig_df.to_csv(f"signal_20260521.csv", index=False, encoding="utf-8-sig")
    w(f"\n  💾 信号已保存: signal_20260521.csv")

    w(f"\n  📋 操作指南:")
    for s in signals:
        if "最优" in s["rating"] or "优质" in s["rating"]:
            w(f"  • {s['ts_code']} → 仓位15-20%, T+2收盘卖出")
        elif "谨慎" in s["rating"]:
            w(f"  • {s['ts_code']} → 仓位≤10%, T+2收盘卖出")
        elif "强更强" in s["rating"]:
            w(f"  • {s['ts_code']} → 仓位≤10%, T+2收盘卖出")
    w(f"  • 止损线: 浮亏 -7% 立即止损")

w(f"\n  完成! {datetime.now().strftime('%H:%M:%S')}")
w(f"{'═' * 70}")
