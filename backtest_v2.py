"""
V2 补丁后策略回测 — 双轨决策树 + 动态涨跌幅 + 20cm纳入
=========================================================
严格复刻 night_radar V2 + morning_sniper V2 的全部逻辑
"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, ".")

import pandas as pd
import numpy as np
import time
from src.data_fetcher import DataFetcher, ts2gm, gm_date

# ═══════════════════════════════════════════════════════════════
# 策略规则 (与实盘脚本完全一致)
# ═══════════════════════════════════════════════════════════════

def get_limit_ratio(ts_code):
    code = ts_code.split(".")[0]
    if code.startswith("30") or code.startswith("68"):
        return 0.20
    return 0.10

def calc_limit_up(t_close, ts_code):
    ratio = get_limit_ratio(ts_code)
    return t_close * (1 + ratio - 0.005)

def is_bse(ts_code):
    code = ts_code.split(".")[0]
    return code.startswith("8") or code.startswith("4")

def tag_board(row):
    ot = int(row.get("open_times", 0)) if pd.notna(row.get("open_times")) else 0
    ft = str(row.get("first_time", ""))
    lt = str(row.get("last_time", ""))
    if ot == 0 and (ft < "103000" or ft < "10:30:00"):
        return "Strong"
    if ot >= 1:
        return "Weak"
    if lt >= "143000" or lt >= "14:30:00":
        return "Weak"
    return "Normal"

def classify_weak(premium, ar):
    if premium >= 0.06:
        return ("极端高开淘汰", False)
    if premium >= 0.03:
        if 0.08 <= ar < 0.15:
            return ("W-谨慎", True)
        return ("强势+AR不匹配", False)
    if 0.04 <= ar < 0.08:
        return ("W-最优", True)
    elif 0.08 <= ar < 0.15:
        return ("W-优质", True)
    return ("AR超范围", False)

def classify_strong(premium, ar):
    if premium < 0:
        return ("强板水下淘汰", False)
    if premium >= 0.06:
        return ("强板极端淘汰", False)
    if 0.04 <= ar < 0.08:
        return ("S-强更强", True)
    if ar >= 0.08:
        return ("强板爆量淘汰", False)
    return ("AR不足", False)


def main():
    print("=" * 85)
    print("  V2 补丁策略回测 — 双轨决策树 + 动态涨跌幅 + 20cm")
    print("  Weak: Premium<6% + AR 4%-15% | Strong: Premium 0-6% + AR 4%-8%")
    print("=" * 85)

    fetcher = DataFetcher()
    cal = fetcher.get_trade_calendar()
    print(f"\n  交易日: {len(cal)} ({cal[0]}~{cal[-1]})")

    all_signals = []
    stats = {"total_pool": 0, "bse_skip": 0, "no_bar": 0, "yizi": 0,
             "green": 0, "weak_pass": 0, "strong_pass": 0,
             "weak_fail": 0, "strong_fail": 0, "normal_skip": 0,
             "cm10_pass": 0, "cm20_pass": 0}

    for i, t_date in enumerate(cal[:-2]):
        t1_date = fetcher.get_next_trade_date(t_date, cal)
        if not t1_date:
            continue

        # 涨停清单
        limit_df = fetcher.get_limit_list(t_date)
        if limit_df.empty:
            continue

        # T-1
        idx = cal.index(t_date)
        prev_date = cal[idx - 1] if idx > 0 else None
        prev_limit = fetcher.get_limit_list(prev_date) if prev_date else pd.DataFrame()
        basic_df = fetcher.get_daily_basic(t_date)

        # ── 过滤(不排除20cm，排除北交所) ──
        pool = limit_df.copy()
        # 排除北交所
        pool = pool[~pool["ts_code"].apply(is_bse)]
        # 排除ST
        pool = pool[~pool["name"].str.contains("ST", case=False, na=False)]
        # 排除连板
        if not prev_limit.empty:
            pool = pool[~pool["ts_code"].isin(prev_limit["ts_code"])]
        # 合并基本面
        if not basic_df.empty:
            pool = pool.merge(basic_df[["ts_code", "turnover_rate_f", "circ_mv"]],
                               on="ts_code", how="left")
        else:
            pool["turnover_rate_f"] = None; pool["circ_mv"] = None
        # 市值 20~100亿, 换手 5~20%
        pool = pool[pool["circ_mv"].between(200000, 1000000, inclusive="both")]
        pool = pool[pool["turnover_rate_f"].between(5.0, 20.0, inclusive="both")]
        # 形态打标
        pool["Board_Type"] = pool.apply(tag_board, axis=1)
        # 只保留 Weak + Strong
        pool = pool[pool["Board_Type"].isin(["Weak", "Strong"])].copy()

        if pool.empty:
            continue

        stats["total_pool"] += len(pool)

        # ── 逐只执行决策树 ──
        for _, row in pool.iterrows():
            ts_code = row["ts_code"]
            board_type = row["Board_Type"]

            # T日掘金日线
            t_daily = fetcher.get_gm_daily(ts_code, t_date)
            if not t_daily or t_daily["volume"] == 0:
                continue
            t_close = t_daily["close"]
            t_vol = t_daily["volume"]

            # T+1首分钟bar
            t1_bar = fetcher.get_gm_first_bar(ts_code, t1_date)
            if not t1_bar:
                stats["no_bar"] += 1
                continue

            bar_open = t1_bar["bar_open"]
            bar_close = t1_bar["bar_close"]
            bar_vol = t1_bar["bar_vol"]

            # ① 防一字板 (动态涨停价)
            limit_up = calc_limit_up(t_close, ts_code)
            if bar_open >= limit_up:
                stats["yizi"] += 1
                continue

            # ② 首分钟收红
            if bar_close < bar_open:
                stats["green"] += 1
                continue

            # 因子
            premium = (bar_open - t_close) / t_close
            ar = bar_vol / t_vol if t_vol > 0 else 0
            buy_price = bar_close

            # ③ 双轨决策树
            if board_type == "Weak":
                rating, passed = classify_weak(premium, ar)
                if passed:
                    stats["weak_pass"] += 1
                else:
                    stats["weak_fail"] += 1
                    continue
            elif board_type == "Strong":
                rating, passed = classify_strong(premium, ar)
                if passed:
                    stats["strong_pass"] += 1
                else:
                    stats["strong_fail"] += 1
                    continue
            else:
                stats["normal_skip"] += 1
                continue

            # 10cm/20cm统计
            if get_limit_ratio(ts_code) == 0.20:
                stats["cm20_pass"] += 1
            else:
                stats["cm10_pass"] += 1

            # ④ T+2收盘价
            t2_data = fetcher.get_gm_t2_close(ts_code, t1_date)
            if not t2_data:
                continue

            t2_close = t2_data["t2_close"]
            trade_yield = (t2_close - buy_price) / buy_price
            win = 1 if trade_yield > 0.003 else 0

            all_signals.append({
                "T_date": t_date, "T1_date": t1_date,
                "ts_code": ts_code, "name": row.get("name", ""),
                "Board_Type": board_type, "Rating": rating,
                "Limit_Ratio": get_limit_ratio(ts_code),
                "T_close": t_close, "T1_Open": bar_open,
                "T1_Buy": buy_price, "T2_Close": t2_close,
                "Premium": premium, "AR": ar,
                "Trade_Yield": trade_yield, "Win": win,
            })

        if (i + 1) % 20 == 0:
            print(f"  [{i+1}/{len(cal)-2}] 信号累计: {len(all_signals)}")

    # ═══════════════════════════════════════════════════════════════
    # 汇总
    # ═══════════════════════════════════════════════════════════════
    if not all_signals:
        print("\n  无信号!")
        return

    df = pd.DataFrame(all_signals)
    df.to_csv("data/v2_backtest.csv", index=False, encoding="utf-8-sig")

    total = len(df)
    wins = int(df["Win"].sum())
    avg_ret = df["Trade_Yield"].mean() * 100

    print(f"\n{'=' * 85}")
    print(f"  V2 回测结果")
    print(f"{'=' * 85}")
    print(f"\n  漏斗统计:")
    print(f"    首板池总量:    {stats['total_pool']}")
    print(f"    无分钟数据:    {stats['no_bar']}")
    print(f"    一字板剔除:    {stats['yizi']}")
    print(f"    首分钟收绿:    {stats['green']}")
    print(f"    Weak通过:      {stats['weak_pass']}")
    print(f"    Weak淘汰:      {stats['weak_fail']}")
    print(f"    Strong通过:    {stats['strong_pass']}")
    print(f"    Strong淘汰:    {stats['strong_fail']}")
    print(f"    10cm信号:      {stats['cm10_pass']}")
    print(f"    20cm信号:      {stats['cm20_pass']}")

    print(f"\n  全局: N={total}, Win={wins} ({wins/total*100:.1f}%), "
          f"AvgRet={avg_ret:+.2f}%")

    # ── 按Rating分组 ──
    print(f"\n  {'─' * 70}")
    print(f"  按信号评级:")
    print(f"  {'─' * 70}")
    print(f"  {'评级':<14} {'N':>5} {'Win%':>7} {'AvgRet%':>9} {'累计收益%':>10}")
    print(f"  {'─' * 50}")

    for rating in ["W-最优", "W-优质", "W-谨慎", "S-强更强"]:
        sub = df[df["Rating"] == rating]
        if sub.empty: continue
        n = len(sub)
        w = sub["Win"].mean() * 100
        r = sub["Trade_Yield"].mean() * 100
        cum = sub["Trade_Yield"].sum() * 100  # 假设每笔等权
        print(f"  {rating:<14} {n:>5} {w:>6.1f}% {r:>+8.2f}% {cum:>+9.1f}%")

    # ── 按形态分组 ──
    print(f"\n  {'─' * 70}")
    print(f"  按形态:")
    for bt in ["Weak", "Strong"]:
        sub = df[df["Board_Type"] == bt]
        if sub.empty: continue
        print(f"    {bt}: N={len(sub)}, Win={sub['Win'].mean()*100:.1f}%, "
              f"Ret={sub['Trade_Yield'].mean()*100:+.2f}%")

    # ── 10cm vs 20cm ──
    print(f"\n  {'─' * 70}")
    print(f"  10cm vs 20cm:")
    for lr, label in [(0.10, "10cm(主板)"), (0.20, "20cm(创/科)")]:
        sub = df[df["Limit_Ratio"] == lr]
        if sub.empty: continue
        print(f"    {label}: N={len(sub)}, Win={sub['Win'].mean()*100:.1f}%, "
              f"Ret={sub['Trade_Yield'].mean()*100:+.2f}%")

    # ── Premium × Rating 交叉 ──
    print(f"\n  {'─' * 70}")
    print(f"  Premium × Rating 交叉 (T+2):")
    print(f"  {'─' * 70}")

    def prem_bucket(p):
        if p < 0: return "A.水下<0%"
        elif p < 0.03: return "B.温和0-3%"
        elif p < 0.06: return "C.强势3-6%"
        else: return "D.极端>6%"

    df["Prem_Bucket"] = df["Premium"].apply(prem_bucket)

    cross = df.groupby(["Prem_Bucket", "Rating"]).agg(
        N=("Trade_Yield", "count"),
        Win=("Win", "mean"),
        Ret=("Trade_Yield", "mean"),
    ).reset_index()
    cross = cross[cross["N"] >= 3].sort_values(["Prem_Bucket", "Rating"])

    print(f"  {'Premium':<14} {'Rating':<14} {'N':>5} {'Win%':>7} {'AvgRet%':>9}")
    print(f"  {'─' * 55}")
    for _, r in cross.iterrows():
        print(f"  {r['Prem_Bucket']:<14} {r['Rating']:<14} {int(r['N']):>5} "
              f"{r['Win']*100:>6.1f}% {r['Ret']*100:>+8.2f}%")

    # ── 模拟账户 ──
    print(f"\n  {'─' * 70}")
    print(f"  模拟账户 (10万本金, Weak=20%仓位, Strong=10%仓位)")
    print(f"  {'─' * 70}")

    capital = 100000.0
    max_cap = capital
    min_cap = capital
    monthly = {}

    for _, row in df.sort_values("T1_date").iterrows():
        pos_pct = 0.20 if row["Board_Type"] == "Weak" else 0.10
        pnl = capital * pos_pct * row["Trade_Yield"]
        capital += pnl
        max_cap = max(max_cap, capital)
        min_cap = min(min_cap, capital)
        # 月度统计
        month = str(row["T1_date"])[:6]
        if month not in monthly:
            monthly[month] = {"trades": 0, "pnl": 0}
        monthly[month]["trades"] += 1
        monthly[month]["pnl"] += pnl

    total_ret = (capital - 100000) / 100000 * 100
    max_dd = (min_cap - max_cap) / max_cap * 100

    print(f"\n  初始: 100,000 → 最终: {capital:,.0f} ({total_ret:+.2f}%)")
    print(f"  最大回撤: {max_dd:.2f}%")
    print(f"\n  月度明细:")
    print(f"  {'月份':<10} {'交易次数':>8} {'盈亏':>10} {'收益率%':>8}")
    cum_base = 100000.0
    for m, v in sorted(monthly.items()):
        mr = v["pnl"] / cum_base * 100
        cum_base += v["pnl"]
        print(f"  {m:<10} {v['trades']:>8} {v['pnl']:>+10.0f} {mr:>+7.2f}%")

    print(f"\n  完成! 结果已保存: data/v2_backtest.csv")


if __name__ == "__main__":
    main()
