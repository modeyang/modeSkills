# 更新日志 - Changelog

**技能名称**: {技能名称}  
**技能路径**: {路径}

所有重要的项目变更都将记录在此文件中。

---

## [未发布]

### Added
- 

### Changed
- 

### Fixed
- 

### Removed
- 

---

## [1.0.0] - 2026-03-06

### Added
- 初始版本发布
- 核心功能实现
- 文档完善

### Changed
- 

### Fixed
- 

### Removed
- 

---

## 版本说明

### 版本号格式

遵循语义化版本（Semantic Versioning）: `主版本号。次版本号。修订号`

- **主版本号 (Major)**: 不兼容的 API 变更
- **次版本号 (Minor)**: 向后兼容的功能新增
- **修订号 (Patch)**: 向后兼容的问题修复

### 更新类型

**Added (新增)**
- 新增功能
- 新增 API
- 新增文档

**Changed (变更)**
- 现有功能的变更
- API 的变更
- 依赖版本更新

**Fixed (修复)**
- Bug 修复
- 安全问题修复
- 性能问题修复

**Removed (移除)**
- 移除功能
- 移除 API
- 移除依赖

**Deprecated (废弃)**
- 即将移除的功能
- 不推荐使用的 API

**Security (安全)**
- 安全补丁
- 安全加固

---

## 编写指南

### 好的更新日志条目

```markdown
### Added
- 新增股票 K 线数据获取功能
- 添加代理支持
- 新增示例代码 3 个

### Changed
- 优化数据获取速度，提升 50%
- 更新依赖 pandas 到 1.5.0

### Fixed
- 修复资金流向数据解析错误
- 修复 Python 3.9 兼容性问题

### Removed
- 移除废弃的 API v1
- 移除对 Python 3.7 的支持
```

### 不好的更新日志条目

```markdown
### Added
- 添加功能
- 修复 bug

### Changed
- 改进性能
```

---

## 版本发布流程

### 发布前

1. **更新版本号**
   - 更新 `skill.json` 中的版本号
   - 更新 `SKILL.md` 中的版本号
   - 更新 `README.md` 中的版本号

2. **更新 CHANGELOG.md**
   - 添加新版本条目
   - 填写更新日期
   - 列出所有变更

3. **测试验证**
   - 运行所有测试
   - 验证功能正常
   - 检查文档完整

### 发布

1. **提交代码**
   ```bash
   git add .
   git commit -m "release: v{版本号} - {简短描述}"
   ```

2. **打标签**
   ```bash
   git tag v{版本号}
   git push origin v{版本号}
   ```

3. **创建 Release**
   - 在 GitHub 创建 Release
   - 填写发布说明
   - 上传附件（如有）

### 发布后

1. **通知用户**
   - 更新文档
   - 发送通知
   - 回复 Issue

2. **监控反馈**
   - 收集用户反馈
   - 修复紧急问题
   - 更新文档

---

## 示例

### 完整示例

```markdown
## [1.1.0] - 2026-03-06

### Added
- 新增股票资金流向查询功能
- 添加概念板块查询 API
- 新增示例代码 5 个

### Changed
- 优化数据获取逻辑，速度提升 50%
- 更新依赖 adata 到 0.5.0
- 改进错误处理机制

### Fixed
- 修复 K 线数据日期解析错误
- 修复 Python 3.9 兼容性问题
- 修复代理设置不生效问题

### Removed
- 移除废弃的 `get_old_data()` API

### Security
- 添加请求频率限制，防止被封禁
- 更新依赖修复安全漏洞
```

---

## 工具推荐

### 自动生成工具

**Python**:
- [gitchangelog](https://github.com/vaab/gitchangelog)
- [auto-changelog](https://github.com/cookpete/auto-changelog)

**Node.js**:
- [standard-changelog](https://github.com/conventional-changelog/conventional-changelog)
- [github-changes](https://github.com/tcannonfodder/github-changes)

### Git 提交规范

**Conventional Commits**:
```
feat: 新功能
fix: Bug 修复
docs: 文档更新
style: 代码格式
refactor: 重构
test: 测试
chore: 构建/工具
```

**示例**:
```bash
git commit -m "feat: 新增股票资金流向查询功能"
git commit -m "fix: 修复 K 线数据日期解析错误"
git commit -m "docs: 更新 README.md 示例"
```

---

*模板版本：v1.0*  
*创建时间：2026-03-06*  
*最后更新：2026-03-06*
