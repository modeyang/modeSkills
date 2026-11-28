# Fixed Bugs — 工具链 bug，已修复

> 这些 gotchas 对应的工具链问题已在基础设施层面修复，不再需要 Agent 关注。

## #11 MX 额度用完 fallback

**原 gotcha**：MX API 返回 403 后需 fallback 到 hithink。
**修复日期**：2026-05（MX 已废弃，改用 tesseract，见 gotchas #15）
**归档原因**：MX 不再使用，fallback 逻辑不再触发。

## #26b-2 output 字段 ≠ 文件存在

**原 gotcha**：`.processed_images.json` 的 `output` 字段与实际文件路径不匹配。
**修复日期**：2026-05-01（修复了 timestamp prefix 生成逻辑）
**归档原因**：代码层面已修复，新文件不会再出现此问题。
