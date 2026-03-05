# Xueqiu Extractor - 雪球数据抓取工具

基于 pysnowball 开源库，获取雪球股票数据。

## 快速开始

```bash
cd /root/clawd/skills/xueqiu-extractor

# 激活环境
source .venv/bin/activate

# 加载 Cookie 配置
source .env

# 使用
python3 xueqiu_tool.py quote SZ000001      # 实时行情
python3 xueqiu_tool.py detail SH600519      # 行情详情
python3 xueqiu_tool.py kline SZ000001       # K线数据
python3 xueqiu_tool.py indicator SZ000001    # 业绩指标
```

## Cookie 配置

Cookie 已保存在 `.env` 文件中。如需更新，请参考 [SKILL.md](./SKILL.md)。

## 常用命令速查

| 功能 | 命令 |
|------|------|
| 实时行情 | `quote <代码>` |
| 行情详情 | `detail <代码>` |
| K线数据 | `kline <代码> [周期] [数量]` |
| 业绩指标 | `indicator <代码>` |
| 利润表 | `income <代码>` |
| 资金流向 | `capital <代码>` |
| 机构评级 | `report <代码>` |
| 十大股东 | `top_holders <代码>` |
| 股票搜索 | `search <关键词>` |

## 完整文档

见 [SKILL.md](./SKILL.md)

## 待补充功能

- 雪球帖子内容抓取
- 评论和回复获取
- 大V观点跟踪
- 技术指标计算
- 数据导出 CSV/Excel
- 价格报警通知
