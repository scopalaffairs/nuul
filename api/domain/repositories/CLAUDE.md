# CLAUDE.md - Domain Repositories (Interfaces)

> **Scope: media vertical only.** `domain/` is **not** a general-purpose layer.
> The only live consumer is the media path
> (`routes/media.py` → `infrastructure/services/media_service.py` →
> `domain.entities.media` + `domain.value_objects.visibility` +
> `domain.repositories.media_repository`). Do not add non-media entities or
> repositories here, and do not treat this as evidence of Clean Architecture —
> the general domain/application/presentation layers were removed.

## Repositories Overview

The `repositories/` directory contains exactly one module: `media_repository.py`.
It defines `MediaRepository`, an abstract base class describing the data-access
contract for the media vertical. This file describes the interface only — it
does not document which concrete implementation is wired up.

## Structure (real)

```
repositories/
├── media_repository.py   # MediaRepository abstract interface
└── __init__.py            # repository interface exports
```

## `MediaRepository` (`media_repository.py`)

An `ABC` with `@abstractmethod` coroutines describing persistence operations
for `Media` / `MediaRendition` (from `domain.entities.media`) and
`Visibility` (from `domain.value_objects.visibility`). No method bodies are
implemented here; this module only defines the contract shape.

**Method groups**:

- **Core media**: `get_by_sha256`, `save_media`, `update_media`,
  `delete_media`, `exists_by_sha256`.
- **Renditions**: `save_rendition`, `get_renditions_by_media_sha256`,
  `get_rendition_by_kind`, `delete_rendition`.
- **Aliases**: `get_by_alias`, `upsert_alias`, `delete_alias`,
  `get_aliases_for_media`, `alias_exists`.
- **Queries**: `get_media_by_owner`, `get_media_by_visibility`,
  `get_media_by_mime_type`, `search_media_by_ocr_text`, `get_recent_media`,
  `get_media_without_renditions`.
- **Statistics**: `get_media_stats`, `get_storage_usage_by_owner`,
  `get_duplicate_candidates`.
- **Batch**: `bulk_create_media`, `bulk_create_renditions`,
  `update_media_visibility_batch`.
- **Embedding search**: `find_media_with_embedding`,
  `find_similar_media_by_embedding`, `get_media_size_distribution`.

## Related

- `domain/entities/media.py` — the `Media` / `MediaRendition` dataclasses this
  interface persists (see that directory's `CLAUDE.md`).
- `domain/value_objects/visibility.py` — the `Visibility` enum used by
  visibility-filtering methods above.
