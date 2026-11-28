import json

import pytest

from scripts.content_extractor import ContentExtractor


@pytest.mark.parametrize(
    ("parse_status", "transcribe_status", "expected_status"),
    [("success", "success", "success"), ("success", "error", "partial_success"), ("error", "error", "error")],
)
def test_extract_saves_metadata_and_reports_each_stage(tmp_path, monkeypatch, parse_status, transcribe_status, expected_status):
    extractor = ContentExtractor(output_dir=tmp_path)
    calls = []

    def fake_parser(url, *, mode):
        calls.append((url, mode))
        if mode == "parse":
            return {"status": parse_status, "title": "示例"}
        return {"status": transcribe_status, "text": "测试转写" if transcribe_status == "success" else ""}

    monkeypatch.setattr(extractor, "_run_parser", fake_parser)
    result = extractor.extract_video("https://example.com/video", "video-1")

    assert result["status"] == expected_status
    assert calls == [("https://example.com/video", "parse"), ("https://example.com/video", "transcribe")]
    metadata = json.loads((tmp_path / "video-1" / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["parse"]["status"] == parse_status
    assert metadata["transcribe"]["status"] == transcribe_status
    assert extractor.get_transcript("video-1") == ("测试转写" if transcribe_status == "success" else None)
