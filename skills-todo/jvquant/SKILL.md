---
description: jvQuant 量化交易接口技能，提供 A 股/美股/港股的实时行情 (Level 1/2/10)、历史数据查询及智能语义搜索功能。
version: 1.0.0
usage:
  - 确保已安装 uv (pip install uv)
  - 配置 Token: 在 src/config.py 中设置或导出环境变量 JVQUANT_TOKEN
  - 运行行情订阅: uv run src/market_socket.py
  - 运行数据查询: uv run src/data_query.py
---

# jvQuant Skill

本技能封装了 jvQuant 的核心功能，帮助用户快速接入量化交易数据服务。

## 目录结构

- `src/`: 源代码目录
  - `config.py`: 配置文件，管理 Token 和日志级别
  - `market_socket.py`: WebSocket 实时行情订阅示例
  - `data_query.py`: 在线数据库与历史数据查询示例
  - `server_alloc.py`: 服务器分配辅助脚本
- `references/`: 参考文档
  - `api_docs.md`: API 接口说明与常量定义

## 功能列表

### 1. 实时行情 (WebSocket)
支持沪深 (ab)、美股 (us)、港股 (hk) 市场的实时行情订阅。
- Level 1 基础行情
- Level 2 十档/千档行情
- 逐笔成交/委托

### 2. 数据查询 (SQL Online)
- 历史分时/K线数据下载
- 智能语义选股 (如："市值大于20亿小于100亿")
- 基础信息查询 (可转债、行业分类等)

### 3. 交易接口
- 支持分配交易服务器
- (注：具体交易指令需参考官方完整文档，本技能提供连接基础)

## 快速开始

### 1. 安装依赖
在技能目录下运行：
```bash
uv sync
```

### 2. 配置 Token
编辑 `src/config.py` 或设置环境变量：
```bash
export JVQUANT_TOKEN="your_token_here"
```

### 3. 运行示例
```bash
# 订阅实时行情
uv run src/market_socket.py

# 查询历史数据
uv run src/data_query.py
```
