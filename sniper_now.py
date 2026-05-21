"""
紧急狙击 — 直接扫描当前18只备选池
输出到文件+终端，避免gm SDK吞stdout
"""
import sys, io, os, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, ".")

import pandas as pd
import yaml
from datetime import datetime

# 双输出：终端+文件
log_path = "data/sniper_0521_live.log"
log_f = open(log_path, "w", encoding="utf-8")

def out(msg=""):
    print(msg)
    log_f.write(msg + "\n")
    log_f.flush()

out("=" * 70)
out(f"  🎯 紧急狙击 — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
out("=" * 70)

# 读取猎物池
pool = pd.read_csv("target_pool.csv")
out(f"\n  猎物池: {len(pool)} 只")

weak_n = len(pool[pool["Board_Type"] == "Weak"])
strong_n = len(pool[pool["Board_Type"] == "Strong"])
out(f"  Weak={weak_n}, Strong={strong_n}")

# 连接掘金
try:
    with open("config.yaml", "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    from gm.api import set_token, history
    set_token(cfg["goldminer"]["token"])
    out("  [OK] 掘金已连接")
except Exception as e:
    out(f"  [FAIL] 掘金连接失败: {e}")
    log_f.close()
    sys.exit(1)

# 等待09:31
now = datetime.now()
target = now.replace(hour=9, minute=31, second=2, microsecond=0)

if now < target:
    wait_sec = int((target - now).total_seconds())
    out(f"\n  ⏳ 当前 {now.strftime('%H:%M:%S')}，等待 09:31:02 触发... (倒计时 {wait_sec}s)")
    while datetime.now() < target:
        remaining = int((target - datetime.now()).total_seconds())
        print(f"  ⏳ 倒计时 {remaining}s ...    ", end="\r")
        time.sleep(1)
    out(f"\n  ⚡ {datetime.now().strftime('%H:%M:%S')} — 触发！")
else:
    out(f"\n  ⚡ 已过09:31，直接扫描")

# 逐只扫描
out(f"\n  {'─' * 65}")
out(f"  🔍 逐只扫描 ({len(pool)} 只)")
out(f"  {'─' * 65}")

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
            out(f"  ✗ {ts_code} {name} [{board_type}] → 首分钟数据为空")
            continue

        bar = bar_df.iloc[0]
        bar_open = float(bar["open"])
        bar_close = float(bar["close"])
        bar_vol = float(bar["volume"])

        premium = (bar_open - t_close) / t_close if t_close > 0 else 0
        ar = bar_vol / t_vol if t_vol > 0 else 0

        # ① 一字板
        if bar_open >= limit_up:
            out(f"  ✗ {ts_code} {name} [{board_type}] → 一字板! O={bar_open:.2f} >= 涨停{limit_up:.2f}")
            continue

        # ② 首分钟收红
        if bar_close < bar_open:
            out(f"  ✗ {ts_code} {name} [{board_type}] → 收绿 O={bar_open:.2f} C={bar_close:.2f}")
            continue

        # ③ 双轨决策树
        if board_type == "Weak":
            if premium >= 0.06:
                rating, passed = "❌ 极端高开淘汰", False
            elif premium >= 0.03:
                if 0.08 <= ar < 0.15:
                    rating, passed = "⚠️ 谨慎信号", True
                else:
                    rating, passed = "❌ 强势高开+AR不匹配", False
            else:
                if 0.04 <= ar < 0.08:
                    rating, passed = "🌟🌟 最优信号", True
                elif 0.08 <= ar < 0.15:
                    rating, passed = "🌟 优质信号", True
                else:
                    rating, passed = f"❌ AR={ar*100:.1f}%超出4%-15%", False

        elif board_type == "Strong":
            if premium < 0:
                rating, passed = "❌ 强板水下=主力出逃", False
            elif premium >= 0.06:
                rating, passed = "❌ 强板极端高开淘汰", False
            elif 0.04 <= ar < 0.08:
                rating, passed = "🥉 强更强备用信号", True
            elif ar >= 0.08:
                rating, passed = "❌ 强板爆量诱多陷阱", False
            else:
                rating, passed = f"❌ AR={ar*100:.1f}%量能不足", False
        else:
            rating, passed = "❌ 未知形态", False

        if not passed:
            out(f"  ✗ {ts_code} {name} [{board_type}] → P={premium*100:+.2f}% AR={ar*100:.2f}% → {rating}")
            continue

        # === 通关! ===
        buy_price = bar_close
        signals.append({
            "ts_code": ts_code, "name": name,
            "buy_price": buy_price, "premium": premium,
            "ar": ar, "rating": rating, "board_type": board_type,
        })

        out("")
        out(f"  ╔{'═'*60}╗")
        out(f"  ║  🚨  决杀信号！                                          ║")
        out(f"  ╠{'═'*60}╣")
        out(f"  ║  股票: {ts_code} {name:<8} [{board_type}]               ║")
        out(f"  ║  买入价(09:31): {buy_price:>10.2f} 元                      ║")
        out(f"  ║  溢价率: {premium*100:>+7.2f}%    爆量比: {ar*100:>6.2f}%             ║")
        out(f"  ║  评级: {rating:<30}              ║")
        out(f"  ╚{'═'*60}╝")
        out("")

        time.sleep(0.1)

    except Exception as e:
        out(f"  ✗ {ts_code} {name} [{board_type}] → 异常: {str(e)[:50]}")

# 汇总
out(f"\n  {'═' * 65}")
if not signals:
    out(f"  📊 今日无决杀信号，空仓等待")
else:
    out(f"  📊 决杀信号: {len(signals)} 只")
    out("")
    out(f"  {'#':<4} {'代码':<12} {'名称':<8} {'形态':<7} {'买入价':>8} {'溢价%':>8} {'AR%':>6} {'评级':<18}")
    out(f"  {'─' * 75}")
    for i, s in enumerate(signals):
        out(f"  {i+1:<4} {s['ts_code']:<12} {s['name']:<8} {s['board_type']:<7} "
            f"{s['buy_price']:>8.2f} {s['premium']*100:>+7.2f}% "
            f"{s['ar']*100:>5.2f}% {s['rating']}")

    # 保存信号
    sig_df = pd.DataFrame(signals)
    sig_file = f"signal_{datetime.now().strftime('%Y%m%d')}.csv"
    sig_df.to_csv(sig_file, index=False, encoding="utf-8-sig")
    out(f"\n  💾 已保存: {sig_file}")

    out(f"\n  📋 操作指南:")
    for s in signals:
        if "最优" in s["rating"] or "优质" in s["rating"]:
            out(f"  • {s['ts_code']} [{s['rating']}] → 仓位15-20%, T+2收盘卖出")
        elif "谨慎" in s["rating"]:
            out(f"  • {s['ts_code']} [{s['rating']}] → 仓位≤10%, T+2收盘卖出")
        elif "强更强" in s["rating"]:
            out(f"  • {s['ts_code']} [{s['rating']}] → 仓位≤10%, T+2收盘卖出")
    out(f"  • 止损线: 浮亏 -7% 立即止损")

out(f"\n  {'═' * 65}")
out(f"  完成! {datetime.now().strftime('%H:%M:%S')}")
log_f.close()
print(f"\n  📄 日志已保存: {log_path}")
