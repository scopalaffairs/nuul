# Media & CSS Stability Test Plan

## Overview
Comprehensive test strategy for media handling (images, audio, PDF) and CSS stability in the Agentic Knowledge System.

## 1. Test Cases Matrix

| ID | Component | Test Case | File Type | Tool | Acceptance Criteria |
|----|-----------|-----------|-----------|------|---------------------|
| **Backend Media Upload** |
| BE-M-001 | Upload API | Valid JPEG upload | `test.jpg` (500KB) | pytest | 201 created, presigned URL returned, SHA256 match |
| BE-M-002 | Upload API | Valid PNG with transparency | `test.png` (200KB) | pytest | 201 created, RGBA preserved, renditions created |
| BE-M-003 | Upload API | Valid PDF document | `test.pdf` (1MB) | pytest | 201 created, no renditions, correct MIME |
| BE-M-004 | Upload API | Valid MP3 audio | `test.mp3` (500KB) | pytest | 201 created, correct MIME, no processing |
| BE-M-005 | Upload API | Oversized file (>200MB) | `huge.jpg` (210MB) | pytest | 400 bad request, clear error message |
| BE-M-006 | Upload API | Wrong MIME type | `malware.exe` | pytest | 400 bad request, unsupported type message |
| BE-M-007 | Upload API | Extension/MIME mismatch | `fake.jpg` (PNG data) | pytest | Corrected MIME via magic bytes, 201 created |
| BE-M-008 | Upload API | EXIF GPS stripping | `gps.jpg` (with GPS) | pytest | GPS data removed, dimensions preserved |
| BE-M-009 | Presigned URL | URL generation | SHA256 ID | pytest | Valid S3 URL, expires_in=900, accessible |
| BE-M-010 | Presigned URL | URL expiration | Expired URL | pytest | 403 forbidden after TTL |
| BE-M-011 | Deduplication | Duplicate file upload | Same `test.jpg` | pytest | Same SHA256, no re-upload, alias updated |
| BE-M-012 | Renditions | Thumbnail generation | `large.jpg` (4000x3000) | pytest | thumb_256 and fit_1024 created, aspect ratio preserved |
| BE-M-013 | Health endpoint | `/health/media` check | - | curl | 200 OK, S3 connectivity, storage stats |
| **Frontend Media Rendering** |
| FE-M-001 | PresignedImage | JPEG display | SHA256 ref | Storybook | Image loads, no console errors, fallback on fail |
| FE-M-002 | PresignedImage | PNG with alpha | SHA256 ref | Storybook | Transparency preserved, correct display |
| FE-M-003 | PresignedImage | Loading state | Slow network | Storybook | Spinner shows, then image, smooth transition |
| FE-M-004 | PresignedImage | Error state | Invalid ref | Storybook | Error icon, retry button, clear message |
| FE-M-005 | PresignedImage | URL refresh | Near-expiry | Storybook | Auto-refreshes before expiry, no flicker |
| FE-M-006 | MediaViewer | PDF viewer | `test.pdf` | Storybook | iframe/embed renders, download link works |
| FE-M-007 | MediaViewer | Audio player | `test.mp3` | Storybook | HTML5 audio controls, playback works |
| FE-M-008 | MediaViewer | Unsupported type | `.zip` | Storybook | Download-only mode, no render attempt |
| FE-M-009 | Error Boundary | Render crash | Corrupt data | Jest | Error caught, fallback UI, console logged |
| FE-M-010 | Token renderer | `[img[alias]]` | Markdown | Jest | Replaced with img tag, presigned URL, lazy load |
| **CSS Stability** |
| CSS-001 | Token centralization | All colors defined | `tokens.css` | Manual | No hardcoded colors in components |
| CSS-002 | Token drift detection | Modify primary color | CI script | CI | Build fails on unauthorized token change |
| CSS-003 | Visual regression | Button snapshot | Storybook | Percy/Playwright | No visual diff vs baseline |
| CSS-004 | Visual regression | Card component | Storybook | Percy/Playwright | No visual diff vs baseline |
| CSS-005 | Visual regression | Modal overlay | Storybook | Percy/Playwright | No visual diff vs baseline |
| CSS-006 | Canary page | All tokens rendered | `/canary.html` | Manual | Visual inspection, all tokens displayed |
| CSS-007 | Responsive | Mobile breakpoint | 375px width | Storybook | Layout adapts, no overflow |
| CSS-008 | Responsive | Tablet breakpoint | 768px width | Storybook | Layout adapts correctly |
| **Integration Tests** |
| INT-001 | Upload + Display | E2E flow | `test.jpg` | Playwright | Upload → store → retrieve → display |
| INT-002 | Batch upload | 10 files | Mixed types | pytest | All process, report shows success/failure |
| INT-003 | Conversation viewer | Images in chat | Message w/ media | Playwright | Inline images render, lazy load |
| INT-004 | Search | Find media messages | Query | Playwright | Media messages returned, thumbnails shown |

## 2. Test File Fixtures

### Required Test Media Files (`api/tests/fixtures/media/`)

```
api/tests/fixtures/media/
├── images/
│   ├── test_small.jpg          # 100KB, 800x600, no EXIF
│   ├── test_large.jpg          # 2MB, 4000x3000, with EXIF
│   ├── test_gps.jpg            # 500KB, with GPS EXIF data
│   ├── test_alpha.png          # 200KB, transparent background
│   ├── test_webp.webp          # 150KB, modern format
│   └── test_corrupted.jpg      # Invalid JPEG data
├── audio/
│   ├── test_short.mp3          # 500KB, 10 seconds
│   ├── test_wav.wav            # 1MB, WAV format
│   └── test_flac.flac          # 2MB, lossless
├── documents/
│   ├── test_simple.pdf         # 100KB, 2 pages
│   ├── test_large.pdf          # 5MB, 50 pages
│   └── test_encrypted.pdf      # Password protected
├── invalid/
│   ├── malware.exe             # Executable (rejected)
│   ├── fake.jpg                # PNG disguised as JPG
│   ├── huge.jpg                # 210MB oversized
│   └── empty.jpg               # 0 bytes
└── README.md                   # Fixture documentation
```

## 3. Tools & Technologies

| Tool | Purpose | Installation |
|------|---------|--------------|
| **pytest** | Backend unit/integration tests | `pip install pytest pytest-asyncio` |
| **pytest-cov** | Code coverage | `pip install pytest-cov` |
| **httpx** | Async HTTP client for tests | `pip install httpx` |
| **Pillow** | Image verification | Already in requirements.txt |
| **Storybook** | Component isolation & snapshots | `npm install --save-dev @storybook/web-components` |
| **Playwright** | Visual regression testing | `npm install --save-dev @playwright/test` |
| **Percy** | Visual diff cloud service | `npm install --save-dev @percy/cli` (optional) |
| **Jest** | Frontend unit tests | `npm install --save-dev jest @testing-library/dom` |
| **GitHub Actions** | CI/CD pipeline | `.github/workflows/ci.yml` |

## 4. Backend Implementation Details

### 4.1 Media Health Endpoint

**File**: `api/presentation/controllers/media_controller.py`

```python
@router.get("/health")
async def media_health_check():
    """
    Check media storage health and connectivity.
    Returns S3 bucket access, storage stats, and recent upload metrics.
    """
    try:
        # Test S3 connectivity
        settings = get_media_settings()  # historical: core/media_settings.py removed 2026-07; media config now lives as env vars used inline in routes/media.py
        storage = create_storage_adapter()

        # Attempt bucket access
        can_access = await storage.test_connectivity()

        # Get storage stats
        stats = await storage.get_storage_stats()

        return {
            "status": "healthy" if can_access else "degraded",
            "storage_backend": settings.storage_backend,
            "bucket": settings.s3_bucket if settings.storage_backend == 's3' else None,
            "region": settings.s3_region if settings.storage_backend == 's3' else None,
            "stats": {
                "total_files": stats.get("file_count", 0),
                "total_size_mb": stats.get("total_size_mb", 0),
                "last_upload": stats.get("last_upload_at")
            },
            "limits": {
                "max_upload_mb": settings.max_upload_mb,
                "allowed_mimes": settings.allowed_mimes_list
            }
        }
    except Exception as e:
        return JSONResponse(
            status_code=503,
            content={
                "status": "unhealthy",
                "error": str(e)
            }
        )
```

### 4.2 Enhanced MIME Validation

**File**: `api/infrastructure/services/media_service.py`

Add strict extension → MIME verification:

```python
def _validate_file(self, file_data: bytes, mime_type: str, filename: str) -> None:
    """Enhanced validation with magic byte verification."""
    # Size check
    if len(file_data) > self.max_file_size_bytes:
        raise ValueError(f"File size exceeds maximum of {self.max_file_size_bytes // (1024*1024)}MB")

    # MIME whitelist check
    if mime_type not in self.allowed_mimes:
        raise ValueError(f"MIME type {mime_type} not allowed. Supported: {', '.join(self.allowed_mimes)}")

    # Magic byte verification (extension vs actual content)
    actual_mime = guess_mime_type(filename, file_data)
    if actual_mime != mime_type and actual_mime != 'application/octet-stream':
        logging.warning(f"MIME mismatch: filename suggests {mime_type}, content is {actual_mime}")
        # Use actual MIME type from magic bytes
        mime_type = actual_mime
```

### 4.3 Backend Test Suite

**File**: `api/tests/test_media_upload.py`

```python
import pytest
from pathlib import Path
from httpx import AsyncClient

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "media"

@pytest.mark.asyncio
async def test_upload_valid_jpeg(async_client: AsyncClient):
    """BE-M-001: Valid JPEG upload"""
    test_file = FIXTURES_DIR / "images" / "test_small.jpg"

    with open(test_file, "rb") as f:
        response = await async_client.post(
            "/api/media",
            files={"file": ("test.jpg", f, "image/jpeg")},
            data={"visibility": "private"}
        )

    assert response.status_code == 201
    data = response.json()
    assert data["id"]  # SHA256
    assert data["mime"] == "image/jpeg"
    assert "urls" in data
    assert "original" in data["urls"]

@pytest.mark.asyncio
async def test_upload_oversized_file(async_client: AsyncClient):
    """BE-M-005: Oversized file rejection"""
    # Create 210MB fake file
    large_data = b"0" * (210 * 1024 * 1024)

    response = await async_client.post(
        "/api/media",
        files={"file": ("huge.jpg", large_data, "image/jpeg")},
        data={"visibility": "private"}
    )

    assert response.status_code == 400
    assert "exceeds maximum" in response.json()["detail"].lower()

@pytest.mark.asyncio
async def test_upload_wrong_mime_type(async_client: AsyncClient):
    """BE-M-006: Wrong MIME type rejection"""
    response = await async_client.post(
        "/api/media",
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
        data={"visibility": "private"}
    )

    assert response.status_code == 400
    assert "not allowed" in response.json()["detail"].lower()
```

## 5. Frontend Implementation Details

### 5.1 MediaViewer Component

**File**: `agentic-ui/src/components/media-viewer.js`

```javascript
export class MediaViewer {
  constructor(mediaType, mediaId, options = {}) {
    this.mediaType = mediaType; // 'image', 'audio', 'pdf', 'video'
    this.mediaId = mediaId;
    this.options = options;
    this.element = null;
    this.errorBoundary = new MediaErrorBoundary();
  }

  async render() {
    try {
      this.element = this.errorBoundary.wrap(() => {
        switch (this.mediaType) {
          case 'image':
            return new PresignedImage({ refId: this.mediaId, ...this.options });
          case 'audio':
            return this.createAudioPlayer();
          case 'pdf':
            return this.createPdfViewer();
          default:
            return this.createDownloadOnly();
        }
      });
      return this.element;
    } catch (error) {
      console.error('MediaViewer render error:', error);
      return this.errorBoundary.renderFallback(error);
    }
  }

  createAudioPlayer() {
    const container = document.createElement('div');
    container.className = 'media-audio-player';

    const audio = document.createElement('audio');
    audio.controls = true;
    audio.preload = 'metadata';

    // Fetch presigned URL
    MediaService.getPresignedUrl(this.mediaId, 'original')
      .then(({ url }) => {
        audio.src = url;
      })
      .catch(error => {
        container.innerHTML = this.errorBoundary.renderFallback(error);
      });

    container.appendChild(audio);
    return container;
  }

  createPdfViewer() {
    const container = document.createElement('div');
    container.className = 'media-pdf-viewer';

    const iframe = document.createElement('iframe');
    iframe.className = 'pdf-frame';
    iframe.style.width = '100%';
    iframe.style.height = '600px';
    iframe.frameBorder = '0';

    MediaService.getPresignedUrl(this.mediaId, 'original')
      .then(({ url }) => {
        iframe.src = url;
      })
      .catch(error => {
        container.innerHTML = this.errorBoundary.renderFallback(error);
      });

    container.appendChild(iframe);
    return container;
  }

  createDownloadOnly() {
    const container = document.createElement('div');
    container.className = 'media-download-only';
    container.innerHTML = `
      <div class="download-prompt">
        <span class="icon">📥</span>
        <p>This file type can't be previewed</p>
        <button class="btn-download">Download</button>
      </div>
    `;

    const btn = container.querySelector('.btn-download');
    btn.addEventListener('click', () => {
      MediaService.getPresignedUrl(this.mediaId, 'original')
        .then(({ url }) => window.open(url, '_blank'))
        .catch(error => alert('Download failed: ' + error.message));
    });

    return container;
  }
}

class MediaErrorBoundary {
  wrap(fn) {
    try {
      return fn();
    } catch (error) {
      console.error('MediaErrorBoundary caught:', error);
      return this.renderFallback(error);
    }
  }

  renderFallback(error) {
    const fallback = document.createElement('div');
    fallback.className = 'media-error-fallback';
    fallback.innerHTML = `
      <div class="error-content">
        <span class="error-icon">⚠️</span>
        <p class="error-message">Failed to load media</p>
        <details class="error-details">
          <summary>Error details</summary>
          <pre>${error.message}</pre>
        </details>
      </div>
    `;
    return fallback;
  }
}
```

### 5.2 CSS Design Tokens Centralization

**File**: `agentic-ui/src/styles/design-tokens.css`

```css
/**
 * Design Tokens - Single Source of Truth
 * DO NOT modify without approval - changes trigger CI failure
 */

:root {
  /* === COLORS === */
  /* Primary Palette */
  --color-primary-dark: #0a0b0d;
  --color-primary-medium: #1a1d21;
  --color-primary-light: #2a2f35;

  /* Accent Colors */
  --color-accent-blue: #3b82f6;
  --color-accent-purple: #8b5cf6;
  --color-accent-cyan: #06b6d4;
  --color-accent-red: #ef4444;
  --color-accent-green: #22c55e;
  --color-accent-yellow: #f59e0b;

  /* Text Colors */
  --color-text-primary: #f8fafc;
  --color-text-secondary: #cbd5e1;
  --color-text-muted: #64748b;
  --color-text-inverse: #1e293b;

  /* Surface Colors */
  --color-surface-glass: rgba(255, 255, 255, 0.05);
  --color-surface-glass-hover: rgba(255, 255, 255, 0.1);
  --color-surface-solid: #1a1d21;
  --color-surface-elevated: #2a2f35;

  /* Border & Divider */
  --color-border-subtle: rgba(255, 255, 255, 0.1);
  --color-border-strong: rgba(255, 255, 255, 0.2);
  --color-divider: rgba(255, 255, 255, 0.05);

  /* === TYPOGRAPHY === */
  /* Font Families */
  --font-family-base: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  --font-family-mono: "SF Mono", Monaco, "Cascadia Code", monospace;

  /* Font Sizes */
  --font-size-xs: 0.7rem;      /* 11.2px */
  --font-size-sm: 0.85rem;     /* 13.6px */
  --font-size-base: 0.95rem;   /* 15.2px */
  --font-size-lg: 1.1rem;      /* 17.6px */
  --font-size-xl: 1.25rem;     /* 20px */
  --font-size-2xl: 1.5rem;     /* 24px */
  --font-size-3xl: 2rem;       /* 32px */

  /* Line Heights */
  --line-height-tight: 1.25;
  --line-height-base: 1.5;
  --line-height-relaxed: 1.75;

  /* Font Weights */
  --font-weight-normal: 400;
  --font-weight-medium: 500;
  --font-weight-semibold: 600;
  --font-weight-bold: 700;

  /* === SPACING === */
  --space-xs: 0.25rem;   /* 4px */
  --space-sm: 0.5rem;    /* 8px */
  --space-md: 1rem;      /* 16px */
  --space-lg: 1.5rem;    /* 24px */
  --space-xl: 2rem;      /* 32px */
  --space-2xl: 3rem;     /* 48px */
  --space-3xl: 4rem;     /* 64px */

  /* === RADIUS === */
  --radius-sm: 4px;
  --radius-md: 8px;
  --radius-lg: 12px;
  --radius-xl: 16px;
  --radius-full: 9999px;

  /* === SHADOWS === */
  --shadow-subtle: 0 4px 20px rgba(0, 0, 0, 0.3);
  --shadow-medium: 0 8px 32px rgba(0, 0, 0, 0.4);
  --shadow-strong: 0 12px 48px rgba(0, 0, 0, 0.5);

  /* === TRANSITIONS === */
  --transition-fast: 150ms cubic-bezier(0.4, 0, 0.2, 1);
  --transition-base: 250ms cubic-bezier(0.4, 0, 0.2, 1);
  --transition-slow: 350ms cubic-bezier(0.4, 0, 0.2, 1);

  /* === Z-INDEX === */
  --z-dropdown: 1000;
  --z-sticky: 1100;
  --z-fixed: 1200;
  --z-modal-backdrop: 1300;
  --z-modal: 1400;
  --z-popover: 1500;
  --z-tooltip: 1600;
}

/* === MEDIA QUERY BREAKPOINTS === */
/* Use these in @media queries */
:root {
  --breakpoint-sm: 480px;
  --breakpoint-md: 768px;
  --breakpoint-lg: 1024px;
  --breakpoint-xl: 1280px;
}
```

**Token Lock Check Script**: `agentic-ui/scripts/check-token-drift.js`

```javascript
#!/usr/bin/env node
const fs = require('fs');
const crypto = require('crypto');

const TOKENS_FILE = 'src/styles/design-tokens.css';
const HASH_FILE = '.token-hash';

function calculateHash(content) {
  return crypto.createHash('sha256').update(content).digest('hex');
}

function main() {
  const content = fs.readFileSync(TOKENS_FILE, 'utf-8');
  const currentHash = calculateHash(content);

  if (!fs.existsSync(HASH_FILE)) {
    // First run - create baseline
    fs.writeFileSync(HASH_FILE, currentHash);
    console.log('✅ Baseline token hash created');
    process.exit(0);
  }

  const baselineHash = fs.readFileSync(HASH_FILE, 'utf-8').trim();

  if (currentHash !== baselineHash) {
    console.error('❌ CSS tokens have changed!');
    console.error('If this change is intentional, run: npm run tokens:update');
    process.exit(1);
  }

  console.log('✅ CSS tokens unchanged');
  process.exit(0);
}

main();
```

### 5.3 Visual Canary Page

**File**: `agentic-ui/canary.html`

```html
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Design Tokens Canary</title>
  <link rel="stylesheet" href="/src/styles/design-tokens.css">
  <style>
    body {
      font-family: var(--font-family-base);
      background: var(--color-primary-dark);
      color: var(--color-text-primary);
      padding: var(--space-xl);
    }
    .section { margin-bottom: var(--space-2xl); }
    .token-grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: var(--space-md);
    }
    .token-swatch {
      padding: var(--space-md);
      border-radius: var(--radius-md);
      border: 1px solid var(--color-border-subtle);
    }
  </style>
</head>
<body>
  <h1>Design Tokens Canary Page</h1>
  <p>This page renders all design tokens for visual regression testing.</p>

  <section class="section">
    <h2>Colors</h2>
    <div class="token-grid">
      <div class="token-swatch" style="background: var(--color-primary-dark);">Primary Dark</div>
      <div class="token-swatch" style="background: var(--color-accent-blue);">Accent Blue</div>
      <div class="token-swatch" style="background: var(--color-accent-purple);">Accent Purple</div>
      <!-- ... more colors ... -->
    </div>
  </section>

  <section class="section">
    <h2>Typography</h2>
    <p style="font-size: var(--font-size-xs);">Extra Small Text (xs)</p>
    <p style="font-size: var(--font-size-base);">Base Text</p>
    <p style="font-size: var(--font-size-xl);">Extra Large Text (xl)</p>
  </section>

  <section class="section">
    <h2>Spacing</h2>
    <div style="display: flex; gap: var(--space-md);">
      <div style="width: var(--space-xs); height: 50px; background: var(--color-accent-cyan);"></div>
      <div style="width: var(--space-md); height: 50px; background: var(--color-accent-cyan);"></div>
      <div style="width: var(--space-xl); height: 50px; background: var(--color-accent-cyan);"></div>
    </div>
  </section>
</body>
</html>
```

## 6. CI/CD Pipeline

**File**: `.github/workflows/ci.yml`

```yaml
name: CI - Media & CSS Tests

on:
  push:
    branches: [main, feat/*, fix/*]
  pull_request:
    branches: [main]

jobs:
  backend-tests:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: pgvector/pgvector:pg15
        env:
          POSTGRES_DB: agentic_test
          POSTGRES_USER: test
          POSTGRES_PASSWORD: test
        options: >-
          --health-cmd pg_isready
          --health-interval 10s
          --health-timeout 5s
          --health-retries 5

    steps:
      - uses: actions/checkout@v3

      - name: Set up Python 3.11
        uses: actions/setup-python@v4
        with:
          python-version: '3.11'

      - name: Cache pip dependencies
        uses: actions/cache@v3
        with:
          path: ~/.cache/pip
          key: ${{ runner.os }}-pip-${{ hashFiles('api/requirements.txt') }}

      - name: Install dependencies
        run: |
          cd api
          pip install -r requirements.txt
          pip install pytest pytest-asyncio pytest-cov httpx

      - name: Run media upload tests
        env:
          DATABASE_URL: postgresql://test:test@localhost:5432/agentic_test
          STORAGE_BACKEND: local
          LOCAL_STORAGE_PATH: /tmp/test_media
        run: |
          cd api
          pytest tests/test_media_upload.py -v --cov=infrastructure/services/media_service --cov-report=term-missing

      - name: Check media health endpoint
        run: |
          cd api
          # Start server in background
          uvicorn main:app --host 0.0.0.0 --port 8000 &
          sleep 5
          curl -f http://localhost:8000/api/media/health || exit 1

  frontend-tests:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3

      - name: Set up Node.js 18
        uses: actions/setup-node@v3
        with:
          node-version: '18'

      - name: Cache node modules
        uses: actions/cache@v3
        with:
          path: agentic-ui/node_modules
          key: ${{ runner.os }}-node-${{ hashFiles('agentic-ui/package-lock.json') }}

      - name: Install dependencies
        run: |
          cd agentic-ui
          npm ci

      - name: Check CSS token drift
        run: |
          cd agentic-ui
          node scripts/check-token-drift.js

      - name: Run Jest unit tests
        run: |
          cd agentic-ui
          npm test

      - name: Build Storybook
        run: |
          cd agentic-ui
          npm run build-storybook

      - name: Run Playwright visual tests
        run: |
          cd agentic-ui
          npx playwright install
          npm run test:visual

  integration-tests:
    runs-on: ubuntu-latest
    needs: [backend-tests, frontend-tests]
    steps:
      - uses: actions/checkout@v3

      - name: Start Docker Compose
        run: |
          docker-compose up -d api postgres
          sleep 10

      - name: Run E2E upload + display test
        run: |
          npx playwright test tests/e2e/media-flow.spec.ts

      - name: Upload Playwright report
        if: always()
        uses: actions/upload-artifact@v3
        with:
          name: playwright-report
          path: playwright-report/
```

## 7. Acceptance Criteria Summary

### Backend
- ✅ Uploads reject files >200MB with clear error
- ✅ MIME type validation via magic bytes
- ✅ Extension/MIME mismatch corrected
- ✅ EXIF GPS data stripped from images
- ✅ `/health/media` endpoint returns S3 status
- ✅ Presigned URLs expire after configured TTL
- ✅ Duplicate uploads return same SHA256

### Frontend
- ✅ Images render with fallback on error
- ✅ Loading spinner shown during fetch
- ✅ Error boundary catches render crashes
- ✅ PDF/audio have appropriate viewers
- ✅ Presigned URLs auto-refresh near expiry
- ✅ Media tokens `[img[alias]]` render correctly

### CSS
- ✅ All design tokens centralized in one file
- ✅ Token drift detection in CI (build fails on unauthorized change)
- ✅ Visual canary page renders all tokens
- ✅ Snapshot tests catch visual regressions

### CI
- ✅ Full test suite runs in <10 minutes
- ✅ Coverage report generated
- ✅ Token drift check fails build
- ✅ E2E tests run on PR

## 8. Risk List & Mitigations

| Risk | Impact | Likelihood | Mitigation |
|------|--------|----------|------------|
| S3 credentials leak | High | Low | Use env vars, never commit .env, add pre-commit hook |
| Large file OOM crash | High | Medium | Streaming upload, memory limits in Docker, file size validation |
| Token drift unnoticed | Medium | Medium | Automated CI check, hash verification, PR reviews |
| Visual regression false positives | Low | High | Percy thresholds, manual review on failures, baseline updates |
| CI timeout (>10min) | Medium | Medium | Parallel jobs, cached dependencies, skip heavy tests on minor changes |
| EXIF data leaks location | High | Low | Always strip GPS by default, test with fixtures, audit on PRs |
| MIME spoofing allows malware | High | Low | Magic byte verification, S3 virus scanning (future), sandboxed viewing |
| Presigned URL sharing | Medium | Medium | Short TTL (15min), per-request generation, no caching of URLs |

## 9. Next Steps

1. **Phase 1 (Week 1)**: Backend tests + health endpoint
2. **Phase 2 (Week 1-2)**: Frontend MediaViewer + error boundaries
3. **Phase 3 (Week 2)**: CSS centralization + token lock
4. **Phase 4 (Week 2-3)**: Storybook setup + snapshot tests
5. **Phase 5 (Week 3)**: CI pipeline + E2E tests
6. **Phase 6 (Week 3-4)**: Documentation + team training

---

**Document Version**: 1.0
**Last Updated**: 2025-10-06
**Owner**: Test/UX Hardening Team
