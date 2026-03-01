#!/usr/bin/env python3
"""
AI Image Generator using Pollinations AI (Free Service)
Generates images based on text prompts for article illustrations
"""

import os
import re
import time
import requests
from pathlib import Path
from typing import List, Dict, Optional
from urllib.parse import quote


class ImageGenerator:
    """Generate images using Pollinations AI (free service)"""

    def __init__(self, config: Dict = None):
        self.config = config or {}
        self.base_url = "https://image.pollinations.ai/prompt"
        self.width = self.config.get('width', 1024)
        self.height = self.config.get('height', 1024)
        self.style = self.config.get('style', 'modern')
        self.save_folder = Path(self.config.get('save_folder', 'output/images'))
        self.save_folder.mkdir(parents=True, exist_ok=True)

    def generate(self, prompt: str, filename: str = None, enhance_prompt: bool = True) -> Optional[str]:
        """
        Generate a single image from prompt

        Args:
            prompt: Text description of the image
            filename: Output filename (auto-generated if not provided)
            enhance_prompt: Whether to enhance the prompt with style keywords

        Returns:
            Path to saved image file, or None if failed
        """
        # Enhance prompt with style
        if enhance_prompt:
            prompt = self._enhance_prompt(prompt, self.style)

        # Build URL
        encoded_prompt = quote(prompt)
        url = f"{self.base_url}/{encoded_prompt}?width={self.width}&height={self.height}&nologo=true"

        # Generate filename
        if not filename:
            filename = self._generate_filename(prompt)

        output_path = self.save_folder / filename

        # Download image
        try:
            print(f"Generating image: {prompt[:60]}...")
            response = requests.get(url, timeout=60)
            response.raise_for_status()

            # Save image
            with open(output_path, 'wb') as f:
                f.write(response.content)

            print(f"Saved: {output_path}")
            return str(output_path)

        except Exception as e:
            print(f"Error generating image: {e}")
            return None

    def generate_batch(self, prompts: List[str], delay: float = 1.0) -> List[str]:
        """
        Generate multiple images

        Args:
            prompts: List of text prompts
            delay: Delay between requests in seconds

        Returns:
            List of paths to saved images
        """
        results = []

        for i, prompt in enumerate(prompts):
            print(f"Generating image {i+1}/{len(prompts)}")

            filename = f"image_{i+1:03d}.jpg"
            result = self.generate(prompt, filename)

            if result:
                results.append(result)

            # Delay to avoid rate limiting
            if i < len(prompts) - 1:
                time.sleep(delay)

        return results

    def generate_for_content(self, content_blocks: List[Dict], interval: int = 5,
                           max_images: int = 10) -> List[Dict]:
        """
        Generate images for content blocks

        Args:
            content_blocks: List of content blocks from markdown parser
            interval: Generate image every N blocks
            max_images: Maximum number of images to generate

        Returns:
            List of dicts with block_index and image_path
        """
        images = []
        generated_count = 0

        # Filter blocks suitable for images (paragraphs, titles)
        image_blocks = [
            b for b in content_blocks
            if b['type'] in ['p', 'h1', 'h2', 'h3'] and b['word_count'] > 20
        ]

        # Select blocks based on interval
        selected_blocks = image_blocks[::interval][:max_images]

        for block in selected_blocks:
            # Generate prompt from content
            prompt = self._create_prompt_from_block(block)

            # Generate image
            filename = f"image_block_{block['index']:03d}.jpg"
            image_path = self.generate(prompt, filename)

            if image_path:
                images.append({
                    'block_index': block['index'],
                    'image_path': image_path,
                    'prompt': prompt
                })
                generated_count += 1

                if generated_count >= max_images:
                    break

        return images

    def generate_cover(self, title: str, keywords: List[str] = None) -> Optional[str]:
        """
        Generate a cover image based on article title

        Args:
            title: Article title
            keywords: Optional keywords for better context

        Returns:
            Path to saved cover image
        """
        # Create enhanced cover prompt
        prompt_parts = [
            "Professional cover image for article titled:",
            f'"{title}"',
        ]

        if keywords:
            prompt_parts.append(f"Keywords: {', '.join(keywords[:5])}")

        prompt_parts.append("Clean, modern design, high quality, suitable for article header")

        prompt = " | ".join(prompt_parts)

        return self.generate(prompt, "cover.jpg")

    def _enhance_prompt(self, prompt: str, style: str) -> str:
        """Enhance prompt with style and quality keywords"""

        style_keywords = {
            'modern': 'modern, clean, minimalist, professional',
            'colorful': 'vibrant colors, colorful, dynamic',
            'minimal': 'minimalist, simple, clean lines, monochrome',
            'illustration': 'digital illustration, artistic, hand-drawn style',
            'photography': 'photorealistic, professional photography',
            'abstract': 'abstract art, creative, artistic',
        }

        # Get style keywords
        style_suffix = style_keywords.get(style, style_keywords['modern'])

        # Build enhanced prompt
        enhanced = f"{prompt} | {style_suffix} | high quality, detailed, professional"

        return enhanced

    def _create_prompt_from_block(self, block: Dict) -> str:
        """Create image prompt from content block"""

        content = block['content']

        # Truncate long content
        if len(content) > 200:
            content = content[:200] + "..."

        # Add context based on block type
        if block.get('is_title'):
            prompt = f"Illustration for section titled: {content}"
        else:
            prompt = f"Illustration showing: {content}"

        return prompt

    def _generate_filename(self, prompt: str) -> str:
        """Generate filename from prompt"""
        # Extract key words from prompt
        words = re.findall(r'\w+', prompt)[:5]
        safe_words = [w for w in words if len(w) > 2]

        if safe_words:
            base = "_".join(safe_words).lower()
            # Limit filename length
            base = base[:50]
            return f"{base}.jpg"
        else:
            return f"generated_{int(time.time())}.jpg"

    def get_image_markdown(self, image_path: str, alt_text: str = "") -> str:
        """
        Get markdown formatted image tag

        Args:
            image_path: Path to image file
            alt_text: Alt text for image

        Returns:
            Markdown image syntax
        """
        # Convert to relative path if possible
        rel_path = Path(image_path).name
        return f"![{alt_text}]({rel_path})"

    def get_image_html(self, image_path: str, alt_text: str = "",
                      style: str = None) -> str:
        """
        Get HTML formatted image tag with inline styles

        Args:
            image_path: Path to image file
            alt_text: Alt text for image
            style: Additional inline styles

        Returns:
            HTML img tag
        """
        # Default style for WeChat
        default_style = "max-width: 100%; height: auto; display: block; margin: 20px auto;"

        if style:
            default_style = style

        return f'<img src="{image_path}" alt="{alt_text}" style="{default_style}">'


class PromptBuilder:
    """Build better image prompts from content"""

    @staticmethod
    def from_title(title: str, style: str = "modern") -> str:
        """Create prompt from article title"""
        return f"Professional illustration representing: {title} | {style} style | high quality"

    @staticmethod
    def from_paragraph(text: str, max_length: int = 100) -> str:
        """Create prompt from paragraph text"""
        # Extract key concepts
        text = text.strip()

        if len(text) > max_length:
            # Get first sentence
            first_sentence = text.split('。')[0]
            text = first_sentence if len(first_sentence) > 20 else text[:max_length]

        return f"Illustration showing: {text}"

    @staticmethod
    def from_keywords(keywords: List[str], style: str = "modern") -> str:
        """Create prompt from keywords"""
        keyword_str = ", ".join(keywords[:5])
        return f"Professional illustration featuring: {keyword_str} | {style} style | high quality"


def main():
    """Command line interface"""
    import argparse

    parser = argparse.ArgumentParser(description="Generate AI images using Pollinations AI")
    parser.add_argument("prompt", help="Text prompt for image generation")
    parser.add_argument("-o", "--output", help="Output filename")
    parser.add_argument("-s", "--style", default="modern", help="Image style")
    parser.add_argument("--width", type=int, default=1024, help="Image width")
    parser.add_argument("--height", type=int, default=1024, help="Image height")
    parser.add_argument("--batch", help="File containing prompts (one per line)")

    args = parser.parse_args()

    config = {
        'width': args.width,
        'height': args.height,
        'style': args.style
    }

    generator = ImageGenerator(config)

    if args.batch:
        # Batch mode
        with open(args.batch, 'r') as f:
            prompts = [line.strip() for line in f if line.strip()]

        results = generator.generate_batch(prompts)
        print(f"\nGenerated {len(results)} images")
    else:
        # Single image mode
        result = generator.generate(args.prompt, args.output)
        if result:
            print(f"\nImage saved to: {result}")
        else:
            print("\nFailed to generate image")


if __name__ == '__main__':
    main()
