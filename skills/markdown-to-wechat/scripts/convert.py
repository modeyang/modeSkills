#!/usr/bin/env python3
"""
Markdown to WeChat HTML Converter
Main entry point for converting Markdown to WeChat-compatible HTML
"""

import sys
import os
import json
import argparse
from pathlib import Path

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).parent))

from markdown_parser import MarkdownParser
from image_generator import ImageGenerator, PromptBuilder


class MarkdownToWechatConverter:
    """Convert Markdown to WeChat HTML with optional AI image generation"""

    def __init__(self, config_path: str = None):
        self.config = self._load_config(config_path)
        self.parser = MarkdownParser(
            self.config.get('html_output', {})
        )
        self.image_generator = None

        if self.config.get('image_generation', {}).get('enabled'):
            self.image_generator = ImageGenerator(
                self.config.get('image_generation', {})
            )

    def _load_config(self, config_path: str = None) -> dict:
        """Load configuration from file or use defaults"""
        default_config = {
            'image_generation': {
                'enabled': False,
                'service': 'pollinations',
                'width': 1024,
                'height': 1024,
                'style': 'modern, colorful',
                'cover_image': False,
                'image_interval': 5,
                'max_images': 10,
                'save_folder': 'output/images'
            },
            'html_output': {
                'font_size': '16px',
                'line_height': '1.8',
                'max_width': '677px',
                'code_theme': 'github'
            }
        }

        if config_path and Path(config_path).exists():
            with open(config_path, 'r') as f:
                user_config = json.load(f)
                # Merge configs
                default_config.update(user_config)

        return default_config

    def convert(self, input_file: str, output_file: str,
                generate_images: bool = None,
                cover_image: bool = None,
                image_interval: int = None) -> dict:
        """
        Convert Markdown file to WeChat HTML

        Args:
            input_file: Input Markdown file path
            output_file: Output HTML file path
            generate_images: Whether to generate AI images
            cover_image: Whether to generate cover image
            image_interval: Images per N content blocks

        Returns:
            Dict with conversion results
        """
        # Read input file
        with open(input_file, 'r', encoding='utf-8') as f:
            markdown_content = f.read()

        # Parse markdown
        html_content, content_blocks = self.parser.parse(markdown_content)

        # Extract title and keywords
        title = self.parser.extract_title(markdown_content)
        keywords = self.parser.extract_keywords(content_blocks)

        result = {
            'title': title,
            'keywords': keywords,
            'content_blocks': len(content_blocks),
            'images_generated': 0,
            'cover_image': None
        }

        # Generate images if enabled
        if self.image_generator and (generate_images or self.config['image_generation']['enabled']):

            # Determine settings
            if cover_image is None:
                cover_image = self.config['image_generation']['cover_image']
            if image_interval is None:
                image_interval = self.config['image_generation']['image_interval']

            # Create output folder for images
            images_dir = Path(output_file).parent / 'images'
            self.image_generator.save_folder = images_dir
            images_dir.mkdir(parents=True, exist_ok=True)

            # Generate cover image
            if cover_image:
                print(f"Generating cover image for: {title}")
                cover_path = self.image_generator.generate_cover(title, keywords)
                if cover_path:
                    result['cover_image'] = cover_path
                    # Insert cover at the beginning
                    cover_html = self.image_generator.get_image_html(
                        f"images/{Path(cover_path).name}",
                        f"Cover: {title}"
                    )
                    html_content = cover_html + html_content

            # Generate content images
            max_images = self.config['image_generation']['max_images']
            print(f"Generating content images (interval: every {image_interval} blocks)...")

            content_images = self.image_generator.generate_for_content(
                content_blocks,
                interval=image_interval,
                max_images=max_images
            )

            result['images_generated'] = len(content_images)

            # Insert images into HTML
            if content_images:
                html_content = self._insert_images(html_content, content_images)

        # Wrap in complete HTML document
        full_html = self._wrap_html(html_content, title)

        # Write output
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(full_html)

        result['output_file'] = str(output_path)

        return result

    def _insert_images(self, html_content: str, images: list) -> str:
        """Insert generated images into HTML content at appropriate positions"""

        # For simplicity, we'll insert images after specific paragraph indices
        # A more sophisticated approach would use BeautifulSoup to insert at exact positions

        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html_content, 'html.parser')
        paragraphs = soup.find_all('p')

        for img_data in images:
            block_index = img_data['block_index']

            # Find paragraph by approximate position
            if block_index < len(paragraphs):
                target_para = paragraphs[block_index]

                # Create image tag
                img_tag = BeautifulSoup(
                    self.image_generator.get_image_html(
                        f"images/{Path(img_data['image_path']).name}",
                        ""
                    ),
                    'html.parser'
                )

                # Insert after paragraph
                target_para.insert_after(img_tag)

        return str(soup)

    def _wrap_html(self, body_content: str, title: str) -> str:
        """Wrap content in complete HTML document"""

        html_template = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>{title}</title>
    <style>
        body {{
            margin: 0;
            padding: 0;
            background-color: #fff;
        }}
    </style>
</head>
<body>
{body_content}
</body>
</html>"""

        return html_template


def main():
    """Command line interface"""
    parser = argparse.ArgumentParser(
        description='Convert Markdown to WeChat Official Account HTML format',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Basic conversion (no images)
  %(prog)s input.md output.html

  # Convert with AI-generated images
  %(prog)s input.md output.html --generate-images

  # Convert with cover image and custom settings
  %(prog)s input.md output.html --generate-images --cover-image --image-interval 3

  # Use custom config file
  %(prog)s input.md output.html --config my-config.json
        """
    )

    parser.add_argument('input', help='Input Markdown file')
    parser.add_argument('output', help='Output HTML file')
    parser.add_argument('--generate-images', action='store_true',
                        help='Generate AI images for content')
    parser.add_argument('--cover-image', action='store_true',
                        help='Generate cover image from title')
    parser.add_argument('--image-interval', type=int, default=5,
                        help='Generate image every N content blocks (default: 5)')
    parser.add_argument('--image-style', default='modern',
                        choices=['modern', 'colorful', 'minimal', 'illustration',
                                'photography', 'abstract'],
                        help='Image generation style (default: modern)')
    parser.add_argument('--config', help='Path to config JSON file')
    parser.add_argument('--verbose', action='store_true',
                        help='Show detailed output')

    args = parser.parse_args()

    # Check input file exists
    if not Path(args.input).exists():
        print(f"Error: Input file not found: {args.input}")
        sys.exit(1)

    # Create converter
    converter = MarkdownToWechatConverter(args.config)

    # Override config with command line args
    if args.image_style:
        converter.config['image_generation']['style'] = args.image_style

    # Convert
    try:
        print(f"Converting {args.input} -> {args.output}")

        result = converter.convert(
            args.input,
            args.output,
            generate_images=args.generate_images,
            cover_image=args.cover_image,
            image_interval=args.image_interval
        )

        # Print results
        print(f"\nConversion complete!")
        print(f"  Title: {result['title']}")
        print(f"  Content blocks: {result['content_blocks']}")
        print(f"  Images generated: {result['images_generated']}")

        if result['cover_image']:
            print(f"  Cover image: {result['cover_image']}")

        print(f"  Output file: {result['output_file']}")

        if args.verbose:
            print(f"\nTop keywords: {', '.join(result['keywords'][:10])}")

    except Exception as e:
        print(f"Error during conversion: {e}", file=sys.stderr)
        if args.verbose:
            import traceback
            traceback.print_exc()
        sys.exit(1)


if __name__ == '__main__':
    main()
