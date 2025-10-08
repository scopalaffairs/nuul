# Integration Guide: "One Thread - Many Lenses" Flow System

## 🎯 Overview

This guide explains how to integrate the new unified flow system that connects all modules (Conversation → Analytics → Clustering → Knowledge Graph → Insights) into a seamless "One Thread - Many Lenses" experience.

## 📐 Architecture

### Core Components

```
┌─────────────────────────────────────────────────────────────┐
│                    SessionContext (Singleton)                │
│  - Single source of truth for session data                  │
│  - Manages: Session, Messages, Clusters, Relations          │
│  - Publishes updates to all lens subscribers                │
└─────────────────────────────────────────────────────────────┘
                              │
                              │ subscribes
                              ↓
┌─────────────────────────────────────────────────────────────┐
│                       LensRouter                             │
│  - Top-level navigation (Chat/Analytics/Graph/Insights)     │
│  - Maintains scroll positions across lens switches          │
│  - Universal search bar (synced across all lenses)          │
│  - Filter badges (synced across all lenses)                 │
└─────────────────────────────────────────────────────────────┘
                              │
                              │ routes to
                              ↓
┌──────────────┬──────────────┬──────────────┬──────────────┐
│  Chat Lens   │Analytics Lens│  Graph Lens  │ Insights Lens│
│  (Content)   │ (Statistics) │ (Relations)  │(Metacognitive)│
└──────────────┴──────────────┴──────────────┴──────────────┘
```

## 🚀 Implementation Steps

### Step 1: Import SessionContext in Your Main App

```javascript
// In your src/app.js or main entry point
import sessionContext from './services/session-context.js';
import { LensRouter } from './components/lens-router.js';

export class AgenticApp {
  constructor() {
    // ... existing code
    this.sessionContext = sessionContext;
    this.lensRouter = null;
  }

  async initializeApp() {
    // ... existing initialization

    // Initialize lens router
    this.initializeLensRouter();

    // Initialize session context with current session
    await sessionContext.loadSession(this.sessionId, 'chat');
  }

  initializeLensRouter() {
    // Create lens router container if not exists
    let lensRouterContainer = document.getElementById('lensRouterContainer');
    if (!lensRouterContainer) {
      lensRouterContainer = document.createElement('div');
      lensRouterContainer.id = 'lensRouterContainer';
      document.querySelector('.portal-container').prepend(lensRouterContainer);
    }

    this.lensRouter = new LensRouter('lensRouterContainer');

    // Register existing chat component as a lens
    if (this.components.conversation) {
      this.lensRouter.registerLensComponent('chat', this.components.conversation);
    }
  }
}
```

### Step 2: Update HTML Structure

Add the lens system to your `index.html`:

```html
<!DOCTYPE html>
<html lang="de">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Agentic Knowledge Portal</title>
  <link rel="stylesheet" href="./src/styles/main.css">
  <link rel="stylesheet" href="./src/styles/styles.css">
  <!-- ADD THIS LINE -->
  <link rel="stylesheet" href="./src/styles/lens-system.css">
</head>

<body>
  <div class="portal-container">
    <!-- Lens Router will be injected here by LensRouter component -->
    <div id="lensRouterContainer"></div>

    <!-- Existing content -->
    <header class="portal-header">
      <h1 class="portal-title text-gradient">Kn🦉EdgeGraph</h1>
    </header>

    <main class="content-grid">
      <!-- Your existing main content -->
    </main>
  </div>

  <script type="module" src="./src/app.js"></script>
</body>
</html>
```

### Step 3: Update ConversationPanel to Use SessionContext

```javascript
// In src/components/conversation-panel.js
import sessionContext from '../services/session-context.js';

export class ConversationPanel {
  constructor(containerId) {
    // ... existing code

    // Subscribe to session context updates
    this.setupSessionContextSubscriptions();
  }

  setupSessionContextSubscriptions() {
    // Subscribe to message changes
    sessionContext.subscribeDataChange('messages', (messages) => {
      this.handleMessagesUpdate(messages);
    });

    // Subscribe to session changes
    sessionContext.subscribeDataChange('session', (session) => {
      this.handleSessionChange(session);
    });

    // Subscribe to hydration events
    sessionContext.subscribeDataChange('hydration', (context) => {
      this.handleHydration(context);
    });
  }

  handleMessagesUpdate(messages) {
    // Re-render conversation with updated messages
    this.renderMessages(messages);
  }

  handleSessionChange(session) {
    // Update UI with new session info
    this.updateSessionIndicator(session);
  }

  handleHydration(context) {
    // Load hydrated conversation into chat
    Logger.info(`[ConversationPanel] Hydrating with ${context.contextMessages.length} messages`);

    // Render messages
    this.clearConversation();
    context.contextMessages.forEach(msg => {
      this.addMessageToUI(msg);
    });

    // Show insight summary if available
    if (context.insightSummary) {
      this.showSystemMessage(`📊 ${context.insightSummary}`);
    }
  }
}
```

### Step 4: Connect Analytics Dashboard to Analytics Lens

```javascript
// In src/dashboard.js or wherever your dashboard is
import sessionContext from './services/session-context.js';

// Instead of creating a separate dashboard modal,
// switch to analytics lens
export class DashboardModule {
  async show() {
    // Switch to analytics lens instead of showing modal
    if (window.agenticApp?.lensRouter) {
      window.agenticApp.lensRouter.switchLens('analytics');
    } else {
      // Fallback to old modal-based dashboard
      this.showModal();
    }
  }
}
```

### Step 5: Update Cluster Explorer to Use SessionContext Filters

```javascript
// In src/cluster-explorer.js
import sessionContext from './services/session-context.js';

export class ClusterExplorer {
  async show(clusterId) {
    // Instead of creating separate modal, use lens system
    if (window.agenticApp?.lensRouter) {
      // Set cluster filter in session context
      sessionContext.setFilter('clusters', [clusterId]);

      // Switch to analytics or graph lens
      window.agenticApp.lensRouter.switchLens('analytics');
    } else {
      // Fallback to old modal-based explorer
      this.showModal(clusterId);
    }
  }
}
```

### Step 6: Implement ConversationViewer Hydration

The ConversationViewer already has the hydration mechanism implemented. When a user clicks "Hier fortsetzen" (Continue from here), it will:

1. Call `sessionContext.hydrateMainChat(sessionId, { insightSummary })`
2. Switch to the 'chat' lens
3. Notify all subscribers (including ConversationPanel)
4. Load messages and context into the active chat

This is already implemented in `/src/components/conversation-viewer.js:1172-1236`.

## 🔄 Data Flow

### Scenario 1: User Searches for a Message

```
User types in universal search bar
  ↓
LensRouter.handleUniversalSearch(query)
  ↓
sessionContext.setFilter('searchQuery', query)
  ↓
Notifies all data subscribers: messages changed
  ↓
All visible lenses update their views:
  - Chat Lens: Highlights matching messages
  - Analytics Lens: Updates timeline/terms with filtered data
  - Graph Lens: Highlights relevant nodes
  - Insights Lens: Updates insights based on filtered messages
```

### Scenario 2: User Clicks on a Cluster

```
User clicks cluster in Analytics Lens
  ↓
AnalyticsLens.exploreCluster(clusterId)
  ↓
sessionContext.setFilter('clusters', [clusterId])
  ↓
Notifies all data subscribers
  ↓
All lenses filter to show only messages in that cluster
  ↓
User can switch to Chat Lens to see filtered conversation
  ↓
User can switch to Graph Lens to see cluster relationships
```

### Scenario 3: User Loads Archived Conversation

```
User searches and opens conversation in ConversationViewer
  ↓
User clicks "Hier fortsetzen" button
  ↓
ConversationViewer.continueFromHere()
  ↓
sessionContext.hydrateMainChat(sessionId, { insightSummary })
  ↓
Updates session, messages, switches to 'chat' lens
  ↓
Notifies all subscribers including ConversationPanel
  ↓
ConversationPanel.handleHydration(context)
  ↓
Loads messages into active chat, user can continue conversation
```

## 🎨 Styling

The lens system uses CSS custom properties (design tokens) from your existing `main.css`. Key styles are in:

- `/src/styles/lens-system.css` - Lens navigation, analytics cards, filters

To customize colors/spacing:

```css
/* In your main.css or theme file */
:root {
  --primary-dark: #0a0b0d;
  --primary-medium: #1a1d21;
  --primary-light: #2a2f35;
  --accent-blue: #3b82f6;
  --accent-purple: #8b5cf6;
  --accent-cyan: #06b6d4;
  /* ... etc */
}
```

## 📊 API Integration

### Required Backend Endpoints

The Analytics Lens expects these endpoints (gracefully degrades if not available):

```
GET /api/analytics/session/:sessionId/metrics
GET /api/analytics/session/:sessionId/timeline
GET /api/analytics/session/:sessionId/topics
GET /api/analytics/conversation-batch-insights?session_id=:sessionId
GET /api/analytics/clusters
POST /api/analytics/cluster-update
```

If these endpoints don't exist yet, the Analytics Lens will:
1. Show fallback data computed from messages in SessionContext
2. Log warnings (not errors) for missing endpoints
3. Continue functioning with reduced features

### Adding Missing Endpoints (Backend)

Create these routes in your FastAPI backend:

```python
# In api/routes/analytics/analytics.py or similar

@router.get("/session/{session_id}/metrics")
async def get_session_metrics(session_id: str):
    # Return basic metrics
    return {
        "message_count": 0,
        "user_messages": 0,
        "ai_messages": 0,
        "avg_response_time": 0
    }

@router.get("/session/{session_id}/timeline")
async def get_session_timeline(session_id: str):
    # Return timeline data (messages grouped by day)
    return {
        "timeline": []
    }

@router.get("/session/{session_id}/topics")
async def get_session_topics(session_id: str):
    # Return extracted topics/themes
    return {
        "topics": []
    }
```

## 🧪 Testing

### Manual Testing Checklist

```bash
# 1. Test lens switching
✓ Click each tab (Chat/Analytics/Graph/Insights)
✓ Verify content changes
✓ Verify scroll position preserved when switching back

# 2. Test universal search
✓ Type query in search bar
✓ Verify all lenses update with filtered data
✓ Clear search, verify all lenses reset

# 3. Test filter synchronization
✓ Click cluster in Analytics Lens
✓ Switch to Chat Lens, verify messages filtered
✓ Clear filter, verify all messages visible

# 4. Test conversation hydration
✓ Open archived conversation in ConversationViewer
✓ Click "Hier fortsetzen"
✓ Verify messages load into Chat Lens
✓ Verify you can continue the conversation

# 5. Test responsive design
✓ Resize browser to mobile width
✓ Verify tabs collapse to icons
✓ Verify search bar remains functional
```

### Debugging

Enable debug logging:

```javascript
// In browser console
sessionContext.debug();  // Shows current session state
window.agenticApp.lensRouter.getCurrentLens();  // Current active lens
Logger.setLevel('debug');  // Enable verbose logging
```

## 🔧 Troubleshooting

### Issue: Lenses not switching

**Cause**: LensRouter not initialized
**Fix**: Ensure `initializeLensRouter()` is called in `initializeApp()`

### Issue: Search not filtering messages

**Cause**: Components not subscribed to SessionContext
**Fix**: Add `sessionContext.subscribeDataChange('messages', callback)` in component

### Issue: Hydration not working

**Cause**: SessionContext not available globally
**Fix**: Ensure `window.sessionContext = sessionContext` is set in `session-context.js`

### Issue: Analytics showing "Failed to load"

**Cause**: Backend endpoints not implemented
**Fix**: Analytics gracefully degrades - this is expected. Implement backend endpoints or use fallback data.

## 📝 Summary

You now have a unified flow system where:

1. **SessionContext** is the single source of truth for all session data
2. **LensRouter** provides seamless navigation between different views
3. **All lenses** (Chat, Analytics, Graph, Insights) share the same data
4. **Filters and search** are synchronized across all lenses
5. **Conversation hydration** allows seamless switching between archived and active sessions

No more lost channels, redundant API calls, or inconsistent state!

## 🎯 Next Steps

1. Implement Graph Lens (similar structure to Analytics Lens)
2. Implement Insights Lens (metacognitive analysis view)
3. Add backend endpoints for full analytics functionality
4. Add keyboard shortcuts for lens switching (Cmd+1, Cmd+2, etc.)
5. Add animation transitions between lenses

## 📚 Related Files

- `/src/services/session-context.js` - Session state management
- `/src/components/lens-router.js` - Lens navigation system
- `/src/lenses/analytics-lens.js` - Analytics view implementation
- `/src/styles/lens-system.css` - Lens system styling
- `/src/components/conversation-viewer.js` - Hydration mechanism

---

**Built with ❤️ for the Agentic Knowledge System**
