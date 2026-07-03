# CLAUDE.md - Domain Entities

> **Scope: media vertical only.** `domain/` is **not** a general-purpose
> layer. The only live consumer is the media path (`routes/media.py` →
> `infrastructure/services/media_service.py` → `domain.entities.media` +
> `domain.value_objects.visibility`; persistence goes through the ORM models
> in root `models.py` — there is no repository layer (removed 2026-07,
> dead-end pass)). Do not add non-media entities or repositories here, and do
> not treat this as evidence of Clean Architecture — the general
> domain/application/presentation layers were removed.

## Entities Overview

The `entities/` directory contains exactly one module: `media.py`. It defines
the `Media` and `MediaRendition` dataclasses used by the media vertical.

## Structure (real)

```
entities/
├── media.py        # Media + MediaRendition dataclasses
└── __init__.py      # entity exports
```

## `Media` (`media.py`)

A `@dataclass` representing a content-addressed media file. Validation runs
in `__post_init__`.

**Fields**: `sha256` (primary key, 64-char hex), `mime`, `size_bytes`,
`width`, `height`, `storage_bucket`, `storage_key_original`, `created_at`,
`owner_id`, `visibility` (`Visibility` value object), `exif`, `ocr_text`,
`image_embedding`, `renditions` (`List[MediaRendition]`).

**Invariants enforced in `__post_init__`**: SHA256 must be 64 lowercase hex
chars; MIME type must match a basic `type/subtype` pattern; `size_bytes` must
be non-negative and under the 200MB ceiling; width/height must be positive
and both-or-neither set for images; storage key must match an allowed
character set.

**Behavior**: `is_image()` / `is_video()` / `is_audio()` / `is_document()`
(MIME-prefix checks); `file_extension`, `aspect_ratio`, `size_mb` properties;
`has_rendition()`, `get_rendition()`, `add_rendition()`,
`best_rendition_for_width()`; `set_exif_data()` (with optional GPS-tag
stripping), `add_ocr_text()`, `set_image_embedding()`; `is_public()` /
`is_private()` / `is_org_visible()` and `can_access(user_id, user_org_id)`
based on `Visibility`.

## `MediaRendition` (`media.py`)

A `@dataclass` representing a processed variant of a `Media` file (e.g. a
thumbnail). Fields: `id`, `media_sha256` (FK to `Media`), `kind`
(`'thumb_256'` | `'fit_1024'` | `'original'`), `storage_bucket`,
`storage_key`, `width`, `height`, `size_bytes`. Validates `kind` against the
allowed set and the storage key character set in `__post_init__`. Helpers:
`aspect_ratio`, `size_mb`, `is_thumbnail()`, `is_web_optimized()`,
`is_original()`, `matches_dimensions()`.

## Related

- `domain/value_objects/visibility.py` — the `Visibility` enum used by `Media`.
- Persistence: `Media`/`MediaRendition` rows are written through the ORM
  models in root `models.py` (see `routes/media.py`); there is no
  repository layer (removed 2026-07, dead-end pass).
