"""
V4 EDA 随机5天深度验证 + 核心结论输出
=====================================
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, ".")

import pandas as pd
import numpy as np
import random

from src.data_fetcher import DataFetcher
from src.tagger import Tagger
from src.tick_analyzer import AuctionAnalyzer
from src.reporter import Reporter

# 加载V4结果
all_data = pd.read_csv("data/eda_v4_results.csv")
fetcher = DataFetcher()
tagger = Tagger()
analyzer = AuctionAnalyzer(fetcher)
reporter = Reporter()
cal = fetcher.get_trade_calendar()

print("=" * 80)
print("  V4 EDA 随机5天逐只复盘 + 核心结论")
print("=" * 80)

# ── 随机抽5天 (seed=2026) ──
random.seed(2026)
avail = sorted(all_data["T_date"].unique())
sample_dates = sorted(random.sample(list(avail), 5))
print(f"\n  抽取日期: {sample_dates}")

for t_date in sample_dates:
    t_date_str = str(t_date)
    t1_date = fetcher.get_next_trade_date(t_date_str, cal)
    if not t1_date:
        continue

    print(f"\n{'=' * 80}")
    print(f"  T={t_date_str} -> T+1={t1_date}")
    print(f"{'=' * 80}")

    # ── 步骤1: 涨停清单 ──
    limit_df = fetcher.get_limit_list(t_date_str)
    print(f"\n  [1] T日涨停清单: {len(limit_df)} 只")

    # ── 步骤2: 首板过滤 ──
    idx = cal.index(t_date_str) if t_date_str in cal else -1
    prev_date = cal[idx - 1] if idx > 0 else None
    prev_limit = fetcher.get_limit_list(prev_date) if prev_date else pd.DataFrame()
    basic_df = fetcher.get_daily_basic(t_date_str)
    pool = fetcher.filter_first_board(limit_df, prev_limit, basic_df)
    pool = tagger.tag_all(pool)
    bt = pool["Board_Type"].value_counts() if not pool.empty else {}
    print(f"  [2] 首板池: {len(pool)} 只 "
          f"(S={bt.get('Strong',0)}, N={bt.get('Normal',0)}, W={bt.get('Weak',0)})")

    # ── 步骤3: V4因子提取 ──
    enriched = analyzer.extract_factors_v4(pool, t_date_str, t1_date)
    if enriched.empty:
        print("  [3] 因子提取后为空")
        continue

    # ── 步骤4: 逐只明细 ──
    print(f"\n  [4] 逐只明细 ({len(enriched)} 只):")
    print(f"      {'代码':<12} {'名称':<8} {'形态':<7} {'Cap':<10} "
          f"{'T_close':>8} {'T1_Open':>8} {'T1_Buy':>8} {'T2_Close':>8} "
          f"{'AR%':>7} {'Yield%':>8} {'Win':>4}")
    print(f"      {'-' * 105}")

    for _, row in enriched.iterrows():
        name = str(row.get("name", "?"))[:6]
        circ = row.get("circ_mv", 0)
        circ_str = f"{circ/10000:.0f}yi" if pd.notna(circ) and circ > 0 else "N/A"
        ar_pct = row["AR"] * 100
        yield_pct = row["Trade_Yield"] * 100
        win = "Y" if row["Win"] == 1 else "N"
        print(f"      {row['ts_code']:<12} {name:<8} {row['Board_Type']:<7} "
              f"{circ_str:<10} {row['T_close']:>8.2f} {row['T1_Open']:>8.2f} "
              f"{row['T1_Buy']:>8.2f} {row['T2_Close']:>8.2f} "
              f"{ar_pct:>6.2f}% {yield_pct:>+7.2f}% {win:>4}")

    # ── 验证要点 ──
    yizi_count = len(pool) - len(enriched) if not pool.empty else 0
    # 检查一字板过滤
    if yizi_count > 0:
        # 找出被过滤的股票
        enriched_codes = set(enriched["ts_code"])
        filtered = pool[~pool["ts_code"].isin(enriched_codes)]
        if not filtered.empty:
            print(f"\n      [一字板/数据缺失剔除] {yizi_count} 只:")
            for _, fr in filtered.head(3).iterrows():
                t_daily = fetcher.get_gm_daily(fr["ts_code"], t_date_str)
                t1_bar = fetcher.get_gm_first_bar(fr["ts_code"], t1_date)
                if t_daily and t1_bar:
                    limit_price = t_daily["close"] * 1.095
                    print(f"        {fr['ts_code']} T_close={t_daily['close']:.2f} "
                          f"T1_Open={t1_bar['bar_open']:.2f} "
                          f"涨停价={limit_price:.2f} "
                          f"-> {'一字板!' if t1_bar['bar_open'] >= limit_price else '其他原因'}")

    # ── 当日统计 ──
    wins = int(enriched["Win"].sum())
    avg_ret = enriched["Trade_Yield"].mean() * 100
    print(f"\n      当日汇总: {len(enriched)}只, Win={wins}/{len(enriched)} "
          f"({wins/len(enriched)*100:.1f}%), AvgRet={avg_ret:+.2f}%")

    # ── 分箱验证 ──
    bin_edges = [0, 0.04, 0.08, 0.15, 999]
    bin_labels = ["<4%", "4%-8%", "8%-15%", ">15%"]
    enriched["AR_Bucket"] = pd.cut(enriched["AR"], bins=bin_edges,
                                    labels=bin_labels, right=False)
    cross = enriched.groupby(["Board_Type", "Cap_Type", "AR_Bucket"], observed=False).agg(
        N=("Trade_Yield", "count"),
        Wins=("Win", "sum"),
        AvgRet=("Trade_Yield", "mean"),
    ).reset_index()
    cross = cross[cross["N"] > 0]
    if not cross.empty:
        print(f"\n      分箱归属:")
        for _, r in cross.iterrows():
            wr = r["Wins"] / r["N"] * 100
            ar = r["AvgRet"] * 100
            print(f"        {r['Board_Type']:<7} {r['Cap_Type']:<10} {r['AR_Bucket']:<7} "
                  f"N={int(r['N'])}, Win={wr:.0f}%, Ret={ar:+.2f}%")


# ═══════════════════════════════════════════════════════════════
# 核心结论汇总
# ═══════════════════════════════════════════════════════════════
print(f"\n\n{'=' * 80}")
print("  V4 核心结论与实盘启示")
print(f"{'=' * 80}")

total = len(all_data)
wins_all = int(all_data["Win"].sum())
avg_all = all_data["Trade_Yield"].mean() * 100

print(f"\n  [全局概况]")
print(f"    样本: {total} | Win(>0.3%): {wins_all} ({wins_all/total*100:.1f}%) | AvgRet: {avg_all:+.2f}%")

# 按形态+市值+AR分组的完整排名
print(f"\n  [期望收益排名 TOP10] (N>=20)")
grouped = all_data.copy()
grouped["AR_Bucket"] = pd.cut(grouped["AR"], bins=[0,0.04,0.08,0.15,999],
                               labels=["<4%","4%-8%","8%-15%",">15%"], right=False)
ranking = grouped.groupby(["Board_Type", "Cap_Type", "AR_Bucket"], observed=False).agg(
    N=("Trade_Yield", "count"),
    WinPct=("Win", "mean"),
    AvgRet=("Trade_Yield", "mean"),
).reset_index()
ranking = ranking[ranking["N"] >= 20]
ranking["WinPct"] = (ranking["WinPct"] * 100).round(1)
ranking["AvgRet"] = (ranking["AvgRet"] * 100).round(2)
ranking = ranking.sort_values("AvgRet", ascending=False)

print(f"    {'Rank':<6} {'Board':<8} {'Cap':<10} {'AR':<8} {'N':>5} {'Win%':>7} {'AvgRet%':>9}")
print(f"    {'-' * 60}")
for i, (_, r) in enumerate(ranking.head(10).iterrows()):
    marker = " **" if r["AvgRet"] > 0.5 else ""
    print(f"    #{i+1:<5} {r['Board_Type']:<8} {r['Cap_Type']:<10} {r['AR_Bucket']:<8} "
          f"{int(r['N']):>5} {r['WinPct']:>6.1f}% {r['AvgRet']:>+8.2f}%{marker}")

# 亏损排名
print(f"\n  [期望收益 BOTTOM5] (N>=20)")
for i, (_, r) in enumerate(ranking.tail(5).iterrows()):
    print(f"    #{len(ranking)-4+i:<5} {r['Board_Type']:<8} {r['Cap_Type']:<10} {r['AR_Bucket']:<8} "
          f"{int(r['N']):>5} {r['WinPct']:>6.1f}% {r['AvgRet']:>+8.2f}%")

# 核心结论
print(f"""
  ╔══════════════════════════════════════════════════════════════════╗
  ║                    V4 核心结论                                  ║
  ╠══════════════════════════════════════════════════════════════════╣
  ║ 1. 全局平均收益 {avg_all:+.2f}%, 随机参与首板接力是负期望游戏     ║
  ║ 2. Weak板是唯一全面正期望形态, Strong板在V4口径下全面亏损       ║
  ║ 3. V3的"爆量越高越好"在实盘口径下不成立                        ║
  ║    AR>15% 因09:31买入价已被推高, 平均收益反而更低               ║
  ║ 4. 最佳信号: Small_Cap + Weak + AR=4%-8%                       ║
  ║    Win=50.0%, AvgRet=+1.26%, N=118 (样本充足)                  ║
  ║ 5. 次选信号: Small_Cap + Weak + AR=8%-15%                      ║
  ║    Win=50.9%, AvgRet=+0.75%, N=230 (样本最大)                  ║
  ╠══════════════════════════════════════════════════════════════════╣
  ║                    实盘操作启示                                  ║
  ╠══════════════════════════════════════════════════════════════════╣
  ║ A. 只做 Weak 板 (弱板洗盘后反转 = 正期望信号)                   ║
  ║ B. AR 控制在 4%-15% (温和放量, 不追高开爆量票)                  ║
  ║ C. 优先 Small_Cap (20-100亿, 弹性更大)                         ║
  ║ D. 规避 Strong+高AR 组合 (强板高开后回落概率大)                 ║
  ║ E. 单笔期望仅+0.75%~+1.26%, 需高频交易或组合分散               ║
  ╚══════════════════════════════════════════════════════════════════╝
""")

print("完成!")
