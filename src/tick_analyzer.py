"""
竞价因子模块 (AuctionAnalyzer) — V4: 09:31右侧确认 + T+2绝对收益
===================================================================
核心变更 (V3 → V4):
  1. 买入价 = 首分钟bar的 close (09:31价格), 非 open → 消灭未来函数
  2. 一字板强过滤: T1_Open >= T_close * 1.095 → 买不进, 直接剔除
  3. T+2 收盘结算: Trade_Yield = (T2_Close - T1_Buy) / T1_Buy
  4. Win 判定: Trade_Yield > 0.003 (覆盖手续费)

因子定义:
  T1_Buy    = T+1首分钟bar close (09:31实际可执行价)
  T1_Open   = T+1首分钟bar open (验证是否一字板)
  AR        = T1_bar_vol / T_daily_vol (同源掘金, 无量纲)
  Trade_Yield = (T2_Close - T1_Buy) / T1_Buy (绝对收益率)
"""

import numpy as np
import pandas as pd
import yaml


class AuctionAnalyzer:
    """V4 掘金 1-Min Bar 竞价因子 + T+2收益计算器"""

    def __init__(self, data_fetcher, config_path="config.yaml"):
        self.fetcher = data_fetcher
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.win_threshold = cfg.get("trade", {}).get("win_threshold", 0.003)

    def extract_factors_v4(self, pool_df, t_date, t1_date):
        """
        V4 因子提取:
          1. 获取 T 日掘金日线 (close, vol)
          2. 获取 T+1 首分钟 bar (open→验证一字板, close→T1_Buy, vol→AR)
          3. 剔除一字板 (T1_Open >= T_close * 1.095)
          4. 获取 T+2 收盘价 (掘金日线 iloc[1])
          5. 计算 Trade_Yield 和 Win

        Returns:
            DataFrame with: T_close, T_vol, T1_Open, T1_Buy, T1_bar_vol,
                           AR, T2_Close, T2_date, Trade_Yield, Win
        """
        if pool_df.empty:
            return pool_df

        results = []
        total = len(pool_df)
        ok = 0
        skip_no_t = 0
        skip_no_t1 = 0
        skip_yizi = 0
        skip_no_t2 = 0

        for _, row in pool_df.iterrows():
            ts_code = row["ts_code"]

            # ── T日 掘金日线 ──
            t_daily = self.fetcher.get_gm_daily(ts_code, t_date)
            if t_daily is None or t_daily["close"] == 0 or t_daily["volume"] == 0:
                skip_no_t += 1
                continue

            t_close = t_daily["close"]
            t_vol = t_daily["volume"]  # 股

            # ── T+1 首根1分钟bar ──
            t1_bar = self.fetcher.get_gm_first_bar(ts_code, t1_date)
            if t1_bar is None:
                skip_no_t1 += 1
                continue

            t1_open = t1_bar["bar_open"]
            t1_buy = t1_bar["bar_close"]   # ← V4核心: 09:31 close 作为买入价
            t1_bar_vol = t1_bar["bar_vol"]  # 股

            # ── 一字板强过滤 ──
            limit_up_price = t_close * 1.095
            if t1_open >= limit_up_price:
                skip_yizi += 1
                continue

            if t1_buy == 0:
                skip_no_t1 += 1
                continue

            # ── T+2 收盘价 ──
            t2_data = self.fetcher.get_gm_t2_close(ts_code, t1_date)
            if t2_data is None:
                skip_no_t2 += 1
                continue

            t2_close = t2_data["t2_close"]
            t2_date = t2_data["t2_date"]

            # ── 计算因子 ──
            ar = t1_bar_vol / t_vol if t_vol > 0 else np.nan
            trade_yield = (t2_close - t1_buy) / t1_buy
            win = 1 if trade_yield > self.win_threshold else 0

            r = row.copy()
            r["T_close"] = t_close
            r["T_vol"] = t_vol
            r["T1_Open"] = t1_open
            r["T1_Buy"] = t1_buy
            r["T1_bar_vol"] = t1_bar_vol
            r["AR"] = ar
            r["T2_Close"] = t2_close
            r["T2_date"] = t2_date
            r["Trade_Yield"] = trade_yield
            r["Win"] = win
            r["T_date"] = t_date
            r["T1_date"] = t1_date
            results.append(r)
            ok += 1

        if not results:
            return pd.DataFrame()

        result_df = pd.DataFrame(results)

        # 日志
        print(f"    V4因子: {ok}/{total} | "
              f"skip(无T日={skip_no_t}, 无T1bar={skip_no_t1}, "
              f"一字板={skip_yizi}, 无T2={skip_no_t2})")
        if ok > 0:
            ar_s = result_df["AR"].dropna()
            ty_s = result_df["Trade_Yield"].dropna()
            w = result_df["Win"].sum()
            if not ar_s.empty:
                print(f"    AR: [{ar_s.min():.4f}, {ar_s.max():.4f}] "
                      f"median={ar_s.median():.4f}")
            if not ty_s.empty:
                print(f"    Yield: [{ty_s.min():+.2%}, {ty_s.max():+.2%}] "
                      f"avg={ty_s.mean():+.2%} | Win={int(w)}/{ok}")

        return result_df
