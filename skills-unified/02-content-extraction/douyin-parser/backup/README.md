# Backup Files

此目录用于归档根目录中已下线的历史文件，包括旧包装器、实验性转写脚本、一次性辅助工具，以及已退役的专题文档。

这些文件不再是项目的主入口。当前推荐使用：

```bash
uv run video-parser parse douyin "<share-url>"
uv run video-parser parse xhs "<share-url>"
uv run video-parser transcribe douyin "<share-url>"
```

已归档的文档示例：

- `README-TRANSCRIBE.md`
- `TRANSCRIBE.md`

如果需要恢复这些历史文件，请先确认它们仍然符合当前 `video_parser/` 的实现和依赖约束。
