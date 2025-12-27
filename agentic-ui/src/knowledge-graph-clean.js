/**
 * Knowledge Graph Explorer - Clean, Production-Ready Version
 *
 * Layout:
 * - Full-width graph canvas on the right
 * - Inspector panel on the left (when node selected)
 * - Clean Kn🦉EdgeGraph branding
 * - No clutter, only working features
 */

import * as d3 from "d3";
import markdownRenderer from "./utils/markdownRenderer.js";

export class KnowledgeGraphClean {
  constructor(apiBaseUrl = "http://localhost:8000") {
    this.apiBaseUrl = apiBaseUrl;
    this.isVisible = false;
    this.nodes = [];
    this.links = [];
    this.simulation = null;
    this.svg = null;
    this.selectedNode = null;

    // Graph dimensions - full width
    this.width = window.innerWidth - 50;
    this.height = window.innerHeight - 100;
    this.nodeRadius = 25;

    this.init();
  }

  init() {
    this.createHTML();
    this.setupEventListeners();
  }

  createHTML() {
    const html = `
      <div id="knowledgeGraphClean" class="knowledge-graph-clean hidden">
        <!-- Full-width Header -->
        <div class="kg-header">
          <div class="kg-brand">
            <button id="kgBackBtn" class="kg-back-btn">←</button>
            <h1 class="kg-title">
              <span class="kg-title-text">Kn</span><span class="kg-owl">🦉</span><span class="kg-title-text">EdgeGraph</span>
            </h1>
            <div class="kg-stats">
              <span id="kgNodeCount">0 nodes</span>
              <span id="kgLinkCount">0 connections</span>
            </div>
          </div>

          <div class="kg-controls">
            <input type="text" id="kgSearch" class="kg-search" placeholder="Suche im Graph..." />
            <button id="kgZoomIn" class="kg-btn" title="Zoom In">🔍+</button>
            <button id="kgZoomOut" class="kg-btn" title="Zoom Out">🔍−</button>
            <button id="kgCenter" class="kg-btn" title="Zentrieren">🎯</button>
          </div>
        </div>

        <!-- Main Layout: Inspector Left + Graph Right -->
        <div class="kg-main">
          <!-- Left Inspector (slides in when node selected) -->
          <div id="kgInspector" class="kg-inspector hidden">
            <div class="kg-inspector-header">
              <h3>🔍 Details</h3>
              <button id="kgCloseInspector" class="kg-close">×</button>
            </div>
            <div id="kgInspectorContent" class="kg-inspector-content">
              <p class="kg-inspector-empty">Wähle einen Node aus, um Details zu sehen</p>
            </div>
          </div>

          <!-- Right Graph Canvas (full width) -->
          <div class="kg-canvas-container">
            <svg id="kgSVG" class="kg-svg"></svg>

            <!-- Loading Overlay -->
            <div id="kgLoading" class="kg-loading hidden">
              <div class="kg-spinner"></div>
              <p>Lade Knowledge Graph...</p>
            </div>

            <!-- Empty State -->
            <div id="kgEmpty" class="kg-empty hidden">
              <div class="kg-empty-icon">🕸️</div>
              <h3>Keine Daten verfügbar</h3>
              <p>Beginne eine Konversation, um deinen Knowledge Graph aufzubauen.</p>
            </div>
          </div>
        </div>
      </div>
    `;

    // Inject HTML
    document.body.insertAdjacentHTML('beforeend', html);

    // Inject CSS
    const style = document.createElement('style');
    style.textContent = `
      .knowledge-graph-clean {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: var(--primary-dark, #0a0b0d);
        z-index: 9999;
        display: flex;
        flex-direction: column;
        overflow: hidden;
      }

      .knowledge-graph-clean.hidden {
        display: none;
      }

      /* Header */
      .kg-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 1rem 1.5rem;
        background: var(--primary-medium, #1a1d21);
        border-bottom: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.1));
        box-shadow: 0 2px 10px rgba(0, 0, 0, 0.3);
      }

      .kg-brand {
        display: flex;
        align-items: center;
        gap: 1rem;
      }

      .kg-back-btn {
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.1);
        color: var(--text-primary, #f8fafc);
        padding: 0.5rem 1rem;
        border-radius: 8px;
        cursor: pointer;
        font-size: 1.2rem;
        transition: all 0.2s ease;
      }

      .kg-back-btn:hover {
        background: rgba(255, 255, 255, 0.1);
        transform: translateX(-2px);
      }

      .kg-title {
        margin: 0;
        font-size: 1.5rem;
        font-weight: 700;
        display: flex;
        align-items: center;
        gap: 0.25rem;
      }

      .kg-title-text {
        background: linear-gradient(135deg, #3b82f6, #8b5cf6);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
        background-clip: text;
      }

      .kg-owl {
        font-size: 1.5rem;
        filter: hue-rotate(260deg) saturate(1.5);
      }

      .kg-stats {
        display: flex;
        gap: 1rem;
        font-size: 0.85rem;
        color: var(--text-secondary, #cbd5e1);
      }

      .kg-stats span {
        padding: 0.25rem 0.75rem;
        background: rgba(255, 255, 255, 0.05);
        border-radius: 6px;
      }

      .kg-controls {
        display: flex;
        align-items: center;
        gap: 0.75rem;
      }

      .kg-search {
        width: 300px;
        padding: 0.5rem 1rem;
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 8px;
        color: var(--text-primary, #f8fafc);
        font-size: 0.9rem;
      }

      .kg-search:focus {
        outline: none;
        border-color: var(--accent-blue, #3b82f6);
        background: rgba(255, 255, 255, 0.08);
      }

      .kg-btn {
        padding: 0.5rem 0.75rem;
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 8px;
        color: var(--text-primary, #f8fafc);
        cursor: pointer;
        font-size: 1rem;
        transition: all 0.2s ease;
      }

      .kg-btn:hover {
        background: rgba(255, 255, 255, 0.1);
        border-color: var(--accent-blue, #3b82f6);
      }

      .kg-close {
        background: none;
        border: none;
        color: var(--text-secondary, #cbd5e1);
        cursor: pointer;
        font-size: 1.5rem;
        padding: 0.25rem;
        line-height: 1;
      }

      .kg-close:hover {
        color: var(--text-primary, #f8fafc);
      }

      /* Main Layout */
      .kg-main {
        flex: 1;
        display: flex;
        overflow: hidden;
        position: relative;
      }

      /* Left Inspector */
      .kg-inspector {
        width: 400px;
        background: var(--primary-medium, #1a1d21);
        border-right: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.1));
        display: flex;
        flex-direction: column;
        transition: transform 0.3s ease;
      }

      .kg-inspector.hidden {
        transform: translateX(-100%);
      }

      .kg-inspector-header {
        padding: 1rem;
        border-bottom: 1px solid var(--border-subtle, rgba(255, 255, 255, 0.1));
        display: flex;
        align-items: center;
        justify-content: space-between;
      }

      .kg-inspector-header h3 {
        margin: 0;
        color: var(--text-primary, #f8fafc);
        font-size: 1rem;
      }

      .kg-inspector-content {
        flex: 1;
        padding: 1rem;
        overflow-y: auto;
        color: var(--text-secondary, #cbd5e1);
      }

      .kg-inspector-empty {
        text-align: center;
        color: var(--text-muted, #64748b);
        padding: 2rem 1rem;
      }

      /* Right Canvas */
      .kg-canvas-container {
        flex: 1;
        position: relative;
        background: var(--primary-dark, #0a0b0d);
      }

      .kg-svg {
        width: 100%;
        height: 100%;
      }

      /* Loading */
      .kg-loading {
        position: absolute;
        top: 50%;
        left: 50%;
        transform: translate(-50%, -50%);
        text-align: center;
      }

      .kg-loading.hidden {
        display: none;
      }

      .kg-spinner {
        width: 50px;
        height: 50px;
        margin: 0 auto 1rem;
        border: 4px solid rgba(255, 255, 255, 0.1);
        border-top-color: var(--accent-blue, #3b82f6);
        border-radius: 50%;
        animation: spin 1s linear infinite;
      }

      @keyframes spin {
        to { transform: rotate(360deg); }
      }

      .kg-loading p {
        color: var(--text-secondary, #cbd5e1);
      }

      /* Empty State */
      .kg-empty {
        position: absolute;
        top: 50%;
        left: 50%;
        transform: translate(-50%, -50%);
        text-align: center;
        max-width: 400px;
      }

      .kg-empty.hidden {
        display: none;
      }

      .kg-empty-icon {
        font-size: 4rem;
        margin-bottom: 1rem;
        opacity: 0.5;
      }

      .kg-empty h3 {
        color: var(--text-primary, #f8fafc);
        margin: 0 0 0.5rem 0;
      }

      .kg-empty p {
        color: var(--text-muted, #64748b);
        font-size: 0.9rem;
      }

      /* Graph Styles */
      .kg-node {
        cursor: pointer;
        transition: all 0.2s ease;
      }

      .kg-node:hover {
        stroke-width: 3px;
      }

      .kg-node.selected {
        stroke: var(--accent-blue, #3b82f6);
        stroke-width: 4px;
      }

      .kg-link {
        stroke: rgba(255, 255, 255, 0.2);
        stroke-width: 2px;
        transition: all 0.2s ease;
      }

      .kg-link:hover {
        stroke: var(--accent-blue, #3b82f6);
        stroke-width: 3px;
      }

      .kg-link.deep-connection {
        stroke: var(--accent-purple, #8b5cf6);
        stroke-dasharray: 5, 3;
      }

      .kg-label {
        font-size: 12px;
        fill: var(--text-secondary, #cbd5e1);
        pointer-events: none;
        user-select: none;
      }
    `;
    document.head.appendChild(style);
  }

  setupEventListeners() {
    document.getElementById('kgBackBtn').addEventListener('click', () => this.hide());
    document.getElementById('kgCloseInspector').addEventListener('click', () => this.closeInspector());
    document.getElementById('kgZoomIn').addEventListener('click', () => this.zoom(1.2));
    document.getElementById('kgZoomOut').addEventListener('click', () => this.zoom(0.8));
    document.getElementById('kgCenter').addEventListener('click', () => this.centerGraph());

    // Search
    document.getElementById('kgSearch').addEventListener('input', (e) => {
      this.handleSearch(e.target.value);
    });

    // Window resize
    window.addEventListener('resize', () => {
      if (this.isVisible) {
        this.width = window.innerWidth - 50;
        this.height = window.innerHeight - 100;
        this.renderGraph();
      }
    });
  }

  async show() {
    console.log('🕸️ Opening clean Knowledge Graph...');
    document.getElementById('knowledgeGraphClean').classList.remove('hidden');
    this.isVisible = true;

    await this.loadData();
  }

  hide() {
    document.getElementById('knowledgeGraphClean').classList.add('hidden');
    this.isVisible = false;
  }

  async loadData() {
    const loading = document.getElementById('kgLoading');
    const empty = document.getElementById('kgEmpty');

    loading.classList.remove('hidden');
    empty.classList.add('hidden');

    try {
      console.log('📡 Loading messages from API...');
      const response = await fetch(
        `${this.apiBaseUrl}/api/analytics/search?query=&limit=50`,
        {
          method: 'GET',
          headers: { 'Content-Type': 'application/json' },
          signal: AbortSignal.timeout(10000),
        }
      );

      if (response.ok) {
        const data = await response.json();
        const messages = data.results || [];

        console.log(`✅ Loaded ${messages.length} messages`);

        await this.processMessages(messages);
        await this.loadKBEdges();
        this.renderGraph();
        this.updateStats();

        loading.classList.add('hidden');

        if (this.nodes.length === 0) {
          empty.classList.remove('hidden');
        }
      } else {
        console.warn(`⚠️ API returned ${response.status}`);
        loading.classList.add('hidden');
        empty.classList.remove('hidden');
      }
    } catch (error) {
      console.error('❌ Failed to load data:', error);
      loading.classList.add('hidden');
      empty.classList.remove('hidden');
    }
  }

  processMessages(messages) {
    this.nodes = [];
    this.links = [];

    messages.forEach((msg, index) => {
      const messageId = msg.message_id || msg.id || index;
      const nodeId = `msg_${messageId}`;
      this.nodes.push({
        id: nodeId,
        message_id: messageId, // Store for KB lookups
        title: this.extractTitle(msg.content),
        content: msg.content || '',
        tags: msg.tags || [],
        created_at: msg.created_at,
        session_id: msg.session_id,
        role: msg.role,
        connections: [], // Will be populated by loadKBEdges
        x: Math.random() * this.width,
        y: Math.random() * this.height,
      });
    });

    console.log(`📊 Processed ${this.nodes.length} nodes`);
  }

  async loadKBEdges() {
    console.log('🔗 Loading KB edges from backend...');

    // Limit to first 20 nodes for performance
    const nodesToFetch = this.nodes.slice(0, 20);
    let edgeCount = 0;

    for (const node of nodesToFetch) {
      try {
        const response = await fetch(
          `${this.apiBaseUrl}/api/kb/${node.message_id}/related?k=10&min_weight=0.15`,
          {
            method: 'GET',
            headers: { 'Content-Type': 'application/json' },
            signal: AbortSignal.timeout(5000),
          }
        );

        if (response.ok) {
          const data = await response.json();
          const relatedItems = data.related_items || [];

          relatedItems.forEach(item => {
            const targetId = `msg_${item.id}`;

            // Check if target node exists
            const targetNode = this.nodes.find(n => n.id === targetId);
            if (!targetNode) return;

            // Check if link already exists
            const linkExists = this.links.find(l =>
              (l.source === node.id && l.target === targetId) ||
              (l.source === targetId && l.target === node.id)
            );

            if (!linkExists) {
              const linkType = this.determineLinkType(item);

              this.links.push({
                source: node.id,
                target: targetId,
                type: linkType,
                strength: item.weight,
                connection_type: item.connection_type,
                relationship_axis: item.relationship_axis,
                deep_explanation: item.deep_explanation,
                deep_analysis_weight: item.deep_analysis_weight,
                semantic_weight: item.semantic_weight,
                isDeepConnection: item.connection_type && item.connection_type !== 'semantic'
              });

              // Update node connections
              node.connections.push({
                nodeId: targetId,
                title: this.extractTitle(item.content || ''),
                weight: item.weight,
                connection_type: item.connection_type,
                relationship_axis: item.relationship_axis,
                deep_explanation: item.deep_explanation
              });

              edgeCount++;
            }
          });
        }
      } catch (error) {
        console.warn(`⚠️ Failed to load KB edges for ${node.message_id}:`, error.message);
      }
    }

    console.log(`✅ Loaded ${edgeCount} KB edges`);
  }

  determineLinkType(edge) {
    if (edge.connection_type && edge.connection_type !== 'semantic') {
      return 'deep_connection'; // Layer 2
    } else if (edge.semantic_weight > 0.5) {
      return 'semantic'; // Layer 1 - high similarity
    } else {
      return 'conceptual'; // Layer 1 - moderate similarity
    }
  }

  extractTitle(content) {
    if (!content) return 'Untitled';
    // Extract first line or first 50 chars
    const firstLine = content.split('\n')[0];
    return firstLine.substring(0, 50) + (firstLine.length > 50 ? '...' : '');
  }

  renderGraph() {
    const svg = d3.select('#kgSVG');
    svg.selectAll('*').remove();

    const width = this.width;
    const height = this.height;

    // Create zoom behavior
    const zoom = d3.zoom()
      .scaleExtent([0.1, 4])
      .on('zoom', (event) => {
        g.attr('transform', event.transform);
      });

    svg.call(zoom);

    const g = svg.append('g');

    // Create force simulation
    this.simulation = d3.forceSimulation(this.nodes)
      .force('link', d3.forceLink(this.links).id(d => d.id).distance(100))
      .force('charge', d3.forceManyBody().strength(-300))
      .force('center', d3.forceCenter(width / 2, height / 2))
      .force('collision', d3.forceCollide().radius(this.nodeRadius + 10));

    // Render links
    const link = g.append('g')
      .selectAll('line')
      .data(this.links)
      .join('line')
      .attr('class', 'kg-link');

    // Render nodes
    const node = g.append('g')
      .selectAll('circle')
      .data(this.nodes)
      .join('circle')
      .attr('class', 'kg-node')
      .attr('r', this.nodeRadius)
      .attr('fill', d => this.getNodeColor(d))
      .attr('stroke', '#fff')
      .attr('stroke-width', 2)
      .call(this.drag(this.simulation))
      .on('click', (event, d) => this.selectNode(d));

    // Render labels
    const label = g.append('g')
      .selectAll('text')
      .data(this.nodes)
      .join('text')
      .attr('class', 'kg-label')
      .text(d => d.title.substring(0, 20))
      .attr('dy', -this.nodeRadius - 5)
      .attr('text-anchor', 'middle');

    // Update positions on tick
    this.simulation.on('tick', () => {
      link
        .attr('x1', d => d.source.x)
        .attr('y1', d => d.source.y)
        .attr('x2', d => d.target.x)
        .attr('y2', d => d.target.y);

      node
        .attr('cx', d => d.x)
        .attr('cy', d => d.y);

      label
        .attr('x', d => d.x)
        .attr('y', d => d.y);
    });
  }

  getNodeColor(node) {
    // Color by tags or default
    if (node.tags && node.tags.length > 0) {
      return '#8b5cf6'; // Purple for tagged
    }
    return '#3b82f6'; // Blue for untagged
  }

  drag(simulation) {
    function dragstarted(event) {
      if (!event.active) simulation.alphaTarget(0.3).restart();
      event.subject.fx = event.subject.x;
      event.subject.fy = event.subject.y;
    }

    function dragged(event) {
      event.subject.fx = event.subject.x;
      event.subject.fy = event.subject.y;
    }

    function dragended(event) {
      if (!event.active) simulation.alphaTarget(0);
      event.subject.fx = null;
      event.subject.fy = null;
    }

    return d3.drag()
      .on('start', dragstarted)
      .on('drag', dragged)
      .on('end', dragended);
  }

  selectNode(node) {
    this.selectedNode = node;

    // Update visual selection
    d3.selectAll('.kg-node').classed('selected', d => d.id === node.id);

    // Show inspector
    const inspector = document.getElementById('kgInspector');
    const content = document.getElementById('kgInspectorContent');

    inspector.classList.remove('hidden');

    // Count connection types
    const connections = node.connections || [];
    const deepConnections = connections.filter(c => c.connection_type && c.connection_type !== 'semantic');
    const semanticConnections = connections.filter(c => !c.connection_type || c.connection_type === 'semantic');

    content.innerHTML = `
      <div class="node-detail">
        <h4>${this.escapeHTML(node.title)}</h4>

        <div class="node-meta" style="
          display: flex;
          flex-wrap: wrap;
          gap: 0.5rem;
          margin: 1rem 0;
          padding: 0.75rem;
          background: rgba(255, 255, 255, 0.05);
          border-radius: 6px;
        ">
          <span style="color: var(--text-muted, #64748b); font-size: 0.8rem;">
            📅 ${new Date(node.created_at).toLocaleDateString('de-DE')}
          </span>
          <span style="color: var(--text-muted, #64748b); font-size: 0.8rem;">
            🔗 ${connections.length} connections
          </span>
          ${deepConnections.length > 0 ? `
            <span style="color: var(--accent-purple, #8b5cf6); font-size: 0.8rem;">
              ✨ ${deepConnections.length} deep
            </span>
          ` : ''}
        </div>

        ${node.tags && node.tags.length > 0 ? `
          <div class="node-tags" style="
            display: flex;
            flex-wrap: wrap;
            gap: 0.5rem;
            margin-bottom: 1rem;
          ">
            ${node.tags.map(tag => `
              <span style="
                padding: 0.25rem 0.75rem;
                background: rgba(59, 130, 246, 0.2);
                border: 1px solid rgba(59, 130, 246, 0.3);
                border-radius: 12px;
                font-size: 0.75rem;
                color: var(--accent-blue, #3b82f6);
              ">${this.escapeHTML(tag)}</span>
            `).join('')}
          </div>
        ` : ''}

        <div class="node-content" style="
          padding: 1rem;
          background: rgba(0, 0, 0, 0.2);
          border-radius: 8px;
          margin-bottom: 1rem;
          max-height: 300px;
          overflow-y: auto;
          font-size: 0.9rem;
          line-height: 1.6;
        ">
          ${markdownRenderer.render(node.content)}
        </div>

        ${connections.length > 0 ? `
          <div class="node-connections">
            <h5 style="
              color: var(--text-primary, #f8fafc);
              font-size: 0.9rem;
              margin: 1.5rem 0 0.75rem 0;
              display: flex;
              align-items: center;
              gap: 0.5rem;
            ">
              <span>🔗</span> Verbindungen
            </h5>

            ${deepConnections.length > 0 ? `
              <div class="deep-connections" style="margin-bottom: 1rem;">
                <h6 style="
                  color: var(--accent-purple, #8b5cf6);
                  font-size: 0.85rem;
                  margin-bottom: 0.5rem;
                ">
                  ✨ Deep Connections (Layer 2)
                </h6>
                ${deepConnections.slice(0, 3).map(conn => `
                  <div style="
                    background: rgba(139, 92, 246, 0.1);
                    border-left: 3px solid var(--accent-purple, #8b5cf6);
                    padding: 0.75rem;
                    margin-bottom: 0.5rem;
                    border-radius: 4px;
                    cursor: pointer;
                  " onclick="window.knowledgeGraphExplorer?.selectNodeById('${conn.nodeId}')">
                    <div style="
                      font-weight: 600;
                      color: var(--text-primary, #f8fafc);
                      margin-bottom: 0.25rem;
                      font-size: 0.85rem;
                    ">
                      ${this.escapeHTML(conn.title)}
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
                        ${this.escapeHTML(conn.connection_type.replace(/_/g, ' '))}
                      </div>
                    ` : ''}
                    ${conn.relationship_axis && conn.relationship_axis.length === 2 ? `
                      <div style="
                        font-size: 0.75rem;
                        color: #a78bfa;
                        margin-bottom: 0.5rem;
                      ">
                        <span>${this.escapeHTML(conn.relationship_axis[0])}</span>
                        <span style="margin: 0 0.25rem;">→</span>
                        <span>${this.escapeHTML(conn.relationship_axis[1])}</span>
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
            ` : ''}

            ${semanticConnections.length > 0 ? `
              <div class="semantic-connections">
                <h6 style="
                  color: var(--accent-blue, #3b82f6);
                  font-size: 0.85rem;
                  margin-bottom: 0.5rem;
                ">
                  🔗 Semantic Connections (Layer 1)
                </h6>
                ${semanticConnections.slice(0, 5).map(conn => `
                  <div style="
                    background: rgba(59, 130, 246, 0.1);
                    border-left: 3px solid var(--accent-blue, #3b82f6);
                    padding: 0.5rem 0.75rem;
                    margin-bottom: 0.25rem;
                    border-radius: 4px;
                    cursor: pointer;
                    font-size: 0.85rem;
                  " onclick="window.knowledgeGraphExplorer?.selectNodeById('${conn.nodeId}')">
                    <span style="color: var(--text-primary, #f8fafc);">
                      ${this.escapeHTML(conn.title)}
                    </span>
                    <span style="
                      color: var(--text-muted, #64748b);
                      font-size: 0.75rem;
                      margin-left: 0.5rem;
                    ">
                      ${Math.round(conn.weight * 100)}%
                    </span>
                  </div>
                `).join('')}
              </div>
            ` : ''}
          </div>
        ` : ''}
      </div>
    `;
  }

  selectNodeById(nodeId) {
    const node = this.nodes.find(n => n.id === nodeId);
    if (node) {
      this.selectNode(node);

      // Center on node
      const svg = d3.select('#kgSVG');
      const zoom = d3.zoom();
      svg.transition().duration(750).call(
        zoom.transform,
        d3.zoomIdentity.translate(this.width / 2 - node.x, this.height / 2 - node.y)
      );
    }
  }

  closeInspector() {
    document.getElementById('kgInspector').classList.add('hidden');
    this.selectedNode = null;
    d3.selectAll('.kg-node').classed('selected', false);
  }

  async handleSearch(query) {
    // Debounce search to avoid excessive API calls
    clearTimeout(this.searchTimeout);

    if (!query || query.length < 2) {
      // Reset to showing all nodes
      d3.selectAll('.kg-node').style('opacity', 1);
      d3.selectAll('.kg-label').style('opacity', 1);
      return;
    }

    this.searchTimeout = setTimeout(async () => {
      try {
        console.log(`🔍 Searching for: "${query}"`);

        // Fetch search results from API
        const response = await fetch(
          `${this.apiBaseUrl}/api/analytics/search?query=${encodeURIComponent(query)}&limit=50`,
          {
            method: 'GET',
            headers: { 'Content-Type': 'application/json' },
            signal: AbortSignal.timeout(10000),
          }
        );

        if (response.ok) {
          const data = await response.json();
          const messages = data.results || [];

          console.log(`✅ Found ${messages.length} results`);

          // Replace graph with search results
          await this.processMessages(messages);
          await this.loadKBEdges();
          this.renderGraph();
          this.updateStats();
        } else {
          console.warn('⚠️ Search failed, filtering existing nodes');
          this.filterNodes(query);
        }
      } catch (error) {
        console.error('❌ Search error:', error);
        // Fallback to filter existing nodes
        this.filterNodes(query);
      }
    }, 500); // 500ms debounce
  }

  filterNodes(query) {
    const lowerQuery = query.toLowerCase();
    d3.selectAll('.kg-node').style('opacity', d => {
      const matches = d.title.toLowerCase().includes(lowerQuery) ||
                     d.content.toLowerCase().includes(lowerQuery) ||
                     d.tags.some(tag => tag.toLowerCase().includes(lowerQuery));
      return matches ? 1 : 0.2;
    });

    d3.selectAll('.kg-label').style('opacity', d => {
      const matches = d.title.toLowerCase().includes(lowerQuery);
      return matches ? 1 : 0.2;
    });
  }

  zoom(factor) {
    const svg = d3.select('#kgSVG');
    svg.transition().call(
      d3.zoom().scaleBy,
      factor
    );
  }

  centerGraph() {
    const svg = d3.select('#kgSVG');
    svg.transition().call(
      d3.zoom().transform,
      d3.zoomIdentity.translate(this.width / 2, this.height / 2)
    );
  }

  updateStats() {
    document.getElementById('kgNodeCount').textContent = `${this.nodes.length} nodes`;
    document.getElementById('kgLinkCount').textContent = `${this.links.length} connections`;
  }

  escapeHTML(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }
}

// Auto-initialize
if (typeof window !== 'undefined') {
  window.KnowledgeGraphClean = KnowledgeGraphClean;
}

export default KnowledgeGraphClean;
