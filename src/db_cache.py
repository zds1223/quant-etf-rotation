"""
SQLite 本地数据缓存 (DbCache)
================================
所有 API 拉取的数据写入本地 SQLite，避免重复请求。
  - trade_calendar: 交易日历
  - limit_list: 每日涨停清单 (Tushare)
  - daily_basic: 市值/换手 (Tushare)
  - gm_daily: 掘金日线 (close, vol)
  - gm_first_bar: 掘金首根1分钟bar (open, vol)
"""

import sqlite3
import os
import pandas as pd
import json


class DbCache:
    """SQLite 本地缓存管理器"""

    def __init__(self, db_path: str = "data/eda_cache.db"):
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self.conn = sqlite3.connect(db_path)
        self._init_tables()
        print(f"[DbCache] SQLite 已连接: {db_path}")

    def _init_tables(self):
        c = self.conn.cursor()

        c.execute("""
            CREATE TABLE IF NOT EXISTS trade_calendar (
                cal_date TEXT PRIMARY KEY,
                is_open INTEGER
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS limit_list (
                ts_code TEXT,
                trade_date TEXT,
                name TEXT,
                close REAL,
                pct_chg REAL,
                fd_amount REAL,
                first_time TEXT,
                last_time TEXT,
                open_times INTEGER,
                up_stat TEXT,
                limit_times INTEGER,
                industry TEXT,
                PRIMARY KEY (ts_code, trade_date)
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS daily_basic (
                ts_code TEXT,
                trade_date TEXT,
                float_mv REAL,
                turnover_rate_f REAL,
                circ_mv REAL,
                PRIMARY KEY (ts_code, trade_date)
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS gm_daily (
                ts_code TEXT,
                trade_date TEXT,
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                volume REAL,
                amount REAL,
                PRIMARY KEY (ts_code, trade_date)
            )
        """)

        c.execute("""
            CREATE TABLE IF NOT EXISTS gm_first_bar (
                ts_code TEXT,
                trade_date TEXT,
                bar_open REAL,
                bar_close REAL,
                bar_high REAL,
                bar_low REAL,
                bar_vol REAL,
                bar_amount REAL,
                bob TEXT,
                eob TEXT,
                PRIMARY KEY (ts_code, trade_date)
            )
        """)

        # 标记某天某表是否已完整拉取
        c.execute("""
            CREATE TABLE IF NOT EXISTS fetch_status (
                table_name TEXT,
                trade_date TEXT,
                fetched INTEGER DEFAULT 1,
                PRIMARY KEY (table_name, trade_date)
            )
        """)

        self.conn.commit()

    # ------------------------------------------------------------------
    # 通用方法
    # ------------------------------------------------------------------
    def is_fetched(self, table_name: str, trade_date: str) -> bool:
        c = self.conn.cursor()
        c.execute("SELECT fetched FROM fetch_status WHERE table_name=? AND trade_date=?",
                  (table_name, trade_date))
        row = c.fetchone()
        return row is not None and row[0] == 1

    def mark_fetched(self, table_name: str, trade_date: str):
        self.conn.execute(
            "INSERT OR REPLACE INTO fetch_status (table_name, trade_date, fetched) VALUES (?, ?, 1)",
            (table_name, trade_date))
        self.conn.commit()

    # ------------------------------------------------------------------
    # 交易日历
    # ------------------------------------------------------------------
    def save_calendar(self, df: pd.DataFrame):
        for _, row in df.iterrows():
            self.conn.execute(
                "INSERT OR IGNORE INTO trade_calendar (cal_date, is_open) VALUES (?, ?)",
                (str(row["cal_date"]), int(row["is_open"])))
        self.conn.commit()

    def get_calendar(self, start: str, end: str) -> pd.DataFrame:
        return pd.read_sql(
            "SELECT cal_date, is_open FROM trade_calendar "
            "WHERE cal_date >= ? AND cal_date <= ? ORDER BY cal_date",
            self.conn, params=(start, end))

    def has_calendar(self, start: str, end: str) -> bool:
        c = self.conn.cursor()
        c.execute("SELECT COUNT(*) FROM trade_calendar WHERE cal_date >= ? AND cal_date <= ?",
                  (start, end))
        return c.fetchone()[0] > 0

    # ------------------------------------------------------------------
    # 涨停清单
    # ------------------------------------------------------------------
    def save_limit_list(self, df: pd.DataFrame, trade_date: str):
        cols = ["ts_code", "trade_date", "name", "close", "pct_chg",
                "fd_amount", "first_time", "last_time", "open_times",
                "up_stat", "limit_times", "industry"]
        for _, row in df.iterrows():
            vals = []
            for c in cols:
                v = row.get(c, None)
                vals.append(v if pd.notna(v) else None)
            self.conn.execute(
                f"INSERT OR REPLACE INTO limit_list ({','.join(cols)}) "
                f"VALUES ({','.join(['?']*len(cols))})", vals)
        self.conn.commit()
        self.mark_fetched("limit_list", trade_date)

    def get_limit_list(self, trade_date: str) -> pd.DataFrame:
        return pd.read_sql(
            "SELECT * FROM limit_list WHERE trade_date=?",
            self.conn, params=(trade_date,))

    # ------------------------------------------------------------------
    # 市值/换手
    # ------------------------------------------------------------------
    def save_daily_basic(self, df: pd.DataFrame, trade_date: str):
        cols = ["ts_code", "trade_date", "float_mv", "turnover_rate_f", "circ_mv"]
        for _, row in df.iterrows():
            vals = [row.get(c, None) for c in cols]
            vals = [v if pd.notna(v) else None for v in vals]
            self.conn.execute(
                f"INSERT OR REPLACE INTO daily_basic ({','.join(cols)}) "
                f"VALUES ({','.join(['?']*len(cols))})", vals)
        self.conn.commit()
        self.mark_fetched("daily_basic", trade_date)

    def get_daily_basic(self, trade_date: str) -> pd.DataFrame:
        return pd.read_sql(
            "SELECT * FROM daily_basic WHERE trade_date=?",
            self.conn, params=(trade_date,))

    # ------------------------------------------------------------------
    # 掘金日线
    # ------------------------------------------------------------------
    def save_gm_daily(self, ts_code: str, trade_date: str,
                      open_p: float, high: float, low: float,
                      close: float, volume: float, amount: float):
        self.conn.execute(
            "INSERT OR REPLACE INTO gm_daily "
            "(ts_code, trade_date, open, high, low, close, volume, amount) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ts_code, trade_date, open_p, high, low, close, volume, amount))
        self.conn.commit()

    def get_gm_daily(self, ts_code: str, trade_date: str):
        c = self.conn.cursor()
        c.execute("SELECT * FROM gm_daily WHERE ts_code=? AND trade_date=?",
                  (ts_code, trade_date))
        row = c.fetchone()
        if row:
            cols = ["ts_code", "trade_date", "open", "high", "low",
                    "close", "volume", "amount"]
            return dict(zip(cols, row))
        return None

    # ------------------------------------------------------------------
    # 掘金首根1分钟bar
    # ------------------------------------------------------------------
    def save_gm_first_bar(self, ts_code: str, trade_date: str,
                          bar_open: float, bar_close: float,
                          bar_high: float, bar_low: float,
                          bar_vol: float, bar_amount: float,
                          bob: str, eob: str):
        self.conn.execute(
            "INSERT OR REPLACE INTO gm_first_bar "
            "(ts_code, trade_date, bar_open, bar_close, bar_high, bar_low, "
            "bar_vol, bar_amount, bob, eob) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ts_code, trade_date, bar_open, bar_close, bar_high, bar_low,
             bar_vol, bar_amount, bob, eob))
        self.conn.commit()

    def get_gm_first_bar(self, ts_code: str, trade_date: str):
        c = self.conn.cursor()
        c.execute("SELECT * FROM gm_first_bar WHERE ts_code=? AND trade_date=?",
                  (ts_code, trade_date))
        row = c.fetchone()
        if row:
            cols = ["ts_code", "trade_date", "bar_open", "bar_close",
                    "bar_high", "bar_low", "bar_vol", "bar_amount",
                    "bob", "eob"]
            return dict(zip(cols, row))
        return None

    # ------------------------------------------------------------------
    # T+2 收盘价 (掘金日线)
    # ------------------------------------------------------------------
    def save_gm_t2_close(self, ts_code: str, t1_date: str,
                         t2_date: str, t2_close: float):
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS gm_t2_close (
                ts_code TEXT,
                t1_date TEXT,
                t2_date TEXT,
                t2_close REAL,
                PRIMARY KEY (ts_code, t1_date)
            )
        """)
        self.conn.execute(
            "INSERT OR REPLACE INTO gm_t2_close "
            "(ts_code, t1_date, t2_date, t2_close) VALUES (?, ?, ?, ?)",
            (ts_code, t1_date, t2_date, t2_close))
        self.conn.commit()

    def get_gm_t2_close(self, ts_code: str, t1_date: str):
        try:
            c = self.conn.cursor()
            c.execute("SELECT t2_date, t2_close FROM gm_t2_close "
                      "WHERE ts_code=? AND t1_date=?",
                      (ts_code, t1_date))
            row = c.fetchone()
            if row:
                return {"t2_date": row[0], "t2_close": row[1]}
        except Exception:
            pass
        return None

    def close(self):
        self.conn.close()
