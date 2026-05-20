import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
"""
V3 EDA 深度验证脚本 — 随机抽取5天完整复盘
==========================================
对每天完整复现:
  1. T日涨停清单 → 首板筛选 → 形态打标
  2. T+1掘金首根1分钟bar → 竞价因子计算
  3. T+1晋级判定 → 逐只股票明细
  4. 与最终透视表的映射关系
"""

import pandas as pd
import numpy as np
import random
import sys
import os

sys.path.insert(0, ".")
from src.data_fetcher import DataFetcher
from src.tagger import Tagger
from src.tick_analyzer import AuctionAnalyzer
from src.reporter import Reporter

# 加载已有结果
all_data = pd.read_csv("data/eda_v3_results.csv")
print(f"总样本: {len(all_data)} 条, 日期: {all_data['T_date'].nunique()} 天")

# 初始化
fetcher = DataFetcher()
tagger = Tagger()
analyzer = AuctionAnalyzer(fetcher)
reporter = Reporter()

cal = fetcher.get_trade_calendar()

# 随机抽5天 (固定seed便于复现)
random.seed(42)
avail_dates = sorted(all_data["T_date"].unique())
sample_dates = sorted(random.sample(list(avail_dates), 5))

print(f"\n随机抽取的5天: {sample_dates}")
print("=" * 80)

for t_date in sample_dates:
    t_date_str = str(t_date)
    t1_date = fetcher.get_next_trade_date(t_date_str, cal)
    if not t1_date:
        print(f"\n[SKIP] {t_date_str} 无T+1日")
        continue

    print(f"\n{'='*80}")
    print(f"  【T日 = {t_date_str}】→【T+1日 = {t1_date}】")
    print(f"{'='*80}")

    # ─── 步骤1: 获取T日涨停清单 ───
    limit_df = fetcher.get_limit_list(t_date_str)
    print(f"\n  ① T日涨停清单: 共 {len(limit_df)} 只涨停")
    if not limit_df.empty:
        print(f"     前5只: {limit_df['ts_code'].head(5).tolist()}")
        # 展示一只的详情
        sample_row = limit_df.iloc[0]
        print(f"     示例: {sample_row['ts_code']} {sample_row['name']} "
              f"涨幅={sample_row.get('pct_chg', 'N/A')}% "
              f"首封时间={sample_row.get('first_time', 'N/A')} "
              f"炸板次数={sample_row.get('open_times', 'N/A')}")

    # ─── 步骤2: 过滤首板 ───
    idx = cal.index(t_date_str) if t_date_str in cal else -1
    prev_date = cal[idx - 1] if idx > 0 else None
    prev_limit = fetcher.get_limit_list(prev_date) if prev_date else pd.DataFrame()
    basic_df = fetcher.get_daily_basic(t_date_str)
    pool = fetcher.filter_first_board(limit_df, prev_limit, basic_df)
    pool = tagger.tag_all(pool)

    non_first = len(limit_df) - len(pool) if not limit_df.empty else 0
    print(f"\n  ② 首板过滤: {len(limit_df)} → {len(pool)} 只")
    print(f"     排除: ST/连板/20cm/市值换手不达标 共 {non_first} 只")
    if not pool.empty:
        bt_counts = pool["Board_Type"].value_counts()
        ct_counts = pool["Cap_Type"].value_counts()
        print(f"     形态: {dict(bt_counts)}")
        print(f"     市值: {dict(ct_counts)}")

    # ─── 步骤3: 竞价因子提取 ───
    print(f"\n  ③ 掘金1-Min Bar竞价因子:")
    enriched = analyzer.extract_auction_factors(pool, t_date_str, t1_date)

    if enriched.empty:
        print("     (无有效因子)")
        continue

    # 获取T+1涨停清单
    t1_limit = fetcher.get_limit_list(t1_date)
    enriched = reporter.judge_promotion(enriched, t1_limit)

    promoted = enriched[enriched["Promoted"] == 1]
    failed = enriched[enriched["Promoted"] == 0]
    print(f"\n  ④ T+1晋级: {len(promoted)}/{len(enriched)} "
          f"({len(promoted)/len(enriched)*100:.1f}%)")

    # ─── 逐只展示明细 (最多10只) ───
    print(f"\n  ⑤ 逐只明细 (共{len(enriched)}只, 展示前10只):")
    print(f"     {'代码':<12} {'名称':<8} {'形态':<8} {'市值':<10} "
          f"{'T_close':>8} {'T1_open':>8} {'Premium':>8} "
          f"{'T_vol':>12} {'T1_bar_vol':>12} {'AR%':>8} {'晋级':>4}")
    print(f"     {'-'*110}")

    for _, row in enriched.head(10).iterrows():
        name = str(row.get("name", "?"))[:6]
        circ = row.get("circ_mv", 0)
        if pd.notna(circ) and circ > 0:
            circ_str = f"{circ/10000:.0f}亿"
        else:
            circ_str = "N/A"
        ar_pct = row["Auction_Ratio"] * 100 if pd.notna(row["Auction_Ratio"]) else 0
        prem_pct = row["Premium"] * 100 if pd.notna(row["Premium"]) else 0
        promo = "Y" if row["Promoted"] == 1 else "N"
        print(f"     {row['ts_code']:<12} {name:<8} {row['Board_Type']:<8} "
              f"{circ_str:<10} {row['T_close']:>8.2f} {row['T1_open']:>8.2f} "
              f"{prem_pct:>+7.2f}% {row['T_vol']:>12.0f} "
              f"{row['T1_bar_vol']:>12.0f} {ar_pct:>7.2f}% {promo:>4}")

    # ─── 展示晋级/失败的对比 ───
    if len(promoted) > 0:
        print(f"\n     [Y] 晋级成功的股票:")
        for _, row in promoted.iterrows():
            ar_pct = row["Auction_Ratio"] * 100
            prem_pct = row["Premium"] * 100
            print(f"       {row['ts_code']} {str(row.get('name',''))[:6]} | "
                  f"AR={ar_pct:.2f}% Prem={prem_pct:+.2f}% "
                  f"形态={row['Board_Type']}")

    # ─── 分箱归属 ───
    print(f"\n  ⑥ 分箱归属预览:")
    # 只看符合 reporter 清洗条件的
    valid = enriched[
        (enriched["Premium"] > 0) &
        (enriched["Premium"] < 0.099) &
        (enriched["Auction_Ratio"].notna())
    ].copy()
    if not valid.empty:
        bin_edges = [0, 0.03, 0.06, 0.12, 999]
        bin_labels = ["<3%", "3%-6%", "6%-12%", ">12%"]
        valid["AR_Bucket"] = pd.cut(valid["Auction_Ratio"], bins=bin_edges,
                                     labels=bin_labels, right=False)
        cross = valid.groupby(["Board_Type", "Cap_Type", "AR_Bucket"], observed=False).agg(
            N=("Promoted", "count"),
            Wins=("Promoted", "sum"),
        ).reset_index()
        cross = cross[cross["N"] > 0]
        for _, r in cross.iterrows():
            wr = r["Wins"] / r["N"] * 100 if r["N"] > 0 else 0
            print(f"     {r['Board_Type']:<8} {r['Cap_Type']:<10} {r['AR_Bucket']:<8} "
                  f"N={int(r['N'])}, Wins={int(r['Wins'])}, WR={wr:.0f}%")
    else:
        print(f"     (清洗后无有效样本, 可能全部低开/平开/一字板)")
        # 说明原因
        low_open = (enriched["Premium"] <= 0).sum()
        yizi = (enriched["Premium"] >= 0.099).sum()
        print(f"     原因: 低开/平开={low_open}只, 一字板={yizi}只")


# ─── 整体汇总验证 ───
print(f"\n\n{'='*80}")
print("  整体数据完整性校验")
print(f"{'='*80}")

# 检查Auction_Ratio分布
ar = all_data["Auction_Ratio"].dropna()
print(f"\n  Auction_Ratio 分位数:")
for pct in [5, 10, 25, 50, 75, 90, 95]:
    print(f"    P{pct}: {ar.quantile(pct/100):.4f} ({ar.quantile(pct/100)*100:.2f}%)")

print(f"\n  Premium 分位数:")
prem = all_data["Premium"].dropna()
for pct in [5, 10, 25, 50, 75, 90, 95]:
    print(f"    P{pct}: {prem.quantile(pct/100):+.4f} ({prem.quantile(pct/100)*100:+.2f}%)")

print(f"\n  Board_Type 分布:")
print(f"    {dict(all_data['Board_Type'].value_counts())}")

print(f"\n  Cap_Type 分布:")
print(f"    {dict(all_data['Cap_Type'].value_counts())}")

# 检查清洗前后
before = len(all_data)
after_prem = len(all_data[all_data["Premium"] > 0])
after_yizi = len(all_data[(all_data["Premium"] > 0) & (all_data["Premium"] < 0.099)])
after_ar = len(all_data[(all_data["Premium"] > 0) & (all_data["Premium"] < 0.099) & all_data["Auction_Ratio"].notna()])
print(f"\n  清洗漏斗:")
print(f"    原始: {before}")
print(f"    → 剔除低开/平开 (Premium>0): {after_prem} (损失 {before-after_prem})")
print(f"    → 剔除一字板 (Premium<9.9%): {after_yizi} (损失 {after_prem-after_yizi})")
print(f"    → 剔除无AR: {after_ar} (损失 {after_yizi-after_ar})")
print(f"    最终有效: {after_ar}")

# 最终晋级率
final = all_data[(all_data["Premium"] > 0) & (all_data["Premium"] < 0.099) & all_data["Auction_Ratio"].notna()]
print(f"\n  最终晋级率: {final['Promoted'].sum()}/{len(final)} = {final['Promoted'].mean():.1%}")

print(f"\n  数据库大小: {os.path.getsize('data/eda_cache.db') / 1024 / 1024:.1f} MB")
print("完成!")
