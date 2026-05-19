# A股低位首板 1进2 全景竞价多轨决杀

## 项目简介

本项目是一个面向 A 股市场的量化因子探索性数据分析 (EDA) 系统，专注于验证：

> **不同形态（强/弱板）以及不同市值大小的首板股票，其次日接力涨停晋级率，对"竞价爆量比"的敏感度截然不同。**

## 核心逻辑

1. **猎物提取**：遍历交易日，从涨停池中筛选符合条件的首板股
2. **双维度切片**：按形态 (Strong/Normal/Weak) 和市值 (Small_Cap/Large_Cap) 打标
3. **高频竞价因子**：通过 Tick 数据提取次日竞价溢价率和爆量比
4. **交叉统计**：输出 Board_Type × Auction_Ratio 的二维胜率矩阵

## 技术栈

- Python 3.10+
- Tushare Pro (10000 积分权限)
- Pandas / NumPy

## 快速开始

```bash
pip install -r requirements.txt
python main.py
```

## 目录结构

```
one-two/
├── config.yaml          # 全局配置
├── main.py              # 主入口
├── requirements.txt     # 依赖
├── src/
│   ├── data_fetcher.py  # 数据拉取模块
│   ├── tagger.py        # 打标模块
│   ├── tick_analyzer.py # 高频竞价因子
│   └── reporter.py      # 统计输出模块
├── data/                # 中间数据缓存
└── output/              # 分析结果
```
