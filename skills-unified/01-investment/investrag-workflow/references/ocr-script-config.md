# kimi_vision_image_ocr.py 配置与调参指南

## 脚本路径
`~/.hermes/scripts/kimi_vision_image_ocr.py`

## 状态追踪机制
- **状态文件**: `~/.hermes/state/tesseract_image_ocr_processed.json`
- **哈希算法**: SHA256(`文件路径` + `文件大小` + `mtime`) → 取前16位hex
- **去重**: 每次运行自动跳过已处理图片，只处理新增
- **注意**: 同一图片在不同目录（如 `assets/` 和 `images/`）会产生不同hash，可能重复处理

## 关键参数

| 参数 | 默认值 | 推荐值 | 说明 |
|------|--------|--------|------|
| `--max-images` | 2 | **10** | 每次运行最多处理图片数 |
| `--lookback-hours` | 24 | **72** | 扫描时间窗口（小时） |
| `--llm-timeout` | 180 | **60** | LLM调用超时（秒） |
| `--ocr-timeout` | 30 | 30 | Tesseract OCR超时（秒） |
| `--no-state` | false | false | 不读写状态文件（仅测试用） |
| `--image` | - | - | 指定图片路径（测试用，绕过扫描） |

## 性能特征
- 每张图片处理时间：Tesseract OCR ~5s + LLM分析 ~30s ≈ **35-40秒/张**
- 10张批量 ≈ 6-7分钟
- 2张批量 ≈ 1.5分钟
- cron超时限制：约120秒（脚本模式），所以cron每次最多处理2-3张
- 交互模式超时：300秒，可处理7-8张

## 评级体系
- **A-**: 3000+字符且5+关键词命中
- **B+**: 1200+字符且4+关键词命中
- **B**: 400+字符
- **C/D**: 低于阈值或OCR失败

B+及以上自动创建Signal文件到 `03_memory/signals/`

## 批量清理积压策略
当有大量未处理图片积压时：
1. 先运行 `--max-images 2` 测试是否正常
2. 确认正常后，循环执行 `--max-images 1` 逐张处理（最稳定）
3. 或使用shell循环：`for i in $(seq 1 N); do python3 ... --max-images 1; done`
4. **不要用大batch**：`--max-images 10` 在交互模式可能超时，在cron模式必然超时

## 已知问题
- **脚本返回0新图片 ≠ 无事可做**（2026-06-21）：脚本只处理新增图片，但之前处理过的图片中可能有大量 `signal_created: false` 的 pending candidates。脚本返回"无新增图片"后，必须用 `grep -l "signal_created: false"` 扫描 `extracted/` 目录查找待处理 Signal 候选。
- LLM API（mimo-v2.5-pro via token-plan）偶发超时，脚本会标记为 `[API_ERROR]` 并跳过
- Tesseract对中文截图OCR质量一般，LLM会做修正，但Signal标题有时是LLM的元语言（如"好的，遵照您的要求"）
- damao_20260617目录的图片在 assets/ 和 images/ 两个目录各有一份，hash不同会重复处理

## Cron Job 配置（2026-06-19更新）
- **job_id**: `cd17d801e1f6`
- **名称**: 每日图片OCR提取
- **调度**: `0 * * * *`（每小时）
- **参数**: `--lookback-hours 72 --max-images 10`
- **模型**: MiniMax-M3
- **投递**: 飞书 modeClub
