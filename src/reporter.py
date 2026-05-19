"""
统计输出模块 (Reporter)
============================
职责：
  1. T+1 涨停晋级判定
  2. 剔除 Premium <= 0 的脏数据
  3. Auction_Ratio 分箱
  4. 输出 Small_Cap / Large_Cap 两张独立二维透视表
"""

import pandas as pd
import numpy as np
import yaml


class Reporter:

    def __init__(self, config_path="config.yaml"):
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        bins_cfg = cfg["auction_bins"]
        self.bin_edges = bins_cfg["edges"]
        self.bin_labels = bins_cfg["labels"]
        self.output_dir = cfg["output"]["report_dir"]

    def judge_promotion(self, result_df, t1_limit_df):
        """判定 T+1 是否涨停晋级: 1=成功, 0=失败"""
        if result_df.empty:
            result_df["Promoted"] = pd.Series(dtype="int")
            return result_df
        if t1_limit_df is not None and not t1_limit_df.empty:
            t1_codes = set(t1_limit_df["ts_code"].unique())
            result_df["Promoted"] = result_df["ts_code"].apply(
                lambda x: 1 if x in t1_codes else 0)
        else:
            result_df["Promoted"] = 0
        return result_df

    def clean_and_bin(self, df):
        """剔除脏数据 + Auction_Ratio 分箱"""
        if df.empty:
            return df
        # 1. 剔除低开/平开 (Premium <= 0)
        df = df[df["Premium"] > 0].copy()
        if df.empty:
            return df
        # 2. 剔除一字涨停开盘 (Premium >= 9.9%，实盘买不进去)
        df = df[df["Premium"] < 0.099].copy()
        if df.empty:
            return df
        # 3. 剔除无竞价量数据 (Daily 回退的没有 Auction_Ratio)
        df = df.dropna(subset=["Auction_Ratio"])
        if df.empty:
            return df
        # 4. 分箱
        df["AR_Bucket"] = pd.cut(
            df["Auction_Ratio"],
            bins=self.bin_edges,
            labels=self.bin_labels,
            right=False,
        )
        return df

    def build_pivot(self, df, cap_type_label):
        """构建 Board_Type × AR_Bucket 的 N + WinRate 透视表"""
        sub = df[df["Cap_Type"] == cap_type_label].copy()
        if sub.empty:
            print(f"\n{'='*60}")
            print(f"  [{cap_type_label}] 无有效样本")
            print(f"{'='*60}")
            return None

        # 按 Board_Type × AR_Bucket 分组
        grouped = sub.groupby(["Board_Type", "AR_Bucket"], observed=False)
        agg = grouped.agg(
            N=("Promoted", "count"),
            Wins=("Promoted", "sum"),
        ).reset_index()

        agg["WinRate"] = (agg["Wins"] / agg["N"] * 100).round(1)
        agg["Cell"] = agg.apply(
            lambda r: f"N={int(r['N'])}, {r['WinRate']:.1f}%" if r["N"] > 0 else "-",
            axis=1,
        )

        pivot = agg.pivot(index="Board_Type", columns="AR_Bucket", values="Cell")
        # 确保行列顺序
        row_order = ["Strong", "Normal", "Weak"]
        pivot = pivot.reindex([r for r in row_order if r in pivot.index])
        pivot = pivot.reindex(columns=self.bin_labels)
        pivot = pivot.fillna("-")
        return pivot

    def print_report(self, all_data_df):
        """终极输出：两张独立透视表"""
        print("\n")
        print("=" * 70)
        print("  【A股低位首板 1进2 全景竞价多轨决杀】— EDA 因子探索结果")
        print("=" * 70)

        # 表一：Small_Cap
        print("\n" + "─" * 70)
        print("  表一：小盘股游资票 (Small_Cap, 20亿~100亿) T+1 连板胜率探针")
        print("  行=Board_Type | 列=Auction_Ratio区间")
        print("─" * 70)
        p1 = self.build_pivot(all_data_df, "Small_Cap")
        if p1 is not None:
            print(p1.to_string())
        else:
            print("  (无数据)")

        # 表二：Large_Cap
        print("\n" + "─" * 70)
        print("  表二：大盘股容量票 (Large_Cap, 100亿~400亿) T+1 连板胜率探针")
        print("  行=Board_Type | 列=Auction_Ratio区间")
        print("─" * 70)
        p2 = self.build_pivot(all_data_df, "Large_Cap")
        if p2 is not None:
            print(p2.to_string())
        else:
            print("  (无数据)")

        # 总体统计
        print("\n" + "─" * 70)
        total = len(all_data_df)
        promoted = all_data_df["Promoted"].sum() if "Promoted" in all_data_df.columns else 0
        print(f"  总样本数: {total} | 晋级成功: {int(promoted)} | 整体胜率: "
              f"{promoted/total*100:.1f}%" if total > 0 else "  无数据")
        print("=" * 70)

        return p1, p2
