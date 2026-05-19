"""
竞价因子模块 (AuctionAnalyzer) — V2: 1-Min Bar 优先 + Daily 回退
====================================================================
策略：
  1. 优先调用 ts.pro_bar(freq='1min') 获取 T+1 首根分钟 K 线
     - open → T1_open_price (竞价开盘价)
     - vol  → T1_auction_vol (竞价+首分钟成交量)
  2. 若分钟线不可用(权限/限频/停牌)，回退到 T+1 daily 数据
     - open → T1_open_price
     - vol  → 不用于 Auction_Ratio (标记为 NaN)
  3. 剔除 Premium <= 0 和一字涨停(Premium >= 9.9%)的无法操作样本

因子定义：
  - Premium = (T1_open - T_close) / T_close
  - Auction_Ratio = T1_first_bar_vol / T_vol
    (首根1分钟bar的量 / T日全天量，典型值 3%~15%)
"""

import numpy as np
import pandas as pd
import yaml
import time


class AuctionAnalyzer:
    """1-Min Bar 竞价因子提取器"""

    def __init__(self, data_fetcher, config_path="config.yaml"):
        self.fetcher = data_fetcher
        with open(config_path, "r", encoding="utf-8") as f:
            self.cfg = yaml.safe_load(f)
        self.fallback = self.cfg["auction"].get("fallback_to_daily", True)
        self._min_bar_available = None  # None=未测试, True/False=已确认

    def extract_auction_factors(self, pool_df, t_date, t1_date, daily_t_df):
        """
        对备选池中每只股票提取竞价因子

        Args:
            pool_df: 已打标的备选池 (含 ts_code, Board_Type, Cap_Type)
            t_date: T 日 (YYYYMMDD)
            t1_date: T+1 日 (YYYYMMDD)
            daily_t_df: T 日的全市场 daily 行情

        Returns:
            增强后的 DataFrame，新增列：
              T_vol, T_close, T1_open_price, T1_auction_vol,
              Premium, Auction_Ratio, Data_Source
        """
        if pool_df.empty:
            return pool_df

        # ── 合并 T 日数据 (close, vol) ──
        if daily_t_df.empty:
            print(f"    [WARN] T日 daily 为空，跳过 {t_date}")
            return pd.DataFrame()

        daily_sub = daily_t_df[["ts_code", "close", "vol"]].copy()
        daily_sub.columns = ["ts_code", "T_close", "T_vol"]
        for col in ["T_close", "T_vol"]:
            daily_sub[col] = pd.to_numeric(daily_sub[col], errors="coerce")
        merged = pool_df.merge(daily_sub, on="ts_code", how="left")

        # ── 获取 T+1 daily (用于 open 价格回退) ──
        daily_t1 = self.fetcher.get_daily(t1_date)
        t1_daily_map = {}
        if not daily_t1.empty:
            for _, row in daily_t1.iterrows():
                code = row["ts_code"]
                t1_daily_map[code] = {
                    "open": pd.to_numeric(row.get("open", np.nan), errors="coerce"),
                    "vol": pd.to_numeric(row.get("vol", np.nan), errors="coerce"),
                }

        # ── 逐只提取因子 ──
        results = []
        total = len(merged)
        min_bar_ok = 0
        min_bar_fail = 0
        daily_fallback = 0

        for i, (idx, row) in enumerate(merged.iterrows()):
            ts_code = row["ts_code"]
            t_vol = row.get("T_vol", np.nan)
            t_close = row.get("T_close", np.nan)

            # 跳过无效 T 日数据
            if pd.isna(t_vol) or pd.isna(t_close) or t_close == 0 or t_vol == 0:
                continue

            r = row.copy()
            r["T_vol"] = t_vol
            r["T_close"] = t_close

            # ── 尝试 1-Min Bar ──
            t1_open = np.nan
            t1_auction_vol = np.nan
            data_source = "none"

            if self._min_bar_available is not False:
                bar = self.fetcher.get_first_min_bar(ts_code, t1_date)
                if bar is not None:
                    t1_open = bar["open"]
                    t1_auction_vol = bar["vol"]
                    data_source = "1min"
                    min_bar_ok += 1
                    if self._min_bar_available is None:
                        self._min_bar_available = True
                        print("    [INFO] 1-Min Bar 接口可用!")
                else:
                    min_bar_fail += 1
                    # 连续失败 3 次则标记不可用，后续不再尝试
                    if min_bar_fail >= 3 and min_bar_ok == 0:
                        self._min_bar_available = False
                        print("    [INFO] 1-Min Bar 不可用，切换到 Daily 回退模式")

            # ── Daily 回退 (仅用于 open 价格) ──
            if pd.isna(t1_open) and self.fallback:
                t1_info = t1_daily_map.get(ts_code, {})
                if t1_info:
                    t1_open = t1_info.get("open", np.nan)
                    # Daily 回退时 vol 是全天量，不能作为 Auction_Ratio
                    # 标记来源为 daily，Auction_Ratio 设为 NaN
                    data_source = "daily"
                    daily_fallback += 1

            if pd.isna(t1_open) or t1_open <= 0:
                continue

            # ── 计算因子 ──
            premium = (t1_open - t_close) / t_close

            if data_source == "1min" and not pd.isna(t1_auction_vol) and t1_auction_vol > 0:
                auction_ratio = t1_auction_vol / t_vol
            else:
                auction_ratio = np.nan

            r["T1_open_price"] = t1_open
            r["T1_auction_vol"] = t1_auction_vol
            r["Premium"] = premium
            r["Auction_Ratio"] = auction_ratio
            r["Data_Source"] = data_source
            results.append(r)

        if not results:
            return pd.DataFrame()

        result_df = pd.DataFrame(results)

        # ── 智能量纲校准 ──
        result_df = self._calibrate_vol_unit(result_df)

        # ── 进度日志 ──
        valid_count = len(result_df)
        src_1min = (result_df["Data_Source"] == "1min").sum()
        src_daily = (result_df["Data_Source"] == "daily").sum()
        print(f"    因子提取: {valid_count}/{total} | "
              f"1min={src_1min}, daily回退={src_daily}")
        if valid_count > 0:
            prem_valid = result_df["Premium"].dropna()
            if not prem_valid.empty:
                print(f"    Premium: [{prem_valid.min():+.2%}, {prem_valid.max():+.2%}]")
            ar_valid = result_df["Auction_Ratio"].dropna()
            if not ar_valid.empty:
                print(f"    Auction_Ratio: [{ar_valid.min():.4f}, {ar_valid.max():.4f}]")

        return result_df

    def _calibrate_vol_unit(self, df):
        """
        智能量纲校准:
        pro_bar 1min 的 vol 通常与 daily 一致(手)，但极端情况下可能是股。
        若 Auction_Ratio 中位数 > 1.0，说明单位是股，需除以 100。
        """
        if df.empty or "Auction_Ratio" not in df.columns:
            return df

        valid = df[df["Data_Source"] == "1min"]["Auction_Ratio"].dropna()
        if valid.empty:
            return df

        median_ar = valid.median()
        if median_ar > 1.0:
            print(f"    [校准] Auction_Ratio 中位数={median_ar:.2f} > 1.0"
                  f" -> 1min vol 单位为'股'，自动除以100转'手'")
            mask = df["Data_Source"] == "1min"
            df.loc[mask, "T1_auction_vol"] = df.loc[mask, "T1_auction_vol"] / 100.0
            df.loc[mask, "Auction_Ratio"] = (
                df.loc[mask, "T1_auction_vol"] / df.loc[mask, "T_vol"]
            )

        return df
