"""
【黄金子集深度分析】— 多周期持仓衰减 + Premium正交增强
======================================================
黄金底座: Small_Cap + Weak + 防一字板 + 首分钟收红 + AR(4%-15%)
分析维度:
  1. Premium(开盘溢价率) 4分箱
  2. 持仓周期 T+2 ~ T+5 收益衰减曲线
"""

import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, ".")

import pandas as pd
import numpy as np
import os
import yaml

from src.data_fetcher import DataFetcher, ts2gm, gm_date


def get_multi_day_closes(fetcher, ts_code, t1_date, t1_buy):
    """
    获取 T+2 ~ T+5 收盘价 (掘金日线, iloc[1]~[4])
    返回 dict: {Y2, Y3, Y4, Y5, T2_close, T3_close, T4_close, T5_close,
                T2_date, T3_date, T4_date, T5_date}
    """
    # 先查DB缓存 (检查是否已有T+5数据)
    cached = fetcher.db.get_gm_t2_close(ts_code, t1_date)

    # 无论是否有T+2缓存, 都需要T+3~T+5, 所以直接走掘金API
    gm_sym = ts2gm(ts_code)
    gm_dt = gm_date(t1_date)
    from datetime import datetime, timedelta
    t1_dt = datetime.strptime(t1_date, "%Y%m%d")
    end_dt = t1_dt + timedelta(days=20)
    end_str = end_dt.strftime("%Y-%m-%d")

    try:
        df = fetcher._gm_history(
            symbol=gm_sym, frequency="1d",
            start_time=gm_dt, end_time=end_str, df=True
        )
    except Exception:
        return None

    if df is None or len(df) < 5:
        # 不足5根日线, 可能停牌退市
        return None

    df = df.sort_values("eob").reset_index(drop=True)

    result = {}
    for i, label in enumerate([2, 3, 4, 5], start=1):
        if i < len(df):
            close_val = float(df.iloc[i]["close"])
            eob_str = str(df.iloc[i]["eob"])[:10].replace("-", "")
            yield_val = (close_val - t1_buy) / t1_buy if t1_buy > 0 else np.nan
            result[f"T{label}_close"] = close_val
            result[f"T{label}_date"] = eob_str
            result[f"Y{label}"] = yield_val
        else:
            result[f"T{label}_close"] = np.nan
            result[f"T{label}_date"] = None
            result[f"Y{label}"] = np.nan

    return result


def main():
    print("=" * 80)
    print("  【黄金子集深度分析】多周期衰减 + Premium正交增强")
    print("  底座: Small_Cap + Weak + 防一字板 + 首分钟收红 + AR(4%-15%)")
    print("=" * 80)

    # ── 初始化 ──
    fetcher = DataFetcher()
    from src.tagger import Tagger
    from src.tick_analyzer import AuctionAnalyzer
    tagger = Tagger()
    analyzer = AuctionAnalyzer(fetcher)
    cal = fetcher.get_trade_calendar()

    print(f"\n  交易日: {len(cal)} ({cal[0]} ~ {cal[-1]})")

    # ══════════════════════════════════════════════════════════════
    # 步骤1: 收集黄金子集
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'─'*80}")
    print("  步骤1: 收集黄金子集 (逐日扫描)")
    print(f"{'─'*80}")

    golden_records = []
    total_first_board = 0
    total_v4_valid = 0

    for i, t_date in enumerate(cal[:-2]):
        t1_date = fetcher.get_next_trade_date(t_date, cal)
        if not t1_date:
            continue

        # 获取涨停清单
        limit_df = fetcher.get_limit_list(t_date)
        if limit_df.empty:
            continue

        # T-1排除连板
        idx = cal.index(t_date) if t_date in cal else -1
        prev_date = cal[idx - 1] if idx > 0 else None
        prev_limit = fetcher.get_limit_list(prev_date) if prev_date else pd.DataFrame()
        basic_df = fetcher.get_daily_basic(t_date)
        pool = fetcher.filter_first_board(limit_df, prev_limit, basic_df)
        if pool.empty:
            continue

        pool = tagger.tag_all(pool)
        total_first_board += len(pool)

        # ── 黄金子集过滤 ──
        for _, row in pool.iterrows():
            ts_code = row["ts_code"]

            # 条件1: Small_Cap
            cap_type = row.get("Cap_Type", "Unknown")
            if cap_type != "Small_Cap":
                continue

            # 条件2: Weak
            if row.get("Board_Type", "") != "Weak":
                continue

            # 获取T日掘金日线
            t_daily = fetcher.get_gm_daily(ts_code, t_date)
            if not t_daily or t_daily["close"] == 0 or t_daily["volume"] == 0:
                continue
            t_close = t_daily["close"]
            t_vol = t_daily["volume"]

            # 获取T+1首根分钟bar
            t1_bar = fetcher.get_gm_first_bar(ts_code, t1_date)
            if not t1_bar:
                continue

            t1_open = t1_bar["bar_open"]
            t1_buy = t1_bar["bar_close"]   # 09:31 close
            t1_bar_vol = t1_bar["bar_vol"]

            if t1_buy == 0:
                continue

            # 条件3: 防一字板
            limit_up = t_close * 1.095
            if t1_open >= limit_up:
                continue

            # 条件4: 首分钟收红 (close >= open)
            if t1_buy < t1_open:
                continue

            # 条件5: AR 4%-15%
            ar = t1_bar_vol / t_vol if t_vol > 0 else 0
            if ar < 0.04 or ar >= 0.15:
                continue

            # ── 通过全部5项过滤! ──
            total_v4_valid += 1

            # 计算Premium
            premium = (t1_open - t_close) / t_close

            golden_records.append({
                "ts_code": ts_code,
                "name": row.get("name", ""),
                "T_date": t_date,
                "T1_date": t1_date,
                "T_close": t_close,
                "T_vol": t_vol,
                "T1_Open": t1_open,
                "T1_Buy": t1_buy,
                "T1_bar_vol": t1_bar_vol,
                "AR": ar,
                "Premium": premium,
                "Board_Type": "Weak",
                "Cap_Type": "Small_Cap",
            })

        if (i + 1) % 20 == 0:
            print(f"    [{i+1}/{len(cal)-2}] 已扫描, 黄金样本累计: {len(golden_records)}")

    print(f"\n  扫描完成: 首板池 {total_first_board} -> 黄金子集 {len(golden_records)}")

    if not golden_records:
        print("  [ERROR] 无黄金样本, 退出")
        return

    gdf = pd.DataFrame(golden_records)

    # ══════════════════════════════════════════════════════════════
    # 步骤2: 获取多周期收盘价 (T+2 ~ T+5)
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'─'*80}")
    print(f"  步骤2: 获取 T+2 ~ T+5 收盘价 ({len(gdf)} 只)")
    print(f"{'─'*80}")

    y2_list, y3_list, y4_list, y5_list = [], [], [], []
    t2c_list, t3c_list, t4c_list, t5c_list = [], [], [], []
    t2d_list, t3d_list, t4d_list, t5d_list = [], [], [], []
    skip_count = 0

    for idx, row in gdf.iterrows():
        result = get_multi_day_closes(fetcher, row["ts_code"],
                                       str(row["T1_date"]), row["T1_Buy"])
        if result is None:
            y2_list.append(np.nan); y3_list.append(np.nan)
            y4_list.append(np.nan); y5_list.append(np.nan)
            t2c_list.append(np.nan); t3c_list.append(np.nan)
            t4c_list.append(np.nan); t5c_list.append(np.nan)
            t2d_list.append(None); t3d_list.append(None)
            t4d_list.append(None); t5d_list.append(None)
            skip_count += 1
            continue

        y2_list.append(result["Y2"]); y3_list.append(result["Y3"])
        y4_list.append(result["Y4"]); y5_list.append(result["Y5"])
        t2c_list.append(result["T2_close"]); t3c_list.append(result["T3_close"])
        t4c_list.append(result["T4_close"]); t5c_list.append(result["T5_close"])
        t2d_list.append(result["T2_date"]); t3d_list.append(result["T3_date"])
        t4d_list.append(result["T4_date"]); t5d_list.append(result["T5_date"])

        if (idx + 1) % 50 == 0:
            print(f"    [{idx+1}/{len(gdf)}] 已获取")

    gdf["Y2"] = y2_list; gdf["Y3"] = y3_list
    gdf["Y4"] = y4_list; gdf["Y5"] = y5_list
    gdf["T2_close"] = t2c_list; gdf["T3_close"] = t3c_list
    gdf["T4_close"] = t4c_list; gdf["T5_close"] = t5c_list
    gdf["T2_date"] = t2d_list; gdf["T3_date"] = t3d_list
    gdf["T4_date"] = t4d_list; gdf["T5_date"] = t5d_list

    # 剔除无效样本
    valid = gdf.dropna(subset=["Y2", "Y3", "Y4", "Y5"]).copy()
    print(f"\n  多周期获取完成: 有效 {len(valid)}/{len(gdf)} (skip={skip_count})")

    if valid.empty:
        print("  [ERROR] 无有效多周期数据")
        return

    # 保存原始数据
    os.makedirs("data", exist_ok=True)
    os.makedirs("output", exist_ok=True)
    valid.to_csv("data/golden_subset_full.csv", index=False, encoding="utf-8-sig")
    print(f"  已保存: data/golden_subset_full.csv")

    # ══════════════════════════════════════════════════════════════
    # 步骤3: Premium 分箱
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'─'*80}")
    print("  步骤3: Premium 分箱")
    print(f"{'─'*80}")

    def premium_bucket(p):
        if p < 0:
            return "水下低开(<0%)"
        elif p < 0.03:
            return "温和高开(0-3%)"
        elif p < 0.06:
            return "强势高开(3-6%)"
        else:
            return "极端高开(>6%)"

    valid["Prem_Bucket"] = valid["Premium"].apply(premium_bucket)

    bucket_order = ["水下低开(<0%)", "温和高开(0-3%)", "强势高开(3-6%)", "极端高开(>6%)"]
    prem_dist = valid["Prem_Bucket"].value_counts()
    for b in bucket_order:
        print(f"    {b}: {prem_dist.get(b, 0)} 只")

    # ══════════════════════════════════════════════════════════════
    # 步骤4: 终极升维透视输出
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'─'*80}")
    print("  步骤4: Alpha衰减生命周期表")
    print(f"{'─'*80}")

    # Win判定: Y > 0.003
    WIN_THR = 0.003
    valid["T2_Win"] = (valid["Y2"] > WIN_THR).astype(int)
    valid["T3_Win"] = (valid["Y3"] > WIN_THR).astype(int)
    valid["T4_Win"] = (valid["Y4"] > WIN_THR).astype(int)
    valid["T5_Win"] = (valid["Y5"] > WIN_THR).astype(int)

    # 分组统计
    stats = []
    for bucket in bucket_order:
        sub = valid[valid["Prem_Bucket"] == bucket]
        if sub.empty:
            stats.append({
                "Premium区间": bucket, "N": 0,
                "T2_Win%": np.nan, "T2_AvgRet": np.nan,
                "T3_Win%": np.nan, "T3_AvgRet": np.nan,
                "T4_Win%": np.nan, "T4_AvgRet": np.nan,
                "T5_Win%": np.nan, "T5_AvgRet": np.nan,
            })
            continue

        n = len(sub)
        stats.append({
            "Premium区间": bucket,
            "N": n,
            "T2_Win%": round(sub["T2_Win"].mean() * 100, 1),
            "T2_AvgRet": round(sub["Y2"].mean() * 100, 2),
            "T3_Win%": round(sub["T3_Win"].mean() * 100, 1),
            "T3_AvgRet": round(sub["Y3"].mean() * 100, 2),
            "T4_Win%": round(sub["T4_Win"].mean() * 100, 1),
            "T4_AvgRet": round(sub["Y4"].mean() * 100, 2),
            "T5_Win%": round(sub["T5_Win"].mean() * 100, 1),
            "T5_AvgRet": round(sub["Y5"].mean() * 100, 2),
        })

    # 全量行
    n_all = len(valid)
    stats.append({
        "Premium区间": "【全量汇总】",
        "N": n_all,
        "T2_Win%": round(valid["T2_Win"].mean() * 100, 1),
        "T2_AvgRet": round(valid["Y2"].mean() * 100, 2),
        "T3_Win%": round(valid["T3_Win"].mean() * 100, 1),
        "T3_AvgRet": round(valid["Y3"].mean() * 100, 2),
        "T4_Win%": round(valid["T4_Win"].mean() * 100, 1),
        "T4_AvgRet": round(valid["Y4"].mean() * 100, 2),
        "T5_Win%": round(valid["T5_Win"].mean() * 100, 1),
        "T5_AvgRet": round(valid["Y5"].mean() * 100, 2),
    })

    result_df = pd.DataFrame(stats)
    result_df = result_df.set_index("Premium区间")

    print("\n")
    print("=" * 95)
    print("  【黄金子集 Alpha衰减生命周期表】")
    print("  底座: Small_Cap + Weak + 防一字板 + 首分钟收红 + AR(4%-15%)")
    print("  买入: T+1 09:31首分钟close | 胜利: Yield > 0.3%")
    print("=" * 95)
    print()

    # 格式化输出
    header = (f"  {'Premium区间':<18} {'N':>5}  "
              f"{'T2_Win%':>8} {'T2_Ret':>8}  "
              f"{'T3_Win%':>8} {'T3_Ret':>8}  "
              f"{'T4_Win%':>8} {'T4_Ret':>8}  "
              f"{'T5_Win%':>8} {'T5_Ret':>8}")
    print(header)
    print(f"  {'─'*93}")

    for _, r in result_df.iterrows():
        name = r.name
        n = int(r["N"]) if r["N"] > 0 else 0
        if n == 0:
            print(f"  {name:<18} {n:>5}  {'—':>8} {'—':>8}  "
                  f"{'—':>8} {'—':>8}  {'—':>8} {'—':>8}  {'—':>8} {'—':>8}")
            continue
        line = f"  {name:<18} {n:>5}  "
        for period in ["T2", "T3", "T4", "T5"]:
            win = r[f"{period}_Win%"]
            ret = r[f"{period}_AvgRet"]
            win_s = f"{win:.1f}%" if pd.notna(win) else "—"
            ret_s = f"{ret:+.2f}%" if pd.notna(ret) else "—"
            line += f"{win_s:>8} {ret_s:>8}  "
        print(line)

    print(f"  {'─'*93}")

    # ══════════════════════════════════════════════════════════════
    # 步骤5: 衰减曲线可视化 (文字版)
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'─'*80}")
    print("  Alpha衰减趋势 (AvgRet% 随持仓天数变化)")
    print(f"{'─'*80}")

    for bucket in bucket_order:
        sub = valid[valid["Prem_Bucket"] == bucket]
        if sub.empty:
            continue
        vals = [sub["Y2"].mean()*100, sub["Y3"].mean()*100,
                sub["Y4"].mean()*100, sub["Y5"].mean()*100]
        bar_str = "  " + f"{bucket:<18} "
        for j, v in enumerate(vals):
            label = f"T+{j+2}"
            blocks = int(abs(v) / 0.3)  # 每0.3%一个block
            blocks = min(blocks, 20)
            if v >= 0:
                bar = "+" * blocks
                bar_str += f"{label}={v:+.2f}% |{'=' * blocks}> "
            else:
                bar = "-" * blocks
                bar_str += f"{label}={v:+.2f}% |{'=' * blocks}< "
        print(bar_str)

    # ══════════════════════════════════════════════════════════════
    # 步骤6: Premium × AR 交叉验证
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'─'*80}")
    print("  Premium × AR 交叉 (T+2收益)")
    print(f"{'─'*80}")

    valid["AR_Sub"] = pd.cut(valid["AR"], bins=[0.04, 0.08, 0.15],
                              labels=["4%-8%", "8%-15%"], right=False)

    cross = valid.groupby(["Prem_Bucket", "AR_Sub"], observed=False).agg(
        N=("Y2", "count"),
        Win=("T2_Win", "mean"),
        Ret=("Y2", "mean"),
    ).reset_index()

    print(f"\n  {'Premium':<18} {'AR区间':<10} {'N':>5} {'Win%':>8} {'AvgRet%':>10}")
    print(f"  {'─'*55}")
    for _, r in cross.iterrows():
        if r["N"] == 0:
            continue
        print(f"  {r['Prem_Bucket']:<18} {r['AR_Sub']:<10} {int(r['N']):>5} "
              f"{r['Win']*100:>7.1f}% {r['Ret']*100:>+9.2f}%")

    # ══════════════════════════════════════════════════════════════
    # 步骤7: 最优格子对账单
    # ══════════════════════════════════════════════════════════════
    print(f"\n{'─'*80}")
    print("  最优格子对账单 (温和高开 + AR=4%-8% 的全部样本)")
    print(f"{'─'*80}")

    best = valid[
        (valid["Prem_Bucket"] == "温和高开(0-3%)") &
        (valid["AR_Sub"] == "4%-8%")
    ].copy()

    if not best.empty:
        best = best.sort_values("T1_date")
        print(f"\n  {'T+1日期':<12} {'代码':<12} {'名称':<8} {'T_close':>8} "
              f"{'09:31买入':>10} {'T2卖出':>8} {'T3':>8} {'T4':>8} {'T5':>8} "
              f"{'AR%':>6} {'Prem%':>7} {'Y2%':>7}")
        print(f"  {'─'*115}")
        for _, r in best.iterrows():
            name = str(r.get("name", ""))[:6]
            print(f"  {str(r['T1_date']):<12} {r['ts_code']:<12} {name:<8} "
                  f"{r['T_close']:>8.2f} {r['T1_Buy']:>10.2f} "
                  f"{r['T2_close']:>8.2f} {r['T3_close']:>8.2f} "
                  f"{r['T4_close']:>8.2f} {r['T5_close']:>8.2f} "
                  f"{r['AR']*100:>5.1f}% {r['Premium']*100:>+6.2f}% "
                  f"{r['Y2']*100:>+6.2f}%")

        print(f"\n  该格子: N={len(best)}, "
              f"T2_Win={best['T2_Win'].mean()*100:.1f}%, "
              f"T2_Ret={best['Y2'].mean()*100:+.2f}%, "
              f"T3_Ret={best['Y3'].mean()*100:+.2f}%, "
              f"T4_Ret={best['Y4'].mean()*100:+.2f}%, "
              f"T5_Ret={best['Y5'].mean()*100:+.2f}%")
    else:
        print("  (无样本)")

    # 保存
    result_df.to_csv("output/golden_alpha_decay.csv", encoding="utf-8-sig")
    valid.to_csv("data/golden_subset_full.csv", index=False, encoding="utf-8-sig")
    print(f"\n  输出: output/golden_alpha_decay.csv")
    print("=" * 80)
    print("  完成!")


if __name__ == "__main__":
    main()
