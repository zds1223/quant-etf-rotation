"""
竞价因子模块 (AuctionAnalyzer) — V3: 掘金量化 1-Min Bar 方案
===============================================================
使用掘金 GoldMiner 的 history(freq='60s') 获取 T+1 首根分钟bar:
  - bar_open → T+1 开盘价 (含竞价开盘)
  - bar_vol  → 首分钟成交量 (含竞价撮合量, 单位=股)

T日成交量也用掘金日线, 确保 vol 单位一致 (股), Auction_Ratio 无量纲问题。

因子定义:
  Premium = (T1_open - T_close) / T_close
  Auction_Ratio = T1_first_bar_vol / T_daily_vol
"""

import numpy as np
import pandas as pd
import yaml


class AuctionAnalyzer:
    """掘金 1-Min Bar 竞价因子提取器"""

    def __init__(self, data_fetcher, config_path="config.yaml"):
        self.fetcher = data_fetcher

    def extract_auction_factors(self, pool_df, t_date, t1_date):
        """
        对备选池中每只股票提取竞价因子

        Args:
            pool_df: 已打标的备选池 (含 ts_code, Board_Type, Cap_Type)
            t_date: T 日 (YYYYMMDD)
            t1_date: T+1 日 (YYYYMMDD)

        Returns:
            增强 DataFrame, 新增列:
              T_close, T_vol, T1_open, T1_bar_vol,
              Premium, Auction_Ratio
        """
        if pool_df.empty:
            return pool_df

        results = []
        total = len(pool_df)
        ok_count = 0
        skip_no_t = 0
        skip_no_t1 = 0

        for i, (idx, row) in enumerate(pool_df.iterrows()):
            ts_code = row["ts_code"]

            # ── T日 掘金日线 (close + vol) ──
            t_daily = self.fetcher.get_gm_daily(ts_code, t_date)
            if t_daily is None or t_daily["close"] == 0 or t_daily["volume"] == 0:
                skip_no_t += 1
                continue

            t_close = t_daily["close"]
            t_vol = t_daily["volume"]  # 单位: 股

            # ── T+1 掘金首根1分钟bar (open + vol) ──
            t1_bar = self.fetcher.get_gm_first_bar(ts_code, t1_date)
            if t1_bar is None or t1_bar["bar_open"] == 0:
                skip_no_t1 += 1
                continue

            t1_open = t1_bar["bar_open"]
            t1_bar_vol = t1_bar["bar_vol"]  # 单位: 股 (与T日vol一致)

            # ── 计算因子 ──
            premium = (t1_open - t_close) / t_close

            if t1_bar_vol > 0 and t_vol > 0:
                auction_ratio = t1_bar_vol / t_vol
            else:
                auction_ratio = np.nan

            r = row.copy()
            r["T_close"] = t_close
            r["T_vol"] = t_vol
            r["T1_open"] = t1_open
            r["T1_bar_vol"] = t1_bar_vol
            r["Premium"] = premium
            r["Auction_Ratio"] = auction_ratio
            r["T_date"] = t_date
            r["T1_date"] = t1_date
            results.append(r)
            ok_count += 1

        if not results:
            return pd.DataFrame()

        result_df = pd.DataFrame(results)

        # ── 日志 ──
        print(f"    因子: {ok_count}/{total} | "
              f"skip(无T日={skip_no_t}, 无T1bar={skip_no_t1})")
        if ok_count > 0:
            prem = result_df["Premium"].dropna()
            ar = result_df["Auction_Ratio"].dropna()
            if not prem.empty:
                print(f"    Premium: [{prem.min():+.2%}, {prem.max():+.2%}]")
            if not ar.empty:
                print(f"    Auction_Ratio: [{ar.min():.4f}, {ar.max():.4f}] "
                      f"median={ar.median():.4f}")

        return result_df
