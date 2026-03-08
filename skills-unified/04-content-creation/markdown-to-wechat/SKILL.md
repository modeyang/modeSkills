---
name: markdown-to-wechat
description: 将Markdown转换为适合微信公众号发布的HTML格式，并自动根据内容生成配图。使用免费AI图片生成服务（Pollinations AI），智能识别段落主题并生成相关图片。当用户需要将Markdown文章转换为公众号格式或需要为文章自动生成配图时使用此技能。
---

# Markdown 转 WeChat 公众号格式

## Overview

将 Markdown 文档转换为适合微信公众号发布的 HTML 格式，并使用免费的 AI 图片生成服务（Pollinations AI）自动为文章生成配图。

**核心功能：**
- Markdown 转 HTML（兼容公众号编辑器）
- 智能内容分析，识别需要配图的段落
- 自动生成相关配图（使用免费 Pollinations AI）
- 优化排版，适合移动端阅读
- 支持代码高亮、表格、引用等格式

## Use This Skill When

- 将 Markdown 文章转换为公众号格式
- 需要为文章自动生成配图
- 批量处理多篇 Markdown 文档
- 优化公众号文章排版
- 提及"公众号"、"微信文章"、"markdown转换"

## Quick Start

### 基础用法

```bash
# 转换Markdown为公众号HTML（不生成图片）
python scripts/convert.py input.md output.html

# 转换并自动生成配图
python scripts/convert.py input.md output.html --generate-images

# 指定图片生成数量（每N段生成一张图片）
python scripts/convert.py input.md output.html --generate-images --image-interval 3
```

### 完整示例

```bash
# 转换文章，生成封面图和内容配图
python scripts/convert.py \
    examples/sample.md \
    output/wechat-article.html \
    --generate-images \
    --cover-image \
    --image-interval 3 \
    --image-style "modern, colorful"
```

## Features

### 1. Markdown 转 HTML

**支持的 Markdown 语法：**
- 标题（h1-h6）
- 段落和换行
- 粗体、斜体、删除线
- 无序/有序列表
- 代码块（带语法高亮）
- 引用块
- 表格
- 链接和图片
- 分隔线

**HTML 输出特点：**
- 内联样式，兼容公众号编辑器
- 移动端优化（响应式字体大小）
- 自带代码高亮样式
- 优化的行间距和段落间距

### 2. 智能图片生成

**生成策略：**

| 场景 | 触发条件 | 生成内容 |
|------|---------|---------|
| 封面图 | `--cover-image` | 基于文章标题生成 |
| 段落配图 | 每 N 段（默认 5） | 基于段落内容生成 |
| 重点配图 | 特殊标记 | 手动指定位置 |

**图片风格选项：**
```
modern: 现代简约风格
colorful: 色彩丰富
minimal: 极简主义
illustration: 插画风格
photography: 摄影风格
abstract: 抽象艺术
```

### 3. 内容分析

**自动识别需要配图的段落：**
- 长段落（>150字）
- 包含关键概念的段落
- 章节开头
- 重要结论

**提示词生成规则：**
- 提取段落核心关键词
- 结合文章主题
- 添加风格修饰词
- 确保画面描述具体

## Configuration

### 图片生成配置

在项目根目录创建 `config.json`：

```json
{
  "image_generation": {
    "enabled": true,
    "service": "pollinations",
    "width": 1024,
    "height": 1024,
    "style": "modern, colorful",
    "cover_image": true,
    "image_interval": 5,
    "max_images": 10,
    "save_folder": "output/images"
  },
  "html_output": {
    "font_size": "16px",
    "line_height": "1.8",
    "max_width": "677px",
    "code_theme": "github"
  }
}
```

### 自定义图片风格

修改 `references/image_styles.md` 添加自定义风格：

```markdown
## 自定义风格: tech-blue

- 关键词: technology, blue theme, futuristic, digital
- 适用场景: 科技类文章
- 色调: 蓝色系
- 元素: 电路板、数据流、科技感
```

## Scripts

### convert.py - 主转换脚本

```bash
# 基本用法
python scripts/convert.py <input.md> <output.html> [options]

# 选项:
--generate-images      # 自动生成配图
--cover-image          # 生成封面图
--image-interval N     # 每N段生成一张图片（默认5）
--image-style STYLE    # 图片风格（默认modern）
--config FILE          # 配置文件路径
--no-confirmation      # 跳过确认提示
```

### generate_image.py - 图片生成脚本

```bash
# 单独生成图片
python scripts/generate_image.py "a beautiful sunset" --output sunset.jpg

# 批量生成
python scripts/generate_image.py --batch prompts.txt --output-dir images/
```

### analyze_content.py - 内容分析脚本

```bash
# 分析文章，建议配图位置
python scripts/analyze_content.py input.md --suggest-images
```

## Examples

### 示例 1: 技术教程文章

**输入 (Markdown):**
```markdown
# Claude Code 使用技巧

Claude Code 是 Anthropic 官方的 CLI 工具...

## 安装方法

通过 npm 安装...
```

**输出 (HTML):**
- 转换后的 HTML，带内联样式
- 自动生成的封面图（主题：AI 编程工具）
- 每 5 段生成配图

### 示例 2: 带 AI 配图的完整文章

```bash
python scripts/convert.py \
    examples/ai-article.md \
    output/article-with-images.html \
    --generate-images \
    --cover-image \
    --image-style "modern, colorful" \
    --image-interval 3
```

**生成内容：**
1. 封面图（基于标题）
2. 每章节配图（基于内容）
3. 图片保存在 `output/images/`
4. HTML 中引用本地图片路径

### 示例 3: 使用配置文件

```bash
# 创建配置
cat > my-config.json << EOF
{
  "image_generation": {
    "enabled": true,
    "style": "minimal, black and white"
  }
}
EOF

# 使用配置
python scripts/convert.py input.md output.html --config my-config.json
```

## Best Practices

### 图片生成优化

1. **合理设置生成间隔**
   - 技术文章：每 3-5 段
   - 叙事文章：每 5-8 段
   - 图文并茂：每 2-3 段

2. **选择合适的风格**
   - 科技类：`modern, colorful`
   - 文学类：`illustration, artistic`
   - 商业类：`professional, clean`

3. **控制图片数量**
   - 公众号建议不超过 10 张
   - 过多图片影响加载速度

### Markdown 写作建议

1. **明确段落结构**
   ```markdown
   段落1：引言

   段落2：背景介绍

   段落3：详细说明
   ```
   清晰的段落有助于生成准确的配图。

2. **使用描述性标题**
   ```markdown
   # 好标题 ✅
   使用 Claude Code 提高 Python 开发效率

   # 差标题 ❌
   开发技巧
   ```

3. **手动指定配图位置**（可选）
   ```markdown
   <!-- IMAGE: 描述画面内容 -->
   ```

### HTML 发布流程

1. 运行转换脚本生成 HTML
2. 在浏览器中打开 HTML 文件
3. 全选（Ctrl+A）复制内容
4. 粘贴到公众号编辑器
5. 检查格式，微调样式

## Troubleshooting

**图片生成失败：**
- 检查网络连接（需要访问 Pollinations AI）
- 确认提示词内容合规
- 查看错误日志：`--verbose` 模式

**样式显示异常：**
- 检查配置文件中的样式参数
- 确认浏览器兼容性
- 尝试使用 `--no-inline-styles` 选项

**转换速度慢：**
- 图片生成需要时间，请耐心等待
- 减少 `--image-interval` 生成更少图片
- 使用 `--no-generate-images` 跳过图片生成

## Resources

### references/

- `image_styles.md` - 图片风格定义
- `html_template.html` - HTML 输出模板
- `supported_formats.md` - 支持的 Markdown 格式

### examples/

- `sample.md` - 示例 Markdown 文档
- `sample_output.html` - 示例输出

### assets/

- `sample_config.json` - 示例配置文件

## Advanced Usage

### 自定义图片提示词模板

编辑 `scripts/prompts.py`：

```python
def generate_prompt(content, style="modern"):
    return f"""
    A {style} illustration showing:
    {content}
    Professional, high quality, vibrant colors
    """
```

### 集成到工作流

```bash
# 批量处理多个文件
for file in articles/*.md; do
    python scripts/convert.py "$file" "output/$(basename $file .md).html" --generate-images
done
```

### 结合其他工具

```bash
# 先用 Pandoc 转换，再用本工具优化
pandoc input.docx -t markdown -o temp.md
python scripts/convert.py temp.md output.html --generate-images
```

## Dependencies

```bash
# Python 依赖
pip install markdown beautifulsoup4 requests pillow

# 可选依赖（用于高级功能）
pip install openai  # 用于 GPT 辅助提示词生成
pip install nltk     # 用于更好的文本分析
```

## License

MIT License - 自由使用和修改

## Credits

- 图片生成服务: [Pollinations AI](https://pollinations.ai/) (免费)
- Markdown 解析: Python-Markdown
- HTML 模板: WeChat Official Accounts 最佳实践
