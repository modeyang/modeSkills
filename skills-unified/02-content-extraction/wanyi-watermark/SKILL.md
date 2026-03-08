# wanyi-watermark - 抖音/小红书去水印工具

抖音/小红书无水印视频提取 + 文本转写工具。

## 功能描述

此工具支持抖音、小红书等平台的无水印视频提取，并支持使用通义千问进行文本转写。

## 安装依赖

### 必需依赖
```bash
cd /root/clawd/skills/wanyi-watermark
source .venv/bin/activate
pip install -r requirements.txt
```

### 可选依赖
```bash
# 文本转写需要
pip install dashscope
```

### 环境要求
- Python >= 3.8
- 需要配置 DASHSCOPE_API_KEY（用于文本转写）

## 使用方法

### 基本用法

```bash
# 提取抖音视频
python3 extract.py douyin "https://v.douyin.com/xxxxx/"

# 提取小红书视频
python3 extract.py xhs "https://www.xiaohongshu.com/..."

# 提取并转写文本
python3 extract.py douyin "https://v.douyin.com/xxxxx/" --transcribe
```

### 高级用法

```bash
# 批量提取
for url in $(cat urls.txt); do
  python3 extract.py douyin "$url"
done

# 指定输出目录
python3 extract.py douyin "url" --output ./videos/
```

## 使用示例

### 示例 1: 下载抖音视频

```bash
python3 extract.py douyin "https://v.douyin.com/PE-eUSHiuug/"
```

### 示例 2: 下载小红书视频

```bash
python3 extract.py xhs "https://www.xiaohongshu.com/explore/xxx"
```

### 示例 3: 提取并转写文本

```bash
python3 extract.py douyin "https://v.douyin.com/xxxxx/" --transcribe
```

## 配置说明

### 环境变量
| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| DASHSCOPE_API_KEY | 通义千问 API Key | 无 | 转写需要 |
| OUTPUT_DIR | 输出目录 | ./downloads | 否 |

## 注意事项

⚠️ **重要提示**:
- 文本转写需要配置 DASHSCOPE_API_KEY
- API 调用有费用
- 控制请求频率

❌ **限制**:
- 部分视频可能无法下载（付费、私密）
- 转写准确率约 90-95%
- 不支持直播回放

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本 | mode |

## 相关技能

- [douyin-extractor](../douyin-extractor/README.md) - 抖音视频提取
- [mp-article-exporter](../mp-article-exporter/README.md) - 公众号文章导出
- [ocr-document-processor](../ocr-document-processor/README.md) - OCR 文档处理

---

*最后更新：2026-03-06*
