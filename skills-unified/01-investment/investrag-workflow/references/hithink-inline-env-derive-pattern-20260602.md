# hithink 内联 env Derive 模式（2026-06-02 验证）

## 核心结论

**hithink CLI 在 execute_code 中可用**——之前 memory 标记"hithink CLI全返401"是过时的。2026-06-02 韬定律h公司局入库时，用内联 env dict 成功调用，返回 6 只韬定律核心标的。

## 正确调用模板

```python
import subprocess, os, json

# 必须从 ~/.hermes/.env 显式注入，subprocess 不继承 hermes .env
env = {}
with open(os.path.expanduser("~/.hermes/.env")) as f:
    for line in f:
        line = line.strip()
        if '=' in line and not line.startswith('#'):
            k, v = line.split('=', 1)
            env[k.strip()] = v.strip()

# 调用 hithink（路径在 ~/agent_knb/skills/hithink-basicinfo-query/）
r = subprocess.run(
    ['python3', '/Users/yanggenxing/agent_knb/skills/hithink-basicinfo-query/scripts/cli.py',
     '--query', '韬定律', '--limit', '10'],
    capture_output=True, text=True, env={**os.environ, **env}, timeout=60
)
data = json.loads(r.stdout)
# data['code_count'] 是匹配公司数
# data['datas'] 是 [{股票代码, 股票简称, 最新价, 最新涨跌幅, 所属主题, 纳入概念原因}, ...]
```

## hithink 主题查询的命中规律

| 查询词类型 | 命中率 | 返回质量 |
|-----------|--------|---------|
| 主题全称（"韬定律"） | 高 | 含"纳入概念原因"详细说明 |
| 行业方向（"混合键合设备"） | 0 | 经常空，方向太窄 |
| 组合词（"3D封装检测设备"） | 0 | 经常空 |
| 概念短语（"封装检测设备 A股"） | 中-高 | 37只（较广） |
| 误入歧义词（"3D封装散热"） | 高 | 17只但全是热电公司，无关 |

## 韬定律主题验证结果（2026-06-02）

| 代码 | 公司 | 价 | 涨跌幅 | hithink 纳入原因 |
|------|------|---|--------|------------------|
| 002281 | 光迅科技 | 203.45 | -0.42% | 数通业务"时间缩微"理念 |
| 600584 | 长电科技 | 75.82 | +0.22% | 3D堆叠+逻辑折叠核心封测 |
| 688072 | 拓荆科技 | 590.00 | +1.14% | 混合键合设备龙头 |
| 688082 | 盛美上海 | 217.00 | +0.86% | 镀铜/清洗设备 |
| 688268 | 华特气体 | 147.00 | -0.44% | 氟碳刻蚀气体 |
| 688347 | 华虹公司 | 222.17 | -0.33% | 华为生态代工合作 |

## 替代方案（hithink 不可用时）

按 KB Verify 优先级链 fallback：
1. `ls ~/INVESTRAG/02_knowledge/companies/ | grep -i "公司简称"` （最快）
2. `grep -ri "公司名" ~/INVESTRAG/02_knowledge/companies/` （公司名在内容但文件名不匹配时）
3. web_search `news-search` 技能

## 错误示范

```python
# ❌ 错误：subprocess 不继承 hermes .env
r = subprocess.run(['python3', '...', '--query', '...'], capture_output=True, text=True)
# → 可能 401 / 500 / timeout

# ❌ 错误：env 字段不读 .env 直接硬编码
env = {'IWENCAI_API_KEY': 'sk-proj-...'}  # hard-code 风险
```
