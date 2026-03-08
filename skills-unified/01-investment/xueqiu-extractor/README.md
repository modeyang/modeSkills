# xueqiu-extractor - 雪球股票数据获取工具

雪球股票数据抓取工具，基于 pysnowball 开源库。

## 简介

此工具基于 pysnowball 库，提供雪球网股票数据的获取能力。支持实时行情、财务指标、资金流向、十大股东、机构评级等多种数据的获取。

**核心价值**:
- 📊 **数据丰富**: 涵盖行情、财务、资金、股东等多维度数据
- 🔓 **免费开放**: 基于开源库，无需付费
- ⚡ **实时数据**: 获取实时行情和资金流向
- 📈 **深度数据**: 支持财务指标和机构评级

## 功能特性

- ✅ 实时行情查询
- ✅ 财务指标获取
- ✅ 资金流向分析
- ✅ K 线数据下载
- ✅ 十大股东查询
- ✅ 机构评级获取
- ✅ 雪球热股榜

## 快速开始

### 安装依赖

```bash
# 进入技能目录
cd /root/clawd/skills/xueqiu-extractor

# 创建虚拟环境
uv venv && source .venv/bin/activate

# 安装 pysnowball
uv pip install git+https://github.com/uname-yang/pysnowball.git
```

### 配置 Cookie

```bash
# 加载 Cookie
source .env

# 或手动设置
export XUEQIU_COOKIE="your_cookie_here"
```

**获取 Cookie**:
1. 登录 https://xueqiu.com
2. 按 F12 打开开发者工具
3. 切换到 Network 标签
4. 刷新页面
5. 复制请求中的 Cookie

### 基本用法

```bash
# 获取实时行情
python3 xueqiu_tool.py quote SZ300017

# 获取行情详情
python3 xueqiu_tool.py detail SH600519

# 获取 K 线数据
python3 xueqiu_tool.py kline SZ000001 day 30

# 获取资金流向
python3 xueqiu_tool.py capital SZ300017

# 获取十大股东
python3 xueqiu_tool.py holders SZ300017

# 获取机构评级
python3 xueqiu_tool.py report SZ300017
```

## 使用示例

### 示例 1: 获取实时行情

```bash
python3 xueqiu_tool.py quote SZ300017
```

**预期输出**:
```
股票代码：SZ300017
股票名称：网宿科技
当前价格：12.34
涨跌幅：+2.5%
成交量：12345678
成交额：152345678.90
...
```

### 示例 2: 获取 K 线数据

```bash
# 获取 30 天日线数据
python3 xueqiu_tool.py kline SZ000001 day 30

# 获取 60 分钟线数据
python3 xueqiu_tool.py kline SZ000001 minute 60
```

### 示例 3: 获取资金流向

```bash
python3 xueqiu_tool.py capital SZ300017
```

**预期输出**:
```
股票代码：SZ300017
股票名称：网宿科技

资金流向:
- 主力资金：+1234.56 万元
- 散户资金：-567.89 万元
- 北向资金：+890.12 万元

近 5 日流向:
- 第 1 日：+100 万元
- 第 2 日：-50 万元
- ...
```

### 示例 4: 获取十大股东

```bash
python3 xueqiu_tool.py holders SZ300017
```

**预期输出**:
```
股票代码：SZ300017
股票名称：网宿科技
报告期：2023-12-31

十大股东:
1. 股东 1 - 持股 10.5%
2. 股东 2 - 持股 8.3%
3. 股东 3 - 持股 5.2%
...
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| XUEQIU_COOKIE | 雪球网 Cookie | 无 | 是 |
| TIMEOUT | 请求超时时间 | 30 | 否 |
| RETRY_COUNT | 重试次数 | 3 | 否 |

### Cookie 管理

Cookie 保存在 `.env` 文件中：

```bash
# .env 文件
XUEQIU_COOKIE="xq_a_token=xxx; xq_r_token=xxx; ..."
```

**Cookie 失效处理**:
1. 重新登录雪球网
2. 获取新的 Cookie
3. 更新 `.env` 文件
4. 验证：`python3 xueqiu_tool.py quote SZ300017`

## 输入输出

### 输入格式

- **股票代码**: 市场代码 + 6 位数字（如：`SZ300017`, `SH600519`）
- **K 线类型**: `day` (日线), `week` (周线), `month` (月线), `minute` (分钟线)
- **周期**: 数字，表示获取的周期数

### 输出格式

- **命令行输出**: 格式化的文本输出
- **JSON 格式**: 使用 `--json` 参数
- **CSV 格式**: 使用 `--csv` 参数

## 注意事项

⚠️ **重要提示**:
- Cookie 会失效，需定期更新
- 控制请求频率，避免被封禁
- 数据仅供参考，不构成投资建议

❌ **限制**:
- 依赖雪球网接口稳定性
- 部分数据需要登录
- 不支持高频请求

## 常见问题

### Q: Cookie 失效了怎么办？

A: 
1. 重新登录雪球网
2. 按 F12 获取新 Cookie
3. 更新 `.env` 文件

### Q: 获取数据失败怎么办？

A:
1. 检查 Cookie 是否有效
2. 检查网络连接
3. 降低请求频率
4. 查看错误日志

### Q: 支持哪些市场？

A: 支持 A 股（SH/SZ）、港股、美股

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，基于 pysnowball | mode |

## 相关技能

- [adata](../adata/README.md) - A 股数据获取
- [pywencai-skill](../pywencai-skill/README.md) - 同花顺问财查询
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
- 原项目：[pysnowball](https://github.com/uname-yang/pysnowball)

---

**技能评级**: ⭐⭐⭐⭐ 待评估  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
