# OCR 工具备选方案

> mmx vision（MiniMax API）已因 Token Plan 配额耗尽而不可用。默认使用 **tesseract**（方案 A）。

## 方案 A：tesseract CLI（默认 ✅）

**安装**：`brew install tesseract`

```bash
# 中文+英文混合（投资内容推荐）
tesseract /path/to/image.png stdout -l chi_sim+eng --psm 6

# 纯中文
tesseract /path/to/image.png stdout -l chi_sim --psm 6

# 参数说明
# -l chi_sim+eng: 简体中文+英文语言包
# --psm 6: 假设统一文本块，对多行段落召回率稳定
# --psm 3: 全自动检测，适合不规则布局
```

**优势**：极快（1-3s），本地运行，无 API 依赖，稳定

**限制**：对极端复杂表格/手写体效果差，产出是纯文本（无结构化分析）

---

## 方案 B：tesseract + Kimi LLM 结构化分析

**当前 cron job（`746db10f0753`）使用**。

> 脚本：`~/.hermes/scripts/kimi_vision_image_ocr.py`

**流程**：
```
tesseract 粗 OCR → hermes chat --provider volcengine-coding-plan --model kimi-k2.6 --toolsets vision
  → LLM 纠错+结构化提取+评级 → 落盘 extracted/source_index/signals
```

**调用方式**（交互式手动模式）：
```bash
# 1. 先用 tesseract 获取 OCR 文本
OCR_TEXT=$(tesseract image.png stdout -l chi_sim+eng --psm 6)

# 2. 用 hermes + Kimi 做结构化分析
hermes chat --provider volcengine-coding-plan --model kimi-k2.6 --toolsets vision -Q "
请对以下投研图片OCR文本进行结构化提取：
1. 修正OCR错误
2. 提取公司名、股票代码、行业环节、关键数字
3. 投资含义：3-6条线索/催化剂/风险
4. 评级 A-/B+/B/C/D
5. 标注不确定项

OCR文本：
$OCR_TEXT
"
```

**优势**：tesseract 速度 + LLM 理解力，适合批量 cron

**限制**：依赖 volcengine API，多图逐张处理慢（~15s/图）

**关键配置**：
- provider: `volcengine-coding-plan`
- model: `kimi-k2.6`
- 关闭 thinking 模式

---

## 方案 C：hermes vision_analyze（交互式首选）

**直接传图给 Kimi-k2.6 视觉模型**，无需先 tesseract。

```bash
# 交互式
hermes chat --provider volcengine-coding-plan --model kimi-k2.6 --toolsets vision
# 然后拖入图片，提问：
# "提取图片中所有投资相关内容，包括公司名、股票代码、数据"

# 单次调用
hermes chat --provider volcengine-coding-plan --model kimi-k2.6 --toolsets vision \
  -Q "提取图片中所有投资相关内容" \
  --image /path/to/image.png
```

**优势**：最高精度，能理解图表结构、复杂排版、手写体

**限制**：API 依赖，单图 ~10-30s，不适合大批量

---

## 方案选择指南

| 场景 | 推荐 | 原因 |
|------|------|------|
| investrag-workflow 交互入库 | **A**（tesseract） | 最快，后续 Derive 阶段 LLM 会分析文字 |
| cron 批量 OCR | **B**（tesseract + LLM） | 已配置，全链路自动化 |
| 复杂图表/产业链图 | **C**（hermes vision） | 需要视觉理解图表结构 |
| 10+ 张图批量 | **A** 或 **B** | C 太慢，大批次会超时 |
| 快速验证图片内容 | **A**（tesseract） | 一行命令，即时 |

---

## mmx vision → tesseract 迁移清单

| 原 mmx 命令 | 替代 |
|------------|------|
| `mmx vision describe --image x.png --prompt "提取文字"` | `tesseract x.png stdout -l chi_sim+eng --psm 6` |
| mmx JSON 输出 `{"content": "..."}` | tesseract 直接文本 stdout，无 JSON 包装 |
| `json.loads(r.stdout)["content"]` | 直接用 `r.stdout`（纯文本） |
| mmx 对大图返回 empty | tesseract 对大图稳定 |
