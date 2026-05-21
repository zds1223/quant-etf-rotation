"""统计18只备选池当前涨跌状态"""
import yaml, time
import pandas as pd
from datetime import datetime

LOG = "data/pool_status.txt"
def w(msg=""):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")

with open(LOG, "w", encoding="utf-8") as f: f.write("")

with open("config.yaml", "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
from gm.api import set_token, current, history
set_token(cfg["goldminer"]["token"])

pool = pd.read_csv("target_pool.csv")
today = datetime.now().strftime("%Y-%m-%d")

w(f"{'═'*75}")
w(f"  📊 18只备选池实时状态 — {datetime.now().strftime('%H:%M:%S')}")
w(f"{'═'*75}")

results = []

for _, row in pool.iterrows():
    gm_sym = row["gm_symbol"]
    ts_code = row["ts_code"]
    name = str(row.get("name",""))[:6]
    t_close = float(row["T_close"])
    board_type = str(row.get("Board_Type",""))

    try:
        snap = current(symbols=gm_sym)
        if snap and len(snap) > 0:
            s = snap[0]
            cur = float(s['price'])
            pct = (cur - t_close) / t_close * 100

            limit_up = round(t_close * 1.10, 2)
            is_limit = abs(cur - limit_up) < 0.05

            results.append({
                "ts_code": ts_code, "name": name, "board_type": board_type,
                "t_close": t_close, "cur_price": cur, "pct": pct,
                "is_limit": is_limit
            })
    except Exception as e:
        results.append({
            "ts_code": ts_code, "name": name, "board_type": board_type,
            "t_close": t_close, "cur_price": 0, "pct": 0, "is_limit": False
        })
    time.sleep(0.05)

# 排序：涨幅从高到低
results.sort(key=lambda x: x["pct"], reverse=True)

# 分类
limit_up = [r for r in results if r["is_limit"]]
red_gt2 = [r for r in results if r["pct"] >= 2 and not r["is_limit"]]
red_lt2 = [r for r in results if 0 < r["pct"] < 2]
green = [r for r in results if r["pct"] <= 0]

# === 涨停 ===
w(f"\n  🔥 涨停封板: {len(limit_up)}只")
w(f"  {'─'*65}")
if limit_up:
    w(f"  {'代码':<12} {'名称':<8} {'形态':<6} {'当前价':>8} {'涨幅':>8}")
    for r in limit_up:
        w(f"  {r['ts_code']:<12} {r['name']:<8} {r['board_type']:<6} {r['cur_price']:>8.2f} {r['pct']:>+7.2f}%  🔥")
else:
    w(f"  (无)")

# === 红盘>2% ===
w(f"\n  🟢 红盘且>2%: {len(red_gt2)}只")
w(f"  {'─'*65}")
if red_gt2:
    w(f"  {'代码':<12} {'名称':<8} {'形态':<6} {'当前价':>8} {'涨幅':>8}")
    for r in red_gt2:
        w(f"  {r['ts_code']:<12} {r['name']:<8} {r['board_type']:<6} {r['cur_price']:>8.2f} {r['pct']:>+7.2f}%")
else:
    w(f"  (无)")

# === 红盘<2% ===
w(f"\n  🟡 红盘0~2%: {len(red_lt2)}只")
w(f"  {'─'*65}")
if red_lt2:
    for r in red_lt2:
        w(f"  {r['ts_code']:<12} {r['name']:<8} {r['board_type']:<6} {r['cur_price']:>8.2f} {r['pct']:>+7.2f}%")

# === 绿盘 ===
w(f"\n  🔴 绿盘: {len(green)}只")
w(f"  {'─'*65}")
if green:
    for r in green:
        w(f"  {r['ts_code']:<12} {r['name']:<8} {r['board_type']:<6} {r['cur_price']:>8.2f} {r['pct']:>+7.2f}%")

# 汇总
w(f"\n{'═'*75}")
w(f"  📊 汇总: 涨停{len(limit_up)} | 红>2%:{len(red_gt2)} | 红<2%:{len(red_lt2)} | 绿盘:{len(green)}")
avg_pct = sum(r['pct'] for r in results) / len(results) if results else 0
w(f"  📊 18只平均涨幅: {avg_pct:+.2f}%")

# 信号验证
w(f"\n  ── 信号验证 ──")
sniper_pass = ["603090.SH", "603353.SH"]  # 决策树通过的
for r in results:
    if r["ts_code"] in sniper_pass:
        tag = "✅ 决策树选中"
    else:
        tag = "❌ 决策树淘汰"
    if r["is_limit"]:
        tag += " → 涨停!"
    elif r["pct"] > 2:
        tag += f" → 赚{r['pct']:.1f}%"
    elif r["pct"] > 0:
        tag += f" → 小赚{r['pct']:.1f}%"
    else:
        tag += f" → 亏{r['pct']:.1f}%"

w(f"\n  决策树选中: {', '.join(sniper_pass)}")
hit = sum(1 for r in results if r['ts_code'] in sniper_pass and r['pct'] > 0)
w(f"  命中: {hit}/{len(sniper_pass)}")

w(f"\n{'═'*75}")
