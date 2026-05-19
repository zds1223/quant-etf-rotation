"""
竞价因子模块 (AuctionAnalyzer)
============================
职责：
  由于 jiaoch.site 代理不支持 stk_tick/stk_mins 高频接口，
  本模块改为使用 T+1 日 daily 行情 + daily_basic 来近似计算竞价因子：

  - Premium (竞价溢价率) = (T1_open - T_close) / T_close
  - Volume_Ratio (量比) = T+1 日的 volume_ratio 字段 (来自 daily_basic)
  - Overnight_Vol_Ratio = T1_vol / T_vol (次日放量比)

  注意：真实 Auction_Ratio (竞价撮合量/前日总量) 需要 Tick 数据，
  此处用 Volume_Ratio 和 Overnight_Vol_Ratio 作为替代因子，
  分析逻辑不变 — 分箱后做交叉统计。
"""

import numpy as np
import pandas as pd
import yaml
import time


class AuctionAnalyzer:
    """基于 Daily 数据的竞价因子近似提取器"""

    def __init__(self, data_fetcher, config_path="config.yaml"):
        self.fetcher = data_fetcher
        with open(config_path, "r", encoding="utf-8") as f:
            self.cfg = yaml.safe_load(f)

    def extract_auction_factors(self, pool_df, t_date, t1_date, daily_t_df):
        """
        对备选池中每只股票提取因子

        Args:
            pool_df: 已打标的备选池 (含 ts_code, Board_Type, Cap_Type 等)
            t_date: T 日 (YYYYMMDD)
            t1_date: T+1 日 (YYYYMMDD)
            daily_t_df: T 日的全市场 daily 行情

        Returns:
            增强后的 DataFrame，新增列：
              T_vol, T_close, T1_open, T1_vol, Premium, Overnight_Vol_Ratio, Volume_Ratio
        """
        if pool_df.empty:
            return pool_df

        # ── T 日数据 ──
        if daily_t_df.empty:
            print(f"    [WARN] T日 daily 为空，跳过 {t_date}")
            return pd.DataFrame()

        daily_sub = daily_t_df[["ts_code", "close", "vol"]].copy()
        daily_sub.columns = ["ts_code", "T_close", "T_vol"]
        for col in ["T_close", "T_vol"]:
            daily_sub[col] = pd.to_numeric(daily_sub[col], errors="coerce")
        merged = pool_df.merge(daily_sub, on="ts_code", how="left")

        # ── T+1 日 daily 数据 ──
        daily_t1 = self.fetcher.get_daily(t1_date)
        if daily_t1.empty:
            print(f"    [WARN] T+1日 daily 为空，跳过 {t1_date}")
            return pd.DataFrame()

        t1_sub = daily_t1[["ts_code", "open", "vol"]].copy()
        t1_sub.columns = ["ts_code", "T1_open", "T1_vol"]
        for col in ["T1_open", "T1_vol"]:
            t1_sub[col] = pd.to_numeric(t1_sub[col], errors="coerce")
        merged = merged.merge(t1_sub, on="ts_code", how="left")

        # ── T+1 日 daily_basic (获取 volume_ratio 量比) ──
        try:
            t1_basic = self.fetcher.pro.daily_basic(
                trade_date=t1_date,
                fields="ts_code,trade_date,turnover_rate_f,volume_ratio",
            )
            time.sleep(0.1)
            if t1_basic is not None and not t1_basic.empty:
                vr_sub = t1_basic[["ts_code", "volume_ratio"]].copy()
                vr_sub["volume_ratio"] = pd.to_numeric(vr_sub["volume_ratio"], errors="coerce")
                merged = merged.merge(vr_sub, on="ts_code", how="left")
            else:
                merged["volume_ratio"] = np.nan
        except Exception as e:
            print(f"    [WARN] T+1 daily_basic 异常: {e}")
            merged["volume_ratio"] = np.nan

        # ── 计算因子 ──
        # Premium: 竞价溢价率
        merged["Premium"] = (merged["T1_open"] - merged["T_close"]) / merged["T_close"]

        # Overnight_Vol_Ratio: 次日放量比 (T+1全天量 / T日全天量)
        merged["Overnight_Vol_Ratio"] = merged["T1_vol"] / merged["T_vol"]

        # Volume_Ratio: 量比 (来自 daily_basic)
        merged["Volume_Ratio"] = merged.get("volume_ratio", np.nan)

        # ── 使用 Overnight_Vol_Ratio 作为主要分箱因子 ──
        # 映射到 Auction_Ratio 列，统一后续 Reporter 处理
        merged["Auction_Ratio"] = merged["Overnight_Vol_Ratio"]

        # 清理无效行
        valid = merged.dropna(subset=["Premium", "Auction_Ratio"])

        # 进度日志
        total = len(pool_df)
        valid_count = len(valid)
        print(f"    因子提取: {valid_count}/{total} 有效")
        if valid_count > 0:
            print(f"    Premium 范围: [{valid['Premium'].min():+.2%}, {valid['Premium'].max():+.2%}]")
            print(f"    OVR 范围: [{valid['Overnight_Vol_Ratio'].min():.2f}, {valid['Overnight_Vol_Ratio'].max():.2f}]")

        return valid
