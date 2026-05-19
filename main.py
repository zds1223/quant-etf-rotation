"""
main.py — A股低位首板 1进2 全景竞价多轨决杀 (EDA 主入口)
================================================================
执行流程：
  Step 1: 加载交易日历，遍历每个 T 日
  Step 2: 提取涨停板 → 首板确认 → 基础过滤
  Step 3: 双维度打标 (Board_Type + Cap_Type)
  Step 4: 拉取 T+1 Tick → 计算 Premium & Auction_Ratio
  Step 5: T+1 涨停晋级判定 → 分箱 → 透视表输出
"""

import os
import sys
import time
import pandas as pd
import numpy as np
import yaml

from src.data_fetcher import DataFetcher
from src.tagger import Tagger
from src.tick_analyzer import AuctionAnalyzer
from src.reporter import Reporter


def main():
    config_path = "config.yaml"

    print("=" * 70)
    print("  A股低位首板 1进2 全景竞价多轨决杀 — EDA 因子探索")
    print("=" * 70)

    # ── 初始化模块 ──
    fetcher = DataFetcher(config_path)
    tagger = Tagger(config_path)
    auction_analyzer = AuctionAnalyzer(fetcher, config_path)
    reporter = Reporter(config_path)

    # ── Step 1: 交易日历 ──
    trade_days = fetcher.get_trade_calendar()
    # 扩展日历（需要 T+1，所以多取一个月）
    ext_days = fetcher.get_extended_trade_calendar("20240601")

    # 构建 T → T+1 映射
    day_to_next = {}
    for i, d in enumerate(ext_days):
        if i + 1 < len(ext_days):
            day_to_next[d] = ext_days[i + 1]

    # ── 主循环 ──
    all_results = []
    total_days = len(trade_days)

    # 缓存前一天的 limit_list
    prev_limit_cache = {}

    for day_idx, t_date in enumerate(trade_days):
        t1_date = day_to_next.get(t_date)
        if not t1_date:
            print(f"\n[{day_idx+1}/{total_days}] {t_date} => 无 T+1 日，跳过")
            continue

        print(f"\n{'━'*60}")
        print(f"  [{day_idx+1}/{total_days}] 处理 T={t_date} → T+1={t1_date}")
        print(f"{'━'*60}")

        try:
            # ── Step 2: 提取涨停板 ──
            limit_df = fetcher.get_limit_list(t_date)
            if limit_df.empty:
                print(f"  {t_date} 无涨停数据")
                prev_limit_cache[t_date] = pd.DataFrame()
                continue

            # 获取 T-1 涨停（用于剔除连板）
            prev_date = trade_days[day_idx - 1] if day_idx > 0 else None
            if prev_date and prev_date in prev_limit_cache:
                prev_limit = prev_limit_cache[prev_date]
            elif prev_date:
                prev_limit = fetcher.get_limit_list(prev_date)
                prev_limit_cache[prev_date] = prev_limit
            else:
                prev_limit = pd.DataFrame()

            # 缓存当天
            prev_limit_cache[t_date] = limit_df

            # daily_basic
            basic_df = fetcher.get_daily_basic(t_date)

            # 首板确认 + 基础过滤
            pool = fetcher.filter_first_board(limit_df, prev_limit, basic_df)

            if pool.empty:
                print(f"  过滤后无有效首板")
                continue

            print(f"  首板候选: {len(pool)} 只")

            # ── Step 3: 双维度打标 ──
            pool = tagger.tag_all(pool)

            board_dist = pool["Board_Type"].value_counts().to_dict()
            cap_dist = pool["Cap_Type"].value_counts().to_dict()
            print(f"  Board分布: {board_dist}")
            print(f"  Cap分布:   {cap_dist}")

            # ── Step 4: Tick 竞价因子 ──
            daily_t = fetcher.get_daily(t_date)
            enriched = auction_analyzer.extract_auction_factors(
                pool, t_date, t1_date, daily_t
            )

            if enriched.empty:
                print(f"  竞价因子提取后无有效数据")
                continue

            # ── Step 5: T+1 晋级判定 ──
            t1_limit = fetcher.get_limit_list(t1_date)
            enriched = reporter.judge_promotion(enriched, t1_limit)

            # 剔除 Premium<=0 + 分箱
            enriched = reporter.clean_and_bin(enriched)

            if not enriched.empty:
                enriched["T_date"] = t_date
                enriched["T1_date"] = t1_date
                all_results.append(enriched)
                valid = len(enriched)
                promoted = enriched["Promoted"].sum()
                print(f"  [OK] 有效样本: {valid} | 晋级: {int(promoted)}")

        except Exception as e:
            print(f"  [ERROR] {t_date} 处理异常: {e}")
            import traceback
            traceback.print_exc()
            continue

        # 清理过期缓存（只保留最近2天）
        if len(prev_limit_cache) > 3:
            oldest = sorted(prev_limit_cache.keys())[:-3]
            for k in oldest:
                del prev_limit_cache[k]

    # ── 汇总输出 ──
    if all_results:
        final_df = pd.concat(all_results, ignore_index=True)

        # 保存中间数据
        os.makedirs("data", exist_ok=True)
        os.makedirs("output", exist_ok=True)
        final_df.to_csv("data/eda_full_results.csv", index=False, encoding="utf-8-sig")
        print(f"\n[保存] 全量数据已保存至 data/eda_full_results.csv ({len(final_df)} 行)")

        # 终极报告
        p1, p2 = reporter.print_report(final_df)

        # 保存透视表
        if p1 is not None:
            p1.to_csv("output/pivot_small_cap.csv", encoding="utf-8-sig")
        if p2 is not None:
            p2.to_csv("output/pivot_large_cap.csv", encoding="utf-8-sig")
        print("[保存] 透视表已保存至 output/ 目录")
    else:
        print("\n[结果] 全区间无有效数据，请检查过滤条件或 API 连接。")

    print("\n" + "=" * 70)
    print("  EDA 分析完成！")
    print("=" * 70)


if __name__ == "__main__":
    main()
