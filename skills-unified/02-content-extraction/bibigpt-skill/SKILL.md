# BibiGPT Skill

当用户需要总结视频/音频内容时使用此技能。

支持平台：
- B 站 (bilibili.com)
- YouTube (youtube.com)
- 小宇宙 (xiaoyuzhoufm.com)
- 播客平台

触发词：
- "总结这个视频"
- "总结这个音频"
- "视频讲了什么"
- "bibigpt"
- "bibi"

使用流程：
1. 从用户输入中提取视频/音频 URL
2. 调用 BibiGPT API 进行总结
3. 返回结构化的总结内容

## API 配置

在技能目录创建 `.env` 文件：
```bash
BIBIGPT_API_KEY=your_api_key_here
BIBIGPT_API_URL=https://api.bibigpt.co/v1
```

## 获取 API Key

1. 访问 https://bibigpt.co
2. 注册/登录账号
3. 在设置中找到 API Key

## 相关链接

- 官网：https://bibigpt.co
- 文档：https://docs.bibigpt.co
- GitHub: https://github.com/JimmyLv/BibiGPT
