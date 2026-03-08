# 版本管理规范 - Version Control Standard

**版本**: v1.0  
**创建时间**: 2026-03-06  
**适用对象**: 所有技能开发者、维护者

---

## 📋 版本号规范

### 语义化版本 (Semantic Versioning)

遵循 [Semantic Versioning 2.0.0](https://semver.org/lang/zh-CN/) 规范：

```
主版本号。次版本号。修订号
Major.Minor.Patch
```

**示例**: `1.0.0`, `1.2.3`, `2.0.1`

### 版本号规则

| 变更类型 | 版本号变更 | 说明 | 示例 |
|---------|-----------|------|------|
| 主版本号 | Major++ | 不兼容的 API 变更 | 1.0.0 → 2.0.0 |
| 次版本号 | Minor++ | 向后兼容的功能新增 | 1.0.0 → 1.1.0 |
| 修订号 | Patch++ | 向后兼容的问题修复 | 1.0.0 → 1.0.1 |

### 版本号定义

**主版本号 (Major)**:
- 移除或修改现有 API
- 改变数据结构格式
- 不兼容的依赖更新

**次版本号 (Minor)**:
- 新增功能
- 新增 API
- 向后兼容的依赖更新

**修订号 (Patch)**:
- Bug 修复
- 性能优化
- 文档更新
- 安全补丁

---

## 📝 版本文件

### skill.json

每个技能必须包含 `skill.json` 文件：

```json
{
  "name": "skill-name",
  "version": "1.0.0",
  "description": "技能描述",
  "author": "作者名",
  "license": "MIT",
  "dependencies": {
    "package1": ">=1.0.0",
    "package2": "^2.0.0"
  }
}
```

### SKILL.md

在 SKILL.md 中包含版本信息：

```markdown
---
description: 技能描述
authors: [作者名]
version: 1.0.0
keywords: [关键词]
---

# 技能名称

...

## 版本历史

| 版本 | 日期 | 更新内容 | 作者 |
|------|------|---------|------|
| v1.0.0 | 2026-03-06 | 初始版本 | 作者 |
```

### CHANGELOG.md

每个技能必须包含 `CHANGELOG.md` 文件：

```markdown
# 更新日志

## [1.0.0] - 2026-03-06

### Added
- 初始版本发布

### Changed
- 

### Fixed
- 

### Removed
- 
```

### README.md

在 README.md 中显示版本：

```markdown
# 技能名称

**版本**: v1.0.0  
**最后更新**: 2026-03-06

...
```

---

## 🔄 版本发布流程

### 发布前准备

**1. 代码审查**
```bash
# 运行代码检查
pylint src/
eslint .

# 运行测试
pytest tests/
npm test
```

**2. 更新版本号**
```bash
# 更新 skill.json
vim skill.json

# 更新 SKILL.md
vim SKILL.md

# 更新 CHANGELOG.md
vim CHANGELOG.md
```

**3. 更新文档**
```bash
# 更新 README.md
vim README.md

# 更新示例代码
vim examples/demo.py
```

### 发布步骤

**1. 提交代码**
```bash
git add .
git commit -m "release: v{版本号} - {简短描述}"
```

**2. 打标签**
```bash
git tag -a v{版本号} -m "版本 {版本号} 发布"
git push origin v{版本号}
```

**3. 创建 Release**
- 在 GitHub/GitLab 创建 Release
- 填写发布说明（从 CHANGELOG.md 复制）
- 上传附件（如有）

### 发布后工作

**1. 通知用户**
- 更新项目主页
- 发送通知邮件
- 回复相关 Issue

**2. 监控反馈**
- 收集用户反馈
- 监控错误日志
- 准备热修复

---

## 📊 版本分支管理

### 分支命名

```
main          - 主分支，稳定版本
develop       - 开发分支
feature/xxx   - 功能分支
release/v1.0  - 发布分支
hotfix/xxx    - 热修复分支
```

### 分支策略

**Git Flow**:
```
main
├── develop
│   ├── feature/new-feature
│   └── feature/another-feature
├── release/v1.0
└── hotfix/urgent-fix
```

### 合并策略

1. **功能开发**: `feature` → `develop`
2. **版本发布**: `release` → `main` + `develop`
3. **热修复**: `hotfix` → `main` + `develop`

---

## 🏷️ Git 标签管理

### 标签命名

```
v{主版本号}.{次版本号}.{修订号}
```

**示例**: `v1.0.0`, `v1.2.3`, `v2.0.0`

### 创建标签

```bash
# 创建轻量标签
git tag v1.0.0

# 创建附注标签（推荐）
git tag -a v1.0.0 -m "版本 1.0.0 发布"

# 推送标签
git push origin v1.0.0

# 推送所有标签
git push origin --tags
```

### 查看标签

```bash
# 查看所有标签
git tag

# 查看标签详情
git show v1.0.0

# 删除标签
git tag -d v1.0.0
git push origin :refs/tags/v1.0.0
```

---

## 📝 提交信息规范

### Conventional Commits

遵循 [Conventional Commits](https://www.conventionalcommits.org/) 规范：

```
<类型>(<范围>): <描述>

[可选的正文]

[可选的脚注]
```

### 提交类型

| 类型 | 说明 | 版本影响 |
|------|------|---------|
| `feat` | 新功能 | Minor |
| `fix` | Bug 修复 | Patch |
| `docs` | 文档更新 | Patch |
| `style` | 代码格式 | Patch |
| `refactor` | 重构 | Patch |
| `test` | 测试 | Patch |
| `chore` | 构建/工具 | Patch |
| `perf` | 性能优化 | Patch |
| `BREAKING CHANGE` | 不兼容变更 | Major |

### 提交示例

```bash
# 新功能
git commit -m "feat: 新增股票资金流向查询功能"

# Bug 修复
git commit -m "fix: 修复 K 线数据日期解析错误"

# 文档更新
git commit -m "docs: 更新 README.md 示例"

# 重构
git commit -m "refactor: 优化数据获取逻辑"

# 性能优化
git commit -m "perf: 提升数据获取速度 50%"

# 包含范围
git commit -m "feat(api): 新增概念板块查询 API"

# 包含正文
git commit -m "fix: 修复资金流向数据解析错误

- 修复日期格式解析问题
- 添加异常处理
- 更新相关测试

Closes #123"
```

---

## 🔧 自动化工具

### 版本管理工具

**Python**:
- [bump2version](https://pypi.org/project/bump2version/)
- [python-semantic-release](https://python-semantic-release.readthedocs.io/)

**Node.js**:
- [npm-version](https://docs.npmjs.com/cli/version)
- [standard-version](https://github.com/conventional-changelog/standard-version)

### 使用示例

**bump2version**:
```bash
# 安装
pip install bump2version

# 配置
bump2version init

# 更新版本号
bump2version patch  # 1.0.0 → 1.0.1
bump2version minor  # 1.0.0 → 1.1.0
bump2version major  # 1.0.0 → 2.0.0
```

**standard-version**:
```bash
# 安装
npm install --save-dev standard-version

# 配置 package.json
{
  "scripts": {
    "release": "standard-version"
  }
}

# 发布新版本
npm run release
```

---

## 📞 最佳实践

### 1. 频繁发布

- 小步快跑，频繁发布
- 每个版本变更不宜过大
- 建议每周或每两周发布一次

### 2. 文档同步

- 版本更新必须同步更新文档
- CHANGELOG.md 必须详细记录变更
- README.md 必须更新版本号

### 3. 向后兼容

- 尽量保持向后兼容
- 必须破坏兼容性时，提前通知
- 提供迁移指南

### 4. 测试覆盖

- 发布前必须通过所有测试
- 关键功能必须有测试覆盖
- 性能回归必须测试

### 5. 版本弃用

- 提前一个版本通知弃用
- 提供替代方案
- 给出迁移时间窗口

---

## 📊 版本统计

### 版本仪表盘

| 指标 | 数值 |
|------|------|
| 总技能数 | 88 |
| 已版本化 | 0 |
| 有 CHANGELOG | 0 |
| 版本规范化 | 0% |

### 目标

- **短期**: 100% 技能有版本号
- **中期**: 100% 技能有 CHANGELOG
- **长期**: 建立自动化发布流程

---

*版本：v1.0*  
*创建时间：2026-03-06*  
*最后更新：2026-03-06*
