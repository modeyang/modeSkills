---
description: 自动分析京北月光公众号文章并生成投资分析报告（带目录结构整理）
arguments:
  - name: date
    description: "目标日期 (格式: YYYY-MM-DD)，默认为昨天"
    required: false
    default: "yesterday"
---

# Blog JBYG Automation

此命令自动搜索"京北月光"公众号的文章，进行投资分析，并按日期归档文件。

## 使用方式

```bash
# 使用昨天的日期（默认）
/blog-jbyg

# 指定具体日期
/blog-jbyg 2026-01-07
/blog-jbyg 2026-01-06

# 指定日期范围
/blog-jbyg 2026-01-01 2026-01-07
```

## 步骤

1.  **执行分析任务**
    - 调用 `Task` 工具运行分析流程

    <tool_code>
    // 解析日期参数
    let dateStr;
    const args = arguments || [];

    if (args.length >= 1) {
      // 用户提供了日期参数
      dateStr = args[0];

      // 验证日期格式 (YYYY-MM-DD)
      const dateRegex = /^\d{4}-\d{2}-\d{2}$/;
      if (!dateRegex.test(dateStr)) {
        throw new Error(`日期格式不正确: ${dateStr}。请使用 YYYY-MM-DD 格式，例如: 2026-01-07`);
      }
    } else {
      // 默认使用昨天的日期
      const yesterday = new Date();
      yesterday.setDate(yesterday.getDate() - 1);
      dateStr = yesterday.toISOString().split('T')[0];
    }

    // 定义相对路径 (相对于 Obsidian Vault 根目录)
    const baseDir = "INVESTMENT/DiaryFinance";
    const dateDir = `${baseDir}/${dateStr}`;
    const assetsDir = `${dateDir}/Assets`;
    const reportFile = `${dateDir}/${dateStr}_京北月光公众号文章投资分析.md`;

    // 从环境变量获取 API 密钥
    const apiKey = process.env.WEIXIN_ARTICLE_API_KEY;
    if (!apiKey) {
      throw new Error("未配置 WEIXIN_ARTICLE_API_KEY 环境变量，请在 ~/.claude/settings.json 的 env 字段中添加");
    }

    // 构建提示词
    const prompt = `请执行京北月光公众号文章自动化分析任务，目标日期为 **${dateStr}**。

请严格按照以下步骤操作：

1.  **创建目录结构**
    - 检查并创建目录：\`${dateDir}\`
    - 检查并创建目录：\`${assetsDir}\`

2.  **获取与下载素材**
    - 使用 \`weixin-article\` skill (密钥: ${apiKey}) 搜索公众号"京北月光"在 **${dateStr}** 发布的所有文章。
    - 遍历每篇文章：
      - 下载文章内容（格式选择 Markdown 以便分析，或者 HTML）。
      - 将下载的源文件保存到 \`${assetsDir}\` 目录中。文件名建议格式：\`文章标题.md\`。

3.  **深度分析**
    - 读取 \`${assetsDir}\` 中的所有文章内容。
    - **股票投资视角分析**：总结归纳文章核心观点。
    - **公司推测解密**：如果文章中出现代号（如"X公司"、大写字母）或隐晦描述，请利用搜索工具根据上下文推测具体是哪家上市公司，并说明推测依据。
    - **投资建议汇总**：提炼明确的投资逻辑和建议。

4.  **生成并保存报告**
    - 将所有分析结果汇总成一篇完整的 Markdown 报告。
    - 将报告保存到路径：\`${reportFile}\`

请确保最终的文件结构如下：
${baseDir}/
└── ${dateStr}/
    ├── ${dateStr}_京北月光公众号文章投资分析.md
    └── Assets/
        ├── 文章1.md
        ├── 文章2.md
        └── ...
`;

    // 调用Task工具
    return {
      tool: "Task",
      parameters: {
        subagent_type: "general-purpose",
        description: `Analyze JBYG articles for ${dateStr} with structured archiving`,
        prompt: prompt
      }
    };
    </tool_code>
