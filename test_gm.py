"""测试掘金量化 SDK 连接和数据获取"""
import sys
import traceback

# Redirect stdout/stderr to file for debugging
log_file = open('gm_test_output.txt', 'w', encoding='utf-8')

try:
    from gm.api import *
    log_file.write("gm.api imported OK\n")
    
    # Set token
    token = '53a63b86e78d1001947b6f3bc89487fc01a7b998'
    set_token(token)
    log_file.write(f"Token set: {token[:10]}...\n")
    
    # Test 1: Trading dates
    log_file.write("\n=== Test 1: Trading dates ===\n")
    try:
        dates = get_trading_dates('SHSE', '2024-01-01', '2024-01-10')
        log_file.write(f"OK! Dates: {dates}\n")
    except Exception as e:
        log_file.write(f"FAIL: {e}\n")
        traceback.print_exc(file=log_file)
    
    # Test 2: History daily
    log_file.write("\n=== Test 2: Daily bars ===\n")
    try:
        df = history(symbol='SHSE.600000', frequency='1d', 
                     start_time='2024-01-02', end_time='2024-01-05', df=True)
        if df is not None and len(df) > 0:
            log_file.write(f"OK! Shape: {df.shape}\n")
            log_file.write(f"Columns: {df.columns.tolist()}\n")
            log_file.write(f"{df.to_string()}\n")
        else:
            log_file.write(f"Empty result: {type(df)}\n")
    except Exception as e:
        log_file.write(f"FAIL: {e}\n")
        traceback.print_exc(file=log_file)
    
    # Test 3: 1-min bars (60s frequency)
    log_file.write("\n=== Test 3: 1-min bars ===\n")
    try:
        df = history(symbol='SHSE.600000', frequency='60s',
                     start_time='2024-01-03 09:25:00', end_time='2024-01-03 09:35:00', 
                     df=True)
        if df is not None and len(df) > 0:
            log_file.write(f"OK! Shape: {df.shape}\n")
            log_file.write(f"Columns: {df.columns.tolist()}\n")
            log_file.write(f"{df.to_string()}\n")
        else:
            log_file.write(f"Empty result: {type(df)}\n")
    except Exception as e:
        log_file.write(f"FAIL: {e}\n")
        traceback.print_exc(file=log_file)
    
    # Test 4: Tick data (最关键 - 集合竞价)
    log_file.write("\n=== Test 4: Tick data (auction) ===\n")
    try:
        df = history(symbol='SHSE.600000', frequency='tick',
                     start_time='2024-01-03 09:15:00', end_time='2024-01-03 09:30:00',
                     df=True)
        if df is not None and len(df) > 0:
            log_file.write(f"OK! Shape: {df.shape}\n")
            log_file.write(f"Columns: {df.columns.tolist()}\n")
            log_file.write(f"{df.head(10).to_string()}\n")
        else:
            log_file.write(f"Empty result: {type(df)}\n")
    except Exception as e:
        log_file.write(f"FAIL: {e}\n")
        traceback.print_exc(file=log_file)
    
    # Test 5: get_open_call_auction (专门的集合竞价接口)
    log_file.write("\n=== Test 5: get_open_call_auction ===\n")
    try:
        result = get_open_call_auction(symbols='SHSE.600000', 
                                        start_date='2024-01-03', 
                                        end_date='2024-01-03')
        log_file.write(f"Result type: {type(result)}\n")
        if result is not None:
            if hasattr(result, 'shape'):
                log_file.write(f"Shape: {result.shape}\n")
                log_file.write(f"{result.to_string()}\n")
            else:
                log_file.write(f"Value: {result}\n")
        else:
            log_file.write("None\n")
    except Exception as e:
        log_file.write(f"FAIL: {e}\n")
        traceback.print_exc(file=log_file)

except Exception as e:
    log_file.write(f"FATAL: {e}\n")
    traceback.print_exc(file=log_file)

log_file.write("\n=== DONE ===\n")
log_file.close()
print("Test complete. Check gm_test_output.txt")
