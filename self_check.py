"""自查：Strong板和20cm的数据真相"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
import pandas as pd
import numpy as np

# 加载V4全量数据
df = pd.read_csv("data/eda_v4_results.csv")
print(f"V4全量样本: {len(df)}")

# ═══════════════════════════════════════════════════════════════
# 问题1: Strong板真的全面负期望吗？
# ═══════════════════════════════════════════════════════════════
print("\n" + "=" * 80)
print("  问题1: Strong板是否真的该被排除？")
print("=" * 80)

# 全维度看Strong
strong = df[df["Board_Type"] == "Strong"]
weak = df[df["Board_Type"] == "Weak"]
normal = df[df["Board_Type"] == "Normal"]

for label, sub in [("Strong", strong), ("Normal", normal), ("Weak", weak)]:
    n = len(sub)
    if n == 0: continue
    win = (sub["Win"] == 1).sum()
    avg = sub["Trade_Yield"].mean() * 100
    print(f"\n  {label}: N={n}, Win={win}/{n} ({win/n*100:.1f}%), AvgRet={avg:+.2f}%")

# Strong 按 Cap + AR 细分
print("\n  Strong 细分 (Cap × AR):")
strong["AR_Bucket"] = pd.cut(strong["AR"], bins=[0,0.04,0.08,0.15,999],
                              labels=["<4%","4%-8%","8%-15%",">15%"], right=False)
for cap in ["Small_Cap", "Large_Cap"]:
    for ar in ["<4%","4%-8%","8%-15%",">15%"]:
        sub = strong[(strong["Cap_Type"]==cap) & (strong["AR_Bucket"]==ar)]
        if len(sub) < 5: continue
        avg = sub["Trade_Yield"].mean() * 100
        win = (sub["Win"]==1).mean() * 100
        print(f"    Strong+{cap}+{ar}: N={len(sub)}, Win={win:.1f}%, Ret={avg:+.2f}%")

# 对比: 如果只加"首分钟收红"这个条件，Strong会怎样？
print("\n  加入'首分钟收红'条件后:")
# T1_Buy >= T1_Open 意味着首分钟收红
strong_red = strong[strong["T1_Buy"] >= strong["T1_Open"]]
strong_green = strong[strong["T1_Buy"] < strong["T1_Open"]]
print(f"    Strong+收红: N={len(strong_red)}, "
      f"Win={strong_red['Win'].mean()*100:.1f}%, "
      f"Ret={strong_red['Trade_Yield'].mean()*100:+.2f}%")
print(f"    Strong+收绿: N={len(strong_green)}, "
      f"Win={strong_green['Win'].mean()*100:.1f}%, "
      f"Ret={strong_green['Trade_Yield'].mean()*100:+.2f}%")

# Strong+收红+AR 4%-15%
strong_gold = strong_red[strong_red["AR"].between(0.04, 0.15, inclusive="left")]
if len(strong_gold) > 0:
    print(f"    Strong+收红+AR(4-15%): N={len(strong_gold)}, "
          f"Win={strong_gold['Win'].mean()*100:.1f}%, "
          f"Ret={strong_gold['Trade_Yield'].mean()*100:+.2f}%")
    # 再分Small/Large
    for cap in ["Small_Cap", "Large_Cap"]:
        s = strong_gold[strong_gold["Cap_Type"]==cap]
        if len(s) >= 5:
            print(f"      +{cap}: N={len(s)}, "
                  f"Win={s['Win'].mean()*100:.1f}%, "
                  f"Ret={s['Trade_Yield'].mean()*100:+.2f}%")

# ═══════════════════════════════════════════════════════════════
# 问题2: 20cm（创业板/科创板）去哪了？
# ═══════════════════════════════════════════════════════════════
print("\n\n" + "=" * 80)
print("  问题2: 20cm涨停板(创业板/科创板)的处理")
print("=" * 80)

# 先看原始涨停清单里有没有20cm
# 从数据库直接查
sys.path.insert(0, ".")
from src.db_cache import DbCache
db = DbCache("data/eda_cache.db")

# 抽查一天的原始涨停清单
sample_date = "20260519"
raw = db.get_limit_list(sample_date)
print(f"\n  {sample_date} 原始涨停清单: {len(raw)} 只")

if not raw.empty:
    # 看涨幅分布
    print(f"  涨幅分布:")
    print(f"    pct_chg < 11%:  {len(raw[raw['pct_chg'] < 11])} 只 (10cm板)")
    print(f"    11% <= pct_chg < 21%: {len(raw[raw['pct_chg'].between(11,21)])} 只 (20cm板)")
    print(f"    pct_chg >= 21%: {len(raw[raw['pct_chg'] >= 21])} 只 (30cm板)")
    
    # 看代码前缀
    raw["prefix"] = raw["ts_code"].str[:3]
    print(f"\n  代码前缀分布:")
    for prefix in sorted(raw["prefix"].unique()):
        sub = raw[raw["prefix"] == prefix]
        avg_chg = sub["pct_chg"].mean()
        print(f"    {prefix}xxx: {len(sub)} 只, 平均涨幅={avg_chg:.1f}%")

    # 20cm的都有谁
    cm20 = raw[raw["pct_chg"] >= 15]
    if not cm20.empty:
        print(f"\n  20cm涨停详情 ({len(cm20)} 只):")
        for _, r in cm20.head(10).iterrows():
            print(f"    {r['ts_code']} {r['name']} 涨幅={r['pct_chg']:.1f}%")

# 在V4结果中验证是否有20cm
print(f"\n  V4结果中的涨幅分布:")
# V4没有pct_chg字段，但可以从T_close和T1_Open推算
# 看是否有300/688开头的
df["prefix"] = df["ts_code"].str[:3]
prefix_dist = df.groupby("prefix").agg(
    N=("Trade_Yield", "count"),
    AvgRet=("Trade_Yield", "mean"),
).reset_index()
print(f"  V4样本中的代码前缀:")
for _, r in prefix_dist.iterrows():
    print(f"    {r['prefix']}xxx: {len(df[df['prefix']==r['prefix']])} 只")

# 300开头 = 创业板(20cm), 688开头 = 科创板(20cm)
has_300 = df[df["ts_code"].str.startswith("300")]
has_688 = df[df["ts_code"].str.startswith("688")]
print(f"\n  创业板(300xxx)在V4中: {len(has_300)} 只")
print(f"  科创板(688xxx)在V4中: {len(has_688)} 只")

if len(has_300) == 0 and len(has_688) == 0:
    print(f"\n  >>> 结论: V4中完全没有20cm票! 它们在第②步 pct_chg>=15% 时被排除了。")
    
    # 看看如果不排除20cm会怎样
    print(f"\n  假设纳入20cm(创业板)的情况:")
    print(f"  注意: 需要调整涨停价计算 T_close * 1.195(非1.095)")
    print(f"  注意: 20cm票的首板行为模式可能完全不同于10cm")
    print(f"  建议: 需要单独对20cm做一轮完整EDA,不能简单混入")

# ═══════════════════════════════════════════════════════════════
# 补充: 看看night_radar里20260519的情况
# ═══════════════════════════════════════════════════════════════
print("\n\n" + "=" * 80)
print("  补充: 2026-05-19 涨停清单中20cm被排除的细节")
print("=" * 80)

if not raw.empty:
    excluded_20cm = raw[raw["pct_chg"] >= 15]
    excluded_st = raw[raw["name"].str.contains("ST", case=False, na=False)]
    total_10cm = raw[raw["pct_chg"] < 15]
    non_st = total_10cm[~total_10cm["name"].str.contains("ST", case=False, na=False)]
    
    print(f"\n  {sample_date} 涨停拆解:")
    print(f"    全部涨停: {len(raw)} 只")
    print(f"    - ST股:   {len(excluded_st)} 只 (排除)")
    print(f"    - 20cm+:  {len(excluded_20cm)} 只 (排除, 因pct_chg>=15%)")
    print(f"    - 10cm非ST: {len(non_st)} 只 (进入后续过滤)")
    
    if not excluded_20cm.empty:
        print(f"\n  被排除的20cm前5只:")
        for _, r in excluded_20cm.head(5).iterrows():
            print(f"    {r['ts_code']} {r['name']} +{r['pct_chg']:.1f}%")

db.close()
print("\n完成!")
