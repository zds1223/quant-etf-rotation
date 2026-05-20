"""掘金量化 - 测试近期数据 + 集合竞价接口"""
import sys
import traceback
import inspect

logf = open('gm_test2_output.txt', 'w', encoding='utf-8')

try:
    from gm.api import *
    set_token('53a63b86e78d1001947b6f3bc89487fc01a7b998')

    # Test 1: 1-min bars (recent date - within 180 days)
    logf.write("=== Test 1: 1-min bars (recent: 2026-05-19) ===\n")
    try:
        df = history(symbol='SHSE.600000', frequency='60s',
                     start_time='2026-05-19 09:25:00', end_time='2026-05-19 09:35:00',
                     df=True)
        if df is not None and len(df) > 0:
            logf.write(f"OK! Shape: {df.shape}\n")
            logf.write(f"Columns: {df.columns.tolist()}\n")
            logf.write(f"{df.to_string()}\n")
            logf.write(f"\nvol unit check: first bar vol = {df.iloc[0]['volume']}\n")
        else:
            logf.write(f"Empty result\n")
    except Exception as e:
        logf.write(f"FAIL: {e}\n")

    # Test 2: Tick data (last 5 trading days)
    logf.write("\n=== Test 2: Tick data (recent: 2026-05-19 auction period) ===\n")
    try:
        df = history(symbol='SHSE.600000', frequency='tick',
                     start_time='2026-05-19 09:15:00', end_time='2026-05-19 09:30:00',
                     df=True)
        if df is not None and len(df) > 0:
            logf.write(f"OK! Shape: {df.shape}\n")
            logf.write(f"Columns: {df.columns.tolist()}\n")
            # Show auction period (09:25)
            logf.write(f"\nFull tick data:\n{df.to_string()}\n")
        else:
            logf.write(f"Empty result\n")
    except Exception as e:
        logf.write(f"FAIL: {e}\n")

    # Test 3: get_open_call_auction - check signature
    logf.write("\n=== Test 3: get_open_call_auction signature ===\n")
    try:
        sig = inspect.signature(get_open_call_auction)
        logf.write(f"Signature: {sig}\n")
        logf.write(f"Parameters: {list(sig.parameters.keys())}\n")
    except Exception as e:
        logf.write(f"Signature check fail: {e}\n")

    # Test 4: Try calling get_open_call_auction with correct params
    logf.write("\n=== Test 4: get_open_call_auction call ===\n")
    try:
        # Try positional or different param names
        result = get_open_call_auction('SHSE.600000', '2026-05-19')
        logf.write(f"Result type: {type(result)}\n")
        if result is not None:
            if hasattr(result, 'shape'):
                logf.write(f"Shape: {result.shape}\n")
                logf.write(f"Columns: {result.columns.tolist()}\n")
                logf.write(f"{result.to_string()}\n")
            elif isinstance(result, list):
                logf.write(f"List len: {len(result)}\n")
                for item in result[:5]:
                    logf.write(f"  {item}\n")
            else:
                logf.write(f"Value: {result}\n")
        else:
            logf.write("None\n")
    except Exception as e:
        logf.write(f"FAIL: {e}\n")

    # Test 5: Try with symbols list
    logf.write("\n=== Test 5: get_open_call_auction list ===\n")
    try:
        result = get_open_call_auction(['SHSE.600000'], '2026-05-19')
        logf.write(f"Result: {type(result)}\n")
        if result is not None:
            if hasattr(result, 'shape'):
                logf.write(f"{result.to_string()}\n")
            elif isinstance(result, list):
                for item in result[:3]:
                    logf.write(f"  {vars(item) if hasattr(item, '__dict__') else item}\n")
    except Exception as e:
        logf.write(f"FAIL: {e}\n")

except Exception as e:
    logf.write(f"FATAL: {e}\n")
    traceback.print_exc(file=log)

logf.write("\n=== DONE ===\n")
logf.close()
print("Done. Check gm_test2_output.txt")
