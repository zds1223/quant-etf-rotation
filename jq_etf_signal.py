# coding=utf-8
"""
ETF轮动信号扫描器 — 在聚宽"研究"模块运行
查看当前应该持有哪2只ETF
"""
import numpy as np
import math
from jqdata import *

# 精选25只候选ETF
all_etfs = {
    # === 科技 ===
    '159995.XSHE': '芯片',
    '512760.XSHG': '半导体',
    '515980.XSHG': '人工智能',
    '512720.XSHG': '计算机',
    '515880.XSHG': '通信5G',
    '515230.XSHG': '软件信创',
    # === 高端制造 ===
    '512660.XSHG': '军工',
    '515030.XSHG': '新能源车',
    '159981.XSHE': '能源化工',
    '516150.XSHG': '稀土',
    '159611.XSHE': '电力',
    '159213.XSHE': '机器人',
    # === 大消费 ===
    '512690.XSHG': '酒/白酒',
    '159992.XSHE': '创新药',
    '512010.XSHG': '医药',
    '159996.XSHE': '家电',
    # === 周期+金融 ===
    '512880.XSHG': '证券',
    '512800.XSHG': '银行',
    '512070.XSHG': '非银金融',
    '512400.XSHG': '有色金属',
    '515220.XSHG': '煤炭',
    # === 防守 ===
    '518880.XSHG': '黄金ETF',
    '511010.XSHG': '国债ETF',
    '510880.XSHG': '红利ETF',
}

def calc_score(etf, end_date, days=20):
    """Slope×R²评分"""
    prices = get_price(etf, end_date=end_date, count=days+5, fields=['close'])
    if prices is None or len(prices) < days:
        return None, None, None, None
    
    c = prices['close'].values[-days:]
    y = np.log(c)
    x = np.arange(len(y))
    
    slope, intercept = np.polyfit(x, y, 1)
    
    y_pred = slope * x + intercept
    ss_res = np.sum((y - y_pred) ** 2)
    ss_tot = np.sum((y - np.mean(y)) ** 2)
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0
    r2 = max(r2, 0)
    
    annualized = math.pow(math.exp(slope), 250) - 1
    
    ma20 = np.mean(c)
    above_ma20 = c[-1] > ma20
    
    # 评分
    if not above_ma20 or annualized <= 0:
        score = None
    else:
        score = annualized * max(r2, 0.1)
    
    return score, annualized, r2, above_ma20

# ===== 运行扫描 =====
from datetime import date
today = date.today().strftime('%Y-%m-%d')
print(f"📅 扫描日期: {today}")
print("=" * 80)

results = []
for etf, name in all_etfs.items():
    score, ann, r2, above = calc_score(etf, today)
    
    # 获取价格信息: 当前价, MA5, 昨收, 20日最高
    try:
        px = get_price(etf, end_date=today, count=25, fields=['close','high'])
        current = px['close'].values[-1]
        prev_close = px['close'].values[-2]
        ma5 = np.mean(px['close'].values[-5:])
        high_20d = np.max(px['high'].values[-20:])
        today_chg = (current - prev_close) / prev_close * 100
    except:
        current = ma5 = high_20d = today_chg = 0
        prev_close = 0
    
    results.append({
        'code': etf,
        'name': name,
        'score': score,
        'annualized': ann,
        'r2': r2,
        'above_ma20': above,
        'current': current,
        'ma5': ma5,
        'high_20d': high_20d,
        'today_chg': today_chg,
    })

# 按评分排序
valid = [r for r in results if r['score'] is not None and r['score'] > 0.05]
valid.sort(key=lambda x: x['score'], reverse=True)

invalid = [r for r in results if r['score'] is None or r['score'] <= 0.05]

def pad_cn(s, width):
    """中文对齐: 每个中文字符占2个宽度"""
    s = str(s)
    cn_count = sum(1 for c in s if '\u4e00' <= c <= '\u9fff' or c in '⭐✅⏳🟢🔴📖🎯📍📅')
    return s + ' ' * (width - len(s) - cn_count)

header = (f"{pad_cn('排名',6)}{pad_cn('名称',10)}{pad_cn('代码',16)}"
          f"{pad_cn('评分',8)}{pad_cn('年化',8)}{pad_cn('R²',6)}"
          f"{pad_cn('现价',10)}{pad_cn('今涨%',8)}{pad_cn('建议介入',10)}"
          f"{pad_cn('止损线',10)}{pad_cn('操作',14)}")

print(f"\n🟢 合格ETF (评分>0.05, 价格>MA20, 共{len(valid)}只):")
print(header)
print("-" * 100)
for i, r in enumerate(valid):
    action = "⭐买入" if i < 2 else ""
    entry = r['ma5']            # 建议介入价 = MA5
    stop = entry * 0.92         # 止损线 = 买入价×0.92(跌破8%卖出, 动态上移)
    
    if r['current'] <= entry * 1.01:
        timing = "✅可入"
    elif r['today_chg'] > 3:
        timing = "⏳等回调"
    else:
        timing = "✅可入"
    
    row = (f"{pad_cn(str(i+1),6)}{pad_cn(r['name'],10)}{pad_cn(r['code'],16)}"
           f"{r['score']:>6.3f}  {r['annualized']*100:>5.0f}%  {r['r2']:>5.2f}"
           f"  {r['current']:>8.3f}  {r['today_chg']:>+6.1f}%"
           f"  {entry:>8.3f}  {stop:>8.3f}    {action} {timing}")
    print(row)

print(f"\n🔴 不合格ETF (共{len(invalid)}只):")
for r in invalid:
    reason = "低于MA20" if not r['above_ma20'] else "动量为负" if (r['annualized'] or 0) <= 0 else "评分太低"
    print(f"  {pad_cn(r['name'],10)}{pad_cn(r['code'],16)}原因: {reason}")

print("\n" + "=" * 80)
print("📖 操作指南:")
if len(valid) >= 2:
    t1, t2 = valid[0], valid[1]
    print(f"  🎯 目标持仓: {t1['name']}({t1['code']}) + {t2['name']}({t2['code']}), 各50%")
    for t in [t1, t2]:
        if t['current'] <= t['ma5'] * 1.01:
            print(f"  ✅ {t['name']}: 当前价{t['current']:.3f} <= MA5({t['ma5']:.3f}), 可直接买入")
        elif t['today_chg'] > 3:
            print(f"  ⏳ {t['name']}: 今日涨{t['today_chg']:.1f}%, 建议等回调到{t['ma5']:.3f}附近再买")
        else:
            print(f"  ✅ {t['name']}: 当前价{t['current']:.3f}, 可买入")
    print(f"\n  📍 止损规则: 从买入后最高价回落8%即卖出(线只会上移不会下移)")
elif len(valid) == 1:
    print(f"  🎯 50%买入 {valid[0]['name']}, 50%买入黄金ETF")
else:
    print(f"  🎯 全仓黄金ETF(518880)")

