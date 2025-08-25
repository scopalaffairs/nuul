# Knowledge Graph Views - Complete Implementation Plan

## 🎯 Vision Summary

**Hybrid AI-Human Knowledge Graph System:**

- ✅ **Backend ist solid**: PostgreSQL + Qdrant + FastAPI + Dynamic Clustering
- 🔥 **Fehlend**: Interactive Knowledge Graph Views für explorative Discovery
- 🧠 **AI-Power**: Aggressive connection suggestions + Human approval workflow
- 🕸️ **Non-linear Navigation**: Von jedem Message/Concept zu related content

---

## 🏗️ Architecture Overview

### Current Stack Analysis

```
✅ BACKEND (Ready to use):
├── PostgreSQL: Messages, Classifications, Tags, Conversations
├── Qdrant: Vector embeddings for semantic search
├── FastAPI: All APIs for data access and AI features
├── Dynamic Clustering: Auto-updating topic clusters
├── AI Classifier: Intent + tags extraction
├── Conversational Agent: Memory + RAG

❌ MISSING FRONTEND:
├── Knowledge Graph Visualization
├── Message-centric exploration
├── AI Connection Suggestions UI
├── Human-in-the-Loop workflow
└── Non-linear navigation between concepts
```

### New Frontend Components Needed

```
New Components to Build:
├── KnowledgeGraphView (main 3D/2D graph)
├── MessageExplorer (message-centric view)
├── ConceptNavigator (concept-based exploration)
├── ConnectionSuggester (AI suggestions + human approval)
├── GraphControls (filters, search, layout options)
└── RelationshipEditor (human edits connections)
```

---

## 🎨 Implementation Plan

### Phase 1: Core Graph Visualization (Week 1-2)

**Goal**: Basic interactive knowledge graph showing messages + conversations

#### 1.1 Technology Stack

```javascript
// Primary Libraries
- react-force-graph-2d (mature, battle-tested)
- d3.js (for custom layouts and interactions)
- zustand (lightweight state management)
- framer-motion (smooth transitions)

// Fallback Option
- react-d3-graph (if performance issues)
```

#### 1.2 Data Transformation Layer

```javascript
// Transform backend data → graph format
class GraphDataTransformer {
  transformMessagesToGraph(messages, conversations, clusters) {
    return {
      nodes: [
        ...messages.map(msg => ({
          id: msg.id,
          type: 'message',
          label: msg.content.substring(0, 50) + '...',
          content: msg.content,
          tags: msg.tags,
          cluster: msg.cluster_id,
          size: msg.content.length / 10,
          color: this.getColorByIntent(msg.intent)
        })),
        ...conversations.map(conv => ({
          id: conv.id,
          type: 'conversation',
          label: conv.title,
          messages: conv.message_count,
          cluster: conv.cluster_id,
          size: conv.message_count * 2,
          color: '#8b5cf6'
        })),
        ...clusters.map(cluster => ({
          id: `cluster_${cluster.id}`,
          type: 'cluster',
          label: cluster.name,
          tags: cluster.tags,
          size: cluster.message_count * 3,
          color: '#06b6d4'
        }))
      ],
      links: [
        // Message → Conversation links
        ...this.createConversationLinks(messages, conversations),
        // Semantic similarity links (AI-generated)
        ...await this.createSemanticLinks(messages),
        // Cluster membership links
        ...this.createClusterLinks(messages, clusters),
        // AI-suggested conceptual links
        ...await this.createAIConceptualLinks(messages)
      ]
    }
  }
}
```

#### 1.3 Basic Graph Component

```jsx
const KnowledgeGraphView = () => {
  const [graphData, setGraphData] = useState({ nodes: [], links: [] });
  const [selectedNode, setSelectedNode] = useState(null);
  const [aiSuggestions, setAISuggestions] = useState([]);
  const fgRef = useRef();

  // Load graph data from your existing APIs
  useEffect(() => {
    const loadGraphData = async () => {
      const messages = await fetch("/api/analytics/search?query=*&limit=100");
      const clusters = await fetch("/api/analytics/clusters");
      const conversations = await fetch("/api/conversations");

      const transformer = new GraphDataTransformer();
      const graph = await transformer.transformMessagesToGraph(
        messages.results,
        conversations,
        clusters.clusters
      );
      setGraphData(graph);
    };
    loadGraphData();
  }, []);

  const handleNodeClick = async (node) => {
    setSelectedNode(node);

    // Get AI suggestions for this node
    const suggestions = await fetch(
      `/api/knowledge-graph/suggest-connections/${node.id}`
    );
    setAISuggestions(suggestions.connections);
  };

  return (
    <div className="knowledge-graph-container">
      <ForceGraph2D
        ref={fgRef}
        graphData={graphData}
        nodeLabel="label"
        nodeColor="color"
        nodeVal="size"
        onNodeClick={handleNodeClick}
        linkDirectionalParticles={2}
        linkDirectionalParticleSpeed={0.006}
        d3Force={{
          link: forceLink().distance(50),
          charge: forceManyBody().strength(-300),
          center: forceCenter(0, 0),
        }}
      />

      <GraphSidebar
        selectedNode={selectedNode}
        aiSuggestions={aiSuggestions}
        onAcceptSuggestion={handleAcceptSuggestion}
      />
    </div>
  );
};
```

### Phase 2: Message-Centric Explorer (Week 2-3)

**Goal**: Detailed view starting from a specific message

#### 2.1 Message Detail View with Connections

```jsx
const MessageExplorer = ({ messageId }) => {
  const [message, setMessage] = useState(null);
  const [relatedContent, setRelatedContent] = useState({
    semanticSimilar: [],
    sameConversation: [],
    sameTags: [],
    aiSuggestions: [],
  });

  useEffect(() => {
    const loadMessageContext = async () => {
      // Use your existing APIs
      const msgResponse = await fetch(`/api/messages/${messageId}`);
      const searchResponse = await fetch(
        `/api/analytics/search?query=${encodeURIComponent(
          msgResponse.content.substring(0, 50)
        )}&limit=10`
      );

      setMessage(msgResponse);
      setRelatedContent({
        semanticSimilar: searchResponse.results,
        // ... load other relations
      });
    };
    loadMessageContext();
  }, [messageId]);

  return (
    <div className="message-explorer">
      <MessageDetailCard message={message} />

      <ConnectionsPanel>
        <SemanticSimilarSection items={relatedContent.semanticSimilar} />
        <SameTagsSection items={relatedContent.sameTags} />
        <AISuggestionsSection
          suggestions={relatedContent.aiSuggestions}
          onAccept={handleAcceptAISuggestion}
        />
      </ConnectionsPanel>

      <MiniGraphView focusNode={messageId} relatedNodes={relatedContent} />
    </div>
  );
};
```

### Phase 3: AI Connection Suggestions + Human Approval (Week 3-4)

**Goal**: AI discovers connections, humans approve/edit them

#### 3.1 AI Connection Discovery Service

```python
# Backend: New API endpoints
class IntelligentConnectionService:
    async def suggest_connections(self, node_id: str, node_type: str):
        """Generate AI connection suggestions"""

        if node_type == 'message':
            message = await get_message(node_id)

            # 1. Semantic similarity via Qdrant
            semantic_matches = await self.find_semantic_matches(message.content)

            # 2. Cross-domain concept extraction via GPT-4
            conceptual_links = await self.extract_conceptual_links(message.content)

            # 3. Pattern-based connections
            pattern_links = await self.find_pattern_connections(message)

            return {
                'semantic': semantic_matches,
                'conceptual': conceptual_links,
                'patterns': pattern_links,
                'confidence_threshold': 0.7
            }

    async def extract_conceptual_links(self, content: str):
        """Use GPT-4 to find non-obvious connections"""
        prompt = f"""
        Analyze this message and suggest 3-5 creative, non-obvious connections to potential concepts, themes, or ideas that might exist in a knowledge base:

        Message: "{content}"

        Focus on:
        - Cross-domain connections (e.g., dreams → machine learning → consciousness)
        - Metaphorical links (e.g., gardening concepts → business growth)
        - Abstract concept bridges (e.g., music theory → system design)
        - Interdisciplinary insights

        Return JSON: [{{"concept": "...", "connection_type": "...", "explanation": "...", "confidence": 0.8}}]
        """

        # Your existing OpenAI integration
        response = await classify_text(prompt)
        return response['suggestions']
```

#### 3.2 Human Approval Interface

```jsx
const AISuggestionApprovalPanel = ({
  suggestions,
  onApprove,
  onReject,
  onEdit,
}) => {
  return (
    <div className="ai-suggestions-panel">
      <h3>🧠 AI-Entdeckte Verbindungen</h3>

      {suggestions.map((suggestion) => (
        <SuggestionCard key={suggestion.id}>
          <ConnectionPreview
            from={suggestion.from}
            to={suggestion.to}
            type={suggestion.connection_type}
            confidence={suggestion.confidence}
          />

          <ExplanationText>{suggestion.explanation}</ExplanationText>

          <ActionButtons>
            <AcceptButton onClick={() => onApprove(suggestion)}>
              ✅ Akzeptieren
            </AcceptButton>

            <EditButton onClick={() => onEdit(suggestion)}>
              ✏️ Bearbeiten
            </EditButton>

            <RejectButton onClick={() => onReject(suggestion)}>
              ❌ Ablehnen
            </RejectButton>
          </ActionButtons>
        </SuggestionCard>
      ))}
    </div>
  );
};
```

#### 3.3 Connection Editor

```jsx
const ConnectionEditor = ({ connection, onSave, onCancel }) => {
  const [editedConnection, setEditedConnection] = useState(connection);

  return (
    <Modal>
      <h3>Verbindung bearbeiten</h3>

      <ConnectionTypeSelector
        value={editedConnection.type}
        onChange={(type) => setEditedConnection({ ...editedConnection, type })}
        options={[
          "semantic",
          "conceptual",
          "causal",
          "temporal",
          "metaphorical",
        ]}
      />

      <StrengthSlider
        value={editedConnection.strength}
        onChange={(strength) =>
          setEditedConnection({ ...editedConnection, strength })
        }
      />

      <ExplanationTextArea
        value={editedConnection.explanation}
        onChange={(explanation) =>
          setEditedConnection({ ...editedConnection, explanation })
        }
        placeholder="Warum sind diese Konzepte verbunden?"
      />

      <DirectionalityToggle
        bidirectional={editedConnection.bidirectional}
        onChange={(bidirectional) =>
          setEditedConnection({ ...editedConnection, bidirectional })
        }
      />

      <ActionButtons>
        <SaveButton onClick={() => onSave(editedConnection)}>
          Speichern
        </SaveButton>
        <CancelButton onClick={onCancel}>Abbrechen</CancelButton>
      </ActionButtons>
    </Modal>
  );
};
```

### Phase 4: Advanced Navigation & Integration (Week 4-5)

**Goal**: Seamless integration with existing dashboard + cluster explorer

#### 4.1 Enhanced Dashboard Integration

```jsx
// Update existing DashboardModule to include graph view
const DashboardModule = () => {
  const [currentView, setCurrentView] = useState("overview");
  const [selectedContext, setSelectedContext] = useState(null);

  return (
    <div className="dashboard-container">
      <DashboardNavigation
        views={["overview", "clusters", "graph", "search"]}
        currentView={currentView}
        onViewChange={setCurrentView}
      />

      {currentView === "graph" && (
        <KnowledgeGraphView
          selectedContext={selectedContext}
          onContextChange={setSelectedContext}
        />
      )}

      {currentView === "clusters" && (
        <ClusterExplorer
          onExploreMessage={(messageId) => {
            setCurrentView("graph");
            setSelectedContext({ type: "message", id: messageId });
          }}
        />
      )}
    </div>
  );
};
```

#### 4.2 Cross-Navigation Between Views

```jsx
// Universal navigation context
const NavigationProvider = ({ children }) => {
  const [navigationState, setNavigationState] = useState({
    currentView: "chat",
    context: null,
    history: [],
  });

  const navigateToMessage = (messageId) => {
    setNavigationState((prev) => ({
      currentView: "messageExplorer",
      context: { type: "message", id: messageId },
      history: [...prev.history, prev],
    }));
  };

  const navigateToGraph = (focusNode = null) => {
    setNavigationState((prev) => ({
      currentView: "knowledgeGraph",
      context: { focusNode },
      history: [...prev.history, prev],
    }));
  };

  return (
    <NavigationContext.Provider
      value={{
        ...navigationState,
        navigateToMessage,
        navigateToGraph,
        navigateBack: () => {
          const previous = navigationState.history.pop();
          setNavigationState(
            previous || { currentView: "chat", context: null, history: [] }
          );
        },
      }}
    >
      {children}
    </NavigationContext.Provider>
  );
};
```

---

## 🚀 Quick Start Implementation

### Step 1: Add Graph Dependencies

```bash
npm install react-force-graph-2d d3 zustand framer-motion
```

### Step 2: Create Basic Graph Component

I'll create a working prototype based on your existing code:

```jsx
// KnowledgeGraphView.jsx - Integration mit deinem bestehenden System
import React, { useState, useEffect, useRef } from "react";
import ForceGraph2D from "react-force-graph-2d";

const KnowledgeGraphView = ({ apiBaseUrl = "http://localhost:8000" }) => {
  const [graphData, setGraphData] = useState({ nodes: [], links: [] });
  const [selectedNode, setSelectedNode] = useState(null);
  const fgRef = useRef();

  useEffect(() => {
    const loadKnowledgeGraph = async () => {
      try {
        // Nutze deine bestehenden APIs
        const searchResponse = await fetch(
          `${apiBaseUrl}/api/analytics/search?query=*&limit=50`
        );
        const clustersResponse = await fetch(
          `${apiBaseUrl}/api/analytics/clusters`
        );

        if (searchResponse.ok && clustersResponse.ok) {
          const searchData = await searchResponse.json();
          const clustersData = await clustersResponse.json();

          // Transform zu Graph-Format
          const graph = transformToGraphFormat(
            searchData.results,
            clustersData.clusters
          );
          setGraphData(graph);
        }
      } catch (error) {
        console.error("Failed to load knowledge graph:", error);
      }
    };

    loadKnowledgeGraph();
  }, [apiBaseUrl]);

  const transformToGraphFormat = (messages, clusters) => {
    const nodes = [
      // Message nodes
      ...messages.map((msg) => ({
        id: `msg_${msg.rank}`,
        type: "message",
        label: msg.content.substring(0, 30) + "...",
        content: msg.content,
        tags: msg.tags || [],
        size: Math.log(msg.content.length) * 2,
        color: getColorByType(msg.type),
      })),

      // Cluster nodes (wenn verfügbar)
      ...(clusters || []).map((cluster) => ({
        id: `cluster_${cluster.cluster_id}`,
        type: "cluster",
        label: `Cluster ${cluster.cluster_id}`,
        tags: cluster.tags || [],
        size: cluster.tag_count * 2,
        color: "#8b5cf6",
      })),
    ];

    const links = [];

    // Semantic similarity links zwischen messages
    messages.forEach((msg1, i) => {
      messages.slice(i + 1).forEach((msg2) => {
        const similarity = calculateSimilarity(msg1.tags, msg2.tags);
        if (similarity > 0.3) {
          links.push({
            source: `msg_${msg1.rank}`,
            target: `msg_${msg2.rank}`,
            strength: similarity,
            type: "semantic",
          });
        }
      });
    });

    return { nodes, links };
  };

  const calculateSimilarity = (tags1, tags2) => {
    if (!tags1 || !tags2) return 0;
    const intersection = tags1.filter((tag) => tags2.includes(tag));
    const union = [...new Set([...tags1, ...tags2])];
    return union.length > 0 ? intersection.length / union.length : 0;
  };

  const getColorByType = (type) => {
    const colors = {
      message: "#3b82f6",
      cluster: "#8b5cf6",
      concept: "#06b6d4",
    };
    return colors[type] || "#64748b";
  };

  const handleNodeClick = (node) => {
    setSelectedNode(node);

    // Focus on clicked node
    if (fgRef.current) {
      fgRef.current.centerAt(node.x, node.y, 1000);
      fgRef.current.zoom(2, 1000);
    }
  };

  return (
    <div style={{ position: "relative", width: "100%", height: "100vh" }}>
      <ForceGraph2D
        ref={fgRef}
        graphData={graphData}
        nodeLabel={(node) =>
          `${node.label}\nType: ${node.type}\nTags: ${node.tags.join(", ")}`
        }
        nodeColor="color"
        nodeVal="size"
        onNodeClick={handleNodeClick}
        linkWidth={(link) => link.strength * 3}
        linkDirectionalParticles={1}
        linkDirectionalParticleSpeed={0.005}
        backgroundColor="#0a0b0d"
        warmupTicks={100}
        cooldownTicks={0}
      />

      {selectedNode && (
        <NodeDetailPanel
          node={selectedNode}
          onClose={() => setSelectedNode(null)}
        />
      )}
    </div>
  );
};

const NodeDetailPanel = ({ node, onClose }) => (
  <div
    style={{
      position: "absolute",
      top: "20px",
      right: "20px",
      background: "rgba(26, 27, 35, 0.95)",
      padding: "20px",
      borderRadius: "12px",
      border: "1px solid rgba(255,255,255,0.1)",
      color: "white",
      maxWidth: "300px",
      backdropFilter: "blur(20px)",
    }}
  >
    <button
      onClick={onClose}
      style={{
        float: "right",
        background: "none",
        border: "none",
        color: "white",
      }}
    >
      ×
    </button>
    <h3>{node.label}</h3>
    <p>
      <strong>Type:</strong> {node.type}
    </p>
    {node.content && (
      <p>
        <strong>Content:</strong> {node.content.substring(0, 100)}...
      </p>
    )}
    <p>
      <strong>Tags:</strong> {node.tags.join(", ")}
    </p>
  </div>
);
```

### Step 3: Integration with Existing Components

```jsx
// Erweitere deine bestehende dashboard.js
import { KnowledgeGraphView } from "./KnowledgeGraphView";

// Im DashboardModule:
const showKnowledgeGraph = () => {
  const graphView = document.createElement("div");
  graphView.id = "knowledgeGraphModal";
  graphView.innerHTML = `
    <div style="position: fixed; top: 0; left: 0; width: 100vw; height: 100vh; 
                z-index: 20000; background: #0a0b0d;">
      <div id="graphContainer" style="width: 100%; height: 100%;"></div>
    </div>
  `;
  document.body.appendChild(graphView);

  // Mount React component
  const container = document.getElementById("graphContainer");
  ReactDOM.render(
    <KnowledgeGraphView apiBaseUrl={this.apiBaseUrl} />,
    container
  );
};
```

---

## 🎯 Expected Results

Nach der Implementierung wirst du haben:

1. **🕸️ Interactive Knowledge Graph**: 2D/3D visualization aller Messages, Conversations, Clusters
2. **🔍 Message Explorer**: Von jedem Message zu related content navigieren
3. **🧠 AI Connection Suggestions**: GPT-4 schlägt überraschende Verbindungen vor
4. **👥 Human-in-the-Loop**: Du kannst AI-Vorschläge akzeptieren, bearbeiten, ablehnen
5. **🔗 Non-linear Navigation**: Von Chat → Graph → Message Explorer → Cluster nahtlos
6. **⚡ Real-time Updates**: Neue Messages erscheinen automatisch im Graph

### User Journey Beispiel:

```
1. User tippt in Chat: "Ich träumte von fliegenden Autos"
2. AI klassifiziert → tags: ["dream", "transportation", "future"]
3. System schlägt Verbindungen vor:
   - Zu Message über "machine learning in transportation"
   - Zu Concept "collective unconscious and technology"
   - Zu Cluster über "future visions"
4. User akzeptiert 2 Verbindungen, editiert 1
5. Graph visualisiert neue Connections
6. User klickt auf verbundene Message → MessageExplorer öffnet
7. Entdeckt weitere related content → endlose exploration!
```

Das ist **exactly** deine Vision: AI-curated, human-controlled, exploratives Knowledge Management mit non-linearer Navigation! 🧠✨

Ready to start building? Welchen Teil möchtest du zuerst implementieren?
