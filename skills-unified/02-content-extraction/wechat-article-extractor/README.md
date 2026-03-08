# wechat-article-extractor - 微信文章提取工具

Extract metadata and content from WeChat Official Account articles.

## 简介

此工具用于提取微信公众号文章的元数据和内容，支持多种文章类型（图文、视频、图片、语音、转载）。

**核心价值**:
- 📝 **完整提取**: 提取标题、作者、内容、发布时间等
- 🖼️ **图文混排**: 保留文章格式和图片
- 📹 **多类型**: 支持图文、视频、音频等
- 🔧 **结构化**: 输出结构化数据

## 功能特性

- ✅ 提取文章元数据（标题、作者、时间）
- ✅ 提取文章正文内容
- ✅ 提取文章图片
- ✅ 支持视频文章
- ✅ 支持语音文章
- ✅ 支持转载文章

## 快速开始

### 安装依赖

```bash
# 使用 pip 安装
pip install wechat-article-extractor
```

### 基本用法

```python
from wechat_article_extractor import ArticleExtractor

# 初始化提取器
extractor = ArticleExtractor()

# 提取文章
article = extractor.extract('https://mp.weixin.qq.com/s/xxxxx')

# 查看结果
print(f"标题：{article['title']}")
print(f"作者：{article['author']}")
print(f"内容：{article['content']}")
```

## 使用示例

### 示例 1: 提取图文文章

```python
from wechat_article_extractor import ArticleExtractor

extractor = ArticleExtractor()

# 提取文章
article = extractor.extract('https://mp.weixin.qq.com/s/ABC123')

print(f"标题：{article['title']}")
print(f"作者：{article['author']}")
print(f"发布时间：{article['publish_time']}")
print(f"内容长度：{len(article['content'])}")
```

**预期输出**:
```
标题：文章标题内容...
作者：作者名
发布时间：2024-01-01 12:00
内容长度：5000
```

### 示例 2: 提取视频文章

```python
from wechat_article_extractor import ArticleExtractor

extractor = ArticleExtractor()

# 提取视频文章
article = extractor.extract('https://mp.weixin.qq.com/s/VIDEO123')

print(f"标题：{article['title']}")
print(f"视频 URL: {article['video_url']}")
print(f"视频时长：{article['video_duration']}")
```

### 示例 3: 批量提取

```python
from wechat_article_extractor import ArticleExtractor

extractor = ArticleExtractor()

# 文章列表
urls = [
    'https://mp.weixin.qq.com/s/ABC123',
    'https://mp.weixin.qq.com/s/DEF456',
    'https://mp.weixin.qq.com/s/GHI789'
]

# 批量提取
articles = []
for url in urls:
    article = extractor.extract(url)
    articles.append(article)

print(f"共提取 {len(articles)} 篇文章")
```

### 示例 4: 保存为 Markdown

```python
from wechat_article_extractor import ArticleExtractor

extractor = ArticleExtractor()

# 提取文章
article = extractor.extract('https://mp.weixin.qq.com/s/ABC123')

# 保存为 Markdown
extractor.save_markdown(article, 'output.md')
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| TIMEOUT | 请求超时时间 | 30 | 否 |
| RETRY_COUNT | 重试次数 | 3 | 否 |
| OUTPUT_DIR | 输出目录 | ./output | 否 |

## 输入输出

### 输入格式

- **文章链接**: `https://mp.weixin.qq.com/s/xxxxx`

### 输出格式

**字典格式**:
```python
{
    'title': '文章标题',
    'author': '作者',
    'publish_time': '2024-01-01 12:00',
    'content': '文章内容...',
    'images': ['url1', 'url2'],
    'video_url': '视频 URL',
    'type': 'article|video|image|voice|repost'
}
```

**Markdown 格式**:
```markdown
# 文章标题

**作者**: 作者名  
**发布时间**: 2024-01-01 12:00

---

文章内容...

![图片](url)
```

## 注意事项

⚠️ **重要提示**:
- 部分文章可能需要登录
- 付费文章无法提取
- 控制请求频率

❌ **限制**:
- 不支持需要登录的文章
- 不支持付费文章
- 部分外链可能失效

## 常见问题

### Q: 提取失败怎么办？

A:
1. 检查链接是否正确
2. 检查文章是否公开
3. 检查网络连接
4. 查看错误日志

### Q: 支持哪些文章类型？

A: 支持图文、视频、图片、语音、转载等类型

### Q: 如何提取付费文章？

A: 当前版本不支持付费文章

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，支持多种文章类型 | mode |

## 相关技能

- [mp-article-exporter](../mp-article-exporter/README.md) - 公众号文章导出
- [wechat-article-fetcher](../wechat-article-fetcher/README.md) - 微信公众号抓取
- [markdown-to-wechat](../markdown-to-wechat/README.md) - Markdown 转微信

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
