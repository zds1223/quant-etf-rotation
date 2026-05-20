"""
╔══════════════════════════════════════════════════════════════════╗
║     🎯 早盘狙击手 morning_sniper.py — V2 双轨决策树            ║
║  运行时机: 次日早晨 09:29 启动                                  ║
║  补丁3: Weak/Strong 分离决策树                                  ║
║         + 动态涨停价(从CSV读取) + 北交所已在雷达端排除          ║
╚══════════════════════════════════════════════════════════════════╝

决策树:
  ┌─ 公共基础 ─────────────────────────────────┐
  │ ① 防一字板: open < Limit_Up_Price          │
  │ ② 首分钟收红: close >= open                │
  └────────────────────────────────────────────┘
       │
  ┌────┴────┐
  Weak       Strong
  │          │
  │  溢价<6%   溢价 0%~6%
  │  AR 4-15%  AR 4-8% (严格)
  │          │
  🌟🌟最优    🥉强更强备用
  🌟优质
  ⚠️谨慎
"""

import os
import sys
import time
import yaml
import pandas as pd
import numpy as np
from datetime import datetime

if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# ─── ANSI ───
RED = "\033[91m"; GREEN = "\033[92m"; YELLOW = "\033[93m"
CYAN = "\033[96m"; BOLD = "\033[1m"; BLINK = "\033[5m"
RESET = "\033[0m"; BG_RED = "\033[41m"; BG_GREEN = "\033[42m"
MAGENTA = "\033[95m"


def load_config(path="config.yaml"):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def alert_sound():
    try:
        import winsound
        winsound.Beep(1000, 300)
        winsound.Beep(1200, 300)
        winsound.Beep(1500, 500)
    except Exception:
        print('\a\a\a')


# ═══════════════════════════════════════════════════════════════
# 补丁3: 双轨决策树
# ═══════════════════════════════════════════════════════════════
def classify_weak(premium: float, ar: float) -> tuple:
    """
    Weak板决策树 (主力信号):
      极端高开>6%  → 淘汰
      强势3-6%     → 仅AR 8-15% → ⚠️谨慎
      水下/温和<3% → AR 4-8% → 🌟🌟最优 | AR 8-15% → 🌟优质
    """
    if premium >= 0.06:
        return ("❌ 极端高开淘汰", False)
    if premium >= 0.03:
        if 0.08 <= ar < 0.15:
            return ("⚠️ 谨慎信号", True)
        return ("❌ 强势高开+AR不匹配", False)
    # 水下/温和 (<3%)
    if 0.04 <= ar < 0.08:
        return ("🌟🌟 最优信号", True)
    elif 0.08 <= ar < 0.15:
        return ("🌟 优质信号", True)
    return ("❌ AR超出4%-15%", False)


def classify_strong(premium: float, ar: float) -> tuple:
    """
    Strong板决策树 (备用信号, 容错率极低):
      水下低开<0%   → 淘汰 (强板低开=主力出逃)
      溢价>=6%     → 淘汰
      溢价 0%~6%   → AR 必须 4%~8% → 🥉强更强备用
      AR>8%        → 淘汰 (爆量诱多陷阱)
    """
    if premium < 0:
        return ("❌ 强板水下=主力出逃", False)
    if premium >= 0.06:
        return ("❌ 强板极端高开淘汰", False)
    if 0.04 <= ar < 0.08:
        return ("🥉 强更强备用信号", True)
    if ar >= 0.08:
        return ("❌ 强板爆量诱多陷阱", False)
    return ("❌ AR<4%量能不足", False)


def print_kill_signal(code, name, price, premium, ar, rating, board_type, board_label):
    """打印决杀信号"""
    prem_pct = premium * 100
    ar_pct = ar * 100

    # 根据评级选色
    if "最优" in rating:
        bg = BG_RED
    elif "优质" in rating:
        bg = BG_GREEN
    elif "强更强" in rating:
        bg = f"\033[43m"  # 黄底
    else:
        bg = BG_RED

    print()
    print(f"{bg}{BOLD}{BLINK}")
    print(f"  ╔{'═'*66}╗")
    print(f"  ║  🚨  决杀信号触发！                                            ║")
    print(f"  ╠{'═'*66}╣")
    print(f"  ║  股票: {code} {name:<8} [{board_label}] [{board_type}]          ║")
    print(f"  ║  买入价(09:31): {price:>10.2f} 元                                ║")
    print(f"  ║  溢价率: {prem_pct:>+7.2f}%    爆量比: {ar_pct:>6.2f}%                   ║")
    print(f"  ║  评级: {rating:<30}                    ║")
    if "强更强" in rating:
        print(f"  ║  ⚠️  单笔期望仅+0.50%, 仓位≤10%                                ║")
    print(f"  ╚{'═'*66}╝")
    print(f"{RESET}")
    alert_sound()


def print_reject(code, name, board_type, reason):
    print(f"  {RED}✗{RESET} {code} {name:<8} [{board_type}] → {reason}")


def main():
    print()
    print(f"{CYAN}╔{'═'*68}╗{RESET}")
    print(f"{CYAN}║{BOLD}  🎯 早盘狙击手 V2 — Weak/Strong 双轨决策树                    {RESET}{CYAN}║{RESET}")
    print(f"{CYAN}╚{'═'*68}╝{RESET}")

    cfg = load_config()

    # ─── 读取猎物池 ───
    csv_path = "target_pool.csv"
    if not os.path.exists(csv_path):
        print(f"\n  {RED}[✗] 未找到 {csv_path}{RESET}")
        return

    pool = pd.read_csv(csv_path)
    if pool.empty:
        print(f"\n  {YELLOW}[!] 猎物池为空, 空仓{RESET}")
        return

    weak_n = len(pool[pool["Board_Type"] == "Weak"])
    strong_n = len(pool[pool["Board_Type"] == "Strong"])
    print(f"\n  {GREEN}[✓]{RESET} 猎物池: {len(pool)} 只 "
          f"(Weak={weak_n}, Strong={strong_n})")

    for i, (_, row) in enumerate(pool.iterrows()):
        name = str(row.get("name", ""))[:6]
        bt = row.get("Board_Type", "?")
        bl = row.get("Board_Label", "?")
        lup = row.get("Limit_Up_Price", 0)
        print(f"      {i+1}. {row['gm_symbol']} {name} [{bt}] [{bl}] "
              f"T_close={row['T_close']:.2f} 涨停价={lup:.2f}")

    # ─── 掘金 ───
    try:
        from gm.api import set_token, history
        set_token(cfg["goldminer"]["token"])
        print(f"  {GREEN}[✓]{RESET} 掘金已连接")
    except Exception as e:
        print(f"  {RED}[✗] 掘金失败: {e}{RESET}")
        return

    # ─── 时间监听 ───
    target_time = "09:31:02"
    print(f"\n  {CYAN}⏰ 等待 {target_time}...{RESET}")
    print(f"  {CYAN}   (Ctrl+C 手动触发测试){RESET}")

    try:
        while True:
            now = datetime.now()
            now_str = now.strftime("%H:%M:%S")
            if now_str >= target_time and now_str < "09:35:00":
                print(f"\n  {GREEN}{BOLD}⚡ {now_str} — 触发！{RESET}")
                break
            if now_str >= "09:25:00" and now_str < target_time:
                from datetime import timedelta
                target_dt = now.replace(hour=9, minute=31, second=2, microsecond=0)
                delta = max(0, int((target_dt - now).total_seconds()))
                print(f"  ⏳ {now_str} 埋伏中... (倒计时 {delta}s)", end="\r")
            else:
                print(f"  💤 {now_str} 待命中...", end="\r")
            time.sleep(1)
    except KeyboardInterrupt:
        print(f"\n\n  {YELLOW}[!] 手动触发模拟{RESET}")

    # ─── 逐只扫描 ───
    print(f"\n  {'─' * 70}")
    print(f"  🔍 逐只扫描 ({len(pool)} 只)")
    print(f"  {'─' * 70}")

    signals = []
    today_str = datetime.now().strftime("%Y-%m-%d")

    for _, row in pool.iterrows():
        gm_sym = row["gm_symbol"]
        ts_code = row["ts_code"]
        name = str(row.get("name", ""))[:6]
        t_close = float(row["T_close"])
        t_vol = float(row["T_vol"])
        limit_up = float(row.get("Limit_Up_Price", t_close * 1.095))
        board_type = str(row.get("Board_Type", "Weak"))
        board_label = str(row.get("Board_Label", "主板"))

        try:
            bar_df = history(
                symbol=gm_sym, frequency='60s',
                start_time=f"{today_str} 09:30:00",
                end_time=f"{today_str} 09:31:00",
                df=True
            )

            if bar_df is None or bar_df.empty:
                print_reject(ts_code, name, board_type, "首分钟数据为空")
                continue

            bar = bar_df.iloc[0]
            bar_open = float(bar["open"])
            bar_close = float(bar["close"])
            bar_vol = float(bar["volume"])

            # ── 公共基础风控 ──

            # ① 防一字板
            if bar_open >= limit_up:
                print_reject(ts_code, name, board_type,
                    f"一字板! O={bar_open:.2f} >= 涨停{limit_up:.2f}")
                continue

            # ② 首分钟收红
            if bar_close < bar_open:
                print_reject(ts_code, name, board_type,
                    f"收绿 O={bar_open:.2f} C={bar_close:.2f}")
                continue

            # 计算因子
            premium = (bar_open - t_close) / t_close if t_close > 0 else 0
            ar = bar_vol / t_vol if t_vol > 0 else 0

            # ── 双轨决策树 ──
            if board_type == "Weak":
                rating, passed = classify_weak(premium, ar)
            elif board_type == "Strong":
                rating, passed = classify_strong(premium, ar)
            else:
                rating, passed = ("❌ 未知形态", False)

            if not passed:
                print_reject(ts_code, name, board_type,
                    f"P={premium*100:+.2f}% AR={ar*100:.2f}% → {rating}")
                continue

            # ═══ 通关! ═══
            buy_price = bar_close

            signals.append({
                "ts_code": ts_code,
                "name": name,
                "buy_price": buy_price,
                "premium": premium,
                "ar": ar,
                "rating": rating,
                "board_type": board_type,
                "board_label": board_label,
                "bar_open": bar_open,
                "bar_close": bar_close,
                "bar_vol": bar_vol,
            })

            print_kill_signal(ts_code, name, buy_price, premium, ar,
                              rating, board_type, board_label)
            time.sleep(0.15)

        except Exception as e:
            print_reject(ts_code, name, board_type, f"异常: {str(e)[:50]}")

    # ─── 汇总 ───
    print(f"\n  {'═' * 70}")

    if not signals:
        print(f"  {YELLOW}📊 今日无决杀信号, 空仓等待{RESET}")
    else:
        print(f"  {GREEN}{BOLD}📊 决杀信号: {len(signals)} 只{RESET}")
        print()
        print(f"  {'#':<4} {'代码':<12} {'名称':<8} {'形态':<7} {'板块':<10} "
              f"{'买入价':>8} {'溢价%':>8} {'AR%':>6} {'评级':<18}")
        print(f"  {'─' * 90}")

        for i, s in enumerate(signals):
            if "最优" in s["rating"]:
                color = GREEN
            elif "强更强" in s["rating"]:
                color = MAGENTA
            elif "优质" in s["rating"]:
                color = GREEN
            else:
                color = YELLOW
            print(f"  {i+1:<4} {s['ts_code']:<12} {s['name']:<8} "
                  f"{s['board_type']:<7} {s['board_label']:<10} "
                  f"{s['buy_price']:>8.2f} {s['premium']*100:>+7.2f}% "
                  f"{s['ar']*100:>5.2f}% {color}{s['rating']}{RESET}")

        sig_df = pd.DataFrame(signals)
        sig_file = f"signal_{datetime.now().strftime('%Y%m%d')}.csv"
        sig_df.to_csv(sig_file, index=False, encoding="utf-8-sig")
        print(f"\n  💾 已保存: {sig_file}")

    print(f"\n  {'═' * 70}")

    if signals:
        print(f"\n  {BOLD}📋 操作指南:{RESET}")
        for s in signals:
            if "最优" in s["rating"] or "优质" in s["rating"]:
                print(f"  • {s['ts_code']} [{s['rating']}] → "
                      f"仓位15-20%, 明日T+2收盘卖出")
            elif "谨慎" in s["rating"]:
                print(f"  • {s['ts_code']} [{s['rating']}] → "
                      f"仓位≤10%, 明日T+2收盘卖出")
            elif "强更强" in s["rating"]:
                print(f"  • {s['ts_code']} [{s['rating']}] → "
                      f"仓位≤10%, 期望+0.50%, T+2收盘卖出")
        print(f"  • 止损线: 浮亏 -7% 立即止损")
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n  {YELLOW}用户退出{RESET}")
    except Exception as e:
        print(f"\n  {RED}[FATAL] {e}{RESET}")
        import traceback
        traceback.print_exc()
