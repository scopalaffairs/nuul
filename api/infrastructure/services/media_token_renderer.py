"""
Media Token Renderer

Renders [img[...]] tokens in content with proper media URL resolution.
Supports various token formats and security validation.
"""

import logging
import re
from typing import Dict, List, Optional, Tuple, Union
from dataclasses import dataclass
from urllib.parse import urljoin

from infrastructure.database.production_media_repository import ProductionMediaRepository
from infrastructure.services.production_media_service import ProductionMediaService


logger = logging.getLogger(__name__)


@dataclass
class MediaToken:
    """Represents a parsed media token."""
    full_match: str          # The complete token including brackets
    media_id: str           # SHA256 hash or alias
    rendition: str          # Rendition type (original, fit_1024, thumb_256)
    alt_text: Optional[str] # Alternative text for accessibility
    css_class: Optional[str] # CSS class for styling
    attributes: Dict[str, str] # Additional HTML attributes
    start_pos: int          # Position in text where token starts
    end_pos: int            # Position in text where token ends


@dataclass
class RenderingResult:
    """Result of token rendering operation."""
    rendered_content: str
    tokens_processed: int
    tokens_resolved: int
    failed_tokens: List[str]
    warnings: List[str]


class MediaTokenRenderer:
    """
    Renders media tokens in content.
    
    Supported formats:
    - [img[sha256_hash]]
    - [img[alias_name]]
    - [img[sha256_hash|thumb_256]]
    - [img[alias_name|fit_1024|Alt text here]]
    - [img[media_id|rendition|alt_text|class=my-class]]
    """
    
    # Regex pattern for media tokens
    TOKEN_PATTERN = re.compile(
        r'\[img\[([^\]]+)\]\]',
        re.IGNORECASE | re.MULTILINE
    )
    
    # Default rendition if not specified
    DEFAULT_RENDITION = "fit_1024"
    
    # Maximum token length to prevent abuse
    MAX_TOKEN_LENGTH = 500
    
    def __init__(
        self,
        media_repository: ProductionMediaRepository,
        media_service: ProductionMediaService,
        default_ttl: int = 900
    ):
        """
        Initialize media token renderer.
        
        Args:
            media_repository: Repository for media lookups
            media_service: Service for URL generation
            default_ttl: Default TTL for presigned URLs in seconds
        """
        self.media_repository = media_repository
        self.media_service = media_service
        self.default_ttl = default_ttl
    
    async def render_content(
        self,
        content: str,
        base_url: Optional[str] = None,
        css_class_prefix: str = "media-",
        max_tokens: int = 50
    ) -> RenderingResult:
        """
        Render all media tokens in content.
        
        Args:
            content: Content containing media tokens
            base_url: Base URL for building absolute URLs
            css_class_prefix: Prefix for generated CSS classes
            max_tokens: Maximum tokens to process (security limit)
            
        Returns:
            RenderingResult with rendered content and statistics
        """
        if not content:
            return RenderingResult(
                rendered_content="",
                tokens_processed=0,
                tokens_resolved=0,
                failed_tokens=[],
                warnings=[]
            )
        
        # Find all tokens
        tokens = self._parse_tokens(content)
        
        if not tokens:
            return RenderingResult(
                rendered_content=content,
                tokens_processed=0,
                tokens_resolved=0,
                failed_tokens=[],
                warnings=[]
            )
        
        # Security check: limit number of tokens
        if len(tokens) > max_tokens:
            logger.warning(f"Content contains {len(tokens)} media tokens, limiting to {max_tokens}")
            tokens = tokens[:max_tokens]
        
        # Process tokens in reverse order to maintain position offsets
        tokens.sort(key=lambda t: t.start_pos, reverse=True)
        
        rendered_content = content
        tokens_resolved = 0
        failed_tokens = []
        warnings = []
        
        for token in tokens:
            try:
                # Resolve media URL
                media_url = await self._resolve_media_url(token)
                
                if media_url:
                    # Generate HTML
                    html = self._generate_html(
                        token=token,
                        media_url=media_url,
                        css_class_prefix=css_class_prefix
                    )
                    
                    # Replace token with HTML
                    rendered_content = (
                        rendered_content[:token.start_pos] +
                        html +
                        rendered_content[token.end_pos:]
                    )
                    
                    tokens_resolved += 1
                    
                else:
                    failed_tokens.append(token.full_match)
                    logger.warning(f"Failed to resolve media token: {token.media_id}")
                    
            except Exception as e:
                failed_tokens.append(token.full_match)
                warnings.append(f"Error processing token {token.media_id}: {str(e)}")
                logger.error(f"Error processing media token {token.media_id}: {e}")
        
        return RenderingResult(
            rendered_content=rendered_content,
            tokens_processed=len(tokens),
            tokens_resolved=tokens_resolved,
            failed_tokens=failed_tokens,
            warnings=warnings
        )
    
    def _parse_tokens(self, content: str) -> List[MediaToken]:
        """
        Parse all media tokens from content.
        
        Args:
            content: Content to parse
            
        Returns:
            List of parsed MediaToken objects
        """
        tokens = []
        
        for match in self.TOKEN_PATTERN.finditer(content):
            full_match = match.group(0)
            token_content = match.group(1)
            
            # Security check: token length limit
            if len(full_match) > self.MAX_TOKEN_LENGTH:
                logger.warning(f"Skipping oversized media token: {len(full_match)} chars")
                continue
            
            try:
                token = self._parse_single_token(
                    full_match=full_match,
                    token_content=token_content,
                    start_pos=match.start(),
                    end_pos=match.end()
                )
                
                if token:
                    tokens.append(token)
                    
            except Exception as e:
                logger.warning(f"Failed to parse media token '{full_match}': {e}")
        
        return tokens
    
    def _parse_single_token(
        self,
        full_match: str,
        token_content: str,
        start_pos: int,
        end_pos: int
    ) -> Optional[MediaToken]:
        """
        Parse a single media token.
        
        Token format: media_id|rendition|alt_text|key=value|key=value
        
        Args:
            full_match: Complete token including brackets
            token_content: Content inside the brackets
            start_pos: Start position in original content
            end_pos: End position in original content
            
        Returns:
            Parsed MediaToken or None if invalid
        """
        # Split by pipe separator
        parts = [part.strip() for part in token_content.split('|')]
        
        if not parts or not parts[0]:
            logger.warning(f"Empty media ID in token: {full_match}")
            return None
        
        media_id = parts[0]
        rendition = self.DEFAULT_RENDITION
        alt_text = None
        css_class = None
        attributes = {}
        
        # Process additional parts
        for i, part in enumerate(parts[1:], start=1):
            if not part:
                continue
            
            # Check if it's a key=value attribute
            if '=' in part:
                key, value = part.split('=', 1)
                key = key.strip().lower()
                value = value.strip()
                
                if key == 'class':
                    css_class = value
                elif key == 'alt':
                    alt_text = value
                else:
                    # Store other attributes
                    attributes[key] = value
            
            # Check if it's a rendition type
            elif part.lower() in ['original', 'fit_1024', 'thumb_256']:
                rendition = part.lower()
            
            # Otherwise, treat as alt text (for backward compatibility)
            elif i == 2 and not alt_text:  # Second parameter is alt text
                alt_text = part
        
        return MediaToken(
            full_match=full_match,
            media_id=media_id,
            rendition=rendition,
            alt_text=alt_text,
            css_class=css_class,
            attributes=attributes,
            start_pos=start_pos,
            end_pos=end_pos
        )
    
    async def _resolve_media_url(self, token: MediaToken) -> Optional[str]:
        """
        Resolve media token to actual URL.
        
        Args:
            token: Parsed media token
            
        Returns:
            Presigned URL or None if not found
        """
        try:
            # First check if media exists
            media = None
            
            # Try as SHA256 hash first
            if len(token.media_id) == 64 and all(c in '0123456789abcdef' for c in token.media_id.lower()):
                media = await self.media_repository.get_by_sha256(token.media_id)
            
            # If not found or not a valid SHA256, try as alias
            if not media:
                media = await self.media_repository.get_by_alias(token.media_id)
            
            if not media:
                logger.debug(f"Media not found for token: {token.media_id}")
                return None
            
            # Generate presigned URL
            url = await self.media_service.resolve_presigned_url(
                id_or_alias=media.sha256,  # Always use SHA256 for resolution
                kind=token.rendition,
                ttl_seconds=self.default_ttl
            )
            
            return url
            
        except Exception as e:
            logger.error(f"Error resolving media URL for {token.media_id}: {e}")
            return None
    
    def _generate_html(
        self,
        token: MediaToken,
        media_url: str,
        css_class_prefix: str
    ) -> str:
        """
        Generate HTML for a media token.
        
        Args:
            token: Parsed media token
            media_url: Resolved media URL
            css_class_prefix: CSS class prefix
            
        Returns:
            HTML string for the media
        """
        # Start building attributes
        attrs = {}
        
        # Add source URL
        attrs['src'] = media_url
        
        # Add alt text
        if token.alt_text:
            attrs['alt'] = self._escape_html_attribute(token.alt_text)
        else:
            attrs['alt'] = f"Media {token.media_id[:8]}"
        
        # Add CSS classes
        css_classes = []
        
        # Default class based on rendition
        css_classes.append(f"{css_class_prefix}{token.rendition.replace('_', '-')}")
        
        # Add custom class if specified
        if token.css_class:
            css_classes.append(self._escape_html_attribute(token.css_class))
        
        attrs['class'] = ' '.join(css_classes)
        
        # Add loading attribute for performance
        attrs['loading'] = 'lazy'
        
        # Add additional attributes from token
        for key, value in token.attributes.items():
            # Sanitize attribute names and values
            safe_key = self._sanitize_attribute_name(key)
            safe_value = self._escape_html_attribute(value)
            
            if safe_key and safe_key not in attrs:
                attrs[safe_key] = safe_value
        
        # Build HTML tag
        attr_strings = [f'{key}="{value}"' for key, value in attrs.items()]
        html = f'<img {" ".join(attr_strings)} />'
        
        return html
    
    def _escape_html_attribute(self, value: str) -> str:
        """
        Escape HTML attribute value.
        
        Args:
            value: Raw attribute value
            
        Returns:
            Escaped value safe for HTML attributes
        """
        if not isinstance(value, str):
            value = str(value)
        
        # Basic HTML escaping for attributes
        value = value.replace('&', '&amp;')
        value = value.replace('"', '&quot;')
        value = value.replace("'", '&#x27;')
        value = value.replace('<', '&lt;')
        value = value.replace('>', '&gt;')
        
        return value
    
    def _sanitize_attribute_name(self, name: str) -> Optional[str]:
        """
        Sanitize HTML attribute name.
        
        Args:
            name: Raw attribute name
            
        Returns:
            Sanitized attribute name or None if invalid
        """
        if not isinstance(name, str):
            return None
        
        # Only allow alphanumeric characters, hyphens, and underscores
        sanitized = re.sub(r'[^a-zA-Z0-9\-_]', '', name.lower())
        
        # Must start with a letter
        if not sanitized or not sanitized[0].isalpha():
            return None
        
        # Blacklist certain attributes for security
        blacklisted = {
            'onclick', 'onload', 'onerror', 'onmouseover', 'onmouseout',
            'onfocus', 'onblur', 'onchange', 'onsubmit', 'script',
            'javascript', 'vbscript', 'data'
        }
        
        if sanitized in blacklisted:
            return None
        
        return sanitized
    
    def extract_media_references(self, content: str) -> List[str]:
        """
        Extract all media references from content without rendering.
        
        Args:
            content: Content to analyze
            
        Returns:
            List of media IDs referenced in the content
        """
        tokens = self._parse_tokens(content)
        return [token.media_id for token in tokens]
    
    def validate_token_syntax(self, token: str) -> Tuple[bool, Optional[str]]:
        """
        Validate media token syntax.
        
        Args:
            token: Token to validate (with or without brackets)
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        # Add brackets if not present
        if not token.startswith('[img[') or not token.endswith(']]'):
            if not token.startswith('['):
                token = f'[img[{token}]]'
            else:
                return False, "Invalid token format"
        
        # Check overall format
        if not self.TOKEN_PATTERN.match(token):
            return False, "Token does not match expected pattern"
        
        # Check length
        if len(token) > self.MAX_TOKEN_LENGTH:
            return False, f"Token too long (max {self.MAX_TOKEN_LENGTH} characters)"
        
        # Try to parse
        try:
            match = self.TOKEN_PATTERN.match(token)
            if match:
                parsed_token = self._parse_single_token(
                    full_match=token,
                    token_content=match.group(1),
                    start_pos=0,
                    end_pos=len(token)
                )
                
                if parsed_token:
                    return True, None
                else:
                    return False, "Failed to parse token content"
            else:
                return False, "Token format validation failed"
                
        except Exception as e:
            return False, f"Token parsing error: {str(e)}"


# Factory function for dependency injection

def create_media_token_renderer(
    media_repository: ProductionMediaRepository,
    media_service: ProductionMediaService,
    default_ttl: int = 900
) -> MediaTokenRenderer:
    """
    Factory function for creating MediaTokenRenderer.
    
    Args:
        media_repository: Media repository implementation
        media_service: Media service implementation
        default_ttl: Default TTL for URLs
        
    Returns:
        Configured MediaTokenRenderer instance
    """
    return MediaTokenRenderer(
        media_repository=media_repository,
        media_service=media_service,
        default_ttl=default_ttl
    )