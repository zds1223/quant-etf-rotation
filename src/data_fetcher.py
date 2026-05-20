"""
数据拉取器 (DataFetcher) — V3: Tushare + GoldMiner 双源 + SQLite 缓存
======================================================================
数据源分工：
  - Tushare 代理: limit_list_d (涨停清单), daily_basic (市值/换手)
  - 掘金量化 GoldMiner: daily (日线 close/vol), 1-min bar (竞价因子)
  - 所有数据拉取后立即写入 SQLite，下次运行直接读库
"""

import tushare as ts
import pandas as pd
import numpy as np
import yaml
import time

from src.db_cache import DbCache


def ts2gm(ts_code: str) -> str:
    """Tushare 代码 → 掘金代码: 000595.SZ → SZSE.000595"""
    code, exch = ts_code.split(".")
    return f"{'SHSE' if exch == 'SH' else 'SZSE'}.{code}"


def gm2ts(gm_symbol: str) -> str:
    """掘金代码 → Tushare 代码: SZSE.000595 → 000595.SZ"""
    exch, code = gm_symbol.split(".")
    return f"{code}.{'SH' if exch == 'SHSE' else 'SZ'}"


def gm_date(yyyymmdd: str) -> str:
    """YYYYMMDD → YYYY-MM-DD (掘金格式)"""
    return f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"


class DataFetcher:
    """双数据源拉取器: Tushare (涨停) + GoldMiner (行情)"""

    def __init__(self, config_path: str = "config.yaml"):
        with open(config_path, "r", encoding="utf-8") as f:
            self.cfg = yaml.safe_load(f)

        # ---- Tushare 代理 (涨停板、市值换手) ----
        ts_cfg = self.cfg["tushare"]
        self.pro = ts.pro_api(ts_cfg["token"])
        self.pro._DataApi__token = ts_cfg["token"]
        self.pro._DataApi__http_url = ts_cfg["proxy_url"]

        # ---- 掘金量化 GoldMiner (日线 + 1分钟线) ----
        gm_cfg = self.cfg["goldminer"]
        from gm.api import set_token, history as gm_history
        set_token(gm_cfg["token"])
        self._gm_history = gm_history

        # ---- SQLite 缓存 ----
        db_path = self.cfg["database"]["path"]
        self.db = DbCache(db_path)

        self.start_date = self.cfg["research"]["start_date"]
        self.end_date = self.cfg["research"]["end_date"]
        self.filters = self.cfg["filters"]

        print(f"[DataFetcher] V3 初始化 | 区间 {self.start_date} ~ {self.end_date}")
        print(f"  Tushare 代理: {ts_cfg['proxy_url']}")
        print(f"  掘金终端: 已连接")

    # ==================================================================
    # 交易日历 (Tushare + DB)
    # ==================================================================
    def get_trade_calendar(self) -> list:
        """获取交易日列表 (优先读库, 升序)"""
        cached = self.db.get_calendar(self.start_date, self.end_date)
        if not cached.empty and len(cached) > 10:
            open_days = sorted(
                cached[cached["is_open"].astype(int) == 1]["cal_date"].tolist()
            )
            if open_days:
                return open_days

        # 从 Tushare 拉取
        df = self.pro.trade_cal(
            exchange="SSE",
            start_date=self.start_date,
            end_date=self.end_date,
            fields="cal_date,is_open",
        )
        if df is not None and not df.empty:
            df["is_open"] = df["is_open"].astype(int)
            self.db.save_calendar(df)
            days = df[df["is_open"] == 1]["cal_date"].tolist()
            return sorted(days)
        return []

    def get_next_trade_date(self, current_date: str, calendar: list) -> str:
        """获取下一个交易日"""
        try:
            idx = calendar.index(current_date)
            if idx + 1 < len(calendar):
                return calendar[idx + 1]
        except ValueError:
            pass
        return None

    # ==================================================================
    # 涨停板清单 (Tushare + DB)
    # ==================================================================
    def get_limit_list(self, trade_date: str) -> pd.DataFrame:
        """获取某日涨停清单 (优先读库)"""
        if self.db.is_fetched("limit_list", trade_date):
            return self.db.get_limit_list(trade_date)

        try:
            df = self.pro.limit_list_d(
                trade_date=trade_date,
                limit_type="U",
                fields="ts_code,trade_date,name,close,pct_chg,fd_amount,"
                       "first_time,last_time,open_times,up_stat,limit_times,industry",
            )
            time.sleep(0.15)
        except Exception as e:
            print(f"  [WARN] limit_list_d({trade_date}): {str(e)[:60]}")
            return pd.DataFrame()

        if df is not None and not df.empty:
            self.db.save_limit_list(df, trade_date)
            return df
        else:
            self.db.mark_fetched("limit_list", trade_date)
            return pd.DataFrame()

    # ==================================================================
    # 市值/换手 (Tushare + DB)
    # ==================================================================
    def get_daily_basic(self, trade_date: str) -> pd.DataFrame:
        """获取某日 daily_basic (优先读库)"""
        if self.db.is_fetched("daily_basic", trade_date):
            return self.db.get_daily_basic(trade_date)

        try:
            df = self.pro.daily_basic(
                trade_date=trade_date,
                fields="ts_code,trade_date,turnover_rate_f,circ_mv",
            )
            time.sleep(0.15)
        except Exception as e:
            print(f"  [WARN] daily_basic({trade_date}): {str(e)[:60]}")
            return pd.DataFrame()

        if df is not None and not df.empty:
            self.db.save_daily_basic(df, trade_date)
            return df
        else:
            self.db.mark_fetched("daily_basic", trade_date)
            return pd.DataFrame()

    # ==================================================================
    # 掘金日线 (close + vol, 用于 T 日基准量)
    # ==================================================================
    def get_gm_daily(self, ts_code: str, trade_date: str) -> dict:
        """获取某只股票某日的掘金日线 (优先读库)"""
        cached = self.db.get_gm_daily(ts_code, trade_date)
        if cached:
            return cached

        gm_sym = ts2gm(ts_code)
        gm_dt = gm_date(trade_date)
        try:
            df = self._gm_history(
                symbol=gm_sym, frequency="1d",
                start_time=gm_dt, end_time=gm_dt, df=True
            )
        except Exception as e:
            return None

        if df is not None and not df.empty:
            row = df.iloc[0]
            data = {
                "ts_code": ts_code, "trade_date": trade_date,
                "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
                "volume": float(row["volume"]), "amount": float(row["amount"]),
            }
            self.db.save_gm_daily(
                ts_code, trade_date,
                data["open"], data["high"], data["low"],
                data["close"], data["volume"], data["amount"]
            )
            return data
        return None

    # ==================================================================
    # 掘金1分钟线 (首根bar, 含竞价量)
    # ==================================================================
    def get_gm_first_bar(self, ts_code: str, trade_date: str) -> dict:
        """获取 T+1 日首根1分钟K线 (优先读库)"""
        cached = self.db.get_gm_first_bar(ts_code, trade_date)
        if cached:
            return cached

        gm_sym = ts2gm(ts_code)
        gm_dt = gm_date(trade_date)
        try:
            df = self._gm_history(
                symbol=gm_sym, frequency="60s",
                start_time=f"{gm_dt} 09:25:00",
                end_time=f"{gm_dt} 09:35:00",
                df=True
            )
        except Exception as e:
            err = str(e)
            if "ERR_NO_DATA_PERMISSION" not in err:
                print(f"    [WARN] gm_first_bar({ts_code}, {trade_date}): {err[:60]}")
            return None

        if df is not None and not df.empty:
            df = df.sort_values("eob").reset_index(drop=True)
            row = df.iloc[0]
            data = {
                "ts_code": ts_code, "trade_date": trade_date,
                "bar_open": float(row["open"]),
                "bar_close": float(row["close"]),
                "bar_high": float(row["high"]),
                "bar_low": float(row["low"]),
                "bar_vol": float(row["volume"]),
                "bar_amount": float(row["amount"]),
                "bob": str(row["bob"]),
                "eob": str(row["eob"]),
            }
            self.db.save_gm_first_bar(
                ts_code, trade_date,
                data["bar_open"], data["bar_close"],
                data["bar_high"], data["bar_low"],
                data["bar_vol"], data["bar_amount"],
                data["bob"], data["eob"]
            )
            return data
        return None

    # ==================================================================
    # T+2 收盘价 (掘金日线: T+1日往后查15天, iloc[1]即为T+2)
    # ==================================================================
    def get_gm_t2_close(self, ts_code: str, t1_date: str) -> dict:
        """获取 T+2 日收盘价 (优先读库)"""
        cached = self.db.get_gm_t2_close(ts_code, t1_date)
        if cached:
            return cached

        gm_sym = ts2gm(ts_code)
        gm_dt = gm_date(t1_date)
        # 往后推15天确保覆盖节假日
        from datetime import datetime, timedelta
        t1_dt = datetime.strptime(t1_date, "%Y%m%d")
        end_dt = t1_dt + timedelta(days=15)
        end_str = end_dt.strftime("%Y-%m-%d")

        try:
            df = self._gm_history(
                symbol=gm_sym, frequency="1d",
                start_time=gm_dt, end_time=end_str, df=True
            )
        except Exception as e:
            return None

        if df is not None and len(df) >= 2:
            df = df.sort_values("eob").reset_index(drop=True)
            t2_row = df.iloc[1]  # iloc[0]=T+1, iloc[1]=T+2
            t2_close = float(t2_row["close"])
            t2_eob = str(t2_row["eob"])
            # 从eob提取日期
            t2_date = t2_eob[:10].replace("-", "")
            self.db.save_gm_t2_close(ts_code, t1_date, t2_date, t2_close)
            return {"t2_date": t2_date, "t2_close": t2_close}
        return None

    # ==================================================================
    # 首板过滤 (逻辑不变)
    # ==================================================================
    def filter_first_board(self, limit_df, prev_limit_df, basic_df) -> pd.DataFrame:
        """过滤出首板股: 非ST, 非一线板, T-1不在涨停清单"""
        if limit_df.empty:
            return pd.DataFrame()

        result = limit_df.copy()

        # 剔除 ST
        result = result[~result["name"].str.contains("ST", case=False, na=False)]

        # 确保 open_times 是数值
        if "open_times" in result.columns:
            result["open_times"] = pd.to_numeric(result["open_times"], errors="coerce").fillna(0).astype(int)

        # 确保 pct_chg 是数值
        if "pct_chg" in result.columns:
            result["pct_chg"] = pd.to_numeric(result["pct_chg"], errors="coerce")
            # 剔除涨幅 >= 15% 的 (20cm 票不在本策略范围)
            result = result[result["pct_chg"] < 15]

        # 排除 T-1 已在涨停清单的 (非首板)
        if prev_limit_df is not None and not prev_limit_df.empty:
            prev_codes = set(prev_limit_df["ts_code"].unique())
            result = result[~result["ts_code"].isin(prev_codes)]

        # 合并 basic 筛选市值/换手
        if basic_df is not None and not basic_df.empty:
            basic_sub = basic_df[["ts_code", "turnover_rate_f", "circ_mv"]].copy()
            for col in ["turnover_rate_f", "circ_mv"]:
                basic_sub[col] = pd.to_numeric(basic_sub[col], errors="coerce")
            result = result.merge(basic_sub, on="ts_code", how="left")
            result = result.dropna(subset=["turnover_rate_f", "circ_mv"])

            f = self.filters
            result = result[
                (result["turnover_rate_f"] >= f["turnover_rate_min"])
                & (result["turnover_rate_f"] <= f["turnover_rate_max"])
                & (result["circ_mv"] >= f["circ_mv_min"])
                & (result["circ_mv"] <= f["circ_mv_max"])
            ].copy()

        return result
