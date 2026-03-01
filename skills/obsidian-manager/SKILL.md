---
name: obsidian-manager
description: Manage Obsidian vault operations including note creation, organization, and maintenance. Use when working with the Obsidian vault at /Users/yanggenxing/Documents/Obsidian Vault.
homepage: https://obsidian.md
metadata:
  openclaw:
    emoji: 💎
---

# Obsidian Manager

Manage the Obsidian vault with automated operations.

## Vault Info

| 项目 | 值 |
|------|-----|
| 路径 | `/Users/yanggenxing/Documents/Obsidian Vault` |
| 笔记数 | ~1193 |
| 主要领域 | INVESTMENT, TECHNOLOGY |

## 常用命令

### 设置默认 Vault

```bash
obsidian-cli set-default "Obsidian Vault"
```

### 搜索笔记

```bash
# 按名称搜索
obsidian-cli search "关键词"

# 搜索内容
obsidian-cli search-content "内容关键词"
```

### 创建笔记

```bash
# 使用模板创建
obsidian-cli create "INVESTMENT/DiaryFinance/新笔记" --content "# 标题"

# 打开创建的笔记
obsidian-cli create "路径/笔记名" --content "内容" --open
```

### 移动笔记（自动更新链接）

```bash
obsidian-cli move "旧路径" "新路径"
```

## 模板位置

```
Templates/
├── investment/
│   ├── 投资分析模板.md
│   ├── 交易日志模板.md
│   └── 产业链分析模板.md
└── technology/
    ├── 技术文档模板.md
    ├── 工具评测模板.md
    └── Agent开发模板.md
```

## 目录结构

```
Obsidian Vault/
├── INVESTMENT/          # 投资领域
│   ├── DiaryFinance/    # 财经日记
│   ├── QuantStock/      # 量化交易
│   └── Trading/         # 交易策略
├── TECHNOLOGY/          # AI技术领域
│   ├── AI_Agents/       # Agent框架
│   ├── AI_Tools/        # AI工具
│   └── Development/     # 开发规范
├── Clippings/           # 剪报收藏
│   ├── investment/      # 投资相关
│   ├── technology/      # 技术相关
│   └── work/            # 工作相关
├── OwnProduction/       # 自制产品
└── INFRASTRUCTURE/      # 基础设施
    └── docs/            # 文档
```

## 工作流

### 新建投资笔记

1. 确定笔记类型（投资分析/交易日志/产业链）
2. 读取对应模板
3. 填充内容
4. 保存到 `INVESTMENT/` 对应子目录

### 新建技术笔记

1. 确定笔记类型（技术文档/工具评测/Agent开发）
2. 读取对应模板
3. 填充内容
4. 保存到 `TECHNOLOGY/` 对应子目录

### 分类剪报

1. 分析剪报内容
2. 判断领域（investment/technology/work）
3. 移动到对应目录
4. 更新 frontmatter tags

## 维护任务

### 定期检查

- Clippings 新笔记分类
- 根目录孤儿笔记清理
- 断链检查

### 心跳任务

参见 `~/clawd/HEARTBEAT.md`

## 注意事项

- 移动笔记使用 `obsidian-cli move` 以自动更新链接
- 新笔记需要填写 frontmatter
- 避免在隐藏目录（`.开头`）创建笔记