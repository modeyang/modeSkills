# Markdown 转 WeChat 公众号格式

将 Markdown 文档转换为适合微信公众号发布的 HTML 格式，并自动使用免费的 AI 服务生成配图。

## 特性

- ✅ Markdown 转 HTML（兼容公众号编辑器）
- ✅ 自动 AI 配图生成（使用免费的 Pollinations AI）
- ✅ 智能内容分析，识别需要配图的段落
- ✅ 移动端优化排版
- ✅ 代码高亮支持
- ✅ 完全免费，无需 API 密钥

## 快速开始

### 1. 安装依赖

```bash
cd scripts
pip install -r requirements.txt
```

### 2. 基础转换

```bash
# 不生成图片
python scripts/convert.py input.md output.html

# 生成配图
python scripts/convert.py input.md output.html --generate-images

# 生成封面图和内容配图
python scripts/convert.py input.md output.html --generate-images --cover-image
```

### 3. 查看结果

在浏览器中打开生成的 HTML 文件，全选复制，粘贴到公众号编辑器。

## 目录结构

```
markdown-to-wechat/
├── SKILL.md                 # 技能说明文档
├── README.md               # 本文件
├── scripts/
│   ├── convert.py          # 主转换脚本
│   ├── markdown_parser.py  # Markdown 解析器
│   ├── image_generator.py  # AI 图片生成器
│   └── requirements.txt    # Python 依赖
├── examples/
│   └── sample.md           # 示例 Markdown 文件
├── references/
│   └── image_styles.md     # 图片风格参考
└── assets/
    └── sample_config.json  # 示例配置文件
```

## 使用场景

- 技术博客转公众号
- 自动生成文章配图
- 批量处理 Markdown 文档
- 优化公众号文章排版

## 配置选项

创建 `config.json` 自定义配置：

```json
{
  "image_generation": {
    "enabled": true,
    "style": "modern, colorful",
    "cover_image": true,
    "image_interval": 5
  }
}
```

## 图片风格

支持多种 AI 图片生成风格：
- `modern` - 现代简约
- `colorful` - 色彩丰富
- `minimal` - 极简主义
- `illustration` - 插画风格
- `photography` - 摄影风格
- `abstract` - 抽象艺术

## 依赖

- Python 3.7+
- markdown
- beautifulsoup4
- requests
- pillow

## License

MIT License
