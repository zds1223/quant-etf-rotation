"""
╔══════════════════════════════════════════════════════════════════╗
║        🎯 早盘狙击手 morning_sniper.py — 09:31 右侧确认        ║
║  运行时机: 次日早晨 09:29 启动挂机                              ║
║  功能: 监听09:31, 抓取首分钟bar, 执行交叉决策树, 输出决杀信号    ║
╚══════════════════════════════════════════════════════════════════╝

交叉决策树:
  底线A: 首分钟收红 (close >= open)
  底线B: AR = 4%~15%
  溢价阀门:
    水下(<0%) / 温和(0-3%): AR 4%-8% = 🌟🌟最优 | AR 8%-15% = 🌟优质
    强势(3%-6%): 仅 AR 8%-15% = ⚠️谨慎 | 其余淘汰
    极端(>6%): 无条件淘汰
"""

import os
import sys
import time
import yaml
import pandas as pd
import numpy as np
from datetime import datetime

# ─── 编码兼容 ───
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# ─── ANSI 颜色 (Windows Terminal / PowerShell 7 支持) ───
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
BOLD = "\033[1m"
BLINK = "\033[5m"
RESET = "\033[0m"
BG_RED = "\033[41m"
BG_GREEN = "\033[42m"


def load_config(path="config.yaml"):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def alert_sound():
    """系统提示音"""
    try:
        import winsound
        winsound.Beep(1000, 300)
        winsound.Beep(1200, 300)
        winsound.Beep(1500, 500)
    except Exception:
        print('\a\a\a')


def classify_signal(premium: float, ar: float) -> tuple:
    """
    交叉决策树
    返回: (等级字符串, 是否通过)
    """
    # 极端高开 > 6%: 无条件淘汰
    if premium >= 0.06:
        return ("❌ 极端高开淘汰", False)

    # 强势高开 3%-6%
    if premium >= 0.03:
        if 0.08 <= ar < 0.15:
            return ("⚠️ 谨慎信号", True)
        else:
            return ("❌ 强势高开+AR不达标", False)

    # 水下(<0%) 或 温和(0-3%)
    if 0.04 <= ar < 0.08:
        return ("🌟🌟 最优信号", True)
    elif 0.08 <= ar < 0.15:
        return ("🌟 优质信号", True)
    else:
        return ("❌ AR超出范围", False)


def print_banner():
    print()
    print(f"{CYAN}╔{'═'*68}╗{RESET}")
    print(f"{CYAN}║{BOLD}       🎯 早盘狙击手 — 09:31 右侧确认决杀系统                  {RESET}{CYAN}║{RESET}")
    print(f"{CYAN}║       交叉决策树: Premium × AR 实时裁决                        ║{RESET}")
    print(f"{CYAN}╚{'═'*68}╝{RESET}")


def print_kill_signal(code, name, price, premium, ar, rating):
    """打印极醒目的决杀信号"""
    prem_pct = premium * 100
    ar_pct = ar * 100

    print()
    print(f"{BG_RED}{BOLD}{BLINK}")
    print(f"  ╔{'═'*64}╗")
    print(f"  ║  🚨🚨🚨  决杀信号触发！  🚨🚨🚨                              ║")
    print(f"  ╠{'═'*64}╣")
    print(f"  ║  股票: {code} {name:<10}                                  ║")
    print(f"  ║  买入价(09:31): {price:>10.2f} 元                              ║")
    print(f"  ║  溢价率: {prem_pct:>+7.2f}%                                       ║")
    print(f"  ║  爆量比: {ar_pct:>7.2f}%                                        ║")
    print(f"  ║  评级: {rating}                                       ║")
    print(f"  ╚{'═'*64}╝")
    print(f"{RESET}")

    # 提示音
    alert_sound()


def print_reject(code, name, reason):
    """打印淘汰信息"""
    print(f"  {RED}✗{RESET} {code} {name:<8} → {reason}")


def main():
    print_banner()

    cfg = load_config()

    # ─── 读取猎物池 ───
    csv_path = "target_pool.csv"
    if not os.path.exists(csv_path):
        print(f"\n  {RED}[✗] 未找到 {csv_path}, 请先运行 night_radar.py{RESET}")
        return

    pool = pd.read_csv(csv_path)
    if pool.empty:
        print(f"\n  {YELLOW}[!] 猎物池为空, 今日无目标, 安全退出{RESET}")
        return

    print(f"\n  {GREEN}[✓]{RESET} 加载猎物池: {len(pool)} 只目标")
    for i, (_, row) in enumerate(pool.iterrows()):
        name = str(row.get("name", ""))[:6]
        print(f"      {i+1}. {row['gm_symbol']} ({row['ts_code']}) "
              f"{name} T_close={row['T_close']:.2f}")

    # ─── 初始化掘金 ───
    try:
        from gm.api import set_token, history
        set_token(cfg["goldminer"]["token"])
        print(f"  {GREEN}[✓]{RESET} 掘金终端已连接")
    except Exception as e:
        print(f"  {RED}[✗] 掘金初始化失败: {e}{RESET}")
        return

    # ─── 时间监听循环 ───
    target_time = "09:31:02"
    print(f"\n  {CYAN}⏰ 等待 {target_time} 触发...{RESET}")
    print(f"  {CYAN}   (Ctrl+C 可手动触发测试){RESET}")

    try:
        while True:
            now = datetime.now()
            now_str = now.strftime("%H:%M:%S")

            if now_str >= target_time and now_str < "09:35:00":
                print(f"\n  {GREEN}{BOLD}⚡ {now_str} — 触发！开始抓取首分钟数据...{RESET}")
                break

            # 盘前倒计时
            if now_str >= "09:25:00" and now_str < target_time:
                remaining = ""
                try:
                    from datetime import timedelta
                    target_dt = now.replace(hour=9, minute=31, second=2, microsecond=0)
                    delta = (target_dt - now).total_seconds()
                    if delta > 0:
                        remaining = f" (倒计时 {int(delta)}s)"
                except Exception:
                    pass
                print(f"  ⏳ {now_str} 静默埋伏中...{remaining}", end="\r")
            else:
                print(f"  💤 {now_str} 盘前待命中...", end="\r")

            time.sleep(1)

    except KeyboardInterrupt:
        print(f"\n\n  {YELLOW}[!] 手动触发! 使用当前时间模拟执行{RESET}")

    # ─── 抓取首分钟数据 & 执行决策 ───
    print(f"\n  {'─' * 68}")
    print(f"  🔍 逐只扫描 ({len(pool)} 只)")
    print(f"  {'─' * 68}")

    signals = []
    today_str = datetime.now().strftime("%Y-%m-%d")

    for _, row in pool.iterrows():
        gm_sym = row["gm_symbol"]
        ts_code = row["ts_code"]
        name = str(row.get("name", ""))[:6]
        t_close = float(row["T_close"])
        t_vol = float(row["T_vol"])

        try:
            # 抓取首根1分钟K线
            bar_df = history(
                symbol=gm_sym,
                frequency='60s',
                start_time=f"{today_str} 09:30:00",
                end_time=f"{today_str} 09:31:00",
                df=True
            )

            if bar_df is None or bar_df.empty:
                print_reject(ts_code, name, "首分钟数据为空")
                continue

            bar = bar_df.iloc[0]
            bar_open = float(bar["open"])
            bar_close = float(bar["close"])
            bar_vol = float(bar["volume"])  # 股

            # ─── 硬性风控 ───

            # 条件A: 首分钟收红
            if bar_close < bar_open:
                print_reject(ts_code, name,
                             f"首分钟收绿 O={bar_open:.2f} C={bar_close:.2f}")
                continue

            # 计算因子
            premium = (bar_open - t_close) / t_close if t_close > 0 else 0
            ar = bar_vol / t_vol if t_vol > 0 else 0

            # 条件B: AR 范围
            if ar < 0.04 or ar >= 0.15:
                print_reject(ts_code, name,
                             f"AR={ar*100:.2f}% 超出4%-15%范围")
                continue

            # 一字板检查
            limit_up = t_close * 1.095
            if bar_open >= limit_up:
                print_reject(ts_code, name,
                             f"一字板 O={bar_open:.2f} >= 涨停{limit_up:.2f}")
                continue

            # ─── 交叉决策树 ───
            rating, passed = classify_signal(premium, ar)

            if not passed:
                print_reject(ts_code, name,
                             f"P={premium*100:+.2f}% AR={ar*100:.2f}% → {rating}")
                continue

            # ═══ 通关! ═══
            buy_price = bar_close  # 09:31 close = 实际买入价
            vol_lots = bar_vol / 100  # 转为手

            signals.append({
                "ts_code": ts_code,
                "name": name,
                "buy_price": buy_price,
                "premium": premium,
                "ar": ar,
                "rating": rating,
                "bar_open": bar_open,
                "bar_close": bar_close,
                "bar_vol_lots": vol_lots,
            })

            # 打印决杀信号
            print_kill_signal(ts_code, name, buy_price, premium, ar, rating)

            time.sleep(0.15)  # 防限流

        except Exception as e:
            print_reject(ts_code, name, f"异常: {str(e)[:50]}")
            continue

    # ─── 汇总 ───
    print(f"\n  {'═' * 68}")

    if not signals:
        print(f"  {YELLOW}📊 今日无决杀信号, 空仓等待{RESET}")
    else:
        print(f"  {GREEN}{BOLD}📊 今日决杀信号: {len(signals)} 只{RESET}")
        print()
        print(f"  {'#':<4} {'代码':<12} {'名称':<8} {'买入价':>8} "
              f"{'溢价%':>8} {'AR%':>6} {'评级':<16}")
        print(f"  {'─' * 68}")

        for i, s in enumerate(signals):
            color = GREEN if "最优" in s["rating"] else YELLOW
            print(f"  {i+1:<4} {s['ts_code']:<12} {s['name']:<8} "
                  f"{s['buy_price']:>8.2f} {s['premium']*100:>+7.2f}% "
                  f"{s['ar']*100:>5.2f}% {color}{s['rating']}{RESET}")

        # 保存信号记录
        sig_df = pd.DataFrame(signals)
        sig_file = f"signal_{datetime.now().strftime('%Y%m%d')}.csv"
        sig_df.to_csv(sig_file, index=False, encoding="utf-8-sig")
        print(f"\n  💾 信号已保存: {sig_file}")

    print(f"\n  {'═' * 68}")

    # 操作提醒
    if signals:
        print(f"\n  {BOLD}📋 操作提醒:{RESET}")
        print(f"  • 🌟🌟最优/🌟优质: 以当前价位市价单买入, 仓位 15%-20%")
        print(f"  • ⚠️谨慎: 仓位不超过 10%")
        print(f"  • 卖出: 温和高开→明日T+2收盘卖 | 水下低开→T+2也建议卖")
        print(f"  • 止损: 浮亏超过 -7% 立即止损")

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
