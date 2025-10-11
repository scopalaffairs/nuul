/**
 * Knowledge Graph Module
 *
 * Provides ego-graph visualization and related content navigation.
 * Integrates with the kb API endpoints for fast, cached graph data.
 */

const API_BASE = 'http://localhost:8000/api';

/**
 * Fetch related items for a message
 * @param {string} messageId - UUID of the message
 * @param {number} k - Number of related items (default: 12)
 * @param {number} minWeight - Minimum weight threshold (default: 0.1)
 * @returns {Promise<Object>} Related items response
 */
export async function fetchRelatedItems(messageId, k = 12, minWeight = 0.1) {
    const url = `${API_BASE}/kb/${messageId}/related?k=${k}&min_weight=${minWeight}`;
    const response = await fetch(url);

    if (!response.ok) {
        throw new Error(`Failed to fetch related items: ${response.statusText}`);
    }

    const data = await response.json();
    console.log(`📊 Related items fetched in ${data.response_time_ms}ms`);
    return data;
}

/**
 * Fetch ego graph for visualization
 * @param {string} messageId - UUID of the central node
 * @param {number} depth - Graph depth (1 or 2)
 * @param {number} minWeight - Minimum edge weight (default: 0.1)
 * @returns {Promise<Object>} Ego graph response {nodes, edges}
 */
export async function fetchEgoGraph(messageId, depth = 1, minWeight = 0.1) {
    const url = `${API_BASE}/kb/${messageId}/ego-graph?depth=${depth}&min_weight=${minWeight}`;
    const response = await fetch(url);

    if (!response.ok) {
        throw new Error(`Failed to fetch ego graph: ${response.statusText}`);
    }

    const data = await response.json();
    console.log(`📊 Ego graph fetched: ${data.node_count} nodes, ${data.edge_count} edges in ${data.response_time_ms}ms`);
    return data;
}

/**
 * Build edges for new/updated messages
 * @param {Object} options - Build options
 * @param {string[]} options.messageIds - Specific messages to process
 * @param {boolean} options.force - Force rebuild
 * @param {number} options.k - Number of neighbors per message
 * @returns {Promise<Object>} Build stats
 */
export async function buildEdges(options = {}) {
    const url = `${API_BASE}/kb/build-edges`;
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(options)
    });

    if (!response.ok) {
        throw new Error(`Failed to build edges: ${response.statusText}`);
    }

    const data = await response.json();
    console.log(`📊 Edge building complete: ${data.messages_processed} messages in ${data.total_time_ms}ms`);
    return data;
}

/**
 * Get knowledge graph statistics
 * @returns {Promise<Object>} KB stats
 */
export async function fetchKBStats() {
    const url = `${API_BASE}/kb/stats`;
    const response = await fetch(url);

    if (!response.ok) {
        throw new Error(`Failed to fetch KB stats: ${response.statusText}`);
    }

    return await response.json();
}

/**
 * Render related content chips in UI
 * @param {string} containerId - DOM element ID to render into
 * @param {string} messageId - Message to show related items for
 * @param {number} limit - Max chips to show (default: 3)
 */
export async function renderRelatedChips(containerId, messageId, limit = 3) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`Container ${containerId} not found`);
        return;
    }

    try {
        const data = await fetchRelatedItems(messageId, limit);

        if (data.related_items.length === 0) {
            container.innerHTML = '<span class="no-related">No related content</span>';
            return;
        }

        const chips = data.related_items.map(item => {
            const weight = (item.weight * 100).toFixed(0);
            const preview = item.content.substring(0, 50) + '...';

            return `
                <div class="related-chip" data-message-id="${item.id}" title="${item.content}">
                    <span class="weight">${weight}%</span>
                    <span class="preview">${preview}</span>
                    ${item.reasons.length > 0 ? `<span class="reason">${item.reasons[0]}</span>` : ''}
                </div>
            `;
        }).join('');

        container.innerHTML = `
            <div class="related-header">Also connects to...</div>
            <div class="related-chips">${chips}</div>
        `;

        // Add click handlers
        container.querySelectorAll('.related-chip').forEach(chip => {
            chip.addEventListener('click', () => {
                const relatedId = chip.dataset.messageId;
                navigateToMessage(relatedId);
            });
        });
    } catch (error) {
        console.error('Failed to render related chips:', error);
        container.innerHTML = '<span class="error">Failed to load related content</span>';
    }
}

/**
 * Render ego graph visualization using D3.js
 * @param {string} containerId - DOM element ID to render into
 * @param {string} messageId - Central node message ID
 * @param {Object} options - Visualization options
 */
export async function renderEgoGraph(containerId, messageId, options = {}) {
    const {
        depth = 1,
        minWeight = 0.1,
        width = 800,
        height = 600
    } = options;

    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`Container ${containerId} not found`);
        return;
    }

    try {
        const data = await fetchEgoGraph(messageId, depth, minWeight);

        // TODO: Implement D3.js force-directed graph
        // For now, show a simple node list
        const nodeList = data.nodes.map(node => {
            const depthClass = `depth-${node.depth}`;
            return `
                <div class="graph-node ${depthClass}" data-node-id="${node.id}">
                    <span class="depth-badge">${node.depth}</span>
                    <span class="content">${node.content.substring(0, 100)}...</span>
                </div>
            `;
        }).join('');

        container.innerHTML = `
            <div class="ego-graph">
                <div class="graph-header">
                    <h3>Knowledge Graph</h3>
                    <p>${data.node_count} nodes, ${data.edge_count} connections</p>
                </div>
                <div class="graph-nodes">${nodeList}</div>
            </div>
        `;

        console.log('📊 Ego graph rendered:', data);
    } catch (error) {
        console.error('Failed to render ego graph:', error);
        container.innerHTML = '<span class="error">Failed to load graph</span>';
    }
}

/**
 * Navigate to a message (placeholder - integrate with your router)
 * @param {string} messageId - Message ID to navigate to
 */
function navigateToMessage(messageId) {
    console.log('Navigate to message:', messageId);
    // TODO: Integrate with your app's navigation system
    // window.location.hash = `#/message/${messageId}`;
}

// CSS for related chips (inject into page)
const styles = `
    .related-header {
        font-size: 0.9em;
        color: #666;
        margin-bottom: 8px;
    }

    .related-chips {
        display: flex;
        gap: 8px;
        flex-wrap: wrap;
    }

    .related-chip {
        display: flex;
        align-items: center;
        gap: 6px;
        padding: 6px 12px;
        background: #f0f0f0;
        border-radius: 16px;
        cursor: pointer;
        transition: all 0.2s;
        font-size: 0.85em;
    }

    .related-chip:hover {
        background: #e0e0e0;
        transform: translateY(-2px);
        box-shadow: 0 2px 4px rgba(0,0,0,0.1);
    }

    .related-chip .weight {
        font-weight: bold;
        color: #4CAF50;
    }

    .related-chip .preview {
        color: #333;
        max-width: 200px;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
    }

    .related-chip .reason {
        font-size: 0.75em;
        color: #666;
        font-style: italic;
    }

    .ego-graph {
        border: 1px solid #ddd;
        border-radius: 8px;
        padding: 16px;
    }

    .graph-header {
        margin-bottom: 16px;
    }

    .graph-header h3 {
        margin: 0 0 4px 0;
    }

    .graph-header p {
        margin: 0;
        color: #666;
        font-size: 0.9em;
    }

    .graph-node {
        padding: 8px 12px;
        margin: 4px 0;
        background: #f9f9f9;
        border-left: 3px solid #ddd;
        border-radius: 4px;
        display: flex;
        align-items: center;
        gap: 8px;
        cursor: pointer;
        transition: all 0.2s;
    }

    .graph-node:hover {
        background: #f0f0f0;
        border-left-color: #4CAF50;
    }

    .graph-node.depth-0 {
        border-left-color: #2196F3;
        background: #E3F2FD;
    }

    .graph-node.depth-1 {
        border-left-color: #4CAF50;
    }

    .graph-node.depth-2 {
        border-left-color: #FF9800;
    }

    .depth-badge {
        display: inline-block;
        width: 24px;
        height: 24px;
        border-radius: 50%;
        background: #4CAF50;
        color: white;
        text-align: center;
        line-height: 24px;
        font-size: 0.8em;
        font-weight: bold;
    }

    .graph-node.depth-0 .depth-badge {
        background: #2196F3;
    }

    .no-related, .error {
        color: #999;
        font-style: italic;
        font-size: 0.9em;
    }

    .error {
        color: #f44336;
    }
`;

// Inject styles
if (typeof document !== 'undefined') {
    const styleEl = document.createElement('style');
    styleEl.textContent = styles;
    document.head.appendChild(styleEl);
}
