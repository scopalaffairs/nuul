/**
 * Knowledge Graph KB Integration
 *
 * Enhances KnowledgeGraphExplorer with backend KB edge system integration:
 * - Fetches pre-computed edges from /api/kb endpoints
 * - Displays Layer 1 (cosine similarity) and Layer 2 (deep analysis) connections
 * - Shows connection types, relationship axes, and deep explanations
 */

/**
 * Extend KnowledgeGraphExplorer with KB integration
 */
export function enhanceWithKBIntegration(knowledgeGraphExplorer) {
  const explorer = knowledgeGraphExplorer;
  const originalProcessData = explorer.processKnowledgeData.bind(explorer);

  /**
   * Load KB edges from backend and integrate into graph
   */
  explorer.loadKBEdges = async function(messageIds) {
    console.log('🔗 Loading KB edges from backend...');

    const kbEdges = [];
    const kbNodeData = new Map(); // Store additional node data

    for (const messageId of messageIds.slice(0, 50)) { // Limit to 50 to avoid overwhelming
      try {
        const response = await fetch(
          `${this.apiBaseUrl}/api/kb/${messageId}/related?k=12&min_weight=0.1`,
          {
            method: 'GET',
            headers: { 'Content-Type': 'application/json' },
            signal: AbortSignal.timeout(10000)
          }
        );

        if (response.ok) {
          const data = await response.json();
          const relatedItems = data.related_items || [];

          relatedItems.forEach(item => {
            kbEdges.push({
              source: messageId,
              target: item.id,
              weight: item.weight,
              reasons: item.reasons || [],
              connection_type: item.connection_type,
              relationship_axis: item.relationship_axis,
              deep_explanation: item.deep_explanation,
              deep_analysis_weight: item.deep_analysis_weight,
              semantic_weight: item.semantic_weight
            });

            // Store target node data if available
            if (item.content) {
              kbNodeData.set(item.id, {
                id: item.id,
                content: item.content,
                created_at: item.created_at
              });
            }
          });
        }
      } catch (error) {
        console.warn(`⚠️ Failed to load KB edges for ${messageId}:`, error.message);
      }
    }

    console.log(`✅ Loaded ${kbEdges.length} KB edges from backend`);

    return { kbEdges, kbNodeData };
  };

  /**
   * Enhanced processKnowledgeData with KB integration
   */
  explorer.processKnowledgeData = async function(data) {
    // Call original processing FIRST
    originalProcessData.call(this, data);

    console.log(`🔗 KB Integration: Processing ${this.nodes.length} nodes`);

    // If no nodes were created, don't try to load KB edges
    if (this.nodes.length === 0) {
      console.warn('⚠️ No nodes to process for KB integration');
      return;
    }

    // Extract message IDs
    const messageIds = this.nodes
      .filter(node => node.type === 'message' && node.message_id)
      .map(node => node.message_id)
      .filter(id => {
        // Only include valid UUIDs
        return /^[a-f0-9-]{36}$/.test(id);
      });

    if (messageIds.length > 0) {
      console.log(`🔗 Fetching KB edges for ${messageIds.length} messages...`);

      try {
        const { kbEdges, kbNodeData } = await this.loadKBEdges(messageIds);

        // Add KB nodes that don't exist yet
        kbNodeData.forEach((nodeData, nodeId) => {
          const nodeExists = this.nodes.find(n =>
            n.id === `msg_${nodeId}` || n.id === nodeId
          );

          if (!nodeExists) {
            this.nodes.push({
              id: `msg_${nodeId}`,
              type: 'message',
              title: this.contentRenderer.extractTitle(nodeData.content),
              content: nodeData.content,
              tags: [],
              created_at: nodeData.created_at || new Date().toISOString(),
              connections: 0,
              x: Math.random() * this.width,
              y: Math.random() * this.height
            });
          }
        });

        // Add KB edges to links
        kbEdges.forEach(edge => {
          const sourceId = `msg_${edge.source}`;
          const targetId = `msg_${edge.target}`;

          // Check if edge already exists
          const existingLink = this.links.find(link =>
            (link.source.id === sourceId && link.target.id === targetId) ||
            (link.source.id === targetId && link.target.id === sourceId)
          );

          if (!existingLink) {
            const linkType = this.determineLinkType(edge);

            this.links.push({
              source: sourceId,
              target: targetId,
              type: linkType,
              strength: edge.weight,
              reason: edge.reasons.join(', ') || 'KB connection',
              // Layer 2 metadata
              connection_type: edge.connection_type,
              relationship_axis: edge.relationship_axis,
              deep_explanation: edge.deep_explanation,
              deep_analysis_weight: edge.deep_analysis_weight,
              semantic_weight: edge.semantic_weight,
              isKBEdge: true,
              isDeepConnection: edge.connection_type && edge.connection_type !== 'semantic'
            });
          }
        });

        console.log(`✅ Integrated ${kbEdges.length} KB edges into graph`);

        // Update connection counts
        this.updateNodeConnectionCounts();
        this.updateStats();

        // Re-render graph with new edges
        if (this.isVisible) {
          this.renderGraph();
        }

      } catch (error) {
        console.error('❌ Failed to load KB edges:', error);
      }
    }
  };

  /**
   * Determine link type from KB edge data
   */
  explorer.determineLinkType = function(edge) {
    if (edge.connection_type && edge.connection_type !== 'semantic') {
      return 'deep_connection'; // Layer 2
    } else if (edge.semantic_weight > 0.5) {
      return 'semantic'; // Layer 1 - high similarity
    } else {
      return 'conceptual'; // Layer 1 - moderate similarity
    }
  };

  /**
   * Enhanced renderGraph to show deep connections differently
   */
  const originalRenderGraph = explorer.renderGraph.bind(explorer);
  explorer.renderGraph = function() {
    // Call original render
    originalRenderGraph.call(this);

    // Add special styling for deep connections
    this.linkLayer.selectAll('.graph-link')
      .filter(d => d.isDeepConnection)
      .classed('deep-connection', true)
      .attr('stroke', '#8b5cf6') // Purple for deep connections
      .attr('stroke-width', d => 2 + d.strength * 3)
      .attr('stroke-dasharray', '5,3'); // Dashed line
  };

  /**
   * Enhanced updateInspector to show deep connection metadata
   */
  const originalUpdateInspector = explorer.updateInspector.bind(explorer);
  explorer.updateInspector = function(node) {
    // Call original inspector update
    originalUpdateInspector.call(this, node);

    // Get connections for this node
    const connections = this.getNodeConnections(node);
    const deepConnections = connections.filter(conn => conn.isDeepConnection);

    if (deepConnections.length > 0) {
      // Add deep connections section
      const nodeInfo = document.getElementById('nodeInfo');
      const deepConnectionsHTML = `
        <div class="deep-connections-section" style="margin-top: 1rem;">
          <h4 style="color: #8b5cf6; font-size: 0.9rem; margin-bottom: 0.5rem;">
            ✨ Deep Connections (Layer 2)
          </h4>
          <div class="deep-connections-list">
            ${deepConnections.slice(0, 3).map(conn => `
              <div class="deep-connection-card" style="
                background: rgba(139, 92, 246, 0.1);
                border-left: 3px solid #8b5cf6;
                padding: 0.75rem;
                margin-bottom: 0.5rem;
                border-radius: 4px;
              ">
                <div style="font-weight: 600; color: #e4e4e7; margin-bottom: 0.25rem;">
                  ${conn.title}
                </div>
                ${conn.connection_type ? `
                  <div style="
                    display: inline-block;
                    padding: 0.125rem 0.5rem;
                    background: rgba(139, 92, 246, 0.3);
                    border-radius: 4px;
                    font-size: 0.7rem;
                    color: #c4b5fd;
                    text-transform: capitalize;
                    margin-bottom: 0.5rem;
                  ">
                    ${conn.connection_type.replace(/_/g, ' ')}
                  </div>
                ` : ''}
                ${conn.relationship_axis && conn.relationship_axis.length === 2 ? `
                  <div style="
                    font-size: 0.75rem;
                    color: #a78bfa;
                    margin-bottom: 0.5rem;
                  ">
                    <span>${conn.relationship_axis[0]}</span>
                    <span style="margin: 0 0.25rem;">→</span>
                    <span>${conn.relationship_axis[1]}</span>
                  </div>
                ` : ''}
                ${conn.deep_explanation ? `
                  <div style="
                    font-size: 0.75rem;
                    color: #cbd5e1;
                    font-style: italic;
                    margin-top: 0.5rem;
                  ">
                    ${this.escapeHTML(conn.deep_explanation)}
                  </div>
                ` : ''}
              </div>
            `).join('')}
          </div>
        </div>
      `;

      nodeInfo.insertAdjacentHTML('beforeend', deepConnectionsHTML);
    }
  };

  /**
   * Enhanced getNodeConnections to include deep connection metadata
   */
  const originalGetNodeConnections = explorer.getNodeConnections.bind(explorer);
  explorer.getNodeConnections = function(node) {
    const connections = originalGetNodeConnections.call(this, node);

    // Enhance connections with deep analysis metadata
    return connections.map(conn => {
      const link = this.links.find(l =>
        (l.source.id === node.id && l.target.id === conn.nodeId) ||
        (l.target.id === node.id && l.source.id === conn.nodeId)
      );

      if (link) {
        return {
          ...conn,
          connection_type: link.connection_type,
          relationship_axis: link.relationship_axis,
          deep_explanation: link.deep_explanation,
          deep_analysis_weight: link.deep_analysis_weight,
          semantic_weight: link.semantic_weight,
          isKBEdge: link.isKBEdge,
          isDeepConnection: link.isDeepConnection
        };
      }

      return conn;
    });
  };

  /**
   * Utility: Escape HTML
   */
  explorer.escapeHTML = function(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  };

  console.log('✅ Knowledge Graph enhanced with KB integration');

  return explorer;
}

/**
 * Auto-enhance when knowledge graph is initialized
 */
if (typeof window !== 'undefined') {
  window.addEventListener('DOMContentLoaded', () => {
    // Wait for knowledge graph to be created
    setTimeout(() => {
      if (window.knowledgeGraphExplorer) {
        enhanceWithKBIntegration(window.knowledgeGraphExplorer);
        console.log('🔗 Knowledge Graph KB integration enabled');
      }
    }, 500);
  });
}

export default enhanceWithKBIntegration;
