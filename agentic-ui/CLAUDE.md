# CLAUDE.md - Frontend (agentic-ui)

## 🎯 Frontend Overview

The **Agentic UI** is a minimalist, modern frontend built with **Vite + Vanilla JavaScript**. It provides an elegant, responsive interface for conversational AI, knowledge exploration, and analytics visualization.

### Design Philosophy

- **Minimalist Aesthetic**: Clean, functional design inspired by midnight/dark themes
- **Performance-First**: Vanilla JS for zero framework overhead
- **Modern CSS**: CSS Grid, Flexbox, and CSS Variables for maintainable styling
- **Progressive Enhancement**: Works without JavaScript, enhanced with it
- **Developer Experience**: Hot Module Reload (HMR) for rapid development

## 🏗️ Directory Structure

```
agentic-ui/
├── 🏠 index.html               # Main application entry point
├── 📁 src/                     # Source code directory
│   ├── 📄 app.js               # Main application logic
│   ├── 📄 main.js              # Application initialization (legacy)
│   ├── 📊 dashboard.js         # Analytics dashboard module
│   ├── 🔍 cluster-explorer.js  # Cluster exploration interface
│   ├── 🕸️ knowledge-graph-explorer.js # Interactive graph visualization
│   ├── 🤖 ai-connection-service.js # AI connection suggestions
│   ├── 📁 styles/              # CSS modules & themes
│   │   ├── 🎨 styles.css       # Main application styles
│   │   ├── 📊 dashboard.css    # Dashboard-specific styles
│   │   └── 📝 markdown-styles.css # Markdown content styling
│   └── 📁 utils/               # JavaScript utilities
│       └── 📝 markdownRenderer.js # Production markdown renderer
├── ⚙️ vite.config.js           # Vite build configuration
├── 📦 package.json             # Dependencies (D3.js, Force-Graph)
├── 🐳 Dockerfile               # Production container
├── 🐳 Dockerfile.dev           # Development container
└── 🔐 .gitignore               # Git ignore patterns
```

## 🎨 Design System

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

## 🧩 Core Components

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

## 🎯 User Interface Flow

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

### Exploration Flow

```
Message → Related Content → Cluster View → Document Detail → Related Documents
   ↓              ↓              ↓              ↓              ↓
Tags Display → Filter Tags → Export/Edit → Copy Content → Navigate Back
```

### Knowledge Graph Flow

```
Graph View → Node Selection → Connection Display → AI Suggestions → Approval Modal
    ↓             ↓               ↓                 ↓              ↓
Zoom/Pan → Node Details → Relationship Types → Human Review → Graph Update
    ↓             ↓               ↓                 ↓              ↓
Search → Filter Nodes → Edge Highlighting → Connection Approval → Real-time Update
```

## 🛠️ Development Setup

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

## 📱 Responsive Design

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

## ⚡ Performance Optimizations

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

## 🔒 Security Considerations

### Content Security

- **DOMPurify Sanitization**: All user content sanitized before rendering
- **XSS Prevention**: No `innerHTML` with unsanitized content
- **Safe Link Handling**: External links open in new tabs with `rel="noopener"`

### API Security

- **CORS Headers**: Properly configured for production
- **Input Validation**: Client-side validation as UX enhancement
- **Error Handling**: No sensitive information in error messages

### Privacy

- **No Local Storage**: Session data not persisted locally
- **Minimal Tracking**: Only functional analytics
- **Secure Communication**: HTTPS in production

## 🧪 Testing Strategy

### Manual Testing Checklist

```bash
# UI Functionality
□ Message sending and display
□ AI response rendering
□ Dashboard modal opening/closing
□ Cluster explorer navigation
□ Responsive design on mobile

# Integration Testing
□ API connectivity (health check)
□ Real-time message classification
□ Analytics data loading
□ Error handling and fallbacks
```

### Browser Testing

- **Chrome/Chromium**: Primary development browser
- **Firefox**: Standards compliance testing
- **Safari**: WebKit compatibility
- **Mobile Browsers**: Touch interaction testing

## 🎨 Styling Architecture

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
.message {
  ...;
}
.dashboard {
  ...;
}

/* 4. Utility Classes */
.hidden {
  display: none;
}

/* 5. Responsive Overrides */
@media (max-width: 768px) {
  ...;
}
```

### CSS Methodologies

- **Component-Scoped**: Styles organized by UI component
- **Utility-First**: Common patterns as reusable utilities
- **Progressive Enhancement**: Base styles work without JavaScript
- **Modern CSS**: Flexbox, Grid, CSS Variables, `clamp()`

## 🔧 Build Configuration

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
    "d3": "^7.9.0", // Data visualization library
    "force-graph": "^1.43.5", // Interactive graph visualization
    "dompurify": "^3.2.6", // XSS protection
    "highlight.js": "^11.11.1", // Syntax highlighting
    "marked": "^16.2.0" // Markdown parsing
  },
  "devDependencies": {
    "vite": "^5.0.0" // Build tool
  }
}
```

## 🚀 Deployment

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

## 🐛 Debugging & Development

### Debug Console Commands

```javascript
// Access application instance
window.agenticInterface.messageCount;

// Access dashboard
window.dashboard.show();

// Access cluster explorer
window.clusterExplorer.show(clusterId);

// Debug API calls
window
  .fetch("/api/health")
  .then((r) => r.json())
  .then(console.log);
```

### Browser DevTools

- **Console**: Application logs and error messages
- **Network**: API request/response monitoring
- **Elements**: CSS debugging and responsive testing
- **Application**: Session storage and cache inspection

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
```

## 📈 Future Enhancements

### Phase 1: Knowledge Graph Views (Ready to Implement)

Based on `Roadmap.md`, the next major frontend enhancement is interactive knowledge graph visualization:

```javascript
// Knowledge Graph Component (planned)
import { KnowledgeGraphView } from "./src/knowledge-graph-view.js";

const graphView = new KnowledgeGraphView({
  container: "#graph-container",
  data: graphData,
  onNodeClick: (node) => showNodeDetails(node),
  onConnectionSuggest: (suggestion) => showApprovalModal(suggestion),
});
```

**Key Features to Implement**:

- 2D/3D force-directed graph visualization
- Message-centric exploration views
- AI connection suggestion interface
- Human approval workflow for AI suggestions
- Cross-domain connection discovery

### Phase 2: Advanced UI Features

- **Real-time Collaboration**: Multi-user interface
- **Voice Interface**: Speech-to-text input
- **Mobile App**: React Native or PWA
- **Offline Support**: Service worker caching

## 🎯 UI/UX Best Practices

### Accessibility

- **Semantic HTML**: Proper heading hierarchy and ARIA labels
- **Keyboard Navigation**: Tab order and focus management
- **Screen Reader Support**: Alt text and descriptive labels
- **Color Contrast**: WCAG AA compliant color ratios
- **Responsive Text**: Readable at all zoom levels

### User Experience

- **Progressive Disclosure**: Show advanced features on demand
- **Consistent Patterns**: Similar interactions work the same way
- **Immediate Feedback**: Visual response to all user actions
- **Error Prevention**: Validation and confirmation for destructive actions
- **Performance Perception**: Loading indicators and skeleton screens

### Interaction Patterns

```javascript
// Debounced search input
const debouncedSearch = debounce((query) => {
  performSearch(query);
}, 300);

// Optimistic UI updates
const sendMessage = async (text) => {
  // Show message immediately
  addMessageToUI(text, "user");

  try {
    const response = await api.sendMessage(text);
    updateMessageStatus("sent");
  } catch (error) {
    updateMessageStatus("failed");
  }
};
```

## 📊 Analytics & Monitoring

### User Analytics (Privacy-Focused)

- **Feature Usage**: Which components are used most
- **Performance Metrics**: Load times and interaction response
- **Error Tracking**: JavaScript errors and API failures
- **User Flow**: Common navigation patterns

### Technical Metrics

```javascript
// Performance monitoring
const perfObserver = new PerformanceObserver((list) => {
  for (const entry of list.getEntries()) {
    if (entry.name === "first-contentful-paint") {
      console.log("FCP:", entry.startTime);
    }
  }
});
perfObserver.observe({ entryTypes: ["paint"] });
```

## 🔗 API Integration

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

---

**💡 Development Tips**:

- Use browser DevTools extensively for CSS debugging
- Test responsive design with device simulation
- Monitor Network tab for API performance
- Use the Vue DevTools browser extension for component inspection (if you add Vue later)
- Leverage Vite's HMR for rapid development iteration
