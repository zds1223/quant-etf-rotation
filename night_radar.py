"""
╔══════════════════════════════════════════════════════════════════╗
║           夜间雷达 night_radar.py — 盘后猎物扫描               ║
║  运行时机: 每日收盘后 (15:30+)                                  ║
║  功能: 筛选今日首板 Weak 标的 → 输出 target_pool.csv            ║
╚══════════════════════════════════════════════════════════════════╝

黄金底座过滤链:
  ① 当日涨停 (limit_list_d)
  ② 排除 ST / 20cm / 连板
  ③ 流通市值 20亿~100亿 (Small_Cap)
  ④ 换手率 5%~20%
  ⑤ 形态 = Weak (炸板>=1 或 最后封板>=14:30)
  ⑥ 预计算 T_close + T_vol (掘金日线)
"""

import os
import sys
import time
import yaml
import pandas as pd
from datetime import datetime

# ─── 编码兼容 ───
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')


def load_config(path="config.yaml"):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def init_tushare(cfg):
    """初始化 Tushare Pro (与 DataFetcher 一致的代理方式)"""
    import tushare as ts
    ts_cfg = cfg["tushare"]
    pro = ts.pro_api(ts_cfg["token"])
    proxy = ts_cfg.get("proxy_url")
    if proxy:
        pro._DataApi__token = ts_cfg["token"]
        pro._DataApi__http_url = proxy
    print(f"  [✓] Tushare 已连接 (proxy={proxy or '直连'})")
    return pro


def init_goldminer(cfg):
    """初始化掘金 SDK"""
    from gm.api import set_token
    set_token(cfg["goldminer"]["token"])
    print(f"  [✓] 掘金终端 已连接")


def ts2gm(ts_code: str) -> str:
    """000001.SZ -> SZSE.000001"""
    code, market = ts_code.split(".")
    return f"{'SHSE' if market == 'SH' else 'SZSE'}.{code}"


def get_today_limit_list(pro, trade_date: str) -> pd.DataFrame:
    """获取指定日期涨停清单"""
    print(f"\n  [1] 拉取 {trade_date} 涨停清单...")
    df = pro.limit_list_d(
        trade_date=trade_date,
        limit_type='U',
        fields='ts_code,trade_date,name,close,pct_chg,fd_amount,'
               'first_time,last_time,open_times,up_stat,limit_times,industry'
    )
    if df is None or df.empty:
        print(f"      ⚠️ {trade_date} 无涨停数据")
        return pd.DataFrame()
    # 去重 (API可能返回多条)
    df = df.drop_duplicates(subset=["ts_code"], keep="first")
    print(f"      全市场涨停: {len(df)} 只")
    return df


def get_prev_limit_list(pro, trade_date: str, cal_df) -> pd.DataFrame:
    """获取前一交易日涨停清单 (排除连板用)"""
    # 找前一交易日
    open_dates = cal_df[cal_df["is_open"] == 1]["cal_date"].astype(str).tolist()
    open_dates.sort()
    try:
        idx = open_dates.index(trade_date)
        if idx > 0:
            prev = open_dates[idx - 1]
            time.sleep(0.5)
            return pro.limit_list_d(trade_date=prev, limit_type='U',
                                     fields='ts_code,trade_date')
    except (ValueError, IndexError):
        pass
    return pd.DataFrame()


def get_daily_basic(pro, trade_date: str) -> pd.DataFrame:
    """获取市值/换手"""
    time.sleep(0.5)
    df = pro.daily_basic(
        trade_date=trade_date,
        fields='ts_code,trade_date,turnover_rate_f,circ_mv'
    )
    return df if df is not None else pd.DataFrame()


def filter_golden_base(limit_df, prev_limit_df, basic_df, cfg):
    """
    静态底座过滤:
      ① 排除 ST
      ② 排除 20cm (pct_chg >= 15%)
      ③ 排除连板 (T-1 也涨停)
      ④ 流通市值 20~100亿
      ⑤ 换手率 5%~20%
      ⑥ 形态 = Weak
    """
    df = limit_df.copy()
    before = len(df)

    # ① ST
    df = df[~df["name"].str.contains("ST", case=False, na=False)]

    # ② 20cm
    df = df[df["pct_chg"] < 15.0]

    # ③ 连板
    if prev_limit_df is not None and not prev_limit_df.empty:
        prev_codes = set(prev_limit_df["ts_code"].tolist())
        df = df[~df["ts_code"].isin(prev_codes)]

    # 合并基本面
    if basic_df is not None and not basic_df.empty:
        df = df.merge(basic_df[["ts_code", "turnover_rate_f", "circ_mv"]],
                       on="ts_code", how="left")
    else:
        df["turnover_rate_f"] = None
        df["circ_mv"] = None

    # ④ 市值: 20亿~100亿 (circ_mv 单位万元)
    df = df[df["circ_mv"].between(200000, 1000000, inclusive="both")]

    # ⑤ 换手率: 5%~20%
    df = df[df["turnover_rate_f"].between(5.0, 20.0, inclusive="both")]

    # ⑥ Weak板: 炸板>=1 或 最后封板>=14:30
    def is_weak(row):
        ot = row.get("open_times", 0)
        if pd.notna(ot) and int(ot) >= 1:
            return True
        lt = str(row.get("last_time", ""))
        if lt >= "143000" or lt >= "14:30:00":
            return True
        return False

    df = df[df.apply(is_weak, axis=1)].copy()

    after = len(df)
    print(f"      过滤: {before} -> {after} 只 "
          f"(排除 {before - after} 只)")
    return df


def enrich_with_gm(pool_df, trade_date: str):
    """用掘金日线获取 T_close 和 T_vol"""
    from gm.api import history
    print(f"\n  [3] 掘金日线补充 T_close + T_vol...")

    results = []
    gm_dt = f"{trade_date[:4]}-{trade_date[4:6]}-{trade_date[6:]}"

    for _, row in pool_df.iterrows():
        ts_code = row["ts_code"]
        gm_sym = ts2gm(ts_code)
        try:
            df = history(symbol=gm_sym, frequency='1d',
                         start_time=gm_dt, end_time=gm_dt, df=True)
            if df is not None and not df.empty:
                r = df.iloc[0]
                results.append({
                    "ts_code": ts_code,
                    "gm_symbol": gm_sym,
                    "name": row.get("name", ""),
                    "T_close": float(r["close"]),
                    "T_vol": float(r["volume"]),  # 股
                    "circ_mv": row.get("circ_mv", 0),
                    "turnover_rate_f": row.get("turnover_rate_f", 0),
                    "Board_Type": "Weak",
                    "open_times": row.get("open_times", 0),
                    "last_time": row.get("last_time", ""),
                    "first_time": row.get("first_time", ""),
                })
            time.sleep(0.15)
        except Exception as e:
            print(f"      ⚠️ {ts_code}: {str(e)[:50]}")

    if not results:
        return pd.DataFrame()
    return pd.DataFrame(results)


def main():
    print()
    print("╔" + "═" * 68 + "╗")
    print("║       🌙 夜间雷达 — A股首板Weak猎物扫描                        ║")
    print("╚" + "═" * 68 + "╝")

    cfg = load_config()

    # ─── 输入日期 ───
    today = datetime.now().strftime("%Y%m%d")
    user_input = input(f"\n  请输入目标交易日 (默认={today}): ").strip()
    trade_date = user_input if user_input else today
    print(f"  目标日期: {trade_date}")

    # ─── 初始化 ───
    try:
        pro = init_tushare(cfg)
        init_goldminer(cfg)
    except Exception as e:
        print(f"  [✗] 初始化失败: {e}")
        return

    # ─── 获取交易日历 ───
    try:
        start_y = str(int(trade_date[:4]) - 1) + "0101"
        cal_df = pro.trade_cal(start_date=start_y, end_date=trade_date)
    except Exception as e:
        print(f"  [✗] 交易日历获取失败: {e}")
        cal_df = pd.DataFrame()

    # ─── 步骤1: 涨停清单 ───
    try:
        limit_df = get_today_limit_list(pro, trade_date)
    except Exception as e:
        print(f"  [✗] 涨停清单获取失败: {e}")
        return

    if limit_df.empty:
        print("  ❌ 无涨停数据, 退出")
        return

    # ─── 步骤2: 静态底座过滤 ───
    print(f"\n  [2] 静态底座过滤...")
    try:
        time.sleep(0.5)
        prev_limit = get_prev_limit_list(pro, trade_date, cal_df)
        time.sleep(0.5)
        basic_df = get_daily_basic(pro, trade_date)
        pool = filter_golden_base(limit_df, prev_limit, basic_df, cfg)
    except Exception as e:
        print(f"  [✗] 过滤异常: {e}")
        return

    if pool.empty:
        print("  ❌ 无符合条件的 Weak 首板, 明日空仓")
        # 写入空文件
        pd.DataFrame(columns=["gm_symbol","ts_code","name","T_close","T_vol"])\
          .to_csv("target_pool.csv", index=False)
        return

    # ─── 步骤3: 掘金日线补充 ───
    try:
        enriched = enrich_with_gm(pool, trade_date)
    except Exception as e:
        print(f"  [✗] 掘金数据异常: {e}")
        return

    if enriched.empty:
        print("  ❌ 掘金日线获取失败")
        return

    # ─── 步骤4: 输出 ───
    output_cols = ["gm_symbol", "ts_code", "name", "T_close", "T_vol",
                   "circ_mv", "turnover_rate_f", "Board_Type",
                   "open_times", "last_time", "first_time"]
    enriched[output_cols].to_csv("target_pool.csv", index=False, encoding="utf-8-sig")

    print(f"\n  {'=' * 68}")
    print(f"  📋 次日备选清单 ({len(enriched)} 只) -> target_pool.csv")
    print(f"  {'=' * 68}")
    print(f"  {'#':<4} {'代码':<14} {'掘金代码':<16} {'名称':<8} "
          f"{'收盘价':>8} {'成交量(万手)':>12} {'流通市值':>10}")
    print(f"  {'─' * 68}")

    for i, (_, row) in enumerate(enriched.iterrows()):
        name = str(row["name"])[:6]
        vol_wan = row["T_vol"] / 10000  # 股->万股≈万手(近似)
        mv_yi = row["circ_mv"] / 10000  # 万元->亿元
        print(f"  {i+1:<4} {row['ts_code']:<14} {row['gm_symbol']:<16} "
              f"{name:<8} {row['T_close']:>8.2f} {vol_wan:>12.1f} "
              f"{mv_yi:>9.1f}亿")

    print(f"\n  ✅ 已保存 target_pool.csv, 明早 09:29 启动 morning_sniper.py")
    print()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  用户中断")
    except Exception as e:
        print(f"\n  [FATAL] {e}")
        import traceback
        traceback.print_exc()
