"""探测 current() 返回结构"""
import yaml
from gm.api import set_token, current

with open("config.yaml", "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
set_token(cfg["goldminer"]["token"])

out = open("data/current_test.txt", "w", encoding="utf-8")
try:
    s = current(symbols='SHSE.603090')
    out.write(f"type: {type(s)}\n")
    if isinstance(s, list) and len(s) > 0:
        item = s[0]
        out.write(f"item type: {type(item)}\n")
        out.write(f"keys: {list(item.keys())}\n")
        for k in item.keys():
            out.write(f"  {k} = {item[k]}\n")
    else:
        out.write(f"raw: {s}\n")
except Exception as e:
    out.write(f"error: {e}\n")
out.close()
