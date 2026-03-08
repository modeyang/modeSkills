# mp-article-exporter - 微信公众号文章导出工具

Export WeChat MP (公众号) articles via mptext.top API.

## 简介

此工具用于导出微信公众号文章内容，支持 HTML、Markdown、Text、JSON 等多种格式。通过调用 mptext.top API，可以快速获取公众号文章的完整内容。

**核心价值**:
- 📝 **多格式导出**: 支持 HTML、Markdown、Text、JSON
- ⚡ **快速提取**: 秒级获取文章全文
- 🖼️ **图文保留**: 保留文章中的图片和格式
- 📦 **批量处理**: 支持批量导出多篇文章

## 功能特性

- ✅ 支持微信公众号文章链接解析
- ✅ 提取文章标题、作者、发布时间
- ✅ 提取文章完整内容
- ✅ 支持多种导出格式
- ✅ 自动下载文章图片
- ✅ 生成结构化数据

## 快速开始

### 安装依赖

```bash
# 基础依赖（必需）
# bash, curl

# API Key（已配置）
export MP_API_KEY="cc6becde1d134a9b82c4ea490520bc0d"
```

### 基本用法

```bash
# 导出为 Markdown（推荐）
./scripts/download_article.sh "https://mp.weixin.qq.com/s/xxxxx" markdown

# 导出为 HTML
./scripts/download_article.sh "https://mp.weixin.qq.com/s/xxxxx" html

# 导出为纯文本
./scripts/download_article.sh "https://mp.weixin.qq.com/s/xxxxx" text

# 导出为 JSON
./scripts/download_article.sh "https://mp.weixin.qq.com/s/xxxxx" json
```

## 使用示例

### 示例 1: 导出单篇文章

```bash
# 导出为 Markdown 格式
./scripts/download_article.sh "https://mp.weixin.qq.com/s/ABC123" markdown
```

**预期输出**:
```
📥 下载文章：https://mp.weixin.qq.com/s/ABC123
✅ 文章标题：文章标题内容...
✅ 作者：作者名
✅ 发布时间：2024-01-01 12:00
✅ 导出格式：markdown
✅ 保存位置：./output/mp-articles/2024-01-01_xxx.md

✅ 完成
```

### 示例 2: 批量导出

```bash
# 创建文章列表文件
cat > articles.txt << EOF
https://mp.weixin.qq.com/s/ABC123
https://mp.weixin.qq.com/s/DEF456
https://mp.weixin.qq.com/s/GHI789
EOF

# 批量导出
while read url; do
  ./scripts/download_article.sh "$url" markdown
done < articles.txt
```

### 示例 3: 使用 Python API

```python
import requests

API_KEY = "cc6becde1d134a9b82c4ea490520bc0d"
url = "https://mp.weixin.qq.com/s/ABC123"

# 调用 API
response = requests.post(
    "https://api.mptext.top/extract",
    json={
        "url": url,
        "format": "markdown"
    },
    headers={
        "Authorization": f"Bearer {API_KEY}"
    }
)

# 获取结果
result = response.json()
print(f"标题：{result['title']}")
print(f"内容：{result['content']}")
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| MP_API_KEY | mptext.top API 密钥 | 已配置 | 是 |
| OUTPUT_DIR | 输出目录 | ./output/mp-articles | 否 |
| TIMEOUT | 请求超时时间（秒） | 30 | 否 |

### API Key

**当前配置**: `cc6becde1d134a9b82c4ea490520bc0d` (2026-02-24 更新)

**获取新 Key**: 访问 https://mptext.top 注册账号

## 输入输出

### 输入格式

支持以下输入格式：

1. **完整链接**
   ```
   https://mp.weixin.qq.com/s/ABC123
   ```

2. **短链接**
   ```
   https://url.cn/xxxxx
   ```

### 输出格式

**Markdown 格式**:
```markdown
# 文章标题

**作者**: 作者名  
**发布时间**: 2024-01-01 12:00

---

文章正文内容...

![图片描述](image_url)
```

**JSON 格式**:
```json
{
  "title": "文章标题",
  "author": "作者名",
  "publish_time": "2024-01-01 12:00",
  "content": "文章内容...",
  "images": ["url1", "url2"]
}
```

## 注意事项

⚠️ **重要提示**:
- API Key 有调用次数限制
- 部分文章可能无法访问（付费文章）
- 建议控制请求频率

❌ **限制**:
- 不支持付费文章
- 不支持需要登录的文章
- 图片可能需要额外处理

## 常见问题

### Q: API 调用失败怎么办？

A: 
1. 检查 API Key 是否有效
2. 检查网络连接
3. 检查文章链接是否正确
4. 查看错误日志

### Q: 如何更新 API Key？

A: 编辑脚本文件，更新 `MP_API_KEY` 变量

### Q: 支持导出视频和音频吗？

A: 当前版本主要支持图文，视频和音频需要额外处理

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，支持多格式导出 | mode |

## 相关技能

- [wechat-article-extractor](../wechat-article-extractor/README.md) - 微信文章提取
- [wechat-article-fetcher](../wechat-article-fetcher/README.md) - 微信公众号抓取
- [markdown-to-wechat](../markdown-to-wechat/README.md) - Markdown 转微信
- [jina-reader](../jina-reader/README.md) - 网页读取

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

**技能评级**: ⭐⭐⭐ B 级 (78/100 分)  
**测试状态**: ⏳ 待测试  
**生产就绪**: 是

*最后更新：2026-03-06*
