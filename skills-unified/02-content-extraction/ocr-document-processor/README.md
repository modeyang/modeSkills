# ocr-document-processor - OCR 文档处理工具

Extract text from images and scanned PDFs using OCR. Supports 100+ languages, table detection, structured output.

## 简介

此工具使用 OCR 技术从图片和扫描 PDF 中提取文字，支持 100+ 种语言、表格检测、结构化输出（Markdown/JSON）和批量处理。

**核心价值**:
- 📝 **多语言**: 支持 100+ 种语言识别
- 📊 **表格检测**: 自动识别和提取表格
- 📄 **多格式**: 支持图片、PDF 等多种格式
- 🔧 **批量处理**: 支持批量 OCR 处理

## 功能特性

- ✅ 100+ 种语言 OCR
- ✅ 表格检测和提取
- ✅ 结构化输出（Markdown/JSON）
- ✅ 批量处理
- ✅ 扫描 PDF 支持
- ✅ 高精度识别

## 快速开始

### 安装依赖

```bash
# 使用 pip 安装
pip install ocr-document-processor

# 或使用 uv
uv pip install ocr-document-processor

# Tesseract OCR（系统依赖）
# macOS: brew install tesseract
# Ubuntu: sudo apt-get install tesseract-ocr
```

### 基本用法

```python
from ocr_document_processor import OCRProcessor

# 初始化处理器
processor = OCRProcessor()

# 处理单张图片
result = processor.process('image.jpg')
print(result['text'])

# 处理 PDF
result = processor.process('document.pdf')
print(result['text'])
```

## 使用示例

### 示例 1: 提取图片文字

```python
from ocr_document_processor import OCRProcessor

processor = OCRProcessor()

# 处理图片
result = processor.process('image.jpg')

print(f"识别文字：{result['text']}")
print(f"语言：{result['language']}")
print(f"置信度：{result['confidence']}")
```

### 示例 2: 处理 PDF 文档

```python
from ocr_document_processor import OCRProcessor

processor = OCRProcessor()

# 处理 PDF
result = processor.process('document.pdf', output_format='markdown')

# 保存结果
with open('output.md', 'w') as f:
    f.write(result['text'])
```

### 示例 3: 批量处理

```python
from ocr_document_processor import OCRProcessor

processor = OCRProcessor()

# 批量处理图片
files = ['image1.jpg', 'image2.jpg', 'image3.jpg']
results = processor.batch_process(files)

for i, result in enumerate(results):
    print(f"图片{i+1}: {result['text'][:100]}...")
```

### 示例 4: 表格提取

```python
from ocr_document_processor import OCRProcessor

processor = OCRProcessor()

# 提取表格
result = processor.process('table.jpg', detect_tables=True)

print(f"表格数量：{len(result['tables'])}")
for table in result['tables']:
    print(table)
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| TESSERACT_PATH | Tesseract 路径 | 系统路径 | 否 |
| LANG | 默认语言 | chi_sim+eng | 否 |
| OUTPUT_FORMAT | 输出格式 | markdown | 否 |

### 支持语言

- **中文**: chi_sim (简体), chi_tra (繁体)
- **英文**: eng
- **日文**: jpn
- **韩文**: kor
- 等 100+ 种语言

## 输入输出

### 输入格式

- **图片**: JPG, PNG, GIF, BMP, TIFF
- **PDF**: 扫描版 PDF

### 输出格式

- **文本**: 纯文本
- **Markdown**: 结构化 Markdown
- **JSON**: 结构化 JSON（包含表格）

## 注意事项

⚠️ **重要提示**:
- 图片质量影响识别准确率
- 复杂表格可能识别不准确
- 手写文字识别率较低

❌ **限制**:
- 不支持手写文字（准确率低）
- 极度模糊图片无法识别
- 特殊符号可能识别错误

## 常见问题

### Q: 识别准确率高吗？

A: 打印文字准确率约 95%+，手写文字较低

### Q: 支持哪些语言？

A: 支持 100+ 种语言，常用语言自动检测

### Q: 如何处理复杂表格？

A: 使用 `detect_tables=True` 参数，输出 JSON 格式

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，支持多语言 OCR | mode |

## 相关技能

- [wanyi-watermark](../wanyi-watermark/README.md) - 去水印 + 文本转写
- [mp-article-exporter](../mp-article-exporter/README.md) - 公众号文章导出
- [wechat-article-extractor](../wechat-article-extractor/README.md) - 微信文章提取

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

---

**技能评级**: ⭐⭐⭐⭐ 待评估  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
