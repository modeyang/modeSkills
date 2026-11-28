from scripts.providers import resolve_provider


def test_match_weixin_domain():
    provider = resolve_provider("https://mp.weixin.qq.com/s/abc")
    assert provider.id == "weixin_article"


def test_match_xueqiu_domain():
    provider = resolve_provider("https://xueqiu.com/123456/789")
    assert provider.id == "xueqiu_article"


def test_match_rss_feed_url_before_domain_mapping():
    provider = resolve_provider("https://xueqiu.com/hots/topic/rss")
    assert provider.id == "rss_feed"


def test_match_local_image():
    provider = resolve_provider("/tmp/chart.png")
    assert provider.id == "local_image"


def test_match_url_with_image_suffix_is_not_local_image():
    provider = resolve_provider("https://example.com/chart.png")
    assert provider.id == "generic_url"


def test_source_hint_takes_precedence():
    provider = resolve_provider("https://mp.weixin.qq.com/s/abc", source_hint="xueqiu_article")
    assert provider.id == "xueqiu_article"


def test_match_share_text_with_plain_host():
    provider = resolve_provider("Please review mp.weixin.qq.com/s/abc for the full article.")
    assert provider.id == "weixin_article"


def test_match_share_text_in_url_context():
    provider = resolve_provider("Read https://example.com/post and mp.weixin.qq.com/s/abc in this note.")
    assert provider.id == "weixin_article"


def test_share_text_false_positive_guard():
    provider = resolve_provider("Examples include notxueqiu.com, examplex.com, and mp.weixin.qq.com.bar.")
    assert provider.id == "generic_url"


def test_match_generic_url_as_fallback():
    provider = resolve_provider("https://example.com/post")
    assert provider.id == "generic_url"
