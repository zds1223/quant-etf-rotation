"""
统计输出模块 (Reporter) — V4: 绝对期望收益矩阵 + 对账单
========================================================
变更:
  1. 不再用 Promoted/limit_list 判断晋级, 改用 Trade_Yield 绝对收益
  2. Win 判定: Trade_Yield > 0.3% (覆盖手续费)
  3. 每格输出 3 指标: N, Win%, AvgRet%
  4. 新增对账单 (从 Small_Cap+Weak+AR>15% 随机抽5只)
"""

import pandas as pd
import numpy as np
import yaml
import random


class Reporter:

    def __init__(self, config_path="config.yaml"):
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        bins_cfg = cfg["auction_bins"]
        self.bin_edges = bins_cfg["edges"]
        self.bin_labels = bins_cfg["labels"]
        self.output_dir = cfg["output"]["report_dir"]
        self.win_threshold = cfg.get("trade", {}).get("win_threshold", 0.003)

    def clean_and_bin(self, df):
        """V4 清洗 + 分箱 (不再用 Promoted/晋级判定)"""
        if df.empty:
            return df

        before = len(df)

        # 1. 必须有 Trade_Yield 和 AR
        df = df.dropna(subset=["Trade_Yield", "AR"]).copy()

        # 2. 分箱 AR
        df["AR_Bucket"] = pd.cut(
            df["AR"],
            bins=self.bin_edges,
            labels=self.bin_labels,
            right=False,
        )

        after = len(df)
        print(f"  清洗: {before} -> {after} (剔除 {before-after} 条无效)")
        return df

    def build_pivot_v4(self, df, cap_type_label):
        """V4 三维矩阵: N + Win% + AvgRet%"""
        sub = df[df["Cap_Type"] == cap_type_label].copy()
        if sub.empty:
            print(f"\n{'='*60}")
            print(f"  [{cap_type_label}] 无有效样本")
            print(f"{'='*60}")
            return None

        grouped = sub.groupby(["Board_Type", "AR_Bucket"], observed=False)
        agg = grouped.agg(
            N=("Trade_Yield", "count"),
            Wins=("Win", "sum"),
            AvgRet=("Trade_Yield", "mean"),
        ).reset_index()

        agg["WinPct"] = (agg["Wins"] / agg["N"] * 100).round(1)
        agg["AvgRetPct"] = (agg["AvgRet"] * 100).round(2)

        # 构造展示内容: 纵向3行
        def _cell(r):
            if r["N"] == 0:
                return "-"
            return (f"N={int(r['N'])}\n"
                    f"Win={r['WinPct']:.1f}%\n"
                    f"Ret={r['AvgRetPct']:+.2f}%")

        agg["Cell"] = agg.apply(_cell, axis=1)

        pivot = agg.pivot(index="Board_Type", columns="AR_Bucket", values="Cell")
        row_order = ["Strong", "Normal", "Weak"]
        pivot = pivot.reindex([r for r in row_order if r in pivot.index])
        pivot = pivot.reindex(columns=self.bin_labels)
        pivot = pivot.fillna("-")
        return pivot

    def print_report(self, all_data_df):
        """终极输出: V4 期望值矩阵"""
        print("\n")
        print("=" * 75)
        print("  【A股低位首板 1进2 — 09:31右侧确认 T+2收盘结算】V4 EDA")
        print("=" * 75)

        # 总体统计
        total = len(all_data_df)
        wins = int(all_data_df["Win"].sum())
        avg_ret = all_data_df["Trade_Yield"].mean() * 100
        print(f"\n  总样本: {total} | Win(>{self.win_threshold*100:.1f}%): "
              f"{wins} ({wins/total*100:.1f}%) | "
              f"全局平均收益: {avg_ret:+.2f}%")

        # 表一: Small_Cap
        print("\n" + "-" * 75)
        print("  表一: 小盘股 (Small_Cap, 20亿~100亿)")
        print("  买入=T+1首分钟close(09:31) | 卖出=T+2收盘")
        print("  行=Board_Type | 列=AR区间 | 格内: N / Win% / AvgRet%")
        print("-" * 75)
        p1 = self.build_pivot_v4(all_data_df, "Small_Cap")
        if p1 is not None:
            self._print_pivot_aligned(p1)
        else:
            print("  (无数据)")

        # 表二: Large_Cap
        print("\n" + "-" * 75)
        print("  表二: 大盘股 (Large_Cap, 100亿~400亿)")
        print("  买入=T+1首分钟close(09:31) | 卖出=T+2收盘")
        print("  行=Board_Type | 列=AR区间 | 格内: N / Win% / AvgRet%")
        print("-" * 75)
        p2 = self.build_pivot_v4(all_data_df, "Large_Cap")
        if p2 is not None:
            self._print_pivot_aligned(p2)
        else:
            print("  (无数据)")

        # 对账单: Small_Cap + Weak + AR>15%
        print("\n" + "-" * 75)
        print("  对账单: Small_Cap + Weak + AR>15% 随机抽5只")
        print("-" * 75)
        self._print_audit_trail(all_data_df)

        print("=" * 75)
        return p1, p2

    def _print_pivot_aligned(self, pivot):
        """打印对齐的三行式透视表"""
        col_width = 18
        # 表头
        header = f"{'Board_Type':<12}"
        for label in self.bin_labels:
            header += f"{label:>{col_width}}"
        print(header)
        print("-" * (12 + col_width * len(self.bin_labels)))

        for bt in pivot.index:
            row_data = pivot.loc[bt]
            # 拆成3行
            lines = [[], [], []]
            for label in self.bin_labels:
                cell = str(row_data.get(label, "-"))
                parts = cell.split("\n")
                for i in range(3):
                    if i < len(parts):
                        lines[i].append(parts[i])
                    else:
                        lines[i].append("")

            # 第一行带 Board_Type
            line1 = f"{bt:<12}"
            for v in lines[0]:
                line1 += f"{v:>{col_width}}"
            print(line1)

            # 第二、三行缩进
            for i in [1, 2]:
                line = f"{'':12}"
                for v in lines[i]:
                    line += f"{v:>{col_width}}"
                print(line)

            print()  # 组间空行

    def _print_audit_trail(self, df):
        """从 Small_Cap + Weak + AR>15% 随机抽5只打印对账单"""
        pool = df[
            (df["Cap_Type"] == "Small_Cap") &
            (df["Board_Type"] == "Weak") &
            (df["AR"] >= 0.15)
        ].copy()

        if pool.empty:
            print("  (无符合条件的样本)")
            return

        random.seed(42)
        n = min(5, len(pool))
        sample = pool.sample(n=n, random_state=42)

        print(f"  {'T+1日期':<12} {'代码':<12} {'名称':<8} {'T日形态':<8} "
              f"{'09:31买入':>10} {'T+2卖出':>10} {'首分AR%':>8} {'净收益%':>8}")
        print(f"  {'-'*86}")

        for _, row in sample.iterrows():
            name = str(row.get("name", "?"))[:6]
            ar_pct = row["AR"] * 100
            yield_pct = row["Trade_Yield"] * 100
            print(f"  {str(row['T1_date']):<12} {row['ts_code']:<12} {name:<8} "
                  f"{row['Board_Type']:<8} "
                  f"{row['T1_Buy']:>10.2f} {row['T2_Close']:>10.2f} "
                  f"{ar_pct:>7.2f}% {yield_pct:>+7.2f}%")

        # 统计
        pool_avg = pool["Trade_Yield"].mean() * 100
        pool_win = (pool["Win"].sum() / len(pool)) * 100
        print(f"\n  该子池全量: N={len(pool)}, Win={pool_win:.1f}%, "
              f"AvgRet={pool_avg:+.2f}%")
