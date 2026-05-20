"""
【A股低位首板 1进2 全景竞价多轨决杀】— EDA 主控 V3
==================================================
数据源: Tushare(涨停) + 掘金量化(行情/竞价)
缓存: SQLite 本地数据库
"""

import pandas as pd
import numpy as np
import os
import sys
import time
import yaml

from src.data_fetcher import DataFetcher
from src.tagger import Tagger
from src.tick_analyzer import AuctionAnalyzer
from src.reporter import Reporter


def main():
    print("=" * 70)
    print("  A股低位首板 1进2 全景竞价多轨决杀 — EDA V3")
    print("  数据源: Tushare + 掘金量化 | 缓存: SQLite")
    print("=" * 70)

    # ── 初始化 ──
    fetcher = DataFetcher()
    tagger = Tagger()
    analyzer = AuctionAnalyzer(fetcher)
    reporter = Reporter()

    # ── 交易日历 ──
    calendar = fetcher.get_trade_calendar()
    print(f"\n交易日: {len(calendar)} 天 "
          f"({calendar[0]} ~ {calendar[-1]})")

    # ── 逐日处理 ──
    all_results = []
    total_pool = 0
    total_enriched = 0

    for i, t_date in enumerate(calendar[:-1]):  # 最后一天无 T+1
        t1_date = fetcher.get_next_trade_date(t_date, calendar)
        if t1_date is None:
            continue

        progress = f"[{i+1}/{len(calendar)-1}]"
        print(f"\n{progress} T={t_date} -> T+1={t1_date}")

        # 步骤1: 获取 T 日涨停清单
        limit_df = fetcher.get_limit_list(t_date)
        if limit_df.empty:
            print(f"  涨停清单为空, 跳过")
            continue

        # T-1 涨停 (排除非首板)
        t_prev = None
        try:
            idx = calendar.index(t_date)
            if idx > 0:
                t_prev = calendar[idx - 1]
        except ValueError:
            pass
        prev_limit = fetcher.get_limit_list(t_prev) if t_prev else pd.DataFrame()

        # 步骤2: 过滤首板 + 合并基本面
        basic_df = fetcher.get_daily_basic(t_date)
        pool = fetcher.filter_first_board(limit_df, prev_limit, basic_df)

        if pool.empty:
            print(f"  首板池为空 (涨停{len(limit_df)}只, 过滤后0只)")
            continue

        # 步骤3: 形态打标
        pool = tagger.tag_all(pool)
        total_pool += len(pool)
        print(f"  首板池: {len(pool)} 只 | "
              f"Strong={len(pool[pool['Board_Type']=='Strong'])}, "
              f"Normal={len(pool[pool['Board_Type']=='Normal'])}, "
              f"Weak={len(pool[pool['Board_Type']=='Weak'])}")

        # 步骤4: 掘金竞价因子提取
        enriched = analyzer.extract_auction_factors(pool, t_date, t1_date)
        if enriched.empty:
            print(f"  因子提取失败, 跳过")
            continue

        # 步骤5: T+1 晋级判定
        t1_limit = fetcher.get_limit_list(t1_date)
        enriched = reporter.judge_promotion(enriched, t1_limit)

        total_enriched += len(enriched)
        all_results.append(enriched)

    # ── 汇总 ──
    if not all_results:
        print("\n[ERROR] 无有效数据, 退出")
        return

    all_data = pd.concat(all_results, ignore_index=True)
    print(f"\n{'='*70}")
    print(f"  数据汇总: 首板池 {total_pool} -> 有效因子 {total_enriched}")
    print(f"{'='*70}")

    # 保存原始结果
    os.makedirs("data", exist_ok=True)
    os.makedirs("output", exist_ok=True)
    all_data.to_csv("data/eda_v3_results.csv", index=False, encoding="utf-8-sig")
    print(f"  原始数据已保存: data/eda_v3_results.csv")

    # 步骤6: 分箱 + 报告
    cleaned = reporter.clean_and_bin(all_data)
    if cleaned.empty:
        print("\n[WARN] 清洗后无有效样本 (可能全部被剔除)")
        # 也输出未过滤的统计
        print(f"\n  原始 Premium 分布:")
        print(f"    > 0: {(all_data['Premium'] > 0).sum()}")
        print(f"    >= 9.9%: {(all_data['Premium'] >= 0.099).sum()}")
        ar = all_data["Auction_Ratio"].dropna()
        print(f"    Auction_Ratio 非空: {len(ar)}")
        return

    print(f"  清洗后有效样本: {len(cleaned)}")

    # 透视表输出
    p1, p2 = reporter.print_report(cleaned)

    # 保存透视表
    if p1 is not None:
        p1.to_csv("output/pivot_small_cap.csv")
    if p2 is not None:
        p2.to_csv("output/pivot_large_cap.csv")

    print(f"\n  输出文件: output/pivot_small_cap.csv, output/pivot_large_cap.csv")
    print(f"  完成!")


if __name__ == "__main__":
    main()
