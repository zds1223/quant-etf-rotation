"""
【A股低位首板 1进2 — 09:31右侧确认战法】— EDA 主控 V4
======================================================
核心逻辑:
  买入 = T+1日09:31首分钟bar close (右侧确认, 无未来函数)
  卖出 = T+2日收盘价
  收益 = (T2_Close - T1_Buy) / T1_Buy
  Win  = 收益 > 0.3% (覆盖手续费)

数据源: Tushare(涨停) + 掘金量化(行情/分钟线/T+2日线)
缓存: SQLite 本地数据库
"""

import pandas as pd
import numpy as np
import os
import yaml

from src.data_fetcher import DataFetcher
from src.tagger import Tagger
from src.tick_analyzer import AuctionAnalyzer
from src.reporter import Reporter


def main():
    print("=" * 75)
    print("  A股低位首板 1进2 — 09:31右侧确认 T+2收盘结算 — EDA V4")
    print("  买入=T+1首分钟close | 卖出=T+2收盘 | Win>0.3%")
    print("=" * 75)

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

    # 最后2天无法算 T+2, 所以用 calendar[:-2]
    for i, t_date in enumerate(calendar[:-2]):
        t1_date = fetcher.get_next_trade_date(t_date, calendar)
        if t1_date is None:
            continue

        progress = f"[{i+1}/{len(calendar)-2}]"
        print(f"\n{progress} T={t_date} -> T+1={t1_date}")

        # 步骤1: T 日涨停清单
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
            print(f"  首板池为空")
            continue

        # 步骤3: 形态打标
        pool = tagger.tag_all(pool)
        total_pool += len(pool)
        bt = pool["Board_Type"].value_counts()
        print(f"  首板池: {len(pool)} 只 | "
              f"S={bt.get('Strong',0)}, N={bt.get('Normal',0)}, "
              f"W={bt.get('Weak',0)}")

        # 步骤4: V4 因子提取 (含一字板过滤 + T+2结算)
        enriched = analyzer.extract_factors_v4(pool, t_date, t1_date)
        if enriched.empty:
            print(f"  因子提取后为空")
            continue

        total_enriched += len(enriched)
        all_results.append(enriched)

    # ── 汇总 ──
    if not all_results:
        print("\n[ERROR] 无有效数据, 退出")
        return

    all_data = pd.concat(all_results, ignore_index=True)
    print(f"\n{'='*75}")
    print(f"  数据汇总: 首板池 {total_pool} -> V4有效 {total_enriched}")
    print(f"{'='*75}")

    # 保存原始结果
    os.makedirs("data", exist_ok=True)
    os.makedirs("output", exist_ok=True)
    all_data.to_csv("data/eda_v4_results.csv", index=False, encoding="utf-8-sig")
    print(f"  原始数据已保存: data/eda_v4_results.csv")

    # 步骤5: 清洗 + 分箱
    cleaned = reporter.clean_and_bin(all_data)
    if cleaned.empty:
        print("\n[WARN] 清洗后无有效样本")
        return

    # 步骤6: V4 期望值矩阵 + 对账单
    p1, p2 = reporter.print_report(cleaned)

    # 保存
    if p1 is not None:
        p1.to_csv("output/pivot_v4_small_cap.csv")
    if p2 is not None:
        p2.to_csv("output/pivot_v4_large_cap.csv")
    cleaned.to_csv("data/eda_v4_cleaned.csv", index=False, encoding="utf-8-sig")

    print(f"\n  输出文件:")
    print(f"    data/eda_v4_results.csv  (全量原始)")
    print(f"    data/eda_v4_cleaned.csv  (清洗后)")
    print(f"    output/pivot_v4_*.csv    (透视表)")
    print(f"  完成!")


if __name__ == "__main__":
    main()
