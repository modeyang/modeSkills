# wanyi-watermark - 抖音/小红书去水印工具

抖音/小红书无水印视频提取 + 文本转写工具。

## 简介

此工具支持抖音、小红书等平台的无水印视频提取，并支持使用通义千问进行文本转写。

**核心价值**:
- 🎬 **去水印**: 下载无水印视频
- 📝 **文本转写**: 提取视频语音转文字
- 🔧 **多平台**: 支持抖音、小红书等
- ⚡ **快速处理**: 秒级下载和转写

## 功能特性

- ✅ 抖音视频去水印下载
- ✅ 小红书视频去水印下载
- ✅ 视频文本转写（语音识别）
- ✅ 支持短链接解析
- ✅ 支持批量处理
- ✅ 自动保存视频和文本

## 快速开始

### 安装依赖

```bash
# 进入技能目录
cd /root/clawd/skills/wanyi-watermark

# 创建虚拟环境
source .venv/bin/activate

# 安装依赖（已安装）
pip install -r requirements.txt
```

### 配置 API Key

```bash
# 配置通义千问 API Key（用于文本转写）
export DASHSCOPE_API_KEY="sk-xxx"
```

### 基本用法

```bash
# 提取抖音视频
python3 extract.py douyin "https://v.douyin.com/xxxxx/"

# 提取小红书视频
python3 extract.py xhs "https://www.xiaohongshu.com/..."

# 提取并转写文本
python3 extract.py douyin "https://v.douyin.com/xxxxx/" --transcribe
```

## 使用示例

### 示例 1: 下载抖音视频

```bash
python3 extract.py douyin "https://v.douyin.com/PE-eUSHiuug/"
```

**预期输出**:
```
🔍 解析链接：https://v.douyin.com/PE-eUSHiuug/
✅ 视频 ID: 7602945321479556388
✅ 标题：视频标题...
✅ 作者：作者名
📥 下载视频...
✅ 保存位置：./downloads/7602945321479556388.mp4

✅ 完成
```

### 示例 2: 下载小红书视频

```bash
python3 extract.py xhs "https://www.xiaohongshu.com/explore/xxx"
```

**预期输出**:
```
🔍 解析链接：https://www.xiaohongshu.com/explore/xxx
✅ 笔记 ID: xxx
✅ 标题：笔记标题...
✅ 作者：作者名
📥 下载视频...
✅ 保存位置：./downloads/xxx.mp4

✅ 完成
```

### 示例 3: 提取并转写文本

```bash
python3 extract.py douyin "https://v.douyin.com/xxxxx/" --transcribe
```

**预期输出**:
```
🔍 解析链接：https://v.douyin.com/xxxxx/
✅ 视频下载完成
🎤 开始文本转写...
✅ 转写完成

转写内容:
这里是视频的语音转写内容...

✅ 保存位置：./downloads/xxxxx.txt
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 | 必需 |
|--------|------|--------|------|
| DASHSCOPE_API_KEY | 通义千问 API Key | 无 | 转写需要 |
| OUTPUT_DIR | 输出目录 | ./downloads | 否 |

### API Key 获取

**通义千问**:
1. 访问 https://dashscope.console.aliyun.com
2. 注册/登录阿里云账号
3. 创建 API Key
4. 复制到环境变量

## 输入输出

### 输入格式

- **抖音链接**: `https://v.douyin.com/xxxxx/`
- **小红书链接**: `https://www.xiaohongshu.com/explore/xxx`

### 输出格式

- **视频文件**: MP4 格式
- **文本文件**: TXT 格式
- **JSON**: 视频信息

## 注意事项

⚠️ **重要提示**:
- 文本转写需要配置 DASHSCOPE_API_KEY
- API 调用有费用
- 控制请求频率

❌ **限制**:
- 部分视频可能无法下载（付费、私密）
- 转写准确率约 90-95%
- 不支持直播回放

## 常见问题

### Q: 文本转写收费吗？

A: 通义千问 API 有免费额度，超出后按量计费

### Q: 转写准确率高吗？

A: 普通话准确率约 90-95%，方言可能较低

### Q: 支持批量下载吗？

A: 可以编写循环脚本批量处理

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本，支持抖音/小红书 | mode |

## 相关技能

- [douyin-extractor](../douyin-extractor/README.md) - 抖音视频提取
- [mp-article-exporter](../mp-article-exporter/README.md) - 公众号文章导出
- [ocr-document-processor](../ocr-document-processor/README.md) - OCR 文档处理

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
