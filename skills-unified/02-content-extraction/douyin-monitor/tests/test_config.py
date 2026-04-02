import json

from scripts.config import load_app_config


def test_load_config_uses_env_cookie_before_helper(monkeypatch, tmp_path):
    helper_dir = tmp_path / "helper"
    helper_dir.mkdir(parents=True, exist_ok=True)
    (helper_dir / "browser_cookie_helper.py").write_text(
        (
            "def get_cookies(domain, browser='chrome', cookie_dir=None, force_refresh=False):\n"
            "    return {'sessionid': 'from_helper'}\n"
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.setenv("DOUYIN_COOKIE", "sessionid=from_env")
    monkeypatch.setenv("DOUYIN_COOKIE_HELPER_DIR", str(helper_dir))

    config = load_app_config()
    assert config.cookie == "sessionid=from_env"


def test_load_config_auto_cookie_from_browser_helper(monkeypatch, tmp_path):
    helper_dir = tmp_path / "helper"
    helper_dir.mkdir(parents=True, exist_ok=True)
    (helper_dir / "browser_cookie_helper.py").write_text(
        (
            "def get_cookies(domain, browser='chrome', cookie_dir=None, force_refresh=False):\n"
            "    assert domain == 'douyin.com'\n"
            "    assert browser == 'chrome'\n"
            "    assert force_refresh is False\n"
            "    return {'sessionid': 'abc', 'ttwid': 'xyz'}\n"
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.delenv("DOUYIN_COOKIE", raising=False)
    monkeypatch.setenv("DOUYIN_COOKIE_HELPER_DIR", str(helper_dir))
    monkeypatch.setenv("DOUYIN_COOKIE_AUTO", "1")
    monkeypatch.delenv("DOUYIN_COOKIE_FORCE_REFRESH", raising=False)

    config = load_app_config()
    assert config.cookie == "sessionid=abc; ttwid=xyz"

    cookie_file = tmp_path / "user-data" / "cookie.json"
    cached = json.loads(cookie_file.read_text(encoding="utf-8"))
    assert cached["cookie"] == "sessionid=abc; ttwid=xyz"


def test_load_config_uses_cookie_file_when_auto_cookie_disabled(monkeypatch, tmp_path):
    helper_dir = tmp_path / "helper"
    helper_dir.mkdir(parents=True, exist_ok=True)
    (helper_dir / "browser_cookie_helper.py").write_text(
        (
            "def get_cookies(domain, browser='chrome', cookie_dir=None, force_refresh=False):\n"
            "    return {'sessionid': 'from_helper'}\n"
        ),
        encoding="utf-8",
    )

    runtime_dir = tmp_path / "user-data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "cookie.json").write_text(
        json.dumps({"cookie": "sessionid=from_file"}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setenv("DOUYIN_MONITOR_HOME", str(tmp_path))
    monkeypatch.delenv("DOUYIN_COOKIE", raising=False)
    monkeypatch.setenv("DOUYIN_COOKIE_HELPER_DIR", str(helper_dir))
    monkeypatch.setenv("DOUYIN_COOKIE_AUTO", "0")

    config = load_app_config()
    assert config.cookie == "sessionid=from_file"
