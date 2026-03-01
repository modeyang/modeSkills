#!/usr/bin/env python3
"""
Markdown Parser for WeChat Official Accounts
Parses Markdown and converts to HTML with inline styles
"""

import re
import markdown
from bs4 import BeautifulSoup
from typing import Dict, List, Tuple


class MarkdownParser:
    """Parse Markdown and analyze content structure"""

    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.md = markdown.Markdown(extensions=[
            'extra',
            'codehilite',
            'tables',
            'toc',
            'fenced_code'
        ])

    def parse(self, markdown_text: str) -> Tuple[str, List[Dict]]:
        """
        Parse markdown text to HTML and extract structure

        Args:
            markdown_text: Raw markdown content

        Returns:
            Tuple of (html_content, content_blocks)
        """
        # Convert markdown to HTML
        html = self.md.convert(markdown_text)
        self.md.reset()

        # Parse with BeautifulSoup
        soup = BeautifulSoup(html, 'html.parser')

        # Extract content blocks
        content_blocks = self._extract_content_blocks(soup)

        # Apply inline styles
        html_with_styles = self._apply_styles(soup)

        return html_with_styles, content_blocks

    def _extract_content_blocks(self, soup: BeautifulSoup) -> List[Dict]:
        """
        Extract structured content blocks for analysis

        Returns:
            List of blocks with type, content, and metadata
        """
        blocks = []
        block_index = 0

        for element in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'blockquote', 'pre', 'ul', 'ol']):
            block = {
                'index': block_index,
                'type': element.name,
                'content': element.get_text(strip=True),
                'html': str(element),
                'word_count': len(element.get_text().split())
            }

            # Add extra metadata for specific types
            if element.name in ['h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                block['level'] = int(element.name[1])
                block['is_title'] = True
            elif element.name == 'blockquote':
                block['is_quote'] = True
            elif element.name == 'pre':
                block['is_code'] = True

            blocks.append(block)
            block_index += 1

        return blocks

    def _apply_styles(self, soup: BeautifulSoup) -> str:
        """Apply inline styles for WeChat compatibility"""

        # Configuration from config or defaults
        font_size = self.config.get('font_size', '16px')
        line_height = self.config.get('line_height', '1.8')
        max_width = self.config.get('max_width', '677px')

        # Container style
        container_style = f"""
            max-width: {max_width};
            margin: 0 auto;
            padding: 20px;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
            font-size: {font_size};
            line-height: {line_height};
            color: #333;
        """.strip().replace('\n', ' ')

        # Wrap in container
        container = soup.find('body') or soup
        wrapper = soup.new_tag('div', **{'style': container_style})
        for child in container.contents:
            wrapper.append(child.extract())
        container.append(wrapper)

        # Style headings
        for tag in soup.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6']):
            level = tag.name[1]
            font_sizes = {'1': '28px', '2': '24px', '3': '20px', '4': '18px', '5': '16px', '6': '14px'}
            tag['style'] = f"""
                font-size: {font_sizes.get(level, '16px')};
                font-weight: bold;
                color: #000;
                margin-top: {30 - level * 4}px;
                margin-bottom: {15 - level * 2}px;
                line-height: 1.4;
            """.strip().replace('\n', ' ')

        # Style paragraphs
        for p in soup.find_all('p'):
            p['style'] = f"""
                margin-bottom: 20px;
                text-align: justify;
                text-indent: 2em;
            """.strip().replace('\n', ' ')
            # Remove text-indent for first paragraph or after headings
            if p.find_previous_sibling(['h1', 'h2', 'h3', 'h4', 'h5', 'h6']):
                p['style'] = p['style'].replace('text-indent: 2em;', 'text-indent: 0;')

        # Style blockquotes
        for quote in soup.find_all('blockquote'):
            quote['style'] = """
                border-left: 4px solid #ddd;
                padding-left: 15px;
                margin: 20px 0;
                color: #666;
                background-color: #f9f9f9;
                padding: 10px 15px;
            """.strip().replace('\n', ' ')

        # Style code blocks
        for code in soup.find_all('pre'):
            code['style'] = """
                background-color: #f6f8fa;
                border-radius: 6px;
                padding: 16px;
                overflow: auto;
                font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
                font-size: 14px;
                line-height: 1.45;
            """.strip().replace('\n', ' ')

        # Style inline code
        for code in soup.find_all('code'):
            if code.parent.name != 'pre':
                code['style'] = """
                    background-color: rgba(27, 31, 35, 0.05);
                    border-radius: 3px;
                    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
                    font-size: 85%;
                    margin: 0;
                    padding: 0.2em 0.4em;
                """.strip().replace('\n', ' ')

        # Style lists
        for ul in soup.find_all('ul'):
            ul['style'] = """
                padding-left: 2em;
                margin-bottom: 20px;
            """.strip().replace('\n', ' ')

        for ol in soup.find_all('ol'):
            ol['style'] = """
                padding-left: 2em;
                margin-bottom: 20px;
            """.strip().replace('\n', ' ')

        # Style tables
        for table in soup.find_all('table'):
            table['style'] = """
                border-collapse: collapse;
                width: 100%;
                margin-bottom: 20px;
                overflow-x: auto;
                display: block;
            """.strip().replace('\n', ' ')

        # Style table cells
        for cell in soup.find_all(['td', 'th']):
            cell['style'] = """
                border: 1px solid #ddd;
                padding: 8px 12px;
                text-align: left;
            """.strip().replace('\n', ' ')

        for th in soup.find_all('th'):
            th['style'] = th.get('style', '') + """
                background-color: #f2f2f2;
                font-weight: bold;
            """.strip().replace('\n', ' ')

        # Style images
        for img in soup.find_all('img'):
            img['style'] = """
                max-width: 100%;
                height: auto;
                display: block;
                margin: 20px auto;
            """.strip().replace('\n', ' ')

        # Style links
        for a in soup.find_all('a'):
            a['style'] = """
                color: #007bff;
                text-decoration: none;
            """.strip().replace('\n', ' ')

        return str(soup)

    def extract_title(self, markdown_text: str) -> str:
        """Extract the first heading as title"""
        lines = markdown_text.split('\n')
        for line in lines:
            if line.startswith('#'):
                return line.lstrip('#').strip()
        return "Untitled"

    def extract_keywords(self, content_blocks: List[Dict], top_n: int = 10) -> List[str]:
        """
        Extract keywords from content blocks

        Args:
            content_blocks: List of content blocks
            top_n: Number of top keywords to return

        Returns:
            List of keywords
        """
        # Simple keyword extraction based on word frequency
        from collections import Counter

        # Filter out common stop words
        stop_words = {'的', '了', '是', '在', '和', '有', '我', '你', '他', '她', '它',
                     'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to'}

        words = []
        for block in content_blocks:
            if block['type'] in ['p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6']:
                # Split into words and filter
                block_words = [
                    w for w in block['content'].split()
                    if len(w) > 1 and w not in stop_words
                ]
                words.extend(block_words)

        # Count frequency
        word_count = Counter(words)

        # Get top keywords
        return [word for word, _ in word_count.most_common(top_n)]


if __name__ == '__main__':
    # Test the parser
    test_md = """
# Test Title

This is a test paragraph with some **bold** and *italic* text.

## Subsection

- Item 1
- Item 2
- Item 3

> This is a quote

```
code here
```
"""

    parser = MarkdownParser()
    html, blocks = parser.parse(test_md)

    print("HTML Output:")
    print(html)
    print("\nContent Blocks:")
    for block in blocks:
        print(f"  {block['type']}: {block['content'][:50]}...")
