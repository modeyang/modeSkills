from scripts.cleaners import clean_content


def test_clean_xueqiu_removes_discussion_tail_and_noise():
    source = """
[](https://xueqiu.com/)
[![雪球](https://xqimg.imedao.com/logo.png)首页](https://xueqiu.com/)
[正弦定理](https://xueqiu.com/6048996265)
来源：雪球App，作者： 正弦定理
这是正文第一段。
这是正文第二段。
### 全部讨论（13）
[chancong](https://xueqiu.com/3309396335)
抱歉，本帖讨论暂时受限
""".strip()

    cleaned, notes = clean_content("xueqiu_article", source, mode="light")

    assert "这是正文第一段" in cleaned
    assert "这是正文第二段" in cleaned
    assert "全部讨论" not in cleaned
    assert "抱歉，本帖讨论暂时受限" not in cleaned
    assert any(note.startswith("clean_mode=") for note in notes)


def test_clean_mode_off_keeps_original_content():
    source = "原文A\n\n原文B"
    cleaned, notes = clean_content("xueqiu_article", source, mode="off")

    assert cleaned == source
    assert notes == ["clean_mode=off"]


def test_clean_weixin_removes_metadata_blockquote_lines():
    source = """
# 标题
> 公众号: 测试号
> 发布时间: 2026年4月13日
> 原文链接: https://mp.weixin.qq.com/s/abc

这是正文
""".strip()

    cleaned, _ = clean_content("weixin_article", source, mode="light")

    assert "公众号:" not in cleaned
    assert "发布时间:" not in cleaned
    assert "原文链接:" not in cleaned
    assert "这是正文" in cleaned


def test_clean_generic_removes_base64_and_comment_tail():
    source = """
# 公告
这是正文第一段
![](data:image/png;base64,AAAA)
这是正文第二段
评论区(145)
这行不应保留
""".strip()

    cleaned, _ = clean_content("generic_url", source, mode="light")

    assert "这是正文第一段" in cleaned
    assert "这是正文第二段" in cleaned
    assert "data:image/png;base64" not in cleaned
    assert "评论区(145)" not in cleaned
    assert "这行不应保留" not in cleaned
