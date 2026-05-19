"""
高频竞价因子模块 (TickAnalyzer)
============================
职责：提取T+1竞价Tick → 计算 Premium & Auction_Ratio → 智能量纲校准
"""

import numpy as np
import pandas as pd
import yaml


class TickAnalyzer:

    def __init__(self, data_fetcher, config_path="config.yaml"):
        self.fetcher = data_fetcher
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        ac = cfg["auction"]
        self.tick_start = ac["tick_time_start"]
        self.tick_end = ac["tick_time_end"]

    def extract_auction_factors(self, pool_df, t_date, t1_date, daily_df):
        if pool_df.empty:
            return pool_df
        if daily_df.empty:
            print(f"    [WARN] T日 daily 为空，跳过 {t_date}")
            return pd.DataFrame()

        daily_sub = daily_df[["ts_code","close","vol"]].rename(
            columns={"close":"T_close","vol":"T_vol"})
        merged = pool_df.merge(daily_sub, on="ts_code", how="left")

        results = []
        total = len(merged)
        for i, (idx, row) in enumerate(merged.iterrows()):
            ts_code = row["ts_code"]
            t_vol = row.get("T_vol", np.nan)
            t_close = row.get("T_close", np.nan)

            if pd.isna(t_vol) or pd.isna(t_close) or t_close==0 or t_vol==0:
                results.append(self._empty(row))
                continue

            tick_df = self.fetcher.get_stk_tick(ts_code, t1_date)
            if tick_df is None or tick_df.empty:
                print(f"      [{i+1}/{total}] {ts_code} => 无Tick")
                results.append(self._empty(row))
                continue

            ar = self._auction_slice(tick_df)
            if ar is None:
                results.append(self._empty(row))
                continue

            premium = (ar["price"] - t_close) / t_close
            a_ratio = ar["vol"] / t_vol

            r = row.copy()
            r["T_vol"] = t_vol
            r["T_close"] = t_close
            r["T1_open_price"] = ar["price"]
            r["T1_auction_vol"] = ar["vol"]
            r["Premium"] = premium
            r["Auction_Ratio"] = a_ratio
            results.append(r)
            print(f"      [{i+1}/{total}] {ts_code} | Prem={premium:+.2%} | AR={a_ratio:.4f}")

        if not results:
            return pd.DataFrame()
        result_df = pd.DataFrame(results)
        return self._calibrate(result_df)

    def _auction_slice(self, tick_df):
        if tick_df.empty:
            return None
        for col in ["time","datetime"]:
            if col in tick_df.columns:
                tc = tick_df[col].astype(str).str.extract(r"(\d{2}:\d{2}:\d{2})")[0]
                mask = (tc >= self.tick_start) & (tc <= self.tick_end)
                sub = tick_df[mask]
                if not sub.empty:
                    f = sub.iloc[0]
                    p = f.get("price", f.get("close", np.nan))
                    v = f.get("vol", f.get("volume", 0))
                    if not pd.isna(p) and p > 0:
                        return {"price": float(p), "vol": float(v)}
        return None

    def _calibrate(self, df):
        if df.empty or "Auction_Ratio" not in df.columns:
            return df
        med = df["Auction_Ratio"].dropna().median()
        if med > 1.0:
            print(f"    [校准] AR中位数={med:.2f}>1 → Tick vol除以100转手")
            df["T1_auction_vol"] = df["T1_auction_vol"] / 100.0
            df["Auction_Ratio"] = df["T1_auction_vol"] / df["T_vol"]
        return df

    @staticmethod
    def _empty(row):
        r = row.copy()
        for c in ["T_vol","T_close","T1_open_price","T1_auction_vol","Premium","Auction_Ratio"]:
            if c not in r.index:
                r[c] = np.nan
        return r
