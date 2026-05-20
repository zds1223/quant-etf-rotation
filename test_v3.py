"""V4 快速测试 - 前3天"""
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, ".")
from src.data_fetcher import DataFetcher
from src.tagger import Tagger
from src.tick_analyzer import AuctionAnalyzer
from src.reporter import Reporter

fetcher = DataFetcher()
tagger = Tagger()
analyzer = AuctionAnalyzer(fetcher)
reporter = Reporter()

cal = fetcher.get_trade_calendar()
print(f"Trading days: {len(cal)} ({cal[0]} ~ {cal[-1]})")

results = []
for i in range(min(3, len(cal)-2)):
    t_date = cal[i]
    t1_date = cal[i+1]
    print(f"\n--- Day {i+1}: T={t_date} T+1={t1_date} ---")

    ll = fetcher.get_limit_list(t_date)
    prev_ll = fetcher.get_limit_list(cal[i-1]) if i > 0 else None
    basic = fetcher.get_daily_basic(t_date)
    pool = fetcher.filter_first_board(ll, prev_ll, basic)
    pool = tagger.tag_all(pool)
    print(f"  Pool: {len(pool)}")

    if not pool.empty:
        enriched = analyzer.extract_factors_v4(pool, t_date, t1_date)
        if not enriched.empty:
            results.append(enriched)
            print(f"  Sample row:")
            row = enriched.iloc[0]
            print(f"    {row['ts_code']}: T_close={row['T_close']:.2f}, "
                  f"T1_Open={row['T1_Open']:.2f}, T1_Buy={row['T1_Buy']:.2f}, "
                  f"T2_Close={row['T2_Close']:.2f}")
            print(f"    AR={row['AR']:.4f}, Trade_Yield={row['Trade_Yield']:+.4f}, "
                  f"Win={int(row['Win'])}")

if results:
    import pandas as pd
    all_data = pd.concat(results, ignore_index=True)
    cleaned = reporter.clean_and_bin(all_data)
    print(f"\nTotal: {len(all_data)}, Cleaned: {len(cleaned)}")
    if not cleaned.empty:
        print(f"Win rate: {cleaned['Win'].mean():.1%}")
        print(f"Avg yield: {cleaned['Trade_Yield'].mean():+.2%}")
