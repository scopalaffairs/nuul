// Knowledge Graph View - AI-Enhanced Interactive Graph Visualization
import ForceGraph from 'force-graph';
import { AIConnectionService } from './ai-connection-service.js';

export class KnowledgeGraphView {
  constructor(apiBaseUrl = 'http://localhost:8000') {
    this.apiBaseUrl = apiBaseUrl;
    this.graph = null;
    this.graphData = { nodes: [], links: [] };
    this.selectedNode = null;
    this.aiSuggestions = [];
    this.container = null;
    this.isVisible = false;
    this.aiConnectionService = new AIConnectionService(apiBaseUrl);
    this.nodeFilters = {
      showMessages: true,
      showClusters: true,
      showConcepts: true,
      minConnections: 0
    };

    this.setupGraphStyles();
  }

  async show() {
    if (this.isVisible) return;
    
    this.createGraphContainer();
    await this.loadGraphData();
    this.initializeGraph();
    this.setupControls();
    this.isVisible = true;
  }

  createGraphContainer() {
    // Create full-screen overlay
    this.container = document.createElement('div');
    this.container.id = 'knowledgeGraphContainer';
    this.container.className = 'knowledge-graph-overlay';
    
    this.container.innerHTML = `
      <div class="graph-header">
        <div class="graph-title">
          <span class="graph-icon">🕸️</span>
          <h2>Knowledge Graph</h2>
          <span class="graph-subtitle">Erkunde dein Wissens-Universum</span>
        </div>
        <button class="graph-close-btn" id="closeGraphBtn">×</button>
      </div>
      
      <div class="graph-body">
        <div class="graph-controls">
          <div class="control-group">
            <label>
              <input type="checkbox" id="showMessages" checked>
              <span>💬 Messages</span>
            </label>
            <label>
              <input type="checkbox" id="showClusters" checked>
              <span>📊 Clusters</span>
            </label>
            <label>
              <input type="checkbox" id="showConcepts" checked>
              <span>🧠 Concepts</span>
            </label>
          </div>
          
          <div class="control-group">
            <label>Min Connections:</label>
            <input type="range" id="minConnections" min="0" max="5" value="0">
            <span id="connectionValue">0</span>
          </div>
          
          <button class="control-btn" id="suggestConnectionsBtn">
            🤖 AI Suggestions
          </button>
          
          <button class="control-btn secondary" id="resetLayoutBtn">
            🔄 Reset Layout
          </button>
        </div>
        
        <div class="graph-container" id="graphViz"></div>
        
        <div class="graph-sidebar" id="graphSidebar">
          <div class="sidebar-content">
            <h3>Node Details</h3>
            <div id="nodeDetails">
              <p>Click on a node to see details</p>
            </div>
            
            <div id="aiSuggestionsPanel" class="ai-suggestions-panel hidden">
              <h3>🤖 AI Connection Suggestions</h3>
              <div id="suggestionsList"></div>
            </div>
          </div>
        </div>
      </div>
    `;
    
    document.body.appendChild(this.container);
    
    // Setup event listeners
    document.getElementById('closeGraphBtn').onclick = () => this.hide();
    document.getElementById('showMessages').onchange = (e) => this.updateFilter('showMessages', e.target.checked);
    document.getElementById('showClusters').onchange = (e) => this.updateFilter('showClusters', e.target.checked);
    document.getElementById('showConcepts').onchange = (e) => this.updateFilter('showConcepts', e.target.checked);
    document.getElementById('minConnections').oninput = (e) => this.updateFilter('minConnections', parseInt(e.target.value));
    document.getElementById('suggestConnectionsBtn').onclick = () => this.generateAIConnections();
    document.getElementById('resetLayoutBtn').onclick = () => this.resetLayout();
  }

  async loadGraphData() {
    try {
      console.log('🔄 Loading knowledge graph data...');
      
      // Load messages, clusters, and conversations in parallel
      const [messagesResponse, clustersResponse, conversationsResponse] = await Promise.all([
        fetch(`${this.apiBaseUrl}/api/analytics/search?query=*&limit=100`),
        fetch(`${this.apiBaseUrl}/api/analytics/clusters`),
        fetch(`${this.apiBaseUrl}/api/conversations`)
      ]);

      const messagesData = messagesResponse.ok ? await messagesResponse.json() : { results: [] };
      const clustersData = clustersResponse.ok ? await clustersResponse.json() : { clusters: [] };
      const conversationsData = conversationsResponse.ok ? await conversationsResponse.json() : [];

      console.log(`📊 Loaded ${messagesData.results?.length || 0} messages, ${clustersData.clusters?.length || 0} clusters`);
      
      this.graphData = this.transformToGraphFormat(
        messagesData.results || [],
        clustersData.clusters || [],
        Array.isArray(conversationsData) ? conversationsData : []
      );
      
      console.log(`🕸️ Graph created with ${this.graphData.nodes.length} nodes and ${this.graphData.links.length} links`);
      
    } catch (error) {
      console.error('Failed to load graph data:', error);
      this.graphData = { nodes: [], links: [] };
    }
  }

  transformToGraphFormat(messages, clusters, conversations) {
    const nodes = [];
    const links = [];
    const nodeMap = new Map(); // To avoid duplicates

    // Create message nodes
    messages.forEach((msg, index) => {
      const nodeId = `msg_${index}`;
      const node = {
        id: nodeId,
        type: 'message',
        label: this.truncateText(msg.content, 40),
        content: msg.content,
        tags: msg.tags || [],
        size: Math.log(msg.content.length + 10) * 2,
        color: this.getColorByType('message'),
        connections: 0,
        rank: msg.rank || index
      };
      
      nodes.push(node);
      nodeMap.set(nodeId, node);
    });

    // Create cluster nodes
    clusters.forEach((cluster) => {
      const nodeId = `cluster_${cluster.cluster_id}`;
      const node = {
        id: nodeId,
        type: 'cluster',
        label: `Cluster ${cluster.cluster_id}`,
        tags: cluster.tags || [],
        size: (cluster.tag_count || 1) * 3,
        color: this.getColorByType('cluster'),
        connections: 0,
        tagCount: cluster.tag_count
      };
      
      nodes.push(node);
      nodeMap.set(nodeId, node);
    });

    // Create semantic similarity links between messages
    this.createSemanticLinks(messages, links, nodeMap);
    
    // Create cluster membership links
    this.createClusterLinks(messages, clusters, links, nodeMap);
    
    // Create tag-based connections
    this.createTagBasedLinks(nodes, links);

    // Update connection counts
    links.forEach(link => {
      const sourceNode = nodeMap.get(link.source);
      const targetNode = nodeMap.get(link.target);
      if (sourceNode) sourceNode.connections++;
      if (targetNode) targetNode.connections++;
    });

    return { nodes, links };
  }

  createSemanticLinks(messages, links, nodeMap) {
    // Create links based on tag similarity
    messages.forEach((msg1, i) => {
      messages.slice(i + 1, i + 10).forEach((msg2, j) => { // Limit comparisons for performance
        const similarity = this.calculateTagSimilarity(msg1.tags || [], msg2.tags || []);
        if (similarity > 0.2) { // Threshold for creating a link
          links.push({
            source: `msg_${i}`,
            target: `msg_${i + j + 1}`,
            strength: similarity,
            type: 'semantic',
            color: 'rgba(59, 130, 246, 0.4)'
          });
        }
      });
    });
  }

  createClusterLinks(messages, clusters, links, nodeMap) {
    // This would require cluster membership data from the API
    // For now, create conceptual links based on shared tags
    clusters.forEach((cluster) => {
      const clusterTags = cluster.tags || [];
      messages.forEach((msg, msgIndex) => {
        const msgTags = msg.tags || [];
        const similarity = this.calculateTagSimilarity(clusterTags, msgTags);
        if (similarity > 0.3) {
          links.push({
            source: `cluster_${cluster.cluster_id}`,
            target: `msg_${msgIndex}`,
            strength: similarity,
            type: 'cluster_member',
            color: 'rgba(139, 92, 246, 0.3)'
          });
        }
      });
    });
  }

  createTagBasedLinks(nodes, links) {
    // Create links between nodes with similar tags
    const messageNodes = nodes.filter(n => n.type === 'message');
    messageNodes.forEach((node1, i) => {
      messageNodes.slice(i + 1, i + 5).forEach((node2) => { // Limit for performance
        const similarity = this.calculateTagSimilarity(node1.tags, node2.tags);
        if (similarity > 0.4) {
          links.push({
            source: node1.id,
            target: node2.id,
            strength: similarity,
            type: 'tag_similarity',
            color: 'rgba(6, 182, 212, 0.3)'
          });
        }
      });
    });
  }

  calculateTagSimilarity(tags1, tags2) {
    if (!tags1 || !tags2 || tags1.length === 0 || tags2.length === 0) return 0;
    
    const set1 = new Set(tags1.map(tag => tag.toLowerCase()));
    const set2 = new Set(tags2.map(tag => tag.toLowerCase()));
    
    const intersection = [...set1].filter(tag => set2.has(tag));
    const union = new Set([...set1, ...set2]);
    
    return union.size > 0 ? intersection.length / union.size : 0;
  }

  initializeGraph() {
    const graphElement = document.getElementById('graphViz');
    
    this.graph = ForceGraph()(graphElement)
      .graphData(this.getFilteredData())
      .nodeId('id')
      .nodeLabel('label')
      .nodeColor('color')
      .nodeVal('size')
      .linkColor('color')
      .linkWidth(link => Math.sqrt(link.strength * 5))
      .linkDirectionalParticles(1)
      .linkDirectionalParticleSpeed(0.002)
      .backgroundColor('#0a0b0d')
      .onNodeClick(node => this.handleNodeClick(node))
      .onNodeHover(node => this.handleNodeHover(node))
      .nodeCanvasObject((node, ctx, globalScale) => {
        // Custom node rendering with labels
        const label = node.label;
        const fontSize = 12/globalScale;
        ctx.font = `${fontSize}px Sans-Serif`;
        
        // Draw node
        ctx.fillStyle = node.color;
        ctx.beginPath();
        ctx.arc(node.x, node.y, Math.sqrt(node.size), 0, 2 * Math.PI, false);
        ctx.fill();
        
        // Draw label
        if (globalScale > 2) { // Only show labels when zoomed in
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillStyle = '#ffffff';
          ctx.fillText(label, node.x, node.y + Math.sqrt(node.size) + fontSize);
        }
      })
      .d3Force('link').distance(50)
      .d3Force('charge').strength(-300);

    // Zoom to fit
    this.graph.zoomToFit(1000);
  }

  getFilteredData() {
    const filteredNodes = this.graphData.nodes.filter(node => {
      if (!this.nodeFilters.showMessages && node.type === 'message') return false;
      if (!this.nodeFilters.showClusters && node.type === 'cluster') return false;
      if (!this.nodeFilters.showConcepts && node.type === 'concept') return false;
      if (node.connections < this.nodeFilters.minConnections) return false;
      return true;
    });

    const filteredNodeIds = new Set(filteredNodes.map(n => n.id));
    const filteredLinks = this.graphData.links.filter(link => 
      filteredNodeIds.has(link.source) && filteredNodeIds.has(link.target)
    );

    return { nodes: filteredNodes, links: filteredLinks };
  }

  updateFilter(filterName, value) {
    this.nodeFilters[filterName] = value;
    
    if (filterName === 'minConnections') {
      document.getElementById('connectionValue').textContent = value;
    }
    
    if (this.graph) {
      this.graph.graphData(this.getFilteredData());
    }
  }

  handleNodeClick(node) {
    this.selectedNode = node;
    this.showNodeDetails(node);
    
    // Center on clicked node
    this.graph.centerAt(node.x, node.y, 1000);
    this.graph.zoom(3, 1000);
  }

  handleNodeHover(node) {
    // Highlight connected nodes
    if (node) {
      this.highlightConnectedNodes(node);
    }
  }

  showNodeDetails(node) {
    const detailsElement = document.getElementById('nodeDetails');
    
    let html = `
      <div class="node-detail-card">
        <div class="node-header">
          <span class="node-type-icon">${this.getNodeIcon(node.type)}</span>
          <h4>${node.label}</h4>
        </div>
        
        <div class="node-stats">
          <span class="stat">Type: ${node.type}</span>
          <span class="stat">Connections: ${node.connections}</span>
          <span class="stat">Size: ${Math.round(node.size)}</span>
        </div>
    `;
    
    if (node.content) {
      html += `
        <div class="node-content">
          <h5>Content:</h5>
          <p>${this.truncateText(node.content, 200)}</p>
        </div>
      `;
    }
    
    if (node.tags && node.tags.length > 0) {
      html += `
        <div class="node-tags">
          <h5>Tags:</h5>
          <div class="tag-list">
            ${node.tags.map(tag => `<span class="tag">${tag}</span>`).join('')}
          </div>
        </div>
      `;
    }
    
    html += `
        <div class="node-actions">
          <button class="action-btn" onclick="knowledgeGraphView.exploreNode('${node.id}')">
            🔍 Explore
          </button>
          <button class="action-btn" onclick="knowledgeGraphView.findSimilar('${node.id}')">
            🔗 Find Similar
          </button>
        </div>
      </div>
    `;
    
    detailsElement.innerHTML = html;
  }

  async generateAIConnections() {
    if (!this.selectedNode) {
      alert('Please select a node first!');
      return;
    }
    
    try {
      console.log('🤖 Generating AI connection suggestions...');
      
      // Use the AI Connection Service
      const suggestions = await this.aiConnectionService.suggestConnections(
        this.selectedNode.id, 
        this.selectedNode.type, 
        this.selectedNode.content
      );
      
      this.aiSuggestions = suggestions;
      this.showAISuggestions(suggestions);
      
    } catch (error) {
      console.error('Failed to generate AI connections:', error);
      alert('Failed to generate AI connection suggestions. Please try again.');
    }
  }

  async mockAIConnectionSuggestions(node) {
    // Mock AI suggestions - in real implementation, this would call your AI API
    return [
      {
        id: 'conn_1',
        from: node.id,
        to: 'msg_5',
        type: 'conceptual',
        confidence: 0.85,
        explanation: 'Both concepts relate to knowledge organization and semantic relationships',
        reasoning: 'AI detected conceptual similarity between these knowledge domains'
      },
      {
        id: 'conn_2',
        from: node.id,
        to: 'cluster_2',
        type: 'thematic',
        confidence: 0.72,
        explanation: 'Shared themes around information processing and analysis',
        reasoning: 'Pattern recognition suggests these belong to the same knowledge cluster'
      }
    ];
  }

  showAISuggestions(suggestions) {
    const panel = document.getElementById('aiSuggestionsPanel');
    const list = document.getElementById('suggestionsList');
    
    let html = '';
    suggestions.forEach(suggestion => {
      html += `
        <div class="ai-suggestion-item" data-suggestion-id="${suggestion.id}">
          <div class="suggestion-header">
            <span class="suggestion-type">${suggestion.type}</span>
            <span class="suggestion-confidence">${Math.round(suggestion.confidence * 100)}%</span>
          </div>
          
          <p class="suggestion-explanation">${suggestion.explanation}</p>
          <small class="suggestion-reasoning">${suggestion.reasoning}</small>
          
          <div class="suggestion-actions">
            <button class="accept-btn" onclick="knowledgeGraphView.acceptSuggestion('${suggestion.id}')">
              ✅ Accept
            </button>
            <button class="edit-btn" onclick="knowledgeGraphView.editSuggestion('${suggestion.id}')">
              ✏️ Edit
            </button>
            <button class="reject-btn" onclick="knowledgeGraphView.rejectSuggestion('${suggestion.id}')">
              ❌ Reject
            </button>
          </div>
        </div>
      `;
    });
    
    list.innerHTML = html;
    panel.classList.remove('hidden');
  }

  async acceptSuggestion(suggestionId) {
    try {
      const suggestion = this.aiSuggestions.find(s => s.id === suggestionId);
      if (!suggestion) return;

      console.log(`✅ Accepting suggestion: ${suggestionId}`);
      
      const result = await this.aiConnectionService.acceptSuggestion(suggestion);
      
      if (result.success) {
        // Add the connection to the graph
        this.addConnectionToGraph(suggestion);
        
        // Remove from suggestions list
        this.removeFromSuggestionsList(suggestionId);
        
        alert('Connection accepted and added to the graph!');
      }
    } catch (error) {
      console.error('Failed to accept suggestion:', error);
      alert('Failed to accept suggestion. Please try again.');
    }
  }

  async editSuggestion(suggestionId) {
    try {
      const suggestion = this.aiSuggestions.find(s => s.id === suggestionId);
      if (!suggestion) return;

      console.log(`✏️ Editing suggestion: ${suggestionId}`);
      
      // Show edit modal
      this.showEditConnectionModal(suggestion);
      
    } catch (error) {
      console.error('Failed to edit suggestion:', error);
      alert('Failed to edit suggestion. Please try again.');
    }
  }

  async rejectSuggestion(suggestionId) {
    try {
      console.log(`❌ Rejecting suggestion: ${suggestionId}`);
      
      const result = await this.aiConnectionService.rejectSuggestion(suggestionId, 'User rejected via UI');
      
      if (result.success) {
        // Remove from suggestions list
        this.removeFromSuggestionsList(suggestionId);
        
        console.log('✅ Suggestion rejected successfully');
      }
    } catch (error) {
      console.error('Failed to reject suggestion:', error);
      alert('Failed to reject suggestion. Please try again.');
    }
  }

  addConnectionToGraph(suggestion) {
    // Add the new link to the graph data
    const newLink = {
      source: suggestion.from,
      target: suggestion.to,
      strength: suggestion.connectionStrength,
      type: suggestion.type,
      color: this.getConnectionColor(suggestion.type),
      aiGenerated: true
    };

    this.graphData.links.push(newLink);
    
    // Update the graph visualization
    if (this.graph) {
      this.graph.graphData(this.getFilteredData());
    }

    console.log(`🔗 Added AI-suggested connection to graph: ${suggestion.from} → ${suggestion.to}`);
  }

  removeFromSuggestionsList(suggestionId) {
    // Remove from local suggestions
    this.aiSuggestions = this.aiSuggestions.filter(s => s.id !== suggestionId);
    
    // Update the UI
    const suggestionElement = document.querySelector(`[data-suggestion-id="${suggestionId}"]`);
    if (suggestionElement) {
      suggestionElement.remove();
    }
  }

  getConnectionColor(connectionType) {
    const colors = {
      conceptual: 'rgba(139, 92, 246, 0.6)',
      cross_domain: 'rgba(16, 185, 129, 0.6)', 
      metaphorical: 'rgba(245, 158, 11, 0.6)',
      temporal: 'rgba(239, 68, 68, 0.6)',
      semantic: 'rgba(59, 130, 246, 0.6)',
      thematic: 'rgba(6, 182, 212, 0.6)'
    };
    return colors[connectionType] || 'rgba(100, 116, 139, 0.4)';
  }

  showEditConnectionModal(suggestion) {
    // Create edit modal
    const modal = document.createElement('div');
    modal.className = 'edit-connection-modal';
    modal.innerHTML = `
      <div class="modal-content">
        <div class="modal-header">
          <h3>Edit Connection</h3>
          <button class="modal-close">×</button>
        </div>
        
        <div class="modal-body">
          <div class="form-group">
            <label>Connection Type:</label>
            <select id="editConnectionType" value="${suggestion.type}">
              <option value="conceptual">Conceptual</option>
              <option value="cross_domain">Cross Domain</option>
              <option value="metaphorical">Metaphorical</option>
              <option value="temporal">Temporal</option>
              <option value="semantic">Semantic</option>
              <option value="thematic">Thematic</option>
            </select>
          </div>
          
          <div class="form-group">
            <label>Strength (0-1):</label>
            <input type="range" id="editConnectionStrength" 
                   min="0" max="1" step="0.1" value="${suggestion.connectionStrength}">
            <span id="strengthValue">${suggestion.connectionStrength}</span>
          </div>
          
          <div class="form-group">
            <label>Explanation:</label>
            <textarea id="editExplanation" rows="3">${suggestion.explanation}</textarea>
          </div>
          
          <div class="form-group">
            <label>
              <input type="checkbox" id="editBidirectional" ${suggestion.bidirectional ? 'checked' : ''}>
              Bidirectional Connection
            </label>
          </div>
        </div>
        
        <div class="modal-footer">
          <button class="save-btn" onclick="knowledgeGraphView.saveEditedConnection('${suggestion.id}')">Save Changes</button>
          <button class="cancel-btn" onclick="knowledgeGraphView.closeEditModal()">Cancel</button>
        </div>
      </div>
    `;

    document.body.appendChild(modal);
    
    // Update strength display
    document.getElementById('editConnectionStrength').oninput = (e) => {
      document.getElementById('strengthValue').textContent = e.target.value;
    };

    // Close modal events
    modal.querySelector('.modal-close').onclick = () => this.closeEditModal();
    modal.querySelector('.cancel-btn').onclick = () => this.closeEditModal();
  }

  async saveEditedConnection(suggestionId) {
    try {
      const modifications = {
        type: document.getElementById('editConnectionType').value,
        connectionStrength: parseFloat(document.getElementById('editConnectionStrength').value),
        explanation: document.getElementById('editExplanation').value,
        bidirectional: document.getElementById('editBidirectional').checked
      };

      const result = await this.aiConnectionService.editSuggestion(suggestionId, modifications);
      
      if (result.success) {
        // Update the suggestion in memory
        const suggestion = this.aiSuggestions.find(s => s.id === suggestionId);
        if (suggestion) {
          Object.assign(suggestion, modifications);
          
          // Refresh the suggestions display
          this.showAISuggestions(this.aiSuggestions);
        }
        
        this.closeEditModal();
        alert('Connection edited successfully!');
      }
    } catch (error) {
      console.error('Failed to save edited connection:', error);
      alert('Failed to save changes. Please try again.');
    }
  }

  closeEditModal() {
    const modal = document.querySelector('.edit-connection-modal');
    if (modal) {
      document.body.removeChild(modal);
    }
  }

  exploreNode(nodeId) {
    console.log(`🔍 Exploring node: ${nodeId}`);
    // Navigate to message explorer or detailed view
  }

  findSimilar(nodeId) {
    console.log(`🔗 Finding similar nodes to: ${nodeId}`);
    // Highlight similar nodes in the graph
  }

  resetLayout() {
    if (this.graph) {
      this.graph.zoomToFit(1000);
    }
  }

  hide() {
    if (this.container) {
      document.body.removeChild(this.container);
      this.container = null;
      this.isVisible = false;
    }
  }

  // Utility methods
  truncateText(text, maxLength) {
    if (!text) return '';
    return text.length > maxLength ? text.substring(0, maxLength) + '...' : text;
  }

  getColorByType(type) {
    const colors = {
      message: '#3b82f6',     // Blue
      cluster: '#8b5cf6',     // Purple
      concept: '#06b6d4',     // Cyan
      conversation: '#10b981'  // Green
    };
    return colors[type] || '#64748b';
  }

  getNodeIcon(type) {
    const icons = {
      message: '💬',
      cluster: '📊',
      concept: '🧠',
      conversation: '💭'
    };
    return icons[type] || '⚫';
  }

  highlightConnectedNodes(node) {
    // Implement node highlighting logic
    // This would highlight connected nodes and links
  }

  setupGraphStyles() {
    const style = document.createElement('style');
    style.textContent = `
      .knowledge-graph-overlay {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: linear-gradient(135deg, #0a0b0d 0%, #1a1d21 50%, #2a2f35 100%);
        z-index: 10000;
        display: flex;
        flex-direction: column;
        color: #f8fafc;
      }

      .graph-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 1rem 2rem;
        background: linear-gradient(135deg, #3b82f6, #8b5cf6);
        border-bottom: 1px solid rgba(255, 255, 255, 0.1);
      }

      .graph-title {
        display: flex;
        align-items: center;
        gap: 1rem;
      }

      .graph-title h2 {
        margin: 0;
        font-size: 1.5rem;
        font-weight: 600;
      }

      .graph-subtitle {
        color: rgba(255, 255, 255, 0.8);
        font-size: 0.9rem;
      }

      .graph-close-btn {
        background: rgba(255, 255, 255, 0.2);
        border: none;
        color: white;
        font-size: 2rem;
        cursor: pointer;
        padding: 0.5rem;
        border-radius: 8px;
        transition: all 0.2s ease;
      }

      .graph-close-btn:hover {
        background: rgba(255, 255, 255, 0.3);
      }

      .graph-body {
        flex: 1;
        display: flex;
        height: calc(100vh - 80px);
      }

      .graph-controls {
        width: 250px;
        padding: 1rem;
        background: rgba(255, 255, 255, 0.05);
        border-right: 1px solid rgba(255, 255, 255, 0.1);
        backdrop-filter: blur(20px);
        display: flex;
        flex-direction: column;
        gap: 1rem;
        overflow-y: auto;
      }

      .control-group {
        background: rgba(255, 255, 255, 0.05);
        padding: 1rem;
        border-radius: 12px;
        border: 1px solid rgba(255, 255, 255, 0.1);
      }

      .control-group label {
        display: flex;
        align-items: center;
        gap: 0.5rem;
        margin-bottom: 0.5rem;
        cursor: pointer;
        font-size: 0.9rem;
      }

      .control-group input[type="checkbox"] {
        accent-color: #3b82f6;
      }

      .control-group input[type="range"] {
        width: 100%;
        accent-color: #3b82f6;
      }

      .control-btn {
        background: linear-gradient(135deg, #3b82f6, #8b5cf6);
        border: none;
        color: white;
        padding: 0.75rem 1rem;
        border-radius: 12px;
        cursor: pointer;
        font-size: 0.9rem;
        font-weight: 500;
        transition: all 0.2s ease;
      }

      .control-btn:hover {
        transform: translateY(-1px);
        box-shadow: 0 4px 12px rgba(59, 130, 246, 0.3);
      }

      .control-btn.secondary {
        background: rgba(255, 255, 255, 0.1);
      }

      .graph-container {
        flex: 1;
        position: relative;
      }

      .graph-sidebar {
        width: 350px;
        background: rgba(255, 255, 255, 0.05);
        border-left: 1px solid rgba(255, 255, 255, 0.1);
        backdrop-filter: blur(20px);
        overflow-y: auto;
      }

      .sidebar-content {
        padding: 1rem;
      }

      .node-detail-card {
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 12px;
        padding: 1rem;
        margin-bottom: 1rem;
      }

      .node-header {
        display: flex;
        align-items: center;
        gap: 0.5rem;
        margin-bottom: 1rem;
      }

      .node-header h4 {
        margin: 0;
        font-size: 1.1rem;
      }

      .node-stats {
        display: flex;
        flex-direction: column;
        gap: 0.25rem;
        margin-bottom: 1rem;
      }

      .stat {
        font-size: 0.85rem;
        color: #cbd5e1;
      }

      .node-content, .node-tags {
        margin-bottom: 1rem;
      }

      .node-content h5, .node-tags h5 {
        margin: 0 0 0.5rem 0;
        font-size: 0.9rem;
        color: #f8fafc;
      }

      .tag-list {
        display: flex;
        flex-wrap: wrap;
        gap: 0.25rem;
      }

      .tag {
        background: #3b82f6;
        color: white;
        padding: 2px 8px;
        border-radius: 16px;
        font-size: 0.75rem;
      }

      .node-actions {
        display: flex;
        gap: 0.5rem;
      }

      .action-btn {
        background: rgba(255, 255, 255, 0.1);
        border: 1px solid rgba(255, 255, 255, 0.2);
        color: #cbd5e1;
        padding: 0.5rem;
        border-radius: 8px;
        cursor: pointer;
        font-size: 0.8rem;
        transition: all 0.2s ease;
      }

      .action-btn:hover {
        background: rgba(255, 255, 255, 0.2);
        color: #f8fafc;
      }

      .ai-suggestions-panel {
        margin-top: 2rem;
        border-top: 1px solid rgba(255, 255, 255, 0.1);
        padding-top: 1rem;
      }

      .ai-suggestions-panel.hidden {
        display: none;
      }

      .ai-suggestion-item {
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 12px;
        padding: 1rem;
        margin-bottom: 1rem;
      }

      .suggestion-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 0.5rem;
      }

      .suggestion-type {
        background: #8b5cf6;
        color: white;
        padding: 2px 8px;
        border-radius: 16px;
        font-size: 0.75rem;
        font-weight: 500;
      }

      .suggestion-confidence {
        color: #10b981;
        font-weight: 600;
        font-size: 0.9rem;
      }

      .suggestion-explanation {
        margin: 0.5rem 0;
        color: #cbd5e1;
        font-size: 0.9rem;
        line-height: 1.4;
      }

      .suggestion-reasoning {
        color: #64748b;
        font-size: 0.8rem;
        display: block;
        margin-bottom: 1rem;
      }

      .suggestion-actions {
        display: flex;
        gap: 0.5rem;
      }

      .accept-btn, .edit-btn, .reject-btn {
        padding: 0.4rem 0.8rem;
        border: none;
        border-radius: 8px;
        cursor: pointer;
        font-size: 0.8rem;
        font-weight: 500;
        transition: all 0.2s ease;
      }

      .accept-btn {
        background: #10b981;
        color: white;
      }

      .edit-btn {
        background: #f59e0b;
        color: white;
      }

      .reject-btn {
        background: #ef4444;
        color: white;
      }

      .accept-btn:hover, .edit-btn:hover, .reject-btn:hover {
        transform: translateY(-1px);
        opacity: 0.9;
      }

      @media (max-width: 1024px) {
        .graph-controls {
          width: 200px;
        }
        
        .graph-sidebar {
          width: 300px;
        }
      }

      @media (max-width: 768px) {
        .graph-body {
          flex-direction: column;
        }
        
        .graph-controls {
          width: 100%;
          height: 150px;
        }
        
        .graph-sidebar {
          width: 100%;
          height: 200px;
        }
        
        .graph-container {
          height: calc(100vh - 430px);
        }
      }

      .edit-connection-modal {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: rgba(0, 0, 0, 0.8);
        display: flex;
        justify-content: center;
        align-items: center;
        z-index: 20000;
      }

      .edit-connection-modal .modal-content {
        background: linear-gradient(135deg, #1a1d21, #2a2f35);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 16px;
        width: 500px;
        max-width: 90vw;
        max-height: 90vh;
        overflow-y: auto;
        color: #f8fafc;
      }

      .edit-connection-modal .modal-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 1.5rem;
        background: linear-gradient(135deg, #3b82f6, #8b5cf6);
        border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 16px 16px 0 0;
      }

      .edit-connection-modal .modal-header h3 {
        margin: 0;
        font-size: 1.2rem;
        font-weight: 600;
      }

      .edit-connection-modal .modal-close {
        background: none;
        border: none;
        color: white;
        font-size: 1.5rem;
        cursor: pointer;
        padding: 0.25rem;
        border-radius: 4px;
      }

      .edit-connection-modal .modal-close:hover {
        background: rgba(255, 255, 255, 0.2);
      }

      .edit-connection-modal .modal-body {
        padding: 1.5rem;
      }

      .edit-connection-modal .form-group {
        margin-bottom: 1rem;
      }

      .edit-connection-modal .form-group label {
        display: block;
        margin-bottom: 0.5rem;
        font-size: 0.9rem;
        font-weight: 500;
        color: #cbd5e1;
      }

      .edit-connection-modal select, 
      .edit-connection-modal input[type="range"], 
      .edit-connection-modal textarea {
        width: 100%;
        background: rgba(255, 255, 255, 0.1);
        border: 1px solid rgba(255, 255, 255, 0.2);
        border-radius: 8px;
        padding: 0.5rem;
        color: #f8fafc;
        font-size: 0.9rem;
      }

      .edit-connection-modal input[type="range"] {
        accent-color: #3b82f6;
      }

      .edit-connection-modal textarea {
        resize: vertical;
        min-height: 80px;
        font-family: inherit;
      }

      .edit-connection-modal .modal-footer {
        display: flex;
        gap: 1rem;
        padding: 1.5rem;
        border-top: 1px solid rgba(255, 255, 255, 0.1);
        justify-content: flex-end;
      }

      .edit-connection-modal .save-btn, 
      .edit-connection-modal .cancel-btn {
        padding: 0.75rem 1.5rem;
        border: none;
        border-radius: 8px;
        cursor: pointer;
        font-size: 0.9rem;
        font-weight: 500;
        transition: all 0.2s ease;
      }

      .edit-connection-modal .save-btn {
        background: linear-gradient(135deg, #10b981, #059669);
        color: white;
      }

      .edit-connection-modal .save-btn:hover {
        transform: translateY(-1px);
        box-shadow: 0 4px 12px rgba(16, 185, 129, 0.3);
      }

      .edit-connection-modal .cancel-btn {
        background: rgba(255, 255, 255, 0.1);
        color: #cbd5e1;
        border: 1px solid rgba(255, 255, 255, 0.2);
      }

      .edit-connection-modal .cancel-btn:hover {
        background: rgba(255, 255, 255, 0.2);
        color: #f8fafc;
      }
    `;
    
    document.head.appendChild(style);
  }
}

// Global instance for easy access
window.knowledgeGraphView = null;

export default KnowledgeGraphView;