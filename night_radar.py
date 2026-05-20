"""
╔══════════════════════════════════════════════════════════════════╗
║       🌙 夜间雷达 night_radar.py — V2 三补丁融合版             ║
║  运行时机: 每日收盘后 (15:30+)                                  ║
║  补丁1: 动态涨跌幅(10cm/20cm) + 排除北交所                     ║
║  补丁2: 信号池扩容(Weak+Strong双轨)                             ║
║  补丁3: 预计算 Limit_Up_Price 写入CSV供狙击端使用               ║
╚══════════════════════════════════════════════════════════════════╝
"""

import os
import sys
import time
import yaml
import pandas as pd
from datetime import datetime

if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')


def load_config(path="config.yaml"):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def init_tushare(cfg):
    """初始化 Tushare Pro"""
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
    from gm.api import set_token
    set_token(cfg["goldminer"]["token"])
    print(f"  [✓] 掘金终端 已连接")


def ts2gm(ts_code: str) -> str:
    code, market = ts_code.split(".")
    return f"{'SHSE' if market == 'SH' else 'SZSE'}.{code}"


# ═══════════════════════════════════════════════════════════════
# 补丁1: 动态涨跌幅识别
# ═══════════════════════════════════════════════════════════════
def get_limit_ratio(ts_code: str) -> float:
    """根据代码前缀判断涨跌幅限制
    30xxxx / 301xxx = 创业板 → 20%
    688xxx          = 科创板 → 20%
    00xxxx / 60xxxx = 主板   → 10%
    """
    code = ts_code.split(".")[0]
    if code.startswith("30") or code.startswith("68"):
        return 0.20
    return 0.10


def calc_limit_up_price(t_close: float, ts_code: str) -> float:
    """动态计算次日涨停价 (含5‰容差)"""
    ratio = get_limit_ratio(ts_code)
    # 涨停价 = T_close * (1 + ratio), 再打 0.5% 容差
    return t_close * (1 + ratio - 0.005)


def is_bse_stock(ts_code: str) -> bool:
    """判断是否为北交所 (8xxxxx / 4xxxxx)"""
    code = ts_code.split(".")[0]
    return code.startswith("8") or code.startswith("4")


def get_board_label(ts_code: str) -> str:
    """获取板块标签"""
    code = ts_code.split(".")[0]
    if code.startswith("30"):
        return "创业板20cm"
    elif code.startswith("68"):
        return "科创板20cm"
    elif code.startswith("00") or code.startswith("001"):
        return "深主板10cm"
    elif code.startswith("60"):
        return "沪主板10cm"
    return "其他"


# ═══════════════════════════════════════════════════════════════
# 数据获取
# ═══════════════════════════════════════════════════════════════
def get_today_limit_list(pro, trade_date):
    print(f"\n  [1] 拉取 {trade_date} 涨停清单...")
    df = pro.limit_list_d(
        trade_date=trade_date, limit_type='U',
        fields='ts_code,trade_date,name,close,pct_chg,fd_amount,'
               'first_time,last_time,open_times,up_stat,limit_times,industry'
    )
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.drop_duplicates(subset=["ts_code"], keep="first")
    print(f"      全市场涨停: {len(df)} 只")
    return df


def get_prev_limit_list(pro, trade_date, cal_df):
    open_dates = cal_df[cal_df["is_open"] == 1]["cal_date"].astype(str).tolist()
    open_dates.sort()
    try:
        idx = open_dates.index(trade_date)
        if idx > 0:
            time.sleep(0.5)
            return pro.limit_list_d(trade_date=open_dates[idx-1],
                                     limit_type='U', fields='ts_code,trade_date')
    except (ValueError, IndexError):
        pass
    return pd.DataFrame()


def get_daily_basic(pro, trade_date):
    time.sleep(0.5)
    df = pro.daily_basic(trade_date=trade_date,
                          fields='ts_code,trade_date,turnover_rate_f,circ_mv')
    return df if df is not None else pd.DataFrame()


# ═══════════════════════════════════════════════════════════════
# 补丁2: 信号池扩容 (Weak + Strong, 排除Normal)
# ═══════════════════════════════════════════════════════════════
def filter_pool(limit_df, prev_limit_df, basic_df):
    """
    过滤链:
      ① 排除北交所 (8/4开头)
      ② 排除 ST
      ③ 排除连板 (T-1也涨停)
      ④ 流通市值 20亿~100亿 (Small_Cap)
      ⑤ 换手率 5%~20%
      ⑥ 形态: 保留 Weak + Strong (排除 Normal)
    """
    df = limit_df.copy()
    before = len(df)

    # ① 北交所
    df = df[~df["ts_code"].apply(is_bse_stock)]

    # ② ST
    df = df[~df["name"].str.contains("ST", case=False, na=False)]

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

    # ④ 市值 20~100亿
    df = df[df["circ_mv"].between(200000, 1000000, inclusive="both")]

    # ⑤ 换手率 5~20%
    df = df[df["turnover_rate_f"].between(5.0, 20.0, inclusive="both")]

    # ⑥ 形态打标: Weak + Strong (不排除 Normal, 先全部打标)
    def tag_board(row):
        ot = row.get("open_times", 0)
        ot = int(ot) if pd.notna(ot) else 0
        ft = str(row.get("first_time", ""))
        lt = str(row.get("last_time", ""))

        # Strong: 10:30前封住 + 0次炸板
        if ot == 0 and ft < "103000" and ft < "10:30:00":
            return "Strong"
        # Weak: 炸板>=1 或 最后封板>=14:30
        if ot >= 1:
            return "Weak"
        if lt >= "143000" or lt >= "14:30:00":
            return "Weak"
        return "Normal"

    df["Board_Type"] = df.apply(tag_board, axis=1)

    # 只保留 Weak 和 Strong
    df = df[df["Board_Type"].isin(["Weak", "Strong"])].copy()

    after = len(df)
    bt = df["Board_Type"].value_counts()
    print(f"      过滤: {before} -> {after} 只 "
          f"(Weak={bt.get('Weak',0)}, Strong={bt.get('Strong',0)})")
    return df


def enrich_with_gm(pool_df, trade_date):
    """掘金日线补充 + 动态涨停价计算"""
    from gm.api import history
    print(f"\n  [3] 掘金日线 + 动态涨停价...")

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
                t_close = float(r["close"])
                t_vol = float(r["volume"])

                # 补丁1: 动态涨停价
                limit_up = calc_limit_up_price(t_close, ts_code)
                limit_ratio = get_limit_ratio(ts_code)
                board_label = get_board_label(ts_code)

                results.append({
                    "ts_code": ts_code,
                    "gm_symbol": gm_sym,
                    "name": row.get("name", ""),
                    "T_close": t_close,
                    "T_vol": t_vol,
                    "Limit_Up_Price": round(limit_up, 2),
                    "Limit_Ratio": limit_ratio,
                    "Board_Label": board_label,
                    "Board_Type": row.get("Board_Type", ""),
                    "circ_mv": row.get("circ_mv", 0),
                    "turnover_rate_f": row.get("turnover_rate_f", 0),
                    "open_times": row.get("open_times", 0),
                    "last_time": row.get("last_time", ""),
                    "first_time": row.get("first_time", ""),
                })
            time.sleep(0.15)
        except Exception as e:
            print(f"      ⚠️ {ts_code}: {str(e)[:50]}")

    return pd.DataFrame(results) if results else pd.DataFrame()


def main():
    print()
    print("╔" + "═" * 68 + "╗")
    print("║  🌙 夜间雷达 V2 — 动态涨跌幅 + Weak/Strong双轨              ║")
    print("╚" + "═" * 68 + "╝")

    cfg = load_config()

    today = datetime.now().strftime("%Y%m%d")
    user_input = input(f"\n  请输入目标交易日 (默认={today}): ").strip()
    trade_date = user_input if user_input else today
    print(f"  目标日期: {trade_date}")

    try:
        pro = init_tushare(cfg)
        init_goldminer(cfg)
    except Exception as e:
        print(f"  [✗] 初始化失败: {e}")
        return

    try:
        start_y = str(int(trade_date[:4]) - 1) + "0101"
        cal_df = pro.trade_cal(start_date=start_y, end_date=trade_date)
    except Exception as e:
        print(f"  [✗] 日历失败: {e}")
        cal_df = pd.DataFrame()

    try:
        limit_df = get_today_limit_list(pro, trade_date)
    except Exception as e:
        print(f"  [✗] 涨停清单失败: {e}")
        return

    if limit_df.empty:
        print("  ❌ 无涨停, 退出")
        return

    print(f"\n  [2] 过滤...")
    try:
        time.sleep(0.5)
        prev_limit = get_prev_limit_list(pro, trade_date, cal_df)
        time.sleep(0.5)
        basic_df = get_daily_basic(pro, trade_date)
        pool = filter_pool(limit_df, prev_limit, basic_df)
    except Exception as e:
        print(f"  [✗] 过滤异常: {e}")
        return

    if pool.empty:
        print("  ❌ 无符合条件标的, 明日空仓")
        pd.DataFrame().to_csv("target_pool.csv", index=False)
        return

    try:
        enriched = enrich_with_gm(pool, trade_date)
    except Exception as e:
        print(f"  [✗] 掘金异常: {e}")
        return

    if enriched.empty:
        print("  ❌ 掘金数据获取失败")
        return

    # 输出
    output_cols = ["gm_symbol", "ts_code", "name", "T_close", "T_vol",
                   "Limit_Up_Price", "Limit_Ratio", "Board_Label",
                   "Board_Type", "circ_mv", "turnover_rate_f",
                   "open_times", "last_time", "first_time"]
    enriched[output_cols].to_csv("target_pool.csv", index=False, encoding="utf-8-sig")

    print(f"\n  {'=' * 78}")
    print(f"  📋 次日备选清单 ({len(enriched)} 只) -> target_pool.csv")
    print(f"  {'=' * 78}")
    print(f"  {'#':<4} {'代码':<12} {'名称':<8} {'板块':<12} {'形态':<7} "
          f"{'收盘价':>8} {'涨停价':>8} {'成交(万)':>10}")
    print(f"  {'─' * 78}")

    for i, (_, row) in enumerate(enriched.iterrows()):
        name = str(row["name"])[:6]
        vol_wan = row["T_vol"] / 10000
        bt_color = "W" if row["Board_Type"] == "Weak" else "S"
        print(f"  {i+1:<4} {row['ts_code']:<12} {name:<8} {row['Board_Label']:<12} "
              f"{bt_color:<7} {row['T_close']:>8.2f} {row['Limit_Up_Price']:>8.2f} "
              f"{vol_wan:>10.1f}")

    # 统计
    weak_n = len(enriched[enriched["Board_Type"] == "Weak"])
    strong_n = len(enriched[enriched["Board_Type"] == "Strong"])
    cm10 = len(enriched[enriched["Limit_Ratio"] == 0.10])
    cm20 = len(enriched[enriched["Limit_Ratio"] == 0.20])
    print(f"\n  汇总: Weak={weak_n} Strong={strong_n} | 10cm={cm10} 20cm={cm20}")
    print(f"  ✅ 已保存, 明早 09:29 启动 morning_sniper.py")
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
