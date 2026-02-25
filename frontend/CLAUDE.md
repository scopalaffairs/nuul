# CLAUDE.md - Frontend (agentic-ui)

## Frontend Overview

The **Agentic UI** is a minimalist, modern frontend built with **Vite + Vanilla JavaScript**. It provides an elegant, responsive interface for conversational AI, knowledge exploration, and analytics visualization.

### Design Philosophy

- **Minimalist Aesthetic**: Clean, functional design inspired by midnight/dark themes
- **Performance-First**: Vanilla JS for zero framework overhead
- **Modern CSS**: CSS Grid, Flexbox, and CSS Variables for maintainable styling
- **Progressive Enhancement**: Works without JavaScript, enhanced with it
- **Developer Experience**: Hot Module Reload (HMR) for rapid development

## Directory Structure

```
agentic-ui/
├── index.html                        # Main application entry point
├── src/                              # Source code directory
│   ├── app.js                        # Main application logic
│   ├── main.js                       # Application initialization (legacy)
│   ├── dashboard.js                  # Analytics dashboard module
│   ├── cluster-explorer.js           # Cluster exploration interface
│   ├── knowledge-graph-explorer.js   # Interactive graph visualization
│   ├── ai-connection-service.js      # AI connection suggestions
│   ├── components/                   # Reusable UI components
│   │   ├── context-panel.js          # Related content after save
│   │   ├── conversation-panel.js     # Conversation history viewer
│   │   ├── conversation-viewer.js    # Individual conversation display
│   │   ├── drawing-modal.js          # Freehand drawing/annotation
│   │   ├── focus-writer.js           # Main writing editor (Tiptap-based)
│   │   ├── lens-router.js            # Multi-view routing
│   │   ├── media-viewer.js           # Image/video/audio/PDF preview
│   │   ├── presigned-image.js        # S3-compatible presigned URL image loading
│   │   ├── related-content-widget.js # Inline related content widget
│   │   ├── rich-text-editor.js       # General rich text editor
│   │   ├── search-panel.js           # Semantic search interface
│   │   ├── sidebar-panel.js          # Navigation and quick-access sidebar
│   │   ├── tiptap-audio-extension.js     # Audio embed for Tiptap
│   │   ├── tiptap-codeblock-component.js # Code block with syntax highlight
│   │   ├── tiptap-codeblock-nodeview.js  # Node view for code blocks
│   │   ├── tiptap-iframe-extension.js    # iframe embed for Tiptap
│   │   ├── tiptap-pdf-extension.js       # PDF embed for Tiptap
│   │   └── tiptap-video-extension.js     # Video embed for Tiptap
│   ├── config/
│   │   └── app-config.js             # Centralized application configuration
│   ├── services/
│   │   ├── api-service.js            # API client with search type whitelist
│   │   └── session-context.js        # Session ID management via localStorage
│   ├── styles/                       # CSS modules & themes
│   │   ├── styles.css                # Main application styles
│   │   ├── dashboard.css             # Dashboard-specific styles
│   │   └── markdown-styles.css       # Markdown content styling
│   └── utils/                        # JavaScript utilities
│       └── markdownRenderer.js       # Production markdown renderer
├── vite.config.js                    # Vite build configuration
├── package.json                      # Dependencies (D3.js, Force-Graph, Tiptap)
├── Dockerfile                        # Production container
├── Dockerfile.dev                    # Development container
└── .gitignore                        # Git ignore patterns
```

## Design System

### Color Palette (CSS Variables)

```css
:root {
  --primary-dark: #0a0b0d; /* Deep space black */
  --primary-medium: #1a1d21; /* Charcoal gray */
  --primary-light: #2a2f35; /* Light charcoal */
  --accent-blue: #3b82f6; /* Electric blue */
  --accent-purple: #8b5cf6; /* Cosmic purple */
  --accent-cyan: #06b6d4; /* Neon cyan */
  --text-primary: #f8fafc; /* Pure white */
  --text-secondary: #cbd5e1; /* Soft gray */
  --text-muted: #64748b; /* Muted gray */
  --surface-glass: rgba(255, 255, 255, 0.05); /* Glass morphism */
  --border-subtle: rgba(255, 255, 255, 0.1); /* Subtle borders */
}
```

### Typography Scale

- **Display**: `clamp(1.5rem, 3vw, 2rem)` - Responsive headings
- **Body**: `0.95rem` - Comfortable reading size
- **Small**: `0.85rem` - Secondary information
- **Micro**: `0.7rem` - Labels and metadata

### Component Patterns

- **Glass Morphism**: `backdrop-filter: blur(20px)` for depth
- **Smooth Animations**: `cubic-bezier(0.4, 0, 0.2, 1)` for organic motion
- **Rounded Corners**: `12px` for modern aesthetic
- **Consistent Spacing**: `1rem` base unit with golden ratio scaling

## Core Components

### src/components/ — Component Directory

All reusable UI components live under `src/components/`. Current components:

| File | Purpose |
|------|---------|
| `context-panel.js` | Shows related content after save. Uses 200-char truncated query (headings stripped) for semantic search precision. Three parallel API calls: `/api/kb/{id}/related`, `/api/analytics/search`, `/api/kb/{id}/ego-graph`. |
| `conversation-panel.js` | Conversation history viewer |
| `conversation-viewer.js` | Individual conversation display |
| `drawing-modal.js` | Freehand drawing/annotation |
| `focus-writer.js` | Main writing editor (Tiptap-based). See Focus Writer section below. |
| `lens-router.js` | Multi-view routing (conversation/analytics/graph/wellness lenses) |
| `media-viewer.js` | Image/video/audio/PDF preview |
| `presigned-image.js` | S3-compatible presigned URL image loading |
| `related-content-widget.js` | Inline related content widget |
| `rich-text-editor.js` | General rich text editor (separate from focus-writer) |
| `search-panel.js` | Semantic search interface |
| `sidebar-panel.js` | Navigation and quick-access sidebar. Default search type: `'hybrid'`. |
| `tiptap-audio-extension.js` | Audio embed for Tiptap |
| `tiptap-codeblock-component.js` | Code block with syntax highlight |
| `tiptap-codeblock-nodeview.js` | Node view for code blocks |
| `tiptap-iframe-extension.js` | iframe embed for Tiptap |
| `tiptap-pdf-extension.js` | PDF embed for Tiptap |
| `tiptap-video-extension.js` | Video embed for Tiptap |

### Focus Writer (`src/components/focus-writer.js`)

**Purpose**: Main writing editor. Tiptap-based, markdown storage, with full session management.

**Key Features**:
- Tiptap Editor with markdown storage (best practice for semantic search)
- CREATE and UPDATE modes (`POST /api/messages` and `PUT /api/messages/{id}`)
- Autosave (3 seconds after last change)
- Drag & Drop for images and files
- Formatting toolbar with insert and action buttons
- Save indicator (Ready / Saving / Saved / Error)
- Full keyboard shortcut support

**Session Management**:
- Default session: `focus_YYYY-MM-DD` (one per day, from date) — stored in localStorage as `agentic_session_id`
- "Neue Session" button (file-circle-plus icon) in toolbar creates: `focus_${Date.now()}`
  - Allows multiple sessions per day or new topic-based sessions
  - Warns if there are unsaved changes (confirm dialog) before resetting
  - Clears editor and resets all state
- `Ctrl+N` creates a new note within the current session (does not reset the session ID)

**Toolbar Layout**:
- Formatting group: Bold, Italic, H1, H2, Bullet list, Ordered list
- Insert group: Link, Image
- Actions group: New note (✨), Neue Session (file-circle-plus icon)
- Dividers between groups

**Keyboard Shortcuts**:

| Shortcut | Action |
|----------|--------|
| `Ctrl+S` | Save note (CREATE or UPDATE depending on mode) |
| `Ctrl+N` | New note within current session |
| `Ctrl+K` | Focus search bar |
| `Ctrl+B` | Bold |
| `Ctrl+I` | Italic |
| `Esc` | Clear search |

### Context Panel (`src/components/context-panel.js`)

**Purpose**: Shows related content after a successful save.

**Behavior**:
- Triggers 1 second after successful save (delay for backend processing)
- Query = first 200 chars of content, markdown headings stripped, whitespace normalized
- Three parallel API calls: `/api/kb/{id}/related`, `/api/analytics/search`, `/api/kb/{id}/ego-graph`
- Deduplicates results across all three sources
- Clicking a related note loads it into the editor (edit mode)

### Main Application (`src/main.js`)

**Purpose**: Application initialization and core conversation interface

**Key Features**:
- Real-time conversational AI interface
- Message history with context indicators
- Background analytics integration
- Session management and persistence

**Usage**:

```javascript
// Application starts automatically on DOMContentLoaded
// Access via global instance
window.agenticInterface.sendMessage(text);
window.agenticInterface.extractInsights();
```

### Dashboard Module (`src/dashboard.js`)

**Purpose**: Analytics and system management interface

**Key Features**:
- Real-time statistics and metrics
- Dynamic cluster visualization
- System health monitoring
- Interactive analytics controls

**Usage**:

```javascript
import { DashboardModule } from "./dashboard.js";

const dashboard = new DashboardModule();
await dashboard.show(); // Opens dashboard modal
```

### Cluster Explorer (`src/cluster-explorer.js`)

**Purpose**: Deep dive exploration of clustered content

**Key Features**:
- Multi-view content exploration (list/cards/timeline)
- Document viewer with syntax highlighting
- Tag-based filtering and search
- Bulk operations on multiple documents
- Uses PUT (not PATCH) for message updates

**Usage**:

```javascript
import { ClusterExplorer } from "./cluster-explorer.js";

const explorer = new ClusterExplorer();
await explorer.show(clusterId); // Explore specific cluster
```

### Markdown Renderer (`src/utils/markdownRenderer.js`)

**Purpose**: Production-grade markdown rendering with security

**Key Features**:
- DOMPurify sanitization for XSS protection
- Syntax highlighting with highlight.js
- Code copy functionality
- Responsive table rendering
- Dark mode support

**Usage**:

```javascript
import markdownRenderer from "./utils/markdownRenderer.js";

// Render to element
markdownRenderer.renderToElement(markdownText, targetElement);

// Get HTML string
const html = markdownRenderer.render(markdownText);
```

### Knowledge Graph Explorer (`src/knowledge-graph-explorer.js`)

**Purpose**: Interactive D3.js-powered knowledge graph visualization

**Key Features**:
- **Force-directed graph layout** with D3.js physics simulation
- **Interactive node exploration** with click-to-expand functionality
- **Connection highlighting** for tracing relationships
- **Zoom and pan controls** for large graph navigation
- **Node clustering** with visual grouping
- **Search and filter** capabilities within the graph

**Usage**:

```javascript
import { KnowledgeGraphExplorer } from "./knowledge-graph-explorer.js";

const graphExplorer = new KnowledgeGraphExplorer({
  containerId: "#graph-container",
  width: 1200,
  height: 800
});

await graphExplorer.loadGraph(graphData);
graphExplorer.on('nodeClick', (node) => showNodeDetails(node));
```

### AI Connection Service (`src/ai-connection-service.js`)

**Purpose**: AI-powered connection suggestions and relationship discovery

**Key Features**:
- **Cross-domain connection discovery** using OpenAI API
- **Relationship type classification** (semantic, metaphorical, functional)
- **Human-in-the-loop approval** workflow for AI suggestions
- **Connection strength scoring** and confidence indicators
- **Batch processing** for multiple connection suggestions

**Usage**:

```javascript
import { AIConnectionService } from "./ai-connection-service.js";

const connectionService = new AIConnectionService();

// Get AI-suggested connections
const suggestions = await connectionService.suggestConnections(nodeId);

// Approve/reject connections
await connectionService.approveConnection(connectionId, approved);
```

## Configuration (`src/config/app-config.js`)

Centralized application configuration. Full analytics endpoint map:

```javascript
analytics: {
  stats: '/api/analytics/stats',
  search: '/api/analytics/search',
  clusters: '/api/analytics/clusters',
  clusterUpdate: '/api/analytics/cluster-update',
  sessionMetrics: '/api/analytics/stats',
  sessionTimeline: '/api/analytics/stats',
  sessionTopics: '/api/analytics/clusters',
  conversationInsights: '/api/messages/insights'
}
```

## Services

### API Service (`src/services/api-service.js`)

Handles all API communication. Search type whitelist:

```javascript
const VALID_SEARCH_TYPES = ['hybrid', 'quick', 'lexical', 'qdrant'];
```

Note: `'dynamic'` is no longer a valid search type.

### Session Context (`src/services/session-context.js`)

Manages the current session ID.

- Reads/writes from localStorage key: `agentic_session_id`
- Default format for daily sessions: `focus_YYYY-MM-DD`
- "Neue Session" format: `focus_${Date.now()}` (timestamp-based, for multiple sessions per day)

## User Interface Flow

### Focus Writer Flow

```
Write content → Autosave (3s) or Ctrl+S → Backend save
                                              ↓ (1s delay)
                                        Context Panel loads
                                        (related notes, search, graph)
                                              ↓
                                        Click related note → Edit mode
                                        Ctrl+N              → New note (same session)
                                        "Neue Session" btn  → New session + clear editor
```

### Conversation Flow

```
User Input → Message Display → AI Thinking Animation → AI Response → Context Badges
     ↓
Background: Classification → Clustering → Insight Extraction
```

### Dashboard Flow

```
Main Interface → Dashboard Button → Analytics Modal → Cluster Explorer → Document Viewer
                      ↓
           Real-time Metrics ← API Polling ← Background Updates
```

### Knowledge Graph Flow

```
Graph View → Node Selection → Connection Display → AI Suggestions → Approval Modal
    ↓             ↓               ↓                 ↓              ↓
Zoom/Pan → Node Details → Relationship Types → Human Review → Graph Update
```

## Backend API Integration

### Verified Endpoints

| Method | Endpoint | Purpose |
|--------|----------|---------|
| `POST` | `/api/messages` | Create note |
| `PUT` | `/api/messages/{id}` | Update note (not PATCH) |
| `POST` | `/api/media/upload` | File upload |
| `GET` | `/api/kb/{id}/related` | Related notes via KB edges |
| `GET` | `/api/analytics/search?query=...&search_type=hybrid` | Semantic search |
| `GET` | `/api/kb/{id}/ego-graph` | Knowledge graph subgraph |
| `GET` | `/api/analytics/stats` | System statistics |
| `GET` | `/api/analytics/clusters` | Cluster data |
| `POST` | `/api/analytics/cluster-update` | Update cluster |
| `GET` | `/api/messages/insights` | Conversation insights |

### API Client Pattern

```javascript
class APIClient {
  constructor(baseURL = "http://localhost:8000") {
    this.baseURL = baseURL;
  }

  async sendMessage(sessionId, content) {
    const response = await fetch(`${this.baseURL}/api/messages/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, content, role: "user" }),
    });

    if (!response.ok) {
      throw new Error(`API Error: ${response.status}`);
    }

    return response.json();
  }
}
```

### Error Handling Strategy

```javascript
// Global error handler
window.addEventListener("unhandledrejection", (event) => {
  console.error("Unhandled promise rejection:", event.reason);
  showUserNotification("Something went wrong. Please try again.");
});

// API error handling
const handleAPIError = (error) => {
  if (error.status === 429) {
    showUserNotification("Too many requests. Please wait a moment.");
  } else if (error.status >= 500) {
    showUserNotification("Server error. We're working on it.");
  } else {
    showUserNotification("Something went wrong. Please try again.");
  }
};
```

## Development Setup

### Development Mode

```bash
# Start development server (Hot Module Reload)
cd agentic-ui
npm run dev

# Access at http://localhost:5173
# Changes auto-reload in browser
```

### Production Build

```bash
# Build optimized static assets
npm run build

# Preview production build
npm run preview

# Serve from dist/ directory
npm run serve
```

### Docker Development

```bash
# Development container (hot reload)
docker-compose up agentic-ui

# Production container
docker build -f Dockerfile .
```

## Responsive Design

### Breakpoint Strategy

```css
/* Desktop First Approach */
@media (max-width: 1024px) {
  /* Tablet */
}
@media (max-width: 768px) {
  /* Mobile */
}
@media (max-width: 480px) {
  /* Small Mobile */
}
```

### Responsive Patterns

- **Flexible Grids**: CSS Grid with `minmax()` and `auto-fit`
- **Fluid Typography**: `clamp()` for responsive text scaling
- **Adaptive Layout**: Sidebar collapse, modal full-screen
- **Touch Optimization**: Larger tap targets on mobile

### Mobile Adaptations

- Full-width modals on small screens
- Collapsible navigation elements
- Optimized input areas for touch
- Simplified multi-column layouts

## Performance Optimizations

### Bundle Optimization

- **Vite Tree Shaking**: Dead code elimination
- **CSS Purging**: Remove unused styles in production
- **Asset Optimization**: Image compression and lazy loading
- **Code Splitting**: Dynamic imports for large modules

### Runtime Optimization

- **Virtual Scrolling**: For large message lists
- **Debounced Search**: Prevent excessive API calls
- **Lazy Rendering**: Render components on demand
- **Memory Management**: Clean up event listeners and timers

### Caching Strategy

```javascript
// API Response Caching
const cache = new Map();
const getCachedData = (key, fetcher, ttl = 300000) => {
  const cached = cache.get(key);
  if (cached && Date.now() - cached.timestamp < ttl) {
    return cached.data;
  }
  const data = await fetcher();
  cache.set(key, { data, timestamp: Date.now() });
  return data;
};
```

## Security Considerations

### Content Security

- **DOMPurify Sanitization**: All user content sanitized before rendering
- **XSS Prevention**: No `innerHTML` with unsanitized content
- **Safe Link Handling**: External links open in new tabs with `rel="noopener"`

### API Security

- **CORS Headers**: Properly configured for production
- **Input Validation**: Client-side validation as UX enhancement
- **Error Handling**: No sensitive information in error messages

### Privacy

- **localStorage**: Used for session ID (`agentic_session_id`) only
- **Minimal Tracking**: Only functional analytics
- **Secure Communication**: HTTPS in production

## Build Configuration

### Vite Configuration (`vite.config.js`)

```javascript
export default defineConfig({
  server: {
    host: "0.0.0.0", // Docker compatibility
    port: 5173, // Development port
    watch: { usePolling: true }, // File watching in containers
    hmr: { port: 5173 }, // Hot Module Reload
  },
  build: {
    outDir: "dist", // Production output
    rollupOptions: {
      input: { main: "./index.html" },
    },
  },
});
```

### Dependencies (`package.json`)

```json
{
  "dependencies": {
    "d3": "^7.9.0",
    "force-graph": "^1.43.5",
    "dompurify": "^3.2.6",
    "highlight.js": "^11.11.1",
    "marked": "^16.2.0"
  },
  "devDependencies": {
    "vite": "^5.0.0"
  }
}
```

## Styling Architecture

### CSS Organization

```css
/* 1. CSS Variables (Design Tokens) */
:root {
  --color-primary: ...;
}

/* 2. Reset & Base Styles */
* {
  box-sizing: border-box;
}

/* 3. Component Styles */
.message { ... }
.dashboard { ... }

/* 4. Utility Classes */
.hidden { display: none; }

/* 5. Responsive Overrides */
@media (max-width: 768px) { ... }
```

### CSS Methodologies

- **Component-Scoped**: Styles organized by UI component
- **Utility-First**: Common patterns as reusable utilities
- **Progressive Enhancement**: Base styles work without JavaScript
- **Modern CSS**: Flexbox, Grid, CSS Variables, `clamp()`

## Debugging & Development

### Debug Console Commands

```javascript
// Access application instance
window.agenticInterface.messageCount;

// Access dashboard
window.dashboard.show();

// Access cluster explorer
window.clusterExplorer.show(clusterId);

// Debug API calls
window.fetch("/api/health").then((r) => r.json()).then(console.log);
```

### Browser DevTools

- **Console**: Application logs and error messages
- **Network**: API request/response monitoring
- **Elements**: CSS debugging and responsive testing
- **Application**: Session storage and cache inspection (check `agentic_session_id`)

### Common Issues

```bash
# Hot reload not working
# Check: vite.config.js polling setting
# Fix: Restart container

# Styles not loading
# Check: CSS import paths
# Check: Vite build configuration

# API calls failing
# Check: CORS configuration in backend
# Check: API_BASE URL configuration

# Search returning no results
# Check: search_type is one of ['hybrid', 'quick', 'lexical', 'qdrant']
# Note: 'dynamic' is no longer a valid search_type
```

## Testing Strategy

### Manual Testing Checklist

```bash
# UI Functionality
[ ] Message sending and display
[ ] AI response rendering
[ ] Dashboard modal opening/closing
[ ] Cluster explorer navigation
[ ] Responsive design on mobile
[ ] Focus writer: CREATE and UPDATE modes
[ ] Focus writer: Autosave (3s delay)
[ ] Focus writer: Neue Session button (unsaved changes warning)
[ ] Context panel: loads after save (1s delay)
[ ] Context panel: deduplicates results

# Integration Testing
[ ] API connectivity (health check)
[ ] Real-time message classification
[ ] Analytics data loading
[ ] Error handling and fallbacks
[ ] PUT (not PATCH) for message updates
```

### Browser Testing

- **Chrome/Chromium**: Primary development browser
- **Firefox**: Standards compliance testing
- **Safari**: WebKit compatibility
- **Mobile Browsers**: Touch interaction testing

## Deployment

### Development Deployment

```bash
# Via Docker Compose (recommended)
docker-compose up agentic-ui

# Local development
npm run dev
```

### Production Deployment

```bash
# Build production assets
npm run build

# Serve with nginx/apache/static server
npm run preview

# Docker production
docker build -f Dockerfile .
docker run -p 80:80 agentic-ui:latest
```

### Environment Configuration

```javascript
// Environment-aware API URLs
const API_BASE =
  process.env.NODE_ENV === "production"
    ? "https://api.yourdomain.com"
    : "http://localhost:8000";
```

---

**Development Tips**:

- Use browser DevTools extensively for CSS debugging
- Test responsive design with device simulation
- Monitor Network tab for API performance
- Leverage Vite's HMR for rapid development iteration
- Session ID is stored in localStorage as `agentic_session_id` — check Application tab to inspect/reset it
