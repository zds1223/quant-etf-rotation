"""
05-19雷达选股 → 05-20实战验证 + 更新05-20备选池
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, ".")

import pandas as pd
import numpy as np
from src.data_fetcher import DataFetcher, ts2gm, gm_date

fetcher = DataFetcher()

# 读取昨天的target_pool
pool = pd.read_csv("target_pool.csv")
print(f"05-19雷达猎物池: {len(pool)} 只")

# ═══════════════════════════════════════════════════════════════
# Part 1: 05-20 实战验证
# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 100)
print("  【05-19选股 → 05-20实战验证】")
print("  买入 = 05-20 09:31 首分钟close | 卖出 = 05-20 收盘价")
print("=" * 100)

t1_date = "20260520"
results = []

for _, row in pool.iterrows():
    ts_code = row["ts_code"]
    gm_sym = row["gm_symbol"]
    name = str(row.get("name", ""))[:6]
    t_close = float(row["T_close"])
    t_vol = float(row["T_vol"])
    limit_up = float(row.get("Limit_Up_Price", t_close * 1.095))

    # 获取05-20首分钟bar
    bar = fetcher.get_gm_first_bar(ts_code, t1_date)
    if not bar:
        results.append({
            "ts_code": ts_code, "name": name,
            "status": "无数据", "rating": "-",
            "T1_Open": None, "T1_Buy": None, "T1_Close_day": None,
            "Premium": None, "AR": None, "Day_Yield": None,
        })
        continue

    bar_open = bar["bar_open"]
    bar_close = bar["bar_close"]  # 09:31 close = 买入价
    bar_vol = bar["bar_vol"]

    # 获取05-20全天收盘价
    daily = fetcher.get_gm_daily(ts_code, t1_date)
    day_close = daily["close"] if daily else None

    premium = (bar_open - t_close) / t_close
    ar = bar_vol / t_vol if t_vol > 0 else 0

    # 决策树判断
    status = ""
    rating = ""

    # 一字板?
    if bar_open >= limit_up:
        status = "一字板剔除"
        rating = "❌"
    # 收绿?
    elif bar_close < bar_open:
        status = "首分钟收绿"
        rating = "❌"
    # AR范围?
    elif ar < 0.04 or ar >= 0.15:
        status = f"AR={ar*100:.1f}%超范围"
        rating = "❌"
    # 极端高开?
    elif premium >= 0.06:
        status = "极端高开淘汰"
        rating = "❌"
    # 强势高开 3-6%
    elif premium >= 0.03:
        if 0.08 <= ar < 0.15:
            status = "通过"
            rating = "⚠️谨慎"
        else:
            status = "强势+AR不匹配"
            rating = "❌"
    # 水下/温和 <3%
    else:
        if 0.04 <= ar < 0.08:
            status = "通过"
            rating = "🌟🌟最优"
        elif 0.08 <= ar < 0.15:
            status = "通过"
            rating = "🌟优质"
        else:
            status = f"AR={ar*100:.1f}%不合格"
            rating = "❌"

    day_yield = None
    if status == "通过" and day_close and bar_close > 0:
        day_yield = (day_close - bar_close) / bar_close

    results.append({
        "ts_code": ts_code, "name": name,
        "T_close": t_close, "T1_Open": bar_open,
        "T1_Buy": bar_close, "T1_Close_day": day_close,
        "Premium": premium, "AR": ar,
        "status": status, "rating": rating,
        "Day_Yield": day_yield,
    })

rdf = pd.DataFrame(results)

# 输出全部21只
print(f"\n  {'#':<3} {'代码':<12} {'名称':<8} {'T收盘':>7} {'T1开盘':>7} "
      f"{'09:31买':>7} {'20日收盘':>8} {'溢价%':>7} {'AR%':>6} "
      f"{'判定':<14} {'评级':<10} {'日收益%':>8}")
print(f"  {'─' * 110}")

pass_count = 0
win_count = 0
yields = []

for i, (_, r) in enumerate(rdf.iterrows()):
    name = str(r["name"])[:6]
    t1o = f"{r['T1_Open']:.2f}" if pd.notna(r.get("T1_Open")) else "-"
    t1b = f"{r['T1_Buy']:.2f}" if pd.notna(r.get("T1_Buy")) else "-"
    t1c = f"{r['T1_Close_day']:.2f}" if pd.notna(r.get("T1_Close_day")) else "-"
    prem = f"{r['Premium']*100:+.2f}%" if pd.notna(r.get("Premium")) else "-"
    ar_s = f"{r['AR']*100:.1f}%" if pd.notna(r.get("AR")) else "-"
    dy = ""
    if r["status"] == "通过" and pd.notna(r.get("Day_Yield")):
        dy_val = r["Day_Yield"] * 100
        dy = f"{dy_val:+.2f}%"
        yields.append(dy_val)
        pass_count += 1
        if dy_val > 0.3:
            win_count += 1
    elif r["status"] == "通过":
        dy = "无收盘"
        pass_count += 1

    print(f"  {i+1:<3} {r['ts_code']:<12} {name:<8} "
          f"{r.get('T_close',''):>7} {t1o:>7} {t1b:>7} {t1c:>8} "
          f"{prem:>7} {ar_s:>6} {r['status']:<14} {r['rating']:<10} {dy:>8}")

print(f"  {'─' * 110}")

# 汇总
reject = len(rdf) - pass_count
print(f"\n  汇总:")
print(f"    总猎物: {len(rdf)} 只")
print(f"    通过决策树: {pass_count} 只")
print(f"    被淘汰: {reject} 只")
if yields:
    print(f"    通过的 {pass_count} 只日内收益:")
    print(f"      胜率(>0.3%): {win_count}/{len(yields)} ({win_count/len(yields)*100:.1f}%)")
    print(f"      平均收益: {np.mean(yields):+.2f}%")
    print(f"      最大盈利: {max(yields):+.2f}%")
    print(f"      最大亏损: {min(yields):+.2f}%")
else:
    print(f"    无通过信号")

print(f"\n  完成!")
