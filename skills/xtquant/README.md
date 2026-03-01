# XtQuant Skill 使用说明

本目录包含基于 `xtquant` SDK 的交易技能实现。

## 目录结构

- `SKILL.md`: 技能核心定义文件，描述了技能的元数据、能力和使用方法。
- `src/`: 源代码目录。
  - `config.py`: 配置文件，用于设置 MiniQMT 路径和账号信息。
  - `demo_trade.py`: 完整的交易示例脚本，包含连接、订阅、查询和回调处理。
- `references/`: 参考资料。
  - `api_cheatsheet.md`: 常用 API、常量和数据结构的速查表。

## 快速开始

1. **环境准备**:
   - 确保已安装 Python 3.6+ (64位)。
   - 确保已安装 `xtquant` 库 (通常随 MiniQMT 客户端提供或单独安装)。
   - 启动 MiniQMT 客户端并登录。

2. **配置**:
   - 打开 `src/config.py`。
   - 修改 `USERDATA_PATH` 为你的 MiniQMT 安装目录下的 `userdata_mini` 文件夹路径。
   - 修改 `ACCOUNT_ID` 为你的资金账号。

3. **运行**:
   ```bash
   python src/demo_trade.py
   ```
   如果连接成功，你将看到资产信息打印在控制台。

## 注意事项

- `xtquant` 依赖于 MiniQMT 客户端的运行，请务必保持客户端开启。
- 实盘交易前请充分测试策略逻辑。
- 本技能提供的示例代码仅供参考。
