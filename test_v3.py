"""快速测试 V3 管线 - 前2天"""
import sys, os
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

for i in range(min(2, len(cal)-1)):
    t_date = cal[i]
    t1_date = cal[i+1]
    print(f"\n--- Day {i+1}: T={t_date} T+1={t1_date} ---")
    
    ll = fetcher.get_limit_list(t_date)
    print(f"  Limit list: {len(ll)}")
    
    prev_ll = fetcher.get_limit_list(cal[i-1]) if i > 0 else None
    basic = fetcher.get_daily_basic(t_date)
    pool = fetcher.filter_first_board(ll, prev_ll, basic)
    pool = tagger.tag_all(pool)
    print(f"  First board pool: {len(pool)}")
    
    if not pool.empty:
        enriched = analyzer.extract_auction_factors(pool, t_date, t1_date)
        if not enriched.empty:
            t1_ll = fetcher.get_limit_list(t1_date)
            enriched = reporter.judge_promotion(enriched, t1_ll)
            promoted = int(enriched["Promoted"].sum())
            print(f"  Enriched: {len(enriched)}, Promoted: {promoted}")
            ar = enriched["Auction_Ratio"].dropna()
            if not ar.empty:
                print(f"  Auction_Ratio: [{ar.min():.4f}, {ar.max():.4f}] median={ar.median():.4f}")
