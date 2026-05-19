"""
数据拉取模块 (DataFetcher)
============================
职责：
  1. 初始化 Tushare Pro API（含 jiaoch.site 代理）
  2. 获取交易日历
  3. 获取涨停板明细 (limit_list)
  4. 获取 daily_basic（流通市值、换手率）
  5. 获取 daily 行情（收盘价、成交量）
  6. 首板确认（剔除连板、一字板、ST）
"""

import time
import tushare as ts
import pandas as pd
import yaml
import os


class DataFetcher:
    """Tushare Pro 数据拉取器，支持双通道（代理+官方）"""

    def __init__(self, config_path: str = "config.yaml"):
        with open(config_path, "r", encoding="utf-8") as f:
            self.cfg = yaml.safe_load(f)

        token = self.cfg["system_api"]["tushare_token"]
        self.pro = ts.pro_api(token)
        # ---- 关键：切换到 jiaoch.site 代理 ----
        self.pro._DataApi__token = token
        self.pro._DataApi__http_url = "http://jiaoch.site"

        # ---- 官方 Tushare API (用于分钟线等高频接口) ----
        official_token = self.cfg["system_api"].get("tushare_official_token", "")
        if official_token:
            self.pro_official = ts.pro_api(official_token)
            print("[DataFetcher] 官方 Tushare API 已初始化 (用于分钟线)")
        else:
            # 无官方 token 时，尝试用代理调分钟线
            self.pro_official = None
            print("[DataFetcher] 无官方 Token，分钟线将尝试通过代理获取")

        self.start_date = self.cfg["research"]["start_date"]
        self.end_date = self.cfg["research"]["end_date"]
        self.filters = self.cfg["filters"]
        self.min_bar_sleep = self.cfg["auction"].get("min_bar_sleep_seconds", 0.3)

        print(f"[DataFetcher] 初始化完成 | 区间 {self.start_date} ~ {self.end_date}")

    # ------------------------------------------------------------------
    # 交易日历
    # ------------------------------------------------------------------
    def get_trade_calendar(self) -> list:
        """返回区间内的交易日列表 (str: YYYYMMDD)"""
        df = self.pro.trade_cal(
            exchange="SSE",
            start_date=self.start_date,
            end_date=self.end_date,
            fields="cal_date,is_open",
        )
        df["is_open"] = pd.to_numeric(df["is_open"], errors="coerce").fillna(0).astype(int)
        trade_days = df[df["is_open"] == 1]["cal_date"].sort_values().tolist()
        print(f"[DataFetcher] 交易日历加载完成: 共 {len(trade_days)} 个交易日")
        return trade_days

    def get_extended_trade_calendar(self, ext_end_date: str) -> list:
        """获取扩展区间的交易日历（用于 T+1 查询）"""
        df = self.pro.trade_cal(
            exchange="SSE",
            start_date=self.start_date,
            end_date=ext_end_date,
            fields="cal_date,is_open",
        )
        df["is_open"] = pd.to_numeric(df["is_open"], errors="coerce").fillna(0).astype(int)
        return df[df["is_open"] == 1]["cal_date"].sort_values().tolist()

    # ------------------------------------------------------------------
    # 涨停板明细
    # ------------------------------------------------------------------
    def get_limit_list(self, trade_date: str, limit_type: str = "U") -> pd.DataFrame:
        """
        获取某日涨停/跌停明细
        limit_type: 'U'=涨停, 'D'=跌停
        """
        try:
            df = self.pro.limit_list_d(
                trade_date=trade_date,
                limit_type=limit_type,
                fields="ts_code,trade_date,name,close,pct_chg,"
                       "fd_amount,first_time,last_time,open_times,"
                       "up_stat,limit_times,industry,float_mv,limit,amount",
            )
            time.sleep(0.15)  # 普通接口限速
            return df if df is not None else pd.DataFrame()
        except Exception as e:
            print(f"  [WARN] limit_list_d({trade_date}) 异常: {e}")
            return pd.DataFrame()

    # ------------------------------------------------------------------
    # 日线行情 + 基本面
    # ------------------------------------------------------------------
    def get_daily_basic(self, trade_date: str) -> pd.DataFrame:
        """获取某日全市场 daily_basic（流通市值、换手率等）"""
        try:
            df = self.pro.daily_basic(
                trade_date=trade_date,
                fields="ts_code,trade_date,turnover_rate_f,circ_mv",
            )
            time.sleep(0.1)
            return df if df is not None else pd.DataFrame()
        except Exception as e:
            print(f"  [WARN] daily_basic({trade_date}) 异常: {e}")
            return pd.DataFrame()

    def get_daily(self, trade_date: str, ts_codes: list = None) -> pd.DataFrame:
        """获取某日 daily 行情（close, vol 等）"""
        try:
            if ts_codes and len(ts_codes) <= 50:
                # 少量股票逐个拉（或逗号拼接）
                codes_str = ",".join(ts_codes)
                df = self.pro.daily(
                    ts_code=codes_str,
                    trade_date=trade_date,
                    fields="ts_code,trade_date,open,high,low,close,pre_close,vol,amount",
                )
            else:
                df = self.pro.daily(
                    trade_date=trade_date,
                    fields="ts_code,trade_date,open,high,low,close,pre_close,vol,amount",
                )
            time.sleep(0.1)
            return df if df is not None else pd.DataFrame()
        except Exception as e:
            print(f"  [WARN] daily({trade_date}) 异常: {e}")
            return pd.DataFrame()

    # ------------------------------------------------------------------
    # Tick 高频数据
    # ------------------------------------------------------------------
    def get_stk_tick(self, ts_code: str, trade_date: str) -> pd.DataFrame:
        """
        获取个股某日 Tick 数据（stk_tick 接口，需 10000 积分）
        ⚠ 每次调用后强制 sleep(0.4) 防封
        """
        try:
            df = self.pro.stk_tick(
                ts_code=ts_code,
                trade_date=trade_date,
            )
            time.sleep(0.4)  # 高频接口必须限速
            return df if df is not None else pd.DataFrame()
        except Exception as e:
            print(f"    [WARN] stk_tick({ts_code}, {trade_date}) 异常: {e}")
            time.sleep(0.4)
            return pd.DataFrame()

    # ------------------------------------------------------------------
    # 首板确认与基础过滤
    # ------------------------------------------------------------------
    def filter_first_board(
        self,
        limit_df: pd.DataFrame,
        prev_limit_df: pd.DataFrame,
        basic_df: pd.DataFrame,
    ) -> pd.DataFrame:
        """
        首板确认 + 基础过滤
        1. 剔除 T-1 日涨停股（连板）
        2. 剔除 ST/*ST
        3. 剔除一字板（振幅 amp <= 1.0，或 open_times==0 且 first_time 极早）
        4. 合并 daily_basic，按换手率/市值过滤
        """
        if limit_df.empty:
            return pd.DataFrame()

        # 1. 剔除连板：T-1 也涨停的
        if not prev_limit_df.empty:
            prev_codes = set(prev_limit_df["ts_code"].unique())
            limit_df = limit_df[~limit_df["ts_code"].isin(prev_codes)].copy()

        if limit_df.empty:
            return pd.DataFrame()

        # 2. 剔除 ST
        limit_df = limit_df[
            ~limit_df["name"].str.contains("ST", case=False, na=False)
        ].copy()

        if limit_df.empty:
            return pd.DataFrame()

        # 3. 剔除一字板：涨幅 >= 9.5% 且 open_times == 0
        #    一字板特征：全天封死不开板，无有效换手
        if "pct_chg" in limit_df.columns and "open_times" in limit_df.columns:
            limit_df["pct_chg"] = pd.to_numeric(limit_df["pct_chg"], errors="coerce").fillna(0)
            limit_df["open_times"] = pd.to_numeric(limit_df["open_times"], errors="coerce").fillna(0)
            yizi_mask = (limit_df["pct_chg"].abs() >= 9.5) & (limit_df["open_times"] == 0)
            # 一字板通常 first_time 非常早（09:25 或 09:30）
            if "first_time" in limit_df.columns:
                ft = limit_df["first_time"].astype(str).str.strip()
                # 兼容纯数字(92500/93000)和冒号(09:25/09:30)两种格式
                early_seal = (
                    ft.str.startswith("09:2") | ft.str.startswith("09:30") |
                    ft.str.startswith("92") | ft.str.startswith("93")
                )
                yizi_mask = yizi_mask & early_seal
            limit_df = limit_df[~yizi_mask].copy()

        if limit_df.empty:
            return pd.DataFrame()

        # 4. 合并 daily_basic
        if basic_df.empty:
            return pd.DataFrame()

        merged = limit_df.merge(
            basic_df[["ts_code", "turnover_rate_f", "circ_mv"]],
            on="ts_code",
            how="left",
        )

        # 5. 绝对底线过滤（确保数值类型）
        for col in ["turnover_rate_f", "circ_mv"]:
            merged[col] = pd.to_numeric(merged[col], errors="coerce")
        merged = merged.dropna(subset=["turnover_rate_f", "circ_mv"])

        f = self.filters
        mask = (
            (merged["turnover_rate_f"] >= f["turnover_rate_min"])
            & (merged["turnover_rate_f"] <= f["turnover_rate_max"])
            & (merged["circ_mv"] >= f["circ_mv_min"])
            & (merged["circ_mv"] <= f["circ_mv_max"])
        )
        result = merged[mask].copy()
        return result

    # ------------------------------------------------------------------
    # 1分钟K线 (首根Bar)
    # ------------------------------------------------------------------
    def get_first_min_bar(self, ts_code: str, trade_date: str):
        """
        获取个股某日 1 分钟 K 线的第一根柱子 (含竞价量+首分钟连续竞价量)

        使用 ts.pro_bar(freq='1min') 接口。
        优先使用官方 Tushare API（若配置了官方 token），否则尝试代理。

        Args:
            ts_code: 股票代码 (如 '000595.SZ')
            trade_date: 交易日 (YYYYMMDD)

        Returns:
            dict {'open': float, 'vol': float} 或 None
            vol 单位与 daily 一致（手）
        """
        api = self.pro_official if self.pro_official else self.pro

        try:
            df = ts.pro_bar(
                ts_code=ts_code,
                freq='1min',
                start_date=trade_date,
                end_date=trade_date,
                api=api,
            )
            time.sleep(self.min_bar_sleep)

            if df is None or df.empty:
                return None

            # 按 trade_time 升序排序，取第一行 (09:30 或 09:31 的首根 bar)
            df = df.sort_values("trade_time", ascending=True).reset_index(drop=True)
            first = df.iloc[0]

            open_price = float(first.get("open", 0))
            vol = float(first.get("vol", 0))

            if open_price <= 0:
                return None

            return {"open": open_price, "vol": vol}

        except Exception as e:
            err_msg = str(e)
            # 静默处理限频和权限错误，避免刷屏
            if "premium" not in err_msg.lower() and "authorized" not in err_msg.lower():
                print(f"    [WARN] pro_bar 1min({ts_code}, {trade_date}): {err_msg[:80]}")
            time.sleep(self.min_bar_sleep)
            return None

