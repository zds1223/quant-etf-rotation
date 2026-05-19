"""分析高胜率格子的详细构成和过拟合风险"""
import pandas as pd
import numpy as np
pd.set_option('display.width', 200)

df = pd.read_csv(r'd:\pycharm\one-two\data\eda_full_results.csv')
sc = df[df['Cap_Type'] == 'Small_Cap'].copy()

# ============================================================
# 1. <0.5x 的 Premium 分析
# ============================================================
low_vol = sc[sc['AR_Bucket'] == '<0.5x']
promoted_count = int(low_vol['Promoted'].sum())
total_count = len(low_vol)
print("=" * 80)
print(f"<0.5x bucket: Total={total_count}, Promoted={promoted_count}")
print(f"Premium range: [{low_vol['Premium'].min():.4f}, {low_vol['Premium'].max():.4f}]")
print(f"Premium mean: {low_vol['Premium'].mean():.4f}")
print(f"OVR range: [{low_vol['Auction_Ratio'].min():.4f}, {low_vol['Auction_Ratio'].max():.4f}]")
print()

# 2. Premium >= 9.9% = T+1 一字/接近涨停开盘
hit_limit = low_vol[low_vol['Premium'] >= 0.099]
print(f"Premium >= 9.9% (T+1 涨停价开盘): {len(hit_limit)} / {total_count} = {len(hit_limit)/total_count:.1%}")
print()

# 3. 时间分布
print("=" * 80)
print("Time distribution of <0.5x samples:")
t_dates = low_vol['T_date'].astype(str)
months = t_dates.str[:6]
print(months.value_counts().sort_index().to_string())
print()

# 4. 0.5-0.8x bucket
mid_vol = sc[sc['AR_Bucket'] == '0.5-0.8x']
print("=" * 80)
print(f"0.5-0.8x bucket: Total={len(mid_vol)}, Promoted={int(mid_vol['Promoted'].sum())}, WinRate={mid_vol['Promoted'].mean():.1%}")
print(f"Premium >= 9.9%: {(mid_vol['Premium'] >= 0.099).sum()} / {len(mid_vol)}")
print()

# 5. Contrast with >1.2x
high_vol = sc[sc['AR_Bucket'] == '>1.2x']
print("=" * 80)
print(f">1.2x bucket: Total={len(high_vol)}, Promoted={int(high_vol['Promoted'].sum())}, WinRate={high_vol['Promoted'].mean():.1%}")
print(f"Premium >= 9.9%: {(high_vol['Premium'] >= 0.099).sum()} / {len(high_vol)} = {(high_vol['Premium'] >= 0.099).mean():.1%}")
print()

# 6. KEY: What % of <0.5x are next-day limit-up opens?
print("=" * 80)
print("CRITICAL FINDING: OVR < 0.5x = next day volume collapsed")
print("Most likely scenarios:")
print("  a) T+1 opened at limit-up (yizi ban) -> almost no trading -> vol tiny")
print("  b) T+1 opened high but got stuck at limit-up most of day")
print()
print("Check: T+1 close vs T+1 open for <0.5x samples:")
if 'T1_open' in low_vol.columns:
    # Need T1_close from daily data but we don't have it in CSV
    # But Premium >= 9.9% means open at limit-up, and Promoted=1 means close at limit-up
    print(f"  Premium >= 9.5%: {(low_vol['Premium'] >= 0.095).sum()}/{total_count} = {(low_vol['Premium'] >= 0.095).mean():.1%}")
    print(f"  Premium 3-9.5%: {((low_vol['Premium'] >= 0.03) & (low_vol['Premium'] < 0.095)).sum()}/{total_count}")
    print(f"  Premium 0-3%: {((low_vol['Premium'] > 0) & (low_vol['Premium'] < 0.03)).sum()}/{total_count}")

# 7. Binomial test: is 29/29 = 100% significantly different from base rate?
from scipy import stats
base_rate = sc['Promoted'].mean()
print()
print("=" * 80)
print("STATISTICAL TESTS")
print(f"Overall Small_Cap win rate: {base_rate:.4f} ({base_rate:.1%})")
print()

for label, subset in [('<0.5x', low_vol), ('0.5-0.8x', mid_vol)]:
    n = len(subset)
    k = int(subset['Promoted'].sum())
    # Binomial test: P(X >= k | n, p=base_rate)
    p_value = 1 - stats.binom.cdf(k - 1, n, base_rate)
    print(f"  [{label}] N={n}, K={k}, WinRate={k/n:.1%}")
    print(f"    H0: true rate = {base_rate:.1%} (overall)")
    print(f"    P(X >= {k} | N={n}, p={base_rate:.4f}) = {p_value:.6f}")
    if p_value < 0.001:
        print(f"    => p < 0.001 *** Highly significant")
    elif p_value < 0.01:
        print(f"    => p < 0.01 ** Significant")
    elif p_value < 0.05:
        print(f"    => p < 0.05 * Marginally significant")
    else:
        print(f"    => p >= 0.05, NOT significant")
    print()
