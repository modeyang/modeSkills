# 技能使用指南 - Skills User Guide

**版本**: v1.0  
**创建时间**: 2026-03-06  
**适用对象**: 技能使用者、开发者

---

## 📖 快速开始

### 1. 查找技能

**方法 1: 按分类查找**
```bash
cd /root/modeSkills/skills-unified

# 查看所有分类
ls -1

# 查看投资分析类技能
ls -1 01-investment/

# 查看内容提取类技能
ls -1 02-content-extraction/
```

**方法 2: 搜索技能**
```bash
# 搜索包含"douyin"的技能
find skills-unified/ -name "*douyin*"

# 搜索包含"stock"的技能
find skills-unified/ -name "*stock*"
```

**方法 3: 查看索引**
```bash
# 查看技能总览索引
cat /root/modeSkills/SKILLS_INDEX.md
```

### 2. 使用技能

**基本步骤**:

1. **查看技能文档**
   ```bash
   cd skills-unified/01-investment/adata
   cat SKILL.md
   cat README.md
   ```

2. **安装依赖**
   ```bash
   # 根据 SKILL.md 安装依赖
   pip install adata
   ```

3. **运行技能**
   ```bash
   # 按照示例运行
   python3 demo.py
   ```

---

## 📚 技能分类说明

### 01-investment (投资分析类)

**用途**: 股票数据获取、分析、量化交易

**常用技能**:
- `adata` - A 股数据获取 (S 级 ⭐)
- `china-stock-analysis` - A 股价值投资分析
- `stock-analyst` - 股票技术分析
- `xueqiu-extractor` - 雪球数据获取
- `pywencai-skill` - 同花顺问财查询

**使用场景**:
- 获取股票实时行情
- 分析股票财务数据
- 量化交易策略开发
- 投资决策支持

### 02-content-extraction (内容提取类)

**用途**: 视频解析、文章抓取、内容提取

**常用技能**:
- `douyin-extractor` - 抖音视频提取 (A 级 ⭐)
- `mp-article-exporter` - 公众号文章导出
- `wanyi-watermark` - 去水印 + 文本转写
- `ocr-document-processor` - OCR 文档处理

**使用场景**:
- 下载抖音视频
- 导出微信公众号文章
- 提取图片文字
- 解析视频链接

### 03-agent-framework (Agent 框架类)

**用途**: Agent 架构、多 Agent 协作

**常用技能**:
- `proactive-agent-1-2-4` - 主动代理模式
- `multi-agent` - 多 Agent 管理
- `self-improving-agent` - 自我改进 Agent

**使用场景**:
- 构建主动型 Agent
- 多 Agent 协作系统
- 自我优化的 Agent

### 04-content-creation (内容创作类)

**用途**: 内容生成、设计、发布

**常用技能**:
- `frontend-design` - 前端设计
- `markdown-to-wechat` - Markdown 转微信
- `image-generation` - 图像生成

**使用场景**:
- 创建网页界面
- 发布微信公众号
- 生成图片内容

### 05-mcp-tools (MCP 工具类)

**用途**: MCP 相关工具

**常用技能**:
- `mcp-builder` - MCP 构建器
- `mcp-add` - MCP 添加
- `mcp-del` - MCP 删除

**使用场景**:
- 构建 MCP 服务
- 管理 MCP 配置

### 06-utilities (通用工具类)

**用途**: 搜索、阅读、管理等

**常用技能**:
- `tavily-search` - Tavily 网页搜索
- `qmd` - Markdown 笔记搜索
- `find-skills` - 发现安装 skills
- `jina-reader` - Jina 网页读取

**使用场景**:
- 网页搜索
- 笔记管理
- 技能管理

---

## 🔧 常见问题

### Q1: 如何安装技能依赖？

**A**: 查看技能的 SKILL.md 中的"安装依赖"部分

```bash
# Python 技能
pip install -r requirements.txt

# Node.js 技能
npm install

# 或直接安装
pip install adata
```

### Q2: 技能无法运行怎么办？

**A**: 按以下步骤排查

1. **检查依赖**
   ```bash
   # 查看依赖是否安装
   pip list | grep <package>
   ```

2. **查看错误信息**
   ```bash
   # 运行技能，查看完整错误
   python3 script.py 2>&1 | tee error.log
   ```

3. **检查环境**
   ```bash
   # 检查 Python 版本
   python3 --version
   
   # 检查 Node.js 版本
   node --version
   ```

4. **查看文档**
   - 阅读 SKILL.md 的注意事项
   - 查看常见问题部分

### Q3: 如何查找特定功能的技能？

**A**: 使用以下方法

1. **查看索引文档**
   ```bash
   cat SKILLS_INDEX.md | grep -i "股票"
   ```

2. **搜索技能名称**
   ```bash
   find skills-unified/ -name "*stock*"
   ```

3. **搜索 SKILL.md 内容**
   ```bash
   grep -r "股票数据" skills-unified/*/SKILL.md
   ```

### Q4: 技能版本如何管理？

**A**: 

1. **查看版本**
   ```bash
   # 查看 skill.json 中的版本
   cat skill.json | grep version
   ```

2. **查看更新历史**
   ```bash
   # 查看 SKILL.md 的版本历史部分
   cat SKILL.md | grep -A 10 "版本历史"
   ```

3. **更新技能**
   ```bash
   # 使用 git 更新
   cd skills-unified/01-investment/adata
   git pull
   ```

---

## 📝 最佳实践

### 1. 使用虚拟环境

**Python 技能**:
```bash
# 创建虚拟环境
python3 -m venv .venv

# 激活虚拟环境
source .venv/bin/activate

# 安装依赖
pip install -r requirements.txt
```

### 2. 备份配置

**环境变量**:
```bash
# 创建 .env 文件
cp .env.example .env

# 编辑配置
vim .env
```

### 3. 测试技能

**基本测试**:
```bash
# 运行测试脚本
./test.sh

# 或运行示例
python3 examples/demo.py
```

### 4. 记录问题

**创建问题日志**:
```bash
# 记录遇到的问题和解决方案
cat >> issues.log << EOF
日期：2026-03-06
问题：依赖安装失败
解决：使用国内镜像源
EOF
```

---

## 🎯 技能推荐

### 投资分析推荐

**新手入门**:
1. `adata` - 功能全面，文档完善
2. `china-stock-analysis` - 价值投资分析
3. `stock-analyst` - 技术分析

**进阶使用**:
1. `invest-master` - 量化交易框架
2. `pywencai-skill` - 自然语言查询
3. `xueqiu-extractor` - 雪球数据

### 内容提取推荐

**视频解析**:
1. `douyin-extractor` - 抖音提取
2. `youtube-parser` - YouTube 解析
3. `bilibili-parser` - B 站解析

**文章抓取**:
1. `mp-article-exporter` - 公众号文章
2. `wechat-article-fetcher` - 微信文章
3. `jina-reader` - 网页读取

---

## 📞 获取帮助

### 文档资源

- **技能索引**: `SKILLS_INDEX.md`
- **标准模板**: `STANDARD_SKILL_TEMPLATE.md`
- **评价体系**: `SKILL_EVALUATION_SYSTEM.md`
- **各技能文档**: `skills-unified/<category>/<skill>/SKILL.md`

### 问题反馈

1. **查看文档** - 大部分问题文档中已有答案
2. **搜索 Issue** - 查看是否有类似问题
3. **创建 Issue** - 详细描述问题和复现步骤

### 贡献技能

1. **Fork 仓库**
2. **创建技能** - 按照标准模板
3. **提交 PR** - 包含详细说明
4. **代码审查** - 等待审核合并

---

## 📊 技能统计

| 指标 | 数值 |
|------|------|
| 总技能数 | 88 个 |
| 分类数 | 7 个 |
| 已评估 | 6 个 |
| S 级技能 | 1 个 |
| A 级技能 | 3 个 |
| 有 README | 17 个 |

---

*版本：v1.0*  
*创建时间：2026-03-06*  
*最后更新：2026-03-06*
