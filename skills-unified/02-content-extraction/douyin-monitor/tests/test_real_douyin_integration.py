import json
import os

import pytest

from scripts import cli


DEFAULT_REAL_REF = "https://v.douyin.com/O61T4AlmHN4/"
RUN_REAL_DOUYIN_TEST = os.getenv("RUN_REAL_DOUYIN_TEST", "").strip() == "1"

pytestmark = pytest.mark.skipif(
    not RUN_REAL_DOUYIN_TEST,
    reason=(
        "真实线上抖音集成测试默认跳过，避免 CI 因网络/风控/鉴权波动不稳定；"
        "显式设置 RUN_REAL_DOUYIN_TEST=1 后才执行。"
    ),
)


def test_real_douyin_monitor_latest_with_live_ref(monkeypatch, tmp_path, capsys):
    real_ref = os.getenv("DOUYIN_REAL_REF", DEFAULT_REAL_REF).strip() or DEFAULT_REAL_REF
    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))

    exit_code = cli.run_cli(["monitor", "latest", "--ref", real_ref, "--dry-run"])
    raw_output = capsys.readouterr().out.strip()

    assert raw_output, "CLI stdout should not be empty."
    output = json.loads(raw_output)
    assert isinstance(output, dict)

    assert exit_code == 0, f"Expected monitor command to complete with code 0, got {exit_code}: {output}"

    required_top_level_keys = {"schema_version", "mode", "summary", "bloggers"}
    assert required_top_level_keys.issubset(output.keys())
    assert output["mode"] == "latest"

    summary = output["summary"]
    assert isinstance(summary, dict)
    assert {"total_bloggers", "succeeded", "failed", "matched_videos", "new_videos", "state_updated"}.issubset(
        summary.keys()
    )

    bloggers = output["bloggers"]
    assert isinstance(bloggers, list)
    assert len(bloggers) >= 1

    first_blogger = bloggers[0]
    assert isinstance(first_blogger, dict)
    assert isinstance(first_blogger.get("blogger_id"), str) and first_blogger["blogger_id"]
    assert isinstance(first_blogger.get("alias"), str) and first_blogger["alias"]
    assert first_blogger.get("status") in {"success", "error"}

    if first_blogger["status"] == "success":
        assert isinstance(first_blogger.get("matched_videos"), list)
        assert isinstance(first_blogger.get("new_videos"), list)
        assert isinstance(first_blogger.get("state"), dict)
    else:
        error = first_blogger.get("error")
        assert isinstance(error, dict)
        assert isinstance(error.get("code"), str) and error["code"]
        assert isinstance(error.get("message"), str) and error["message"]
