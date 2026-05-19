"""深入剖析: <0.5x 的29只股票 T+1 当天到底发生了什么"""
import pandas as pd
import numpy as np
pd.set_option('display.width', 250)
pd.set_option('display.max_colwidth', 10)

df = pd.read_csv(r'd:\pycharm\one-two\data\eda_full_results.csv')
sc = df[df['Cap_Type'] == 'Small_Cap'].copy()
low_vol = sc[sc['AR_Bucket'] == '<0.5x'].copy()

print("=" * 100)
print(" <0.5x 全部29只股票的 T+1 日详细分析")
print("=" * 100)
print()

# 分三类:
# A) Premium >= 9.9% (一字涨停开盘) -> 25只
# B) Premium 3%~9.9% -> 4只
# C) Premium 0~3% -> 0只

print("-" * 100)
print("A类: T+1 涨停价开盘 (Premium >= 9.9%) - 共25只")
print("-" * 100)
a = low_vol[low_vol['Premium'] >= 0.099]
print(a[['ts_code', 'name', 'T_date', 'T1_date', 'Premium', 'Auction_Ratio', 
         'Promoted', 'Board_Type', 'circ_mv']].to_string(index=False))
print(f"\n  这25只全部 T+1 以涨停价开盘，OVR < 0.5x = 全天几乎没有换手")
print(f"  本质: 这是'T日涨停 -> T+1一字涨停'的连板，不是竞价博弈的结果")
print(f"  Promoted 全部 = 1，因为它们 T+1 收盘仍在涨停 (一字涨停当然收盘也封住)")
print()

print("-" * 100)
print("B类: T+1 高开但非涨停 (Premium 3%~9.9%) - 共4只")
print("-" * 100)
b = low_vol[(low_vol['Premium'] >= 0.03) & (low_vol['Premium'] < 0.099)]
print(b[['ts_code', 'name', 'T_date', 'T1_date', 'Premium', 'Auction_Ratio', 
         'Promoted', 'Board_Type', 'circ_mv', 'turnover_rate_f']].to_string(index=False))
print(f"\n  这4只 T+1 高开 3-10%，但OVR < 0.5x 说明全天量不到T日一半")
print(f"  Promoted 也全部 = 1 (4/4)")

print()
print("=" * 100)
print(" 结论: <0.5x 胜率100% 的本质")
print("=" * 100)
print()
print("  29只中有25只 (86%) 是 T+1 一字涨停 (涨停价开盘+收盘)")
print("  这是一个循环论证:")
print("    1. 一字涨停 -> 全天几乎无换手 -> OVR 极小 (<0.5x)")
print("    2. 一字涨停 -> 收盘仍封涨停 -> Promoted = 1")
print("  所以 OVR<0.5x 的100%胜率是一字涨停的必然结果，不是选股能力")
print()
print("  致命问题: 一字板你根本买不进去!")
print("  如果你按这个信号实盘操作:")
print("    - T日收盘后发现目标")  
print("    - T+1想买入 -> 但开盘就一字涨停，挂单也买不到")
print("    - 即使买到也不是竞价策略的功劳")

print()
print("=" * 100)
print(" 0.5-0.8x (N=70, 40%) 的构成分析")
print("=" * 100)
mid_vol = sc[sc['AR_Bucket'] == '0.5-0.8x'].copy()
mid_limit_open = mid_vol[mid_vol['Premium'] >= 0.099]
print(f"  Premium >= 9.9% (近涨停开): {len(mid_limit_open)} / {len(mid_vol)} = {len(mid_limit_open)/len(mid_vol):.1%}")
print(f"  其中 Promoted=1: {int(mid_limit_open['Promoted'].sum())} / {len(mid_limit_open)}")
print()

# 剔除一字板后的胜率
mid_real = mid_vol[mid_vol['Premium'] < 0.099]
wr = mid_real['Promoted'].mean() if len(mid_real) > 0 else 0
print(f"  剔除涨停开盘后: N={len(mid_real)}, Promoted={int(mid_real['Promoted'].sum())}, WinRate={wr:.1%}")
print()

# ALL buckets: 剔除一字板(Premium>=9.9%)后的真实胜率
print("=" * 100)
print(" 剔除 T+1 涨停开盘 (Premium >= 9.9%) 后的真实胜率")
print("=" * 100)
sc_real = sc[sc['Premium'] < 0.099].copy()
print(f"  剔除前: N={len(sc)}, WinRate={sc['Promoted'].mean():.1%}")
print(f"  剔除后: N={len(sc_real)}, WinRate={sc_real['Promoted'].mean():.1%}")
print()

for bt in ['Strong', 'Normal', 'Weak']:
    row_data = []
    for bucket in ['<0.5x', '0.5-0.8x', '0.8-1.2x', '>1.2x']:
        sub = sc_real[(sc_real['Board_Type'] == bt) & (sc_real['AR_Bucket'] == bucket)]
        n = len(sub)
        k = int(sub['Promoted'].sum())
        wr = f"{k/n*100:.0f}%" if n > 0 else "-"
        row_data.append(f"N={n}, {wr}")
    print(f"  {bt:8s} | {row_data[0]:15s} | {row_data[1]:15s} | {row_data[2]:15s} | {row_data[3]:15s}")
