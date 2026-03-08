# pywencai-skill - 同花顺问财查询工具

同花顺问财自然语言查询工具，基于 pywencai 库。

## 简介

此工具基于 pywencai 库，提供同花顺问财的自然语言查询能力。你可以用中文自然语言查询股票数据、资金流向、技术选股等信息。

**核心价值**:
- 💬 **自然语言**: 用中文直接查询，无需学习复杂语法
- 📊 **数据丰富**: 支持行情、资金、财务、技术等多种数据
- 🔍 **智能选股**: 支持条件选股、策略回测
- ⚡ **实时数据**: 获取实时行情和资金流向

## 功能特性

- ✅ 自然语言查询
- ✅ 实时行情查询
- ✅ 资金流向分析
- ✅ 技术选股（涨停、MACD 金叉等）
- ✅ 基本面筛选（低 PE、高 ROE 等）
- ✅ 龙虎榜数据
- ✅ 概念板块查询

## 快速开始

### 安装依赖

```bash
# 进入技能目录
cd /root/clawd/skills/pywencai-skill

# 创建虚拟环境
uv venv && source .venv/bin/activate

# 安装 pywencai
uv pip install -e .
```

### 配置 Cookie

```bash
# Cookie 保存在 cookie.txt 文件
# 或设置环境变量
export WENCAI_COOKIE="your_cookie_here"
```

**获取 Cookie**:
1. 登录 https://www.iwencai.com
2. 按 F12 打开开发者工具
3. 切换到 Network 标签
4. 刷新页面
5. 复制请求中的 Cookie
6. 保存到 `cookie.txt` 文件

### 基本用法

```bash
# 查询基本行情
python3 wencai_tool.py quote 网宿科技

# 查询涨停股票
python3 wencai_tool.py limit_up

# 查询资金流向
python3 wencai_tool.py capital

# 查询概念板块
python3 wencai_tool.py industry 边缘计算

# 查询龙虎榜
python3 wencai_tool.py lhb

# 自定义查询
python3 wencai_tool.py query "网宿科技 资金流向"
```

## 使用示例

### 示例 1: 查询股票行情

```bash
python3 wencai_tool.py quote 网宿科技
```

**预期输出**:
```
股票名称：网宿科技
股票代码：300017
当前价格：12.34
涨跌幅：+2.5%
成交量：12345678
成交额：152345678.90
市盈率：25.6
市净率：3.2
...
```

### 示例 2: 查询涨停股票

```bash
python3 wencai_tool.py limit_up
```

**预期输出**:
```
涨停股票列表:
1. 股票 1 - 价格：10.00 - 涨幅：10.0%
2. 股票 2 - 价格：20.50 - 涨幅：10.0%
3. 股票 3 - 价格：15.80 - 涨幅：10.0%
...
```

### 示例 3: 查询资金流向

```bash
python3 wencai_tool.py capital
```

**预期输出**:
```
资金流向 Top10:
1. 股票 1 - 主力流入：+1234 万元
2. 股票 2 - 主力流入：+890 万元
3. 股票 3 - 主力流入：+567 万元
...
```

### 示例 4: 查询概念板块

```bash
python3 wencai_tool.py industry 边缘计算
```

**预期输出**:
```
边缘计算概念:
1. 网宿科技 - 300017 - +2.5%
2. 股票 2 - 代码 - +1.8%
3. 股票 3 - 代码 - +1.2%
...
```

### 示例 5: 自定义查询

```bash
python3 wencai_tool.py query "市盈率小于 20 且 ROE 大于 15%"
```

**预期输出**:
```
查询结果:
1. 股票 1 - PE: 15.2 - ROE: 18.5%
2. 股票 2 - PE: 12.8 - ROE: 20.3%
3. 股票 3 - PE: 18.5 - ROE: 16.2%
...
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| WENCAI_COOKIE | 同花顺问财 Cookie | 无 | 是 |
| TIMEOUT | 请求超时时间 | 30 | 否 |

### Cookie 管理

Cookie 保存在 `cookie.txt` 文件中：

```
your_cookie_string_here
```

**Cookie 失效处理**:
1. 重新登录同花顺问财
2. 获取新的 Cookie
3. 更新 `cookie.txt` 文件
4. 验证：`python3 wencai_tool.py quote 网宿科技`

## 预设查询命令

| 命令 | 功能 | 示例 |
|------|------|------|
| `quote <股票>` | 基本行情 | `quote 网宿科技` |
| `limit_up` | 涨停股票 | `limit_up` |
| `limit_down` | 跌停股票 | `limit_down` |
| `pe_low` | 低 PE 股票 | `pe_low` |
| `roe_high` | 高 ROE 股票 | `roe_high` |
| `capital` | 资金流向 | `capital` |
| `lhb` | 龙虎榜 | `lhb` |
| `industry <概念>` | 概念板块 | `industry 边缘计算` |
| `query <查询>` | 自定义查询 | `query "网宿科技 资金流向"` |

## 注意事项

⚠️ **重要提示**:
- Cookie 会失效，需定期更新
- 控制请求频率，避免被封禁
- 查询结果仅供参考，不构成投资建议

❌ **限制**:
- 依赖同花顺接口稳定性
- 部分数据需要登录
- 不支持高频请求

## 常见问题

### Q: Cookie 失效了怎么办？

A: 
1. 重新登录同花顺问财
2. 按 F12 获取新 Cookie
3. 更新 `cookie.txt` 文件

### Q: 查询失败怎么办？

A:
1. 检查 Cookie 是否有效
2. 检查网络连接
3. 检查查询语句是否正确
4. 查看错误日志

### Q: 支持哪些查询类型？

A: 支持行情、资金、财务、技术、龙虎榜、概念板块等多种查询

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，基于 pywencai | mode |

## 相关技能

- [adata](../adata/README.md) - A 股数据获取
- [xueqiu-extractor](../xueqiu-extractor/README.md) - 雪球数据获取
- [stock-analyst](../stock-analyst/README.md) - 股票技术分析
- [china-stock-analysis](../china-stock-analysis/README.md) - A 股价值投资分析

## 贡献指南

欢迎提交 Issue 和 Pull Request！

1. Fork 本仓库
2. 创建功能分支
3. 提交更改
4. 推送到分支
5. 创建 Pull Request

## 许可证

MIT License

## 联系方式

- 作者：mode
- GitHub: [@modeyang](https://github.com/modeyang)
- 原项目：[pywencai](https://github.com/pywencai/pywencai)

---

**技能评级**: ⭐⭐⭐⭐ 待评估  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
