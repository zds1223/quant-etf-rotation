"""
赞宇科技跌停分析 — Tick级成交解剖
"""
import yaml
import pandas as pd
import numpy as np
from datetime import datetime

LOG = "data/zanyu_analysis.txt"

def w(msg=""):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")

with open(LOG, "w", encoding="utf-8") as f:
    f.write("")

with open("config.yaml", "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
from gm.api import set_token, history, current
set_token(cfg["goldminer"]["token"])

today = datetime.now().strftime("%Y-%m-%d")
gm_sym = "SZSE.002637"

w(f"{'═'*70}")
w(f"  🔍 赞宇科技(002637.SZ) 跌停分析 — {datetime.now().strftime('%H:%M:%S')}")
w(f"{'═'*70}")

# 1) 实时快照
try:
    snap = current(symbols=gm_sym)
    s = snap[0]
    cur_price = float(s['price'])
    cur_open = float(s['open'])
    cur_high = float(s['high'])
    cur_low = float(s['low'])
    cum_vol = float(s['cum_volume'])
    cum_amt = float(s['cum_amount'])
    quotes = s['quotes']

    # 估算昨收（从涨跌幅反推，或用high/low推断）
    # 跌停价 = 昨收 * 0.9，涨停价 = 昨收 * 1.1
    # 如果当前是跌停，cur_price ≈ 昨收 * 0.9
    est_prev_close = cur_low / 0.9 if cur_low > 0 else cur_price / 0.9
    limit_down = round(est_prev_close * 0.9, 2)
    limit_up = round(est_prev_close * 1.1, 2)
    pct_chg = (cur_price - est_prev_close) / est_prev_close * 100

    w(f"\n  【实时状态】")
    w(f"  当前价: {cur_price:.2f}  估算昨收: {est_prev_close:.2f}")
    w(f"  涨跌幅: {pct_chg:+.2f}%")
    w(f"  今开: {cur_open:.2f}  最高: {cur_high:.2f}  最低: {cur_low:.2f}")
    w(f"  跌停价: {limit_down:.2f}  涨停价: {limit_up:.2f}")
    w(f"  累计成交: {cum_vol/10000:.1f}万股  金额: {cum_amt/100000000:.2f}亿")

    if abs(cur_price - limit_down) < 0.02:
        w(f"\n  🔴🔴🔴 确认跌停中！当前价={cur_price:.2f} ≈ 跌停价={limit_down:.2f}")
    elif abs(cur_price - cur_low) < 0.02:
        w(f"\n  🔴 在日内最低位附近")

    # 五档盘口
    if quotes and len(quotes) >= 5:
        total_bid = sum(q['bid_v'] for q in quotes)
        total_ask = sum(q['ask_v'] for q in quotes)

        w(f"\n  【五档盘口】")
        w(f"  {'卖/买':<6} {'价格':>8} {'挂单量':>10} {'金额(万)':>10}")
        w(f"  {'─'*40}")
        for i in range(4, -1, -1):
            q = quotes[i]
            amt = q['ask_p'] * q['ask_v'] / 10000
            w(f"  卖{i+1}    {q['ask_p']:>8.2f} {q['ask_v']:>10} {amt:>10.1f}")
        w(f"  {'─'*40}")
        for i in range(5):
            q = quotes[i]
            amt = q['bid_p'] * q['bid_v'] / 10000
            w(f"  买{i+1}    {q['bid_p']:>8.2f} {q['bid_v']:>10} {amt:>10.1f}")

        w(f"\n  买盘总量: {total_bid:>10}  卖盘总量: {total_ask:>10}")

        if total_bid > 0 and total_ask == 0:
            w(f"  → 卖盘清零! 纯买盘排队，可能要开板")
        elif total_ask > 0 and total_bid == 0:
            w(f"  → 🔴 买盘清零! 全是卖盘排队，死封跌停")
        elif total_bid > 0:
            ratio = total_ask / total_bid if total_bid > 0 else 999
            w(f"  卖/买比: {ratio:.2f}")
            if ratio > 5:
                w(f"  → 🔴 巨量卖盘碾压，跌停死封")
            elif ratio > 2:
                w(f"  → 🔴 卖压极重")

        # 跌停封单量
        if quotes[0]['bid_p'] <= limit_down + 0.01:
            seal_vol = total_bid
            seal_amt = seal_vol * cur_price / 10000
            w(f"\n  🔴 跌停封单: {seal_vol}股 ({seal_vol/10000:.1f}万股) ≈ {seal_amt:.0f}万元")

except Exception as e:
    w(f"  快照异常: {e}")
    cur_price = 0

# 2) 全部分钟线
try:
    bars = history(
        symbol=gm_sym, frequency='60s',
        start_time=f"{today} 09:30:00",
        end_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        df=True
    )

    if bars is not None and not bars.empty:
        bars = bars.sort_values('eob').reset_index(drop=True)
        n = len(bars)
        closes = bars['close'].values
        opens = bars['open'].values
        volumes = bars['volume'].values
        highs = bars['high'].values
        lows = bars['low'].values

        w(f"\n  【分钟线走势】 共{n}根")

        # 找关键转折点
        peak_idx = np.argmax(highs)
        peak_price = highs[peak_idx]
        trough_idx = np.argmin(lows)
        trough_price = lows[trough_idx]

        w(f"  日内最高: {peak_price:.2f} (第{peak_idx+1}分钟)")
        w(f"  日内最低: {trough_price:.2f} (第{trough_idx+1}分钟)")
        if peak_price > 0:
            drop = (trough_price - peak_price) / peak_price * 100
            w(f"  最大跌幅: {drop:.2f}% (从最高到最低)")

        # 逐分钟输出
        w(f"\n  {'时间':>8} {'开':>7} {'高':>7} {'低':>7} {'收':>7} {'量(万)':>7} {'走势'}")
        w(f"  {'─'*60}")

        for i, (_, b) in enumerate(bars.iterrows()):
            t_str = str(b['eob'])
            try:
                t_show = t_str[11:16]
            except:
                t_show = f"M{i+1}"

            bo, bh, bl, bc = float(b['open']), float(b['high']), float(b['low']), float(b['close'])
            bv = float(b['volume']) / 10000
            chg = (bc - bo) / bo * 100 if bo > 0 else 0

            # 走势可视化
            bar_len = int(abs(chg) * 2)
            if bc >= bo:
                vis = "▲" + "█" * min(bar_len, 10)
            else:
                vis = "▼" + "█" * min(bar_len, 10)

            # 标记关键分钟
            mark = ""
            if i == peak_idx:
                mark = " ← 日内最高"
            if i == trough_idx:
                mark = " ← 日内最低"
            if i == 0:
                mark = " ← 开盘"

            w(f"  {t_show:>8} {bo:>7.2f} {bh:>7.2f} {bl:>7.2f} {bc:>7.2f} {bv:>6.1f}  {vis}{mark}")

        # 成交量分布
        w(f"\n  【成交量分布】")
        total_vol = sum(volumes)

        # 分3段
        seg = n // 3
        if seg > 0:
            vol_seg1 = sum(volumes[:seg]) / total_vol * 100
            vol_seg2 = sum(volumes[seg:seg*2]) / total_vol * 100
            vol_seg3 = sum(volumes[seg*2:]) / total_vol * 100
            w(f"  前段(开盘): {vol_seg1:.1f}%  中段: {vol_seg2:.1f}%  后段(近期): {vol_seg3:.1f}%")

        # 找成交量最大的3根bar
        vol_sorted = sorted(range(n), key=lambda i: volumes[i], reverse=True)[:3]
        w(f"\n  成交量最大的3根分钟线:")
        for rank, idx in enumerate(vol_sorted):
            b = bars.iloc[idx]
            t_str = str(b['eob'])[11:16]
            bc = float(b['close'])
            bo = float(b['open'])
            bv = float(b['volume']) / 10000
            chg_pct = (bc - bo) / bo * 100 if bo > 0 else 0
            w(f"  #{rank+1} {t_str} 成交{bv:.1f}万股 涨跌{chg_pct:+.2f}% (大单{'砸盘' if chg_pct < -0.5 else '承接' if chg_pct > 0.5 else '换手'})")

        # 连跌分析
        max_streak = 0
        cur_streak = 0
        for i in range(1, n):
            if closes[i] < closes[i-1]:
                cur_streak += 1
                max_streak = max(max_streak, cur_streak)
            else:
                cur_streak = 0

        w(f"\n  最长连跌: {max_streak}根分钟线")

        # 跌停时间
        if cur_price > 0:
            limit_d = cur_price  # 当前如果就是跌停价
            for i in range(n):
                if lows[i] <= limit_d + 0.02:
                    t_str = str(bars.iloc[i]['eob'])[11:16]
                    w(f"  首次触及跌停价: 第{i+1}分钟 ({t_str})")
                    break

        # 分析跌停原因
        w(f"\n  {'═'*55}")
        w(f"  【跌停原因分析】")

        reasons = []

        # 开盘就低开
        first_bar = bars.iloc[0]
        open_gap = (float(first_bar['open']) - est_prev_close) / est_prev_close * 100
        if open_gap < -5:
            reasons.append(f"🔴 开盘大幅低开 {open_gap:.2f}%，可能有重大利空")
        elif open_gap < -2:
            reasons.append(f"🔴 开盘低开 {open_gap:.2f}%，抛压从竞价就开始")
        elif open_gap < 0:
            reasons.append(f"🟡 小幅低开 {open_gap:.2f}%")
        else:
            reasons.append(f"开盘平/高开 {open_gap:+.2f}%，盘中杀跌")

        # 成交量集中度
        if seg > 0 and vol_seg1 > 50:
            reasons.append("🔴 超50%成交量集中在开盘段，恐慌性抛售")
        
        # 大单砸盘
        big_dump = sum(1 for idx in vol_sorted if 
                       (float(bars.iloc[idx]['close']) - float(bars.iloc[idx]['open'])) / float(bars.iloc[idx]['open']) * 100 < -0.5)
        if big_dump >= 2:
            reasons.append(f"🔴 {big_dump}根大成交量分钟线为阴线，主力集中砸盘")

        # 连跌
        if max_streak >= 5:
            reasons.append(f"🔴 最长连跌{max_streak}根，空头完全控盘")

        # 振幅
        amplitude = (peak_price - trough_price) / est_prev_close * 100 if est_prev_close > 0 else 0
        if amplitude > 10:
            reasons.append(f"🔴 振幅{amplitude:.1f}%，天地板级别走势")

        if not reasons:
            reasons.append("需要结合消息面判断")

        for r in reasons:
            w(f"  • {r}")

        w(f"\n  【可能触发因素】(需核实消息面)")
        w(f"  • 业绩暴雷 / 利润预警")
        w(f"  • 大股东减持 / 解禁")
        w(f"  • 行业利空政策")
        w(f"  • 涉嫌违规被调查")
        w(f"  • 游资接力失败+情绪踩踏")
        w(f"  {'═'*55}")

except Exception as e:
    w(f"  K线分析异常: {e}")

w(f"\n{'═'*70}")
w(f"  分析完成 {datetime.now().strftime('%H:%M:%S')}")
w(f"{'═'*70}")
