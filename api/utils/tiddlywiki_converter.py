"""
TiddlyWiki to Markdown Converter

Transparent conversion of TiddlyWiki format to Markdown for editor compatibility.
No legacy endpoints - just smart detection and conversion on the fly.

Phase 3 Optimization: Handle existing TiddlyWiki formatted messages
"""

import re
from typing import Tuple


def detect_tiddlywiki_format(content: str) -> bool:
    """
    Detect if content uses TiddlyWiki format.

    TiddlyWiki patterns:
    - [img[path]] for images
    - [img[title|path]] for images with titles
    - [[link]] for links
    - [[text|link]] for links with custom text
    - [Text](#Tag) for tag links (TiddlyWiki style)

    Args:
        content: Message content to check

    Returns:
        True if TiddlyWiki format detected, False otherwise
    """
    if not content:
        return False

    # Check for TiddlyWiki image syntax: [img[...]]
    if '[img[' in content and ']]' in content:
        return True

    # Check for TiddlyWiki link syntax: [[...]]
    # But exclude Markdown links: [text](url)
    if '[[' in content and ']]' in content:
        # Simple heuristic: if we have [[text]] but no [text](url), it's TiddlyWiki
        has_tiddly_links = bool(re.search(r'\[\[([^\]]+)\]\]', content))
        has_markdown_links = bool(re.search(r'\[([^\]]+)\]\(([^\)]+)\)', content))

        # If we have [[]] syntax and it's not clearly Markdown, assume TiddlyWiki
        if has_tiddly_links and not has_markdown_links:
            return True

    # Check for TiddlyWiki-style tag links: [Text](#Tag) with URL-encoded spaces
    # This is a hybrid format used by some TiddlyWiki exports
    if re.search(r'\[[^\]]+\]\(#[^\)]+%20[^\)]*\)', content):
        return True

    return False


def tiddlywiki_to_markdown(content: str) -> str:
    """
    Convert TiddlyWiki format to Markdown.

    Conversions:
    - [img[path]] → ![](path)
    - [img[title|path]] → ![title](path)
    - [[link]] → [link](link)
    - [[text|link]] → [text](link)
    - [Person Name](#Tag%20Name) → #TagName (convert to hashtag)

    Args:
        content: TiddlyWiki formatted content

    Returns:
        Markdown formatted content
    """
    if not content:
        return content

    result = content

    # Helper function to resolve image paths
    def resolve_image_path(path: str) -> str:
        """Resolve relative image paths to external media or keep as-is."""
        import urllib.parse

        # If already absolute URL, keep it
        if path.startswith('http://') or path.startswith('https://') or path.startswith('/'):
            return path

        # Relative path - resolve to external media endpoint with URL encoding
        # IMPORTANT: URL encode the path to handle spaces and special characters
        encoded_path = urllib.parse.quote(path)
        return f'/api/media/external/{encoded_path}'

    # 1. Convert TiddlyWiki images with title: [img[title|path]] → ![title](resolved_path)
    def replace_img_with_title(match):
        title = match.group(1)
        path = match.group(2)
        resolved_path = resolve_image_path(path)
        return f'![{title}]({resolved_path})'

    result = re.sub(
        r'\[img\[([^\|]+)\|([^\]]+)\]\]',
        replace_img_with_title,
        result
    )

    # 2. Convert TiddlyWiki images without title: [img[path]] → ![](resolved_path)
    def replace_img_without_title(match):
        path = match.group(1)
        resolved_path = resolve_image_path(path)
        return f'![]({resolved_path})'

    result = re.sub(
        r'\[img\[([^\]]+)\]\]',
        replace_img_without_title,
        result
    )

    # 3. Convert TiddlyWiki-style tag links: [Person Name](#Tag%20Name) → #TagName
    # This converts URL-encoded spaces and creates hashtags
    def convert_tag_link(match):
        text = match.group(1)
        tag = match.group(2)
        # Decode URL encoding and remove spaces for hashtag
        import urllib.parse
        decoded_tag = urllib.parse.unquote(tag)
        # Remove # prefix if present
        decoded_tag = decoded_tag.lstrip('#')
        # Convert to hashtag (remove spaces)
        hashtag = decoded_tag.replace(' ', '')
        return f'#{hashtag}'

    result = re.sub(
        r'\[([^\]]+)\]\(#([^\)]+)\)',
        convert_tag_link,
        result
    )

    # 4. Convert TiddlyWiki links with custom text: [[text|link]] → [text](link)
    result = re.sub(
        r'\[\[([^\|]+)\|([^\]]+)\]\]',
        r'[\1](\2)',
        result
    )

    # 5. Convert TiddlyWiki links without custom text: [[link]] → [link](link)
    result = re.sub(
        r'\[\[([^\]]+)\]\]',
        r'[\1](\1)',
        result
    )

    return result


def markdown_to_tiddlywiki(content: str) -> str:
    """
    Convert Markdown format to TiddlyWiki (reverse operation).

    This is provided for completeness but not currently used,
    as we always store Markdown in the database.

    Args:
        content: Markdown formatted content

    Returns:
        TiddlyWiki formatted content
    """
    if not content:
        return content

    result = content

    # 1. Convert Markdown images with alt text: ![alt](path) → [img[alt|path]]
    result = re.sub(
        r'!\[([^\]]*)\]\(([^\)]+)\)',
        lambda m: f'[img[{m.group(1)}|{m.group(2)}]]' if m.group(1) else f'[img[{m.group(2)}]]',
        result
    )

    # 2. Convert Markdown links: [text](url) → [[text|url]] (if text != url)
    # or [[url]] (if text == url)
    result = re.sub(
        r'\[([^\]]+)\]\(([^\)]+)\)',
        lambda m: f'[[{m.group(1)}]]' if m.group(1) == m.group(2) else f'[[{m.group(1)}|{m.group(2)}]]',
        result
    )

    return result


def get_format_info(content: str) -> Tuple[str, bool]:
    """
    Detect format and check if conversion is needed.

    Args:
        content: Message content

    Returns:
        Tuple of (format_name, needs_conversion)
        - format_name: 'tiddlywiki' or 'markdown'
        - needs_conversion: True if content should be converted
    """
    if detect_tiddlywiki_format(content):
        return ('tiddlywiki', True)
    else:
        return ('markdown', False)


# Example usage and tests
if __name__ == '__main__':
    # Test cases
    test_cases = [
        # TiddlyWiki images
        ('[img[photo.jpg]]', '![](photo.jpg)'),
        ('[img[My Photo|photo.jpg]]', '![My Photo](photo.jpg)'),

        # TiddlyWiki links
        ('[[Home]]', '[Home](Home)'),
        ('[[Click Here|https://example.com]]', '[Click Here](https://example.com)'),

        # Mixed content
        ('Check out [[this link]] and [img[image.png]]!',
         'Check out [this link](this link) and ![](image.png)!'),

        # Already Markdown (should remain unchanged)
        ('![Alt text](image.jpg)', '![Alt text](image.jpg)'),
        ('[Link](http://example.com)', '[Link](http://example.com)'),
    ]

    print("🧪 TiddlyWiki Converter Tests\n")

    all_passed = True
    for i, (input_text, expected) in enumerate(test_cases, 1):
        is_tiddly = detect_tiddlywiki_format(input_text)
        output = tiddlywiki_to_markdown(input_text) if is_tiddly else input_text
        passed = output == expected
        all_passed = all_passed and passed

        status = "✅" if passed else "❌"
        print(f"{status} Test {i}:")
        print(f"   Input:    {input_text}")
        print(f"   Expected: {expected}")
        print(f"   Got:      {output}")
        print(f"   TiddlyWiki detected: {is_tiddly}\n")

    print(f"\n{'✅ All tests passed!' if all_passed else '❌ Some tests failed!'}")
