"""
打标模块 (Tagger)
============================
职责：
  1. Board_Type 形态打标：Strong / Normal / Weak
  2. Cap_Type 市值打标：Small_Cap / Large_Cap
"""

import pandas as pd
import yaml


class Tagger:
    """双维度切片标签器"""

    def __init__(self, config_path: str = "config.yaml"):
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.board_cfg = cfg["board_type"]
        self.cap_cfg = cfg["cap_type"]

    # ------------------------------------------------------------------
    # Board_Type 形态打标
    # ------------------------------------------------------------------
    def tag_board_type(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        根据 first_time, last_time, open_times 打标 Board_Type

        Rules:
          - Strong : first_time <= 10:30:00 且 open_times == 0
          - Weak   : last_time >= 14:30:00 或 open_times >= 1
          - Normal : 其余
        """
        if df.empty:
            df["Board_Type"] = pd.Series(dtype="str")
            return df

        strong_cutoff = self.board_cfg["strong_first_time_cutoff"]
        weak_cutoff = self.board_cfg["weak_last_time_cutoff"]
        weak_min_opens = self.board_cfg["weak_min_open_times"]

        def _normalize_time(raw):
            """将时间统一为 HH:MM:SS 格式
            处理: '95624' -> '09:56:24', '103000' -> '10:30:00', '14:30:00' -> '14:30:00'
            """
            s = str(raw).strip()
            if not s or s == "nan":
                return ""
            # 已经是 HH:MM:SS 格式
            if ":" in s:
                return s
            # 纯数字格式：补齐6位再切分
            s = s.zfill(6)
            return f"{s[0:2]}:{s[2:4]}:{s[4:6]}"

        def _classify(row):
            first_t = _normalize_time(row.get("first_time", ""))
            last_t = _normalize_time(row.get("last_time", ""))
            open_t = row.get("open_times", 0)

            # 容错：空值直接归 Normal
            if not first_t or not last_t:
                return "Normal"

            try:
                open_t = int(float(open_t))
            except (ValueError, TypeError):
                open_t = 0

            # Strong: 早封 + 无炸板
            if first_t <= strong_cutoff and open_t == 0:
                return "Strong"

            # Weak: 尾盘封板 或 有炸板
            if last_t >= weak_cutoff or open_t >= weak_min_opens:
                return "Weak"

            return "Normal"

        df["Board_Type"] = df.apply(_classify, axis=1)
        return df

    # ------------------------------------------------------------------
    # Cap_Type 市值打标
    # ------------------------------------------------------------------
    def tag_cap_type(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        根据 circ_mv 打标 Cap_Type

        Rules:
          - Small_Cap : 200,000 <= circ_mv < 1,000,000 (20亿~100亿)
          - Large_Cap : 1,000,000 <= circ_mv <= 4,000,000 (100亿~400亿)
        """
        if df.empty:
            df["Cap_Type"] = pd.Series(dtype="str")
            return df

        s_min = self.cap_cfg["small_cap_min"]
        s_max = self.cap_cfg["small_cap_max"]
        l_min = self.cap_cfg["large_cap_min"]
        l_max = self.cap_cfg["large_cap_max"]

        def _classify(mv):
            try:
                mv = float(mv)
            except (ValueError, TypeError):
                return "Unknown"
            if s_min <= mv < s_max:
                return "Small_Cap"
            elif l_min <= mv <= l_max:
                return "Large_Cap"
            else:
                return "Unknown"

        if "circ_mv" not in df.columns:
            df["Cap_Type"] = "Unknown"
            return df
        df["Cap_Type"] = df["circ_mv"].apply(_classify)
        return df

    # ------------------------------------------------------------------
    # 统一打标入口
    # ------------------------------------------------------------------
    def tag_all(self, df: pd.DataFrame) -> pd.DataFrame:
        """一次性完成 Board_Type + Cap_Type 双维度打标"""
        df = self.tag_board_type(df)
        df = self.tag_cap_type(df)
        return df
