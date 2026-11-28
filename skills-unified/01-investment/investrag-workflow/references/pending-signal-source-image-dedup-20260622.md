# Pending Signal Source Image 反向去重 + 日交易笔记排除（2026-06-22 实测）

## 核心教训

扫描 `signal_created: false` 文件后，不能直接对每个 B+/A- 文件创建 Signal。必须先做两层过滤：
1. **按 source_basename 分组** → 检查该源图是否已有 Signal
2. **日交易笔记排除** → 多主题盘前策略不建 Signal

## 实战数据（2026-06-22）

- 总计扫描到 105 个 `signal_created: false` 文件
- 8 个唯一源图
- 5 个已有 Signal 覆盖（不需要新建）：
  - CPO/NPO/OCS：19 文件 → `2026-06-21_光通信_CPO_NPO_OCS生态竞争_Aminus.md`
  - 锂电Q2业绩：7 文件 → `2026-06-22_锂电Q2业绩预告_排产高增_A-.md`
  - 半导体设备Fab：11 文件 → `2026-06-22_半导体设备Fab扩产_盛美上海订单爆发_A-.md`
  - 国泰海通光通信：5 文件 → `2026-06-22_国泰海通6月光通信产业链推荐_A-.md`
  - 盘前策略（多主题）：6 文件 → 不建 Signal（日交易笔记）
- 2 个 B+ 文件内容不足（OCR 失败/模糊）
- 1 个真正新建 Signal：光模块设备产业链二阶导效应（B+）

## Source Image 反向去重流程

```python
from collections import defaultdict
import os

extracted_dir = "/Users/yanggenxing/INVESTRAG/01_sources/extracted"
signals_dir = "/Users/yanggenxing/INVESTRAG/03_memory/signals"

# Step 1: 按 source_basename 分组
groups = defaultdict(list)
for fname in os.listdir(extracted_dir):
    if not fname.endswith('.md'):
        continue
    fpath = os.path.join(extracted_dir, fname)
    with open(fpath) as f:
        content = f.read()
    if 'signal_created: false' not in content:
        continue
    
    # 提取 rating
    rating = ""
    source_basename = ""
    for line in content.split('\n'):
        if line.startswith('rating:'):
            rating = line.split(':', 1)[1].strip()
        if 'source_basename:' in line:
            source_basename = line.split(':', 1)[1].strip()
    
    if rating not in ('A-', 'B+', 'A'):
        continue  # 低评级直接跳过
    
    key = source_basename or fname
    groups[key].append({'fname': fname, 'rating': rating, 'fpath': fpath})

# Step 2: 检查每个源图是否已有 Signal
existing_signals = set(os.listdir(signals_dir))

for source_img, files in groups.items():
    has_signal = False
    for sig in existing_signals:
        sig_path = os.path.join(signals_dir, sig)
        with open(sig_path) as f:
            sig_content = f.read()
        for f_info in files:
            if f_info['fname'] in sig_content:
                has_signal = True
                break
        if has_signal:
            break
    
    if has_signal:
        for f_info in files:
            with open(f_info['fpath']) as f:
                c = f.read()
            c = c.replace("signal_created: false", "signal_created: true")
            with open(f_info['fpath'], 'w') as f:
                f.write(c)
    else:
        # 按主题聚合决策是否创建 Signal
        pass
```

## 日交易笔记排除规则

**识别标志**：文件名或内容含"盘前策略""早盘观察""盘前必读" + 内容覆盖 ≥5 个独立板块

**判定条件（满足任一即排除）**：
1. 多主题散点：≥5 个独立板块提及，无统一投资逻辑链
2. 定性判断为主："科技有行情""关注Q2业绩"，无具体时间窗口和预期差
3. 盘面复盘性质："指数高开回落""美股大涨"，当日一次性定价

**处理方式**：直接标记 `signal_created: true`，不创建 Signal

**反面案例（2026-06-22）**：
- 微信图片_20260610090355_181977_2154.png（A-）：6 个文件，内容为"周三盘前策略"，覆盖芳纶+六氟化钨+玻璃基板+MLCC+HVDC+光通信+半导体 → 日交易笔记，不建 Signal

## B+ 级内容不足排除

| 情况 | 示例 | 处理 |
|------|------|------|
| OCR 失败 | vision_analyze connection error | 标记 signal_created: true |
| 内容过于模糊 | "PCB几个票"无具体公司 | 标记 signal_created: true |
| 原始文本几乎无投资内容 | 乱码+语气词 | 标记 signal_created: true |
