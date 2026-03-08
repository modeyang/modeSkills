# douyin - 抖音视频下载工具

Download Douyin (抖音) videos. Supports short links and full URLs.

## 简介

此工具用于下载抖音视频，支持短链接 (v.douyin.com) 和完整链接，可获取视频信息（标题、作者、统计数据）。

**核心价值**:
- 🎬 **视频下载**: 下载抖音视频
- 📊 **信息获取**: 获取视频统计信息
- 🔗 **链接支持**: 支持短链接和完整链接
- ⚡ **快速处理**: 秒级下载

## 功能特性

- ✅ 解析抖音短链接
- ✅ 解析抖音完整链接
- ✅ 获取视频 ID
- ✅ 获取视频真实 URL
- ✅ 获取视频信息（标题、作者、点赞等）
- ✅ 下载视频文件

## 快速开始

### 安装依赖

```bash
# 进入技能目录
cd /root/clawd/skills/douyin

# 创建虚拟环境
uv venv && source .venv/bin/activate

# 安装依赖
uv pip install -r requirements.txt
```

### 基本用法

```bash
# 下载视频
python3 douyin_tool.py download "https://v.douyin.com/xxxxx/"

# 获取视频信息
python3 douyin_tool.py info "https://v.douyin.com/xxxxx/"

# 下载并保存
python3 douyin_tool.py save "https://v.douyin.com/xxxxx/" --output ./videos/
```

## 使用示例

### 示例 1: 下载视频

```bash
python3 douyin_tool.py download "https://v.douyin.com/PE-eUSHiuug/"
```

**预期输出**:
```
🔍 解析链接：https://v.douyin.com/PE-eUSHiuug/
✅ 视频 ID: 7602945321479556388
📥 下载视频...
✅ 保存位置：./downloads/7602945321479556388.mp4

✅ 完成
```

### 示例 2: 获取视频信息

```bash
python3 douyin_tool.py info "https://v.douyin.com/PE-eUSHiuug/"
```

**预期输出**:
```
视频信息:
🆔 ID: 7602945321479556388
📝 标题：视频标题内容...
👤 作者：作者名
❤️  点赞：12345
💬 评论：678
↗️  分享：901
🎬 视频 URL: https://...
```

### 示例 3: 批量下载

```bash
# 创建链接列表
cat > urls.txt << EOF
https://v.douyin.com/link1/
https://v.douyin.com/link2/
https://v.douyin.com/link3/
EOF

# 批量下载
while read url; do
  python3 douyin_tool.py download "$url"
done < urls.txt
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| OUTPUT_DIR | 输出目录 | ./downloads | 否 |
| TIMEOUT | 请求超时时间 | 30 | 否 |

## 输入输出

### 输入格式

- **短链接**: `https://v.douyin.com/xxxxx/`
- **完整链接**: `https://www.douyin.com/video/xxxxx`

### 输出格式

- **视频文件**: MP4 格式
- **信息**: JSON 格式

## 注意事项

⚠️ **重要提示**:
- 抖音反爬机制严格
- 控制下载频率
- 仅用于个人学习

❌ **限制**:
- 部分视频可能无法下载
- 不支持批量下载（需脚本）
- 不支持直播回放

## 常见问题

### Q: 下载失败怎么办？

A:
1. 检查链接是否正确
2. 检查网络连接
3. 降低下载频率
4. 查看错误日志

### Q: 支持批量下载吗？

A: 可以编写循环脚本批量处理

### Q: 视频有水印吗？

A: 下载的视频带有抖音水印，去水印请使用 wanyi-watermark 技能

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，支持视频下载 | mode |

## 相关技能

- [douyin-extractor](../douyin-extractor/README.md) - 抖音视频提取
- [wanyi-watermark](../wanyi-watermark/README.md) - 去水印工具
- [douyin-monitor](../douyin-monitor/README.md) - 抖音博主监控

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
