# investrag-workflow 执行要点（2026-05-25 实录）

## execute_code 会话状态隔离陷阱

**症状**：在同一个 task 的多个 `execute_code` 调用之间，前一次调用中定义的变量在后续调用中不可用。

```python
# 调用1
results = [...]  # 定义了变量

# 调用2（不同的 execute_code call）
for r in results:  # ❌ NameError: name 'results' is not defined
    ...
```

**根因**：每次 `execute_code` 调用是独立的 Python 解释器会话，变量不跨调用持久化。

**防御**：
1. 在单次 `execute_code` 中完成完整流程（多步骤分析+写入），不要拆分到多次调用
2. 如果必须分步（如先扫描、再处理、最后写入），在最后一次调用中组合所有中间结果
3. 用 `subprocess.run` 在单次 `execute_code` 内调用外部命令，而不是分多次调用

**正确模式**：
```python
import subprocess, os, json

# 单次 execute_code 完成全流程
# 1. 扫描
r = subprocess.run('find ...', capture_output=True, text=True, shell=True)
imgs = [f for f in r.stdout.strip().split('\n') if f]

# 2. 去重
def strip_ext(fname): return os.path.splitext(fname)[0]
processed = {strip_ext(f) for f in os.listdir(extracted_dir) if f.endswith('.md')}
unprocessed = [img for img in imgs if strip_ext(os.path.basename(img)) not in processed]

# 3. OCR + 写入
for img in unprocessed:
    r = subprocess.run(['mmx', 'vision', 'describe', '--image', img, ...], capture_output=True, text=True)
    d = json.loads(r.stdout)  # 不要在循环外 split stdout
    content = d.get('content', '')
    # 写入文件...

# 全流程在一个 execute_code call 内完成 ✅
```

## mmx vision PARSE_ERROR 的Retry模式

**症状**：部分图片（复杂截图、密集文字）mmx vision 返回 `PARSE_ERROR`，stdout len=11（只有 `b"{}"` 或类似）。

**已验证有效**：对 PARSE_ERROR 图片单独 Retry，4张全部成功。

**处理流程**：
```python
results = []
for img_path in all_imgs:
    r = subprocess.run(['timeout', '45', 'mmx', 'vision', 'describe', '--image', img_path,
                        '--prompt', '...'], capture_output=True, text=True, timeout=50)
    try:
        d = json.loads(r.stdout)
        content = d.get('content', 'NO CONTENT')
        results.append({'status': 'OK', 'content': content})
    except json.JSONDecodeError:
        # 单独Retry
        r2 = subprocess.run(['timeout', '45', 'mmx', 'vision', 'describe', '--image', img_path,
                             '--prompt', '...'], capture_output=True, text=True, timeout=50)
        try:
            d2 = json.loads(r2.stdout)
            content = d2.get('content', '[RETRY_OK]')
            results.append({'status': 'RETRY_OK', 'content': content})
        except:
            results.append({'status': 'FAILED', 'content': r2.stdout[:200]})
```

## f-string 嵌套大括号语法陷阱

**症状**：`LOG_PATH = f"{INVESTRAG/log.md"` → `SyntaxError: f-string: expecting '}`

**根因**：f-string 中嵌入文件路径时，`{` 被当作格式占位符。

**正确写法**：
```python
# ❌ 错误
LOG_PATH = f"{INVESTRAG/log.md"

# ✅ 正确：用加号拼接
LOG_PATH = INVESTRAG + "/log.md"

# ✅ 正确：用双括号转义
LOG_PATH = f"{INVESTRAG}/log.md"
```

## 本次OCR批次关键数据（2026-05-25）

| 图片时间 | 内容 | 评级 | Signal |
|---------|------|------|--------|
| 19:29 | 光隔离器涨价：均价+8%-12%，订单+40%-50%，福晶科技弹性首推 | B+ | ❌（无具体标的，无时间窗口） |
| 20:16 | Rubin平台PCB+233%，MLCC+182%，HDI升级 | B | ❌（竞争格局信息） |
| 20:18 | MLCC检测设备：杰普特/博杰股份 | B | ❌（无明确时间窗口） |
| 21:02 | 壁仞科技/沐曦股份：国产AI芯片 | B | ❌（未上市公司+无明确标的） |
| 21:53 | 光隔离器相关 | B | ❌ |
| 21:54 | 华盛昌收购伽蓝特(4.6亿) | B+ | ✅ 2026-05-25_华盛昌收购伽蓝特_光通信_Bplus.md |
| 21:54 | Rubin平台VR200产业链 | B | ❌ |

**Signal决策说明**：华盛昌(002980)收购伽蓝特是本次唯一满足B+级Signal条件的图片（有具体标的+有明确收购事件+时间窗口明确）。光隔离器涨价虽有数据，但"福晶科技"未在图内直接点名，属于对标推导而非直接推荐，不满足B+ Signal的"有具体A股标的"条件。