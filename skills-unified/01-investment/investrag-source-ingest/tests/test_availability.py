import investrag_source_ingest_providers as providers


def _patch_availability(monkeypatch, skill_map=None, cli_map=None, env_map=None):
    skill_map = skill_map or {}
    cli_map = cli_map or {}
    env_map = env_map or {}

    monkeypatch.setattr(providers, "_skill_exists", lambda skill: skill_map.get(skill, False))
    monkeypatch.setattr(providers, "_cli_exists", lambda command: cli_map.get(command, False))
    monkeypatch.setattr(providers, "_env_var_set", lambda env_var: env_map.get(env_var, False))


def test_presence_helpers_detect_skills_clis_and_env(monkeypatch, tmp_path):
    monkeypatch.setattr(providers.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(providers.shutil, "which", lambda command: f"/usr/bin/{command}" if command == "bird" else None)
    monkeypatch.setenv("INVESTRAG_TEST_TOKEN", "present")

    hermes_skill = tmp_path / ".hermes" / "skills" / "knowledge-management" / "weixin-article"
    agents_skill = tmp_path / ".agents" / "skills" / "media" / "douyin-parser"
    hermes_skill.mkdir(parents=True)
    agents_skill.mkdir(parents=True)
    (hermes_skill / "SKILL.md").write_text("skill: weixin\n", encoding="utf-8")
    (agents_skill / "SKILL.md").write_text("skill: douyin\n", encoding="utf-8")

    assert providers._skill_exists("weixin-article")
    assert providers._skill_exists("douyin-parser")
    assert providers._cli_exists("bird")
    assert not providers._cli_exists("opencli")
    assert providers._env_var_set("INVESTRAG_TEST_TOKEN")


def test_primary_paths_mark_enabled(monkeypatch):
    _patch_availability(
        monkeypatch,
        skill_map={
            "weixin-article": True,
            "xueqiu-article-extract": True,
            "youtube-content": True,
            "douyin-parser": True,
            "ocr-and-documents": False,
            "jina-reader": False,
        },
        cli_map={
            "mmx": True,
            "tesseract": False,
            "opencli": True,
            "bird": True,
            "summarize": True,
            "you-get": False,
            "yt-dlp": False,
            "blogwatcher-cli": False,
        },
        env_map={},
    )

    statuses = providers.provider_status_map()

    assert statuses["weixin_article"] == "enabled"
    assert statuses["xueqiu_article"] == "enabled"
    assert statuses["youtube"] == "enabled"
    assert statuses["bilibili"] == "enabled"
    assert statuses["douyin"] == "enabled"
    assert statuses["x_twitter"] == "enabled"
    assert statuses["bloomberg"] == "enabled"
    assert statuses["generic_url"] == "enabled"
    assert statuses["local_image"] == "enabled"
    assert statuses["rss_feed"] == "disabled"


def test_xueqiu_requires_mmx_even_when_skill_exists(monkeypatch):
    _patch_availability(
        monkeypatch,
        skill_map={
            "xueqiu-article-extract": True,
        },
        cli_map={
            "mmx": False,
            "summarize": False,
            "opencli": True,
            "you-get": False,
            "yt-dlp": False,
            "bird": False,
            "blogwatcher-cli": False,
        },
        env_map={},
    )

    statuses = providers.provider_status_map()

    assert statuses["xueqiu_article"] == "disabled"


def test_youtube_fallback_only_is_degraded(monkeypatch):
    _patch_availability(
        monkeypatch,
        skill_map={
            "youtube-content": False,
        },
        cli_map={
            "opencli": True,
            "summarize": True,
            "tesseract": False,
            "you-get": False,
            "yt-dlp": False,
            "mmx": False,
            "bird": False,
            "blogwatcher-cli": False,
        },
        env_map={},
    )

    statuses = providers.provider_status_map()

    assert statuses["youtube"] == "degraded"


def test_bilibili_fallback_only_is_degraded(monkeypatch):
    _patch_availability(
        monkeypatch,
        skill_map={},
        cli_map={
            "opencli": False,
            "you-get": True,
            "yt-dlp": False,
            "tesseract": False,
            "summarize": False,
            "mmx": False,
            "bird": False,
            "blogwatcher-cli": False,
        },
        env_map={},
    )

    statuses = providers.provider_status_map()

    assert statuses["bilibili"] == "degraded"


def test_bloomberg_fallback_only_is_degraded(monkeypatch):
    _patch_availability(
        monkeypatch,
        skill_map={},
        cli_map={
            "opencli": False,
            "summarize": True,
            "tesseract": False,
            "you-get": False,
            "yt-dlp": False,
            "mmx": False,
            "bird": False,
            "blogwatcher-cli": False,
        },
        env_map={},
    )

    statuses = providers.provider_status_map()

    assert statuses["bloomberg"] == "degraded"


def test_generic_url_and_local_image_rules_are_honest(monkeypatch):
    _patch_availability(
        monkeypatch,
        skill_map={
            "ocr-and-documents": False,
            "jina-reader": True,
        },
        cli_map={
            "summarize": False,
            "mmx": True,
            "tesseract": False,
            "opencli": False,
            "you-get": False,
            "yt-dlp": False,
            "bird": False,
            "blogwatcher-cli": False,
        },
        env_map={},
    )

    statuses = providers.provider_status_map()

    assert statuses["generic_url"] == "degraded"
    assert statuses["local_image"] == "enabled"


def test_generic_url_is_disabled_when_primary_and_fallback_are_missing(monkeypatch):
    _patch_availability(
        monkeypatch,
        skill_map={
            "jina-reader": False,
        },
        cli_map={
            "summarize": False,
            "mmx": False,
            "tesseract": False,
            "opencli": False,
            "you-get": False,
            "yt-dlp": False,
            "bird": False,
            "blogwatcher-cli": False,
        },
        env_map={},
    )

    statuses = providers.provider_status_map()

    assert statuses["generic_url"] == "disabled"


def test_rss_feed_enabled_with_blogwatcher_binary(monkeypatch):
    _patch_availability(
        monkeypatch,
        skill_map={},
        cli_map={
            "blogwatcher-cli": False,
            "blogwatcher": True,
        },
        env_map={},
    )

    statuses = providers.provider_status_map()
    assert statuses["rss_feed"] == "enabled"
