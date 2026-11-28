import pytest

from scripts.raw_writer import render_raw_markdown


def test_render_raw_markdown_matches_plan_sample_contract():
    md = render_raw_markdown(
        title="Storage Cycle Note",
        source_type="xueqiu",
        source_url="https://xueqiu.com/example",
        author="Analyst",
        content="Body text",
    )

    frontmatter, body = _split_frontmatter_and_body(md)
    yaml = pytest.importorskip("yaml")
    metadata = yaml.safe_load(frontmatter)

    assert list(metadata) == [
        "title",
        "source_type",
        "source_url",
        "author",
        "source_date",
        "created",
        "provider_id",
        "ingest_mode",
        "content_kind",
    ]
    assert metadata == {
        "title": "Storage Cycle Note",
        "source_type": "xueqiu",
        "source_url": "https://xueqiu.com/example",
        "author": "Analyst",
        "source_date": "",
        "created": "",
        "provider_id": "unknown",
        "ingest_mode": "raw",
        "content_kind": "text",
    }

    assert body == [
        "# Storage Cycle Note",
        "",
        "## Raw Content",
        "",
        "    Body text",
    ]
    assert "## Source Metadata" not in md
    assert "## Media References" not in md
    assert "## Extraction Notes" not in md


def test_render_raw_markdown_quotes_yaml_semantic_scalars_and_round_trips():
    md = render_raw_markdown(
        title="true",
        source_type="xueqiu",
        source_url="https://xueqiu.com/example",
        author="Analyst",
        content="Body text",
        source_date="2026-04-13",
    )

    frontmatter, _ = _split_frontmatter_and_body(md)
    yaml = pytest.importorskip("yaml")
    metadata = yaml.safe_load(frontmatter)

    assert "title: 'true'" in frontmatter
    assert "source_date: '2026-04-13'" in frontmatter
    assert metadata["title"] == "true"
    assert metadata["source_date"] == "2026-04-13"
    assert isinstance(metadata["title"], str)
    assert isinstance(metadata["source_date"], str)


def test_render_raw_markdown_normalizes_multiline_title_heading():
    md = render_raw_markdown(
        title="Line One\nLine Two",
        source_type="xueqiu",
        source_url="https://xueqiu.com/example",
        author="Analyst",
        content="Body text",
    )

    frontmatter, body = _split_frontmatter_and_body(md)
    yaml = pytest.importorskip("yaml")
    metadata = yaml.safe_load(frontmatter)

    assert body[0] == "# Line One Line Two"
    assert "title: |" in frontmatter
    assert metadata["title"] == "Line One\nLine Two"


@pytest.mark.parametrize("value", ["1_000", "0x10", ".inf", ".nan"])
def test_render_raw_markdown_quotes_yaml_native_numeric_scalars(value: str):
    md = render_raw_markdown(
        title=value,
        source_type="xueqiu",
        source_url="https://xueqiu.com/example",
        author="Analyst",
        content="Body text",
    )

    frontmatter, _ = _split_frontmatter_and_body(md)
    yaml = pytest.importorskip("yaml")
    metadata = yaml.safe_load(frontmatter)

    assert f"title: '{value}'" in frontmatter
    assert metadata["title"] == value
    assert isinstance(metadata["title"], str)


def _split_frontmatter_and_body(markdown: str) -> tuple[str, list[str]]:
    lines = markdown.splitlines()
    assert lines and lines[0] == "---"
    end = lines.index("---", 1)
    frontmatter = "\n".join(lines[1:end])
    body = lines[end + 1 :]
    return frontmatter, body
