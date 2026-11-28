# WeChat mmbiz 图片 URL 处理

**日期**: 2026-04-30
**问题**: mmx OCR 对 WeChat 图片 URL 返回品牌名称而非内容

## 现象

`browser_get_images()` 返回的 WeChat 图片 URL 包含大量查询参数：

```
https://mmbiz.qpic.cn/mmbiz_png/tnaibJibGHOKStJvxd0SbRwIExpAdmq5lSRbCcIgnz46aOXL3KDhbGyhBiazCpuWVp3PfPOUKrD7rpNX6ic1tF36RrFP38IDqo50RIMJskYu7Ak/640?wx_fmt=png&tp=webp&wxfrom=5&wx_lazy=1#imgIndex=0
```

直接传给 mmx OCR，只返回品牌名称"先知突发"，无法获取内容。

## 原因

WeChat 图片 CDN 在带 query 参数时返回缩略图或 WebP 格式，图片内容被截断。

## 解决方法

**strip query fragment，只保留基础路径**：

```bash
# ❌ 错误：带完整 query + fragment
mmx vision describe --image "https://mmbiz.qpic.cn/.../640?wx_fmt=png&tp=webp&wxfrom=5&wx_lazy=1#imgIndex=0"

# ✅ 正确：只保留路径，strip ? 和 #
mmx vision describe --image "https://mmbiz.qpic.cn/.../640"
```

URL 中 `?` 后面是查询参数，`#` 后面是锚点。保留到第一个 `/数字` 之后的路径即可。

## 实战验证

| 方式 | mmx 输出 |
|------|---------|
| 原始 URL（带 `?wx_fmt=png&...`） | 品牌名称"先知突发" |
| 基础路径（strip 到 `/640`） | 企查查公司详情，含股权结构、注册资本等 |
| 基础路径（strip 到 `/300`） | 作者头像（应排除） |

## 判断标准

- `width > 200` 且 `height > 200` 的内容图
- 排除含 `avatar`、`logo`、`default`、`medal`、`p_50`、`跳转二维码` 的图片
- 内容图通常是大表格、K线图、产业链图、企查查截图
