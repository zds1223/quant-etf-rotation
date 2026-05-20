"""查看05-20备选池18只的板块共振"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, ".")

import pandas as pd
import tushare as ts
import yaml
import time

with open("config.yaml", "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)

ts_cfg = cfg["tushare"]
pro = ts.pro_api(ts_cfg["token"])
pro._DataApi__token = ts_cfg["token"]
pro._DataApi__http_url = ts_cfg["proxy_url"]

pool = pd.read_csv("target_pool.csv")
codes = pool["ts_code"].tolist()

# 获取行业+概念
print(f"备选池: {len(codes)} 只\n")

# 1) 从limit_list_d获取行业标签
time.sleep(0.3)
limit = pro.limit_list_d(trade_date="20260520", limit_type='U',
    fields='ts_code,name,industry,close,pct_chg,first_time,last_time,open_times')
limit = limit.drop_duplicates(subset=["ts_code"])
limit = limit[limit["ts_code"].isin(codes)]

# 2) 获取股票基本信息(所属行业+概念)
time.sleep(0.3)
stock_basic = pro.stock_basic(fields='ts_code,name,industry,market,list_date')
stock_info = stock_basic[stock_basic["ts_code"].isin(codes)]

# 合并
merged = pool.merge(limit[["ts_code","industry"]], on="ts_code", how="left")
merged = merged.merge(stock_info[["ts_code","market"]], on="ts_code", how="left")

print("=" * 80)
print("  05-20备选池 — 板块分析")
print("=" * 80)

print(f"\n  {'#':<3} {'代码':<12} {'名称':<8} {'形态':<5} {'行业':<12} {'收盘':>7}")
print(f"  {'─'*55}")
for i, (_, r) in enumerate(merged.iterrows()):
    name = str(r.get("name",""))[:6]
    ind = str(r.get("industry",""))[:10]
    bt = "W" if r["Board_Type"]=="Weak" else "S"
    print(f"  {i+1:<3} {r['ts_code']:<12} {name:<8} {bt:<5} {ind:<12} {r['T_close']:>7.2f}")

# 行业共振分析
print(f"\n{'─'*55}")
print("  行业分布:")
ind_counts = merged["industry"].value_counts()
for ind, cnt in ind_counts.items():
    if cnt >= 2:
        names = merged[merged["industry"]==ind][["ts_code","name"]].values
        stock_list = ", ".join([f"{c} {n[:6]}" for c, n in names])
        print(f"  🔥 {ind} ({cnt}只共振): {stock_list}")
    else:
        name_row = merged[merged["industry"]==ind].iloc[0]
        print(f"     {ind} (1只): {name_row['ts_code']} {str(name_row['name'])[:6]}")

# 3) 查概念板块(用ths_member获取同花顺概念)
print(f"\n{'─'*55}")
print("  概念标签追踪:")
concept_map = {}
for code in codes:
    try:
        time.sleep(0.35)
        df = pro.ths_member(ts_code=code, fields='ts_code,con_code,con_name')
        if df is not None and not df.empty:
            concepts = df["con_name"].tolist()[:8]
            concept_map[code] = concepts
            name = str(merged[merged["ts_code"]==code]["name"].values[0])[:6]
            print(f"  {code} {name}: {', '.join(concepts[:5])}")
    except Exception as e:
        print(f"  {code}: 概念获取失败 {str(e)[:30]}")

# 找概念交集
if concept_map:
    print(f"\n{'─'*55}")
    print("  概念共振 (>=2只共享):")
    from collections import Counter
    all_concepts = []
    for code, concepts in concept_map.items():
        for c in concepts:
            all_concepts.append(c)
    concept_freq = Counter(all_concepts)
    hot = [(c, n) for c, n in concept_freq.items() if n >= 2]
    hot.sort(key=lambda x: -x[1])

    for concept, freq in hot[:15]:
        members = [code for code, cs in concept_map.items() if concept in cs]
        member_names = []
        for m in members:
            n = str(merged[merged["ts_code"]==m]["name"].values[0])[:6] if len(merged[merged["ts_code"]==m]) > 0 else ""
            member_names.append(f"{m}({n})")
        print(f"  🔥 [{concept}] {freq}只: {', '.join(member_names)}")

print(f"\n完成!")
