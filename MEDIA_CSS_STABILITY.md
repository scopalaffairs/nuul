# Media & CSS Stability

## Overview

This document describes the media handling and CSS stability features of the Agentic Knowledge System, including testing strategies, validation rules, and stability guarantees.

## Media Handling

### Supported File Types

| Type | MIME Types | Max Size | Features |
|------|-----------|----------|----------|
| **Images** | `image/jpeg`, `image/png`, `image/webp`, `image/gif` | 200MB | Renditions, EXIF stripping, deduplication |
| **Audio** | `audio/mpeg`, `audio/wav`, `audio/flac` | 200MB | Streaming playback |
| **Video** | `video/mp4`, `video/webm`, `video/quicktime` | 200MB | HTML5 player |
| **Documents** | `application/pdf` | 200MB | Iframe viewer + download |

### Upload Validation

All uploads are validated against:

1. **Size limits**: Maximum 200MB per file
2. **MIME type whitelist**: Only allowed types accepted
3. **Magic byte verification**: Extension matches content
4. **SHA256 deduplication**: Identical files stored once
5. **EXIF GPS stripping**: Location data removed from images (configurable)

### API Endpoints

#### Upload Single File

```bash
POST /api/media
Content-Type: multipart/form-data

Parameters:
- file: File (required)
- alias: string (optional) - Custom filename alias
- visibility: "private" | "org" | "public" (default: "private")
- owner_id: UUID (optional)

Response: 201 Created
{
  "id": "sha256...",
  "mime": "image/jpeg",
  "size_bytes": 1024000,
  "width": 1920,
  "height": 1080,
  "urls": {
    "original": "https://...",
    "fit_1024": "https://...",
    "thumb_256": "https://..."
  },
  "renditions_created": 2,
  "processing_time_ms": 450
}
```

#### Upload Batch

```bash
POST /api/media/batch
Content-Type: multipart/form-data

Parameters:
- files: File[] (required)
- visibility: "private" | "org" | "public"
- alias_strategy: "filename" | "none"

Response: 200 OK
{
  "total_files": 10,
  "successful_uploads": 9,
  "failed_uploads": 1,
  "results": [...]
}
```

#### Get Presigned URL

```bash
GET /api/media/{id_or_alias}/url?kind=fit_1024&ttl=900

Response: 200 OK
{
  "url": "https://s3.../presigned...",
  "expires_in": 900,
  "kind": "fit_1024"
}
```

#### Health Check

```bash
GET /api/media/health

Response: 200 OK (healthy) or 503 (degraded)
{
  "status": "healthy",
  "storage_backend": "s3",
  "bucket": "scopal-dev",
  "region": "eu-central-1",
  "connectivity": {
    "can_access": true,
    "error": null
  },
  "limits": {
    "max_upload_mb": 200,
    "allowed_mimes": [...],
    "presign_ttl_seconds": 900
  }
}
```

### Image Renditions

For images larger than 1024px, the system automatically generates:

1. **Original**: Untouched original file
2. **fit_1024**: Max dimension 1024px, maintaining aspect ratio
3. **thumb_256**: Max dimension 256px thumbnail

All renditions:
- Use JPEG format with 85% quality
- Preserve aspect ratio
- Apply EXIF orientation
- Strip GPS EXIF data

### Frontend Components

#### MediaViewer Component

Universal media display component with error boundaries:

```javascript
import { MediaViewer } from './components/media-viewer.js';

const viewer = new MediaViewer('image', 'sha256_or_alias', {
  kind: 'fit_1024',
  className: 'my-media',
  alt: 'Description'
});

const element = await viewer.render();
document.body.appendChild(element);
```

**Supported Types**:
- `'image'` - PresignedImage component with lazy loading
- `'audio'` - HTML5 audio player
- `'video'` - HTML5 video player
- `'pdf'` - Iframe viewer + download link
- `'unknown'` - Download-only interface

**Error Handling**:
- Loading states with spinners
- Error boundaries catch render crashes
- Retry buttons on failures
- Fallback UI for unsupported types

#### PresignedImage Component

Smart image component with URL refresh:

```javascript
import { PresignedImage } from './components/presigned-image.js';

const img = new PresignedImage({
  refId: 'media_id_or_alias',
  kind: 'fit_1024',
  alt: 'My image',
  loading: 'lazy'
});

// Auto-refreshes presigned URL before expiry
// Shows loading/error states
// Graceful fallback on failure
```

### Storage

**Production**: AWS S3 with content-addressed storage
- Content-addressed keys: `original/{sha[:2]}/{sha256}`
- Rendition keys: `renditions/{kind}/{sha[:2]}/{sha256}`
- Presigned URLs with 15min TTL (configurable)
- Deduplication via SHA256

**Development**: Local filesystem
- Path: `/tmp/agentic_media_dev` (configurable)
- Same key structure for consistency

### Security

1. **Input Validation**: Size, MIME, extension verification
2. **EXIF Stripping**: GPS data removed by default
3. **Presigned URLs**: Short-lived (15min), per-request generation
4. **Virus Scanning**: Disabled by default (optional integration)
5. **XSS Protection**: DOMPurify sanitization on frontend

## CSS Stability

### Design Tokens

All design tokens centralized in `agentic-ui/src/styles/design-tokens.css`:

```css
:root {
  /* Colors */
  --color-primary-dark: #0a0b0d;
  --color-accent-blue: #3b82f6;
  --color-text-primary: #f8fafc;

  /* Typography */
  --font-size-base: 0.95rem;
  --font-weight-medium: 500;

  /* Spacing */
  --space-md: 1rem;
  --space-xl: 2rem;

  /* Shadows */
  --shadow-medium: 0 8px 32px rgba(0, 0, 0, 0.4);

  /* Transitions */
  --transition-base: 250ms cubic-bezier(0.4, 0, 0.2, 1);

  /* ... 100+ tokens */
}
```

### Token Categories

- **Colors**: Primary palette, accents, semantic, text, surfaces, borders
- **Typography**: Font families, sizes, weights, line heights, letter spacing
- **Spacing**: 0px to 128px scale
- **Sizing**: Common dimensions
- **Border Radius**: sm to full
- **Shadows**: xs to 2xl
- **Transitions**: Duration and easing
- **Z-Index**: Layer hierarchy
- **Breakpoints**: Responsive design

### Token Drift Detection

CI pipeline checks for unauthorized token changes:

```bash
# .token-hash contains SHA256 of design-tokens.css
# CI fails if tokens change without updating hash

# To intentionally update tokens:
node -e "
  const fs = require('fs');
  const crypto = require('crypto');
  const content = fs.readFileSync('src/styles/design-tokens.css', 'utf-8');
  const hash = crypto.createHash('sha256').update(content).digest('hex');
  fs.writeFileSync('.token-hash', hash);
"
```

### Visual Canary Page

Test page rendering all tokens: `agentic-ui/canary.html`

- Displays all color swatches
- Shows typography scale
- Demonstrates spacing
- Renders shadows and radius
- Button states
- Transition examples

Use for:
- Visual regression testing
- Design review
- Token verification
- Screenshot baselines

## Testing

### Backend Tests

Located in `api/tests/test_media_upload.py`:

```bash
cd api
pytest tests/test_media*.py -v --cov=infrastructure/services
```

**Coverage**:
- ✅ Valid uploads (JPEG, PNG, PDF, audio)
- ✅ Size validation (reject >200MB)
- ✅ MIME validation (whitelist enforcement)
- ✅ Extension/MIME mismatch correction
- ✅ EXIF GPS stripping
- ✅ Deduplication (same SHA256)
- ✅ Rendition generation
- ✅ Presigned URL generation
- ✅ Health endpoint
- ✅ Batch uploads

### CI Pipeline

GitHub Actions workflow in `.github/workflows/ci.yml`:

```yaml
jobs:
  backend-tests:
    - Install deps
    - Run pytest with coverage
    - Test health endpoint
    - Upload coverage report

  frontend-tests:
    - Install deps
    - Check CSS token drift (FAIL on change)
    - Build frontend
    - Upload artifacts

  integration-tests:
    - Start Docker services
    - Test E2E upload flow
    - Verify health endpoints
```

**Success Criteria**:
- All tests pass
- Coverage >80%
- No token drift
- Build completes <10min

### Manual Testing

1. Upload test media via `/docs` (Swagger UI)
2. Verify renditions created in S3/local storage
3. Check presigned URLs work
4. Test frontend MediaViewer component
5. Inspect canary page for visual regressions

## Configuration

### Environment Variables

```bash
# Storage
STORAGE_BACKEND=s3  # or 'local'
S3_ACCESS_KEY=AKIA...
S3_SECRET_KEY=...
S3_BUCKET=scopal-dev
S3_REGION=eu-central-1

# Limits
MAX_UPLOAD_MB=200
PRESIGN_TTL_S=900

# Security
STRIP_EXIF=true
VIRUS_SCANNING_ENABLED=false
IMAGE_QUALITY=85
```

### Docker Compose

Media service is configured in `docker-compose.yml`:

```yaml
api:
  environment:
    - STORAGE_BACKEND=${STORAGE_BACKEND:-local}
    - S3_ACCESS_KEY=${S3_ACCESS_KEY}
    - S3_SECRET_KEY=${S3_SECRET_KEY}
    - MAX_UPLOAD_MB=${MAX_UPLOAD_MB:-200}
```

## Troubleshooting

### Upload Fails

**Error**: "File size exceeds maximum"
- **Cause**: File >200MB
- **Fix**: Reduce file size or increase `MAX_UPLOAD_MB`

**Error**: "MIME type not allowed"
- **Cause**: File type not in whitelist
- **Fix**: Check `allowed_mimes` in settings, verify magic bytes

**Error**: "S3 connection failed"
- **Cause**: Invalid credentials or bucket
- **Fix**: Verify `S3_ACCESS_KEY`, `S3_SECRET_KEY`, bucket permissions

### CSS Token Drift

**Error**: "CSS tokens have changed!"
- **Cause**: design-tokens.css modified
- **Fix**: If intentional, update `.token-hash`. Otherwise, revert changes.

### Presigned URL Expired

**Error**: "403 Forbidden" on media access
- **Cause**: URL TTL expired (>15min old)
- **Fix**: Frontend auto-refreshes. Manual: fetch new URL via `/api/media/{id}/url`

## Risk Mitigations

| Risk | Mitigation |
|------|-----------|
| Credentials leak | Env vars only, never commit .env, pre-commit hooks |
| OOM on large files | Streaming upload, Docker memory limits, size validation |
| Token drift | CI hash check, PR reviews, protected branches |
| EXIF GPS leak | Strip by default, test with fixtures, audit on PRs |
| MIME spoofing | Magic byte verification, S3 virus scanning (future) |
| URL sharing | Short TTL (15min), per-request generation, no URL caching |

## Performance

- **Upload**: ~450ms for 1MB image (includes renditions)
- **Presigned URL**: ~50ms (cached in frontend for 14min)
- **Rendition generation**: Parallel processing, CPU-optimized
- **Deduplication**: SHA256 check before upload

## Monitoring

Use `/api/media/health` endpoint for:
- Storage connectivity
- Bucket access
- Configuration verification
- Limits and settings

Recommended monitoring:
- Grafana dashboard for health endpoint
- Alerts on 503 status
- Upload success/failure metrics
- Presigned URL generation rate

---

**Last Updated**: 2025-10-06
**Maintained By**: Test/UX Hardening Team
