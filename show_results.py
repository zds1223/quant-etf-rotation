"""输出最终结果"""
import pandas as pd

df = pd.read_csv("data/eda_v3_results.csv")
print(f"Total records: {len(df)}")
print(f"Date range: {df['T_date'].min()} ~ {df['T_date'].max()}")
print(f"T1 date range: {df['T1_date'].min()} ~ {df['T1_date'].max()}")
print(f"Unique stocks: {df['ts_code'].nunique()}")
print(f"Unique dates: {df['T_date'].nunique()}")
print(f"Promoted total: {int(df['Promoted'].sum())}/{len(df)} = {df['Promoted'].mean():.1%}")
print(f"Auction_Ratio: median={df['Auction_Ratio'].median():.4f}, mean={df['Auction_Ratio'].mean():.4f}")
print()

p1 = pd.read_csv("output/pivot_small_cap.csv", index_col=0)
p2 = pd.read_csv("output/pivot_large_cap.csv", index_col=0)
print("=== Small Cap (20-100 亿) ===")
print(p1.to_string())
print()
print("=== Large Cap (100-400 亿) ===")
print(p2.to_string())
