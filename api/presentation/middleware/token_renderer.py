"""
Media Token Renderer

Middleware for rendering [img[...]] tokens in message content to HTML img tags
with presigned URLs.
"""

import re
import logging
from typing import Optional, Dict, Any
import asyncio

import httpx


logger = logging.getLogger(__name__)


class MediaTokenRenderer:
    """
    Renderer for media tokens in message content.
    
    Converts [img[alias_or_id]] tokens to HTML img tags with presigned URLs.
    """
    
    def __init__(
        self,
        media_api_base_url: str = "http://localhost:8000/api/media",
        default_kind: str = "fit_1024",
        default_ttl: int = 900,
        cache_ttl: int = 300,
        timeout_seconds: int = 5
    ):
        """
        Initialize media token renderer.
        
        Args:
            media_api_base_url: Base URL for media API
            default_kind: Default rendition kind to use
            default_ttl: Default URL TTL in seconds
            cache_ttl: Cache TTL for resolved URLs
            timeout_seconds: HTTP request timeout
        """
        self.media_api_base_url = media_api_base_url.rstrip('/')
        self.default_kind = default_kind
        self.default_ttl = default_ttl
        self.cache_ttl = cache_ttl
        self.timeout_seconds = timeout_seconds
        
        # Simple in-memory cache for resolved URLs
        self._url_cache: Dict[str, Dict[str, Any]] = {}
        
        # Regex pattern for media tokens
        self.media_token_pattern = re.compile(r'\[img\[([^\]]+)\]\]')
    
    async def render_media_tokens(self, text: str) -> str:
        """
        Render media tokens in text to HTML img tags.
        
        Args:
            text: Text content with potential media tokens
            
        Returns:
            Text with media tokens replaced by HTML img tags
        """
        if not text or '[img[' not in text:
            return text
        
        # Find all media tokens
        tokens = self.media_token_pattern.findall(text)
        if not tokens:
            return text
        
        # Resolve URLs for all tokens concurrently
        url_tasks = [
            self._resolve_media_url(token.strip())
            for token in tokens
        ]
        
        try:
            resolved_urls = await asyncio.gather(*url_tasks, return_exceptions=True)
        except Exception as e:
            logger.error(f"Failed to resolve media URLs: {e}")
            # Return original text if resolution fails
            return text
        
        # Replace tokens with HTML img tags
        rendered_text = text
        for i, token in enumerate(tokens):
            token_pattern = f'[img[{token}]]'
            
            # Get resolved URL (or exception)
            url_result = resolved_urls[i]
            
            if isinstance(url_result, Exception):
                logger.warning(f"Failed to resolve media token '{token}': {url_result}")
                # Replace with placeholder or remove token
                img_tag = f'<span class="media-error" data-token="{token}">⚠️ Media not available</span>'
            else:
                # Create img tag with resolved URL
                img_tag = self._create_img_tag(token, url_result)
            
            rendered_text = rendered_text.replace(token_pattern, img_tag)
        
        return rendered_text
    
    async def _resolve_media_url(self, id_or_alias: str) -> str:
        """
        Resolve media ID or alias to a presigned URL.
        
        Args:
            id_or_alias: Media identifier or alias
            
        Returns:
            Presigned URL for the media
            
        Raises:
            Exception: If URL resolution fails
        """
        # Check cache first
        cache_key = f"{id_or_alias}:{self.default_kind}"
        cached_entry = self._url_cache.get(cache_key)
        
        if cached_entry and self._is_cache_valid(cached_entry):
            return cached_entry['url']
        
        # Resolve URL via API
        api_url = f"{self.media_api_base_url}/{id_or_alias}/url"
        params = {
            'kind': self.default_kind,
            'ttl': self.default_ttl
        }
        
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            try:
                response = await client.get(api_url, params=params)
                response.raise_for_status()
                
                data = response.json()
                resolved_url = data['url']
                
                # Cache the resolved URL
                self._cache_url(cache_key, resolved_url)
                
                return resolved_url
                
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    raise FileNotFoundError(f"Media not found: {id_or_alias}")
                else:
                    raise RuntimeError(f"API error: {e.response.status_code}")
                    
            except httpx.TimeoutException:
                raise TimeoutError(f"Timeout resolving media: {id_or_alias}")
                
            except Exception as e:
                raise RuntimeError(f"Failed to resolve media URL: {e}")
    
    def _create_img_tag(self, token: str, url: str) -> str:
        """
        Create HTML img tag with proper attributes.
        
        Args:
            token: Original media token
            url: Resolved presigned URL
            
        Returns:
            HTML img tag string
        """
        return (
            f'<img src="{url}" '
            f'loading="lazy" '
            f'decoding="async" '
            f'referrerpolicy="no-referrer" '
            f'data-media-token="{token}" '
            f'alt="Media: {token}" '
            f'style="max-width: 100%; height: auto;" '
            f'/>'
        )
    
    def _cache_url(self, cache_key: str, url: str) -> None:
        """Cache a resolved URL."""
        import time
        self._url_cache[cache_key] = {
            'url': url,
            'cached_at': time.time()
        }
        
        # Simple cache cleanup - remove old entries
        self._cleanup_cache()
    
    def _is_cache_valid(self, cache_entry: Dict[str, Any]) -> bool:
        """Check if cached URL is still valid."""
        import time
        age = time.time() - cache_entry['cached_at']
        return age < self.cache_ttl
    
    def _cleanup_cache(self) -> None:
        """Remove expired entries from cache."""
        import time
        current_time = time.time()
        expired_keys = [
            key for key, entry in self._url_cache.items()
            if current_time - entry['cached_at'] > self.cache_ttl
        ]
        
        for key in expired_keys:
            del self._url_cache[key]
    
    def extract_media_tokens(self, text: str) -> list[str]:
        """
        Extract all media tokens from text without rendering.
        
        Args:
            text: Text to extract tokens from
            
        Returns:
            List of media tokens found
        """
        if not text:
            return []
        
        return self.media_token_pattern.findall(text)
    
    def has_media_tokens(self, text: str) -> bool:
        """
        Check if text contains any media tokens.
        
        Args:
            text: Text to check
            
        Returns:
            True if media tokens are found
        """
        return bool(text and '[img[' in text and self.media_token_pattern.search(text))


# Global renderer instance
_renderer_instance: Optional[MediaTokenRenderer] = None


def get_media_token_renderer() -> MediaTokenRenderer:
    """
    Get global media token renderer instance.
    
    Returns:
        MediaTokenRenderer instance
    """
    global _renderer_instance
    if _renderer_instance is None:
        _renderer_instance = MediaTokenRenderer()
    return _renderer_instance


def configure_media_token_renderer(
    media_api_base_url: str = "http://localhost:8000/api/media",
    default_kind: str = "fit_1024",
    default_ttl: int = 900,
    cache_ttl: int = 300,
    timeout_seconds: int = 5
) -> None:
    """
    Configure global media token renderer.
    
    Args:
        media_api_base_url: Base URL for media API
        default_kind: Default rendition kind
        default_ttl: Default URL TTL
        cache_ttl: Cache TTL for URLs
        timeout_seconds: HTTP timeout
    """
    global _renderer_instance
    _renderer_instance = MediaTokenRenderer(
        media_api_base_url=media_api_base_url,
        default_kind=default_kind,
        default_ttl=default_ttl,
        cache_ttl=cache_ttl,
        timeout_seconds=timeout_seconds
    )


async def render_media_tokens(text: str) -> str:
    """
    Convenience function to render media tokens in text.
    
    Uses the global renderer instance.
    
    Args:
        text: Text content with potential media tokens
        
    Returns:
        Text with media tokens replaced by HTML img tags
    """
    renderer = get_media_token_renderer()
    return await renderer.render_media_tokens(text)


# Helper functions for message processing

async def process_message_content(content: str) -> str:
    """
    Process message content to render all media tokens.
    
    This is the main function to use when displaying message content
    in the frontend or API responses.
    
    Args:
        content: Raw message content
        
    Returns:
        Processed content with rendered media
    """
    return await render_media_tokens(content)


def preprocess_message_for_storage(content: str) -> str:
    """
    Preprocess message content before storage.
    
    This function can be used to validate or normalize media tokens
    before storing messages in the database.
    
    Args:
        content: Message content to preprocess
        
    Returns:
        Preprocessed content
    """
    # For now, just return content as-is
    # Could add validation logic here
    return content


async def get_message_media_references(content: str) -> list[str]:
    """
    Get list of media references in message content.
    
    Useful for analytics and dependency tracking.
    
    Args:
        content: Message content to analyze
        
    Returns:
        List of media IDs/aliases referenced
    """
    renderer = get_media_token_renderer()
    return renderer.extract_media_tokens(content)


# Integration example for existing message processing

class MessageContentProcessor:
    """
    Example processor that integrates media token rendering
    with existing message processing pipeline.
    """
    
    def __init__(self):
        self.renderer = get_media_token_renderer()
    
    async def process_for_display(self, message_content: str) -> str:
        """
        Process message content for display in UI.
        
        Args:
            message_content: Raw message content
            
        Returns:
            Processed content ready for display
        """
        # First, render media tokens
        content_with_media = await self.renderer.render_media_tokens(message_content)
        
        # Could add other processing here:
        # - Markdown rendering
        # - Link detection
        # - Mention processing
        # - Code highlighting
        
        return content_with_media
    
    async def process_for_api(self, message_content: str) -> dict:
        """
        Process message content for API response.
        
        Args:
            message_content: Raw message content
            
        Returns:
            Dictionary with processed content and metadata
        """
        # Render media tokens
        rendered_content = await self.renderer.render_media_tokens(message_content)
        
        # Extract media references
        media_refs = self.renderer.extract_media_tokens(message_content)
        
        return {
            "raw_content": message_content,
            "rendered_content": rendered_content,
            "media_references": media_refs,
            "has_media": len(media_refs) > 0
        }