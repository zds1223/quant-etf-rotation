"""
黄金子集随机选股 — 逐日收益跟踪对账单
======================================
从已保存的 golden_subset_full.csv 中随机抽取样本,
展示买入后 T+2 ~ T+5 每日的持仓盈亏变化。
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import pandas as pd
import numpy as np

df = pd.read_csv("data/golden_subset_full.csv")
print(f"黄金子集总样本: {len(df)}")

# 按 Premium 分组统计
def prem_bucket(p):
    if p < 0: return "A.水下低开"
    elif p < 0.03: return "B.温和高开"
    elif p < 0.06: return "C.强势高开"
    else: return "D.极端高开"

df["Prem_Bucket"] = df["Premium"].apply(prem_bucket)

# 随机抽取15只 (按Premium分层抽样)
np.random.seed(2026)
samples = []
for bucket in ["A.水下低开", "B.温和高开"]:
    sub = df[df["Prem_Bucket"] == bucket]
    n = min(8, len(sub))
    samples.append(sub.sample(n=n, random_state=2026))

# 强势高开也抽几只对比
sub_c = df[df["Prem_Bucket"] == "C.强势高开"]
if len(sub_c) > 0:
    samples.append(sub_c.sample(n=min(4, len(sub_c)), random_state=2026))

all_samples = pd.concat(samples).sort_values("T1_date")

print(f"抽取样本: {len(all_samples)} 只")
print()

# ═══════════════════════════════════════════════════════════════
# 输出逐日对账单
# ═══════════════════════════════════════════════════════════════
print("=" * 120)
print("  【黄金子集随机选股 — 逐日收益跟踪】")
print("  条件: Small_Cap + Weak + 防一字板 + 首分钟收红 + AR(4%-15%)")
print("  买入 = T+1日09:31首分钟close")
print("=" * 120)

print(f"\n  {'#':<3} {'T+1日期':<10} {'代码':<12} {'名称':<8} {'Premium':<10} "
      f"{'买入价':>8} {'T+2':>8} {'T+3':>8} {'T+4':>8} {'T+5':>8} "
      f"{'Y2%':>8} {'Y3%':>8} {'Y4%':>8} {'Y5%':>8} {'AR%':>6} {'信号':<12}")
print(f"  {'─' * 117}")

total_y2, total_y3, total_y4, total_y5 = [], [], [], []
win_count = 0

for i, (_, row) in enumerate(all_samples.iterrows()):
    name = str(row.get("name", ""))[:6]
    prem_pct = row["Premium"] * 100
    y2 = row["Y2"] * 100; y3 = row["Y3"] * 100
    y4 = row["Y4"] * 100; y5 = row["Y5"] * 100
    ar_pct = row["AR"] * 100

    total_y2.append(y2); total_y3.append(y3)
    total_y4.append(y4); total_y5.append(y5)
    if y2 > 0.3: win_count += 1

    # 每日标色: 正=+, 负=-
    def fmt_y(v):
        return f"{v:+7.2f}%"

    # 判断信号类型
    bucket = row["Prem_Bucket"]
    if "水下" in bucket:
        signal = "持到T+4"
    elif "温和" in bucket:
        signal = "T+2快出"
    else:
        signal = "谨慎"

    print(f"  {i+1:<3} {str(row['T1_date']):<10} {row['ts_code']:<12} {name:<8} "
          f"{prem_pct:>+6.2f}%    {row['T1_Buy']:>8.2f} "
          f"{row['T2_close']:>8.2f} {row['T3_close']:>8.2f} "
          f"{row['T4_close']:>8.2f} {row['T5_close']:>8.2f} "
          f"{fmt_y(y2)} {fmt_y(y3)} {fmt_y(y4)} {fmt_y(y5)} "
          f"{ar_pct:>5.1f}% {signal:<12}")

print(f"  {'─' * 117}")

# 汇总统计
n = len(all_samples)
avg_y2 = np.mean(total_y2); avg_y3 = np.mean(total_y3)
avg_y4 = np.mean(total_y4); avg_y5 = np.mean(total_y5)

print(f"\n  {'汇总':<3} {'':10} {'':12} {'':8} {'':10} {'':>8} {'':>8} {'':>8} {'':>8} {'':>8} "
      f"{avg_y2:+7.2f}% {avg_y3:+7.2f}% {avg_y4:+7.2f}% {avg_y5:+7.2f}%")
print(f"\n  样本: {n} 只 | T+2 Win(>0.3%): {win_count}/{n} ({win_count/n*100:.1f}%)")

# ═══════════════════════════════════════════════════════════════
# 按操作建议分组对比
# ═══════════════════════════════════════════════════════════════
print(f"\n\n{'=' * 80}")
print("  按操作建议分组对比")
print(f"{'=' * 80}")

for bucket_name, hold_advice, sell_day in [
    ("A.水下低开", "持到T+4", "Y4"),
    ("B.温和高开", "T+2快出", "Y2"),
    ("C.强势高开", "谨慎", "Y2"),
]:
    sub = all_samples[all_samples["Prem_Bucket"] == bucket_name]
    if sub.empty:
        continue

    print(f"\n  {'─' * 70}")
    print(f"  【{bucket_name}】建议: {hold_advice} | 样本={len(sub)}")
    print(f"  {'─' * 70}")

    # 逐日收益曲线
    days = ["Y2", "Y3", "Y4", "Y5"]
    day_labels = ["T+2(次日)", "T+3(第3天)", "T+4(第4天)", "T+5(第5天)"]
    for d, label in zip(days, day_labels):
        vals = sub[d] * 100
        avg = vals.mean()
        win = (vals > 0.3).sum()
        # 简易柱状图
        bar_len = int(abs(avg) / 0.2)
        bar_len = min(bar_len, 30)
        if avg >= 0:
            bar = "+" * bar_len
            marker = " <<< 建议卖出日" if d == sell_day else ""
        else:
            bar = "-" * bar_len
            marker = " !!! 已转亏" if d == sell_day else ""
        print(f"    {label:<14} Avg={avg:+6.2f}% Win={win}/{len(sub)} "
              f"|{'=' * bar_len}>{marker}")

    # 如果按建议操作的实际收益
    if sell_day in sub.columns:
        actual = sub[sell_day] * 100
        print(f"\n    >> 按建议操作: 平均每笔 {actual.mean():+.2f}%, "
              f"胜率 {(actual > 0.3).mean()*100:.0f}%")

# ═══════════════════════════════════════════════════════════════
# 模拟实盘账户
# ═══════════════════════════════════════════════════════════════
print(f"\n\n{'=' * 80}")
print("  模拟实盘账户 (初始资金10万, 每笔20%仓位)")
print(f"{'=' * 80}")

capital = 100000.0
trade_log = []

for _, row in all_samples.iterrows():
    bucket = row["Prem_Bucket"]
    # 按策略决定持仓天数
    if "水下" in bucket:
        yield_rate = row["Y4"]  # 持到T+4
        hold_days = 3
    else:
        yield_rate = row["Y2"]  # T+2 卖出
        hold_days = 1

    position = capital * 0.20  # 20% 仓位
    pnl = position * yield_rate
    capital += pnl

    trade_log.append({
        "date": row["T1_date"],
        "code": row["ts_code"],
        "name": str(row.get("name", ""))[:6],
        "bucket": bucket,
        "hold": hold_days,
        "yield": yield_rate * 100,
        "pnl": pnl,
        "capital": capital,
    })

print(f"\n  {'#':<3} {'买入日':<10} {'代码':<12} {'名称':<8} {'信号':<12} "
      f"{'持仓':>4} {'收益%':>8} {'盈亏':>10} {'总资产':>12}")
print(f"  {'─' * 90}")

for i, t in enumerate(trade_log):
    print(f"  {i+1:<3} {str(t['date']):<10} {t['code']:<12} {t['name']:<8} "
          f"{t['bucket']:<12} {t['hold']:>3}天 {t['yield']:>+7.2f}% "
          f"{t['pnl']:>+10.0f} {t['capital']:>12,.0f}")

final = capital
total_ret = (final - 100000) / 100000 * 100
wins = sum(1 for t in trade_log if t['yield'] > 0.3)
print(f"  {'─' * 90}")
print(f"\n  初始资金: 100,000 | 最终资产: {final:,.0f} | "
      f"总收益: {total_ret:+.2f}%")
print(f"  交易笔数: {len(trade_log)} | 盈利笔数: {wins} | "
      f"胜率: {wins/len(trade_log)*100:.1f}%")
print(f"  平均每笔: {np.mean([t['yield'] for t in trade_log]):+.2f}%")
print()
