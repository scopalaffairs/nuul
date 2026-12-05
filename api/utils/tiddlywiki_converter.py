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

    # ---- Media handling -------------------------------------------------
    # Route every media reference through /api/media/by-name/, which resolves
    # the bytes from the media store (by filename or alias) and falls back to
    # the external TiddlyWiki mount. Pick the output markup by file type so the
    # editor renders images, audio, video and PDFs correctly (not just images).
    import urllib.parse

    AUDIO_EXTS = {'mp3', 'wav', 'aif', 'aiff', 'flac', 'ogg', 'oga',
                  'aac', 'm4a', 'opus'}
    VIDEO_EXTS = {'mp4', 'webm', 'mov', 'm4v', 'ogv'}
    IMAGE_EXTS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp',
                  'tif', 'tiff', 'heic', 'heif', 'avif'}

    def _attr_escape(value: str) -> str:
        return (value or '').replace('&', '&amp;').replace('"', '&quot;') \
            .replace('<', '&lt;').replace('>', '&gt;')

    def resolve_media_url(ref: str) -> str:
        """Resolve a media reference (filename, sha256 or URL) to a URL the
        backend can serve. Absolute URLs and paths are kept as-is; everything
        else is routed through the by-name resolver endpoint."""
        ref = (ref or '').strip()
        if ref.startswith(('http://', 'https://', '/')):
            return ref
        return f'/api/media/by-name/{urllib.parse.quote(ref, safe="")}'

    def _ext(ref: str) -> str:
        name = ref.split('/')[-1].split('?')[0]
        return name.rsplit('.', 1)[-1].lower() if '.' in name else ''

    def emit_media(ref: str, title: str = '') -> str:
        """Return Markdown/HTML for a media reference based on its type.
        Images use Markdown; audio/video/pdf use HTML tags that the editor's
        Tiptap extensions render as players. Block tags are wrapped in blank
        lines so the Markdown parser treats them as standalone HTML blocks."""
        ref = (ref or '').strip()
        title = (title or '').strip()
        url = resolve_media_url(ref)
        ext = _ext(ref)
        filename = ref.split('/')[-1]

        if ext in AUDIO_EXTS:
            return f'\n\n<audio src="{_attr_escape(url)}" controls></audio>\n\n'
        if ext in VIDEO_EXTS:
            return f'\n\n<video src="{_attr_escape(url)}" controls></video>\n\n'
        if ext == 'pdf':
            return (f'\n\n<div data-type="pdf" data-src="{_attr_escape(url)}" '
                    f'data-filename="{_attr_escape(filename)}"></div>\n\n')
        # Default: render as image. Covers known image extensions as well as
        # extension-less / sha256 references (previously treated as images too).
        return f'![{title}]({url})'

    # 1. TiddlyWiki media with title: [img[title|path]] → typed media markup
    result = re.sub(
        r'\[img\[([^\|\]]+)\|([^\]]+)\]\]',
        lambda m: emit_media(m.group(2), m.group(1)),
        result
    )

    # 2. TiddlyWiki media without title: [img[path]] → typed media markup
    result = re.sub(
        r'\[img\[([^\]]+)\]\]',
        lambda m: emit_media(m.group(1)),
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

    # 6. Conservative media transclusions: {{file.ext}} where the body is a
    #    single bare filename with a known media extension. Template macros
    #    such as {{!!title}} or {{Foo||template}} are left untouched.
    def _maybe_media_transclusion(match):
        inner = match.group(1).strip()
        if any(ch in inner for ch in ('|', '{', '}', '!')):
            return match.group(0)
        ext = _ext(inner)
        if ext in IMAGE_EXTS or ext in AUDIO_EXTS or ext in VIDEO_EXTS or ext == 'pdf':
            return emit_media(inner)
        return match.group(0)

    result = re.sub(r'\{\{([^{}]+)\}\}', _maybe_media_transclusion, result)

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
        # TiddlyWiki media -> routed through the by-name resolver, typed by extension
        ('[img[photo.jpg]]', '![](/api/media/by-name/photo.jpg)'),
        ('[img[My Photo|photo.jpg]]', '![My Photo](/api/media/by-name/photo.jpg)'),
        ('[img[song.mp3]]',
         '\n\n<audio src="/api/media/by-name/song.mp3" controls></audio>\n\n'),
        ('[img[clip.mp4]]',
         '\n\n<video src="/api/media/by-name/clip.mp4" controls></video>\n\n'),

        # Absolute URLs are kept as-is
        ('[img[https://example.com/a.png]]', '![](https://example.com/a.png)'),

        # TiddlyWiki links
        ('[[Home]]', '[Home](Home)'),
        ('[[Click Here|https://example.com]]', '[Click Here](https://example.com)'),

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
