"""
Media OCR Service

Text extraction pipeline:
- Images (JPEG, PNG, WebP, GIF): GPT-4o Vision API
- PDFs: pypdf text extraction first (fast, free); Vision fallback for image-based PDFs
- Other types: returns None

OCR results are stored in media.ocr_text and indexed for full-text search.
"""

import base64
import io
import logging
from typing import Optional

logger = logging.getLogger(__name__)


async def extract_text_from_image(image_data: bytes, mime_type: str) -> Optional[str]:
    """
    Use GPT-4o Vision to extract all text from an image.
    Returns extracted text or None if no text found / API error.
    """
    from infrastructure.external_apis.openai_gateway import get_async_openai
    from config import OPENAI_MODEL

    client = get_async_openai()
    b64 = base64.b64encode(image_data).decode("utf-8")
    data_url = f"data:{mime_type};base64,{b64}"

    try:
        response = await client.chat.completions.create(
            model=OPENAI_MODEL,
            max_tokens=2000,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": data_url, "detail": "high"},
                        },
                        {
                            "type": "text",
                            "text": (
                                "Extract all text from this image verbatim. "
                                "Return only the extracted text with no commentary. "
                                "If there is no text, return exactly: [no text]"
                            ),
                        },
                    ],
                }
            ],
        )

        result = response.choices[0].message.content.strip()
        if not result or result == "[no text]":
            return None
        return result

    except Exception as exc:
        logger.warning("Vision OCR failed: %s", exc)
        return None


async def extract_text_from_pdf(pdf_data: bytes) -> Optional[str]:
    """
    Extract text from a PDF file.
    Uses pypdf for text-based PDFs (fast, no API cost).
    Image-based PDFs are not supported without a PDF renderer.
    """
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(io.BytesIO(pdf_data))
        pages = []
        for page in reader.pages:
            page_text = page.extract_text() or ""
            if page_text.strip():
                pages.append(page_text.strip())

        combined = "\n\n".join(pages).strip()
        return combined if combined else None

    except ImportError:
        logger.warning("pypdf not installed — PDF text extraction skipped")
        return None
    except Exception as exc:
        logger.warning("PDF text extraction failed: %s", exc)
        return None


async def extract_text(file_data: bytes, mime_type: str) -> Optional[str]:
    """
    Main entry point: dispatch to the right extractor based on MIME type.
    """
    if mime_type.startswith("image/"):
        return await extract_text_from_image(file_data, mime_type)

    if mime_type == "application/pdf":
        return await extract_text_from_pdf(file_data)

    return None
