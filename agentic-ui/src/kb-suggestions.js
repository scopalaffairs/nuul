/**
 * KB Suggestions Module
 *
 * LLM-powered connection suggestions with human-in-the-loop confirmation.
 * Single bounded prompt, SHA256 caching, 24h rate limiting.
 */

const API_BASE = 'http://localhost:8000/api';

/**
 * Generate LLM suggestions for a message
 * @param {string} messageId - UUID of the message
 * @param {Object} options - Suggestion options
 * @returns {Promise<Object>} Suggestion response
 */
export async function suggestLinks(messageId, options = {}) {
    const {
        force = false,
        kNeighbors = 8,
        maxSuggestions = 5,
        createEdges = true
    } = options;

    const url = `${API_BASE}/kb/${messageId}/suggest-links`;
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            force,
            k_neighbors: kNeighbors,
            max_suggestions: maxSuggestions,
            create_edges: createEdges
        })
    });

    if (!response.ok) {
        throw new Error(`Failed to suggest links: ${response.statusText}`);
    }

    const data = await response.json();

    if (data.cached) {
        console.log(`💾 Cache hit for ${messageId}`);
    } else {
        console.log(`🤖 Generated ${data.suggestions.length} suggestions (${data.tokens_used} tokens)`);
    }

    return data;
}

/**
 * Get pending suggestions for a message
 * @param {string} messageId - UUID of the message
 * @returns {Promise<Object>} Pending suggestions
 */
export async function getPendingSuggestions(messageId) {
    const url = `${API_BASE}/kb/${messageId}/pending-suggestions`;
    const response = await fetch(url);

    if (!response.ok) {
        throw new Error(`Failed to get pending suggestions: ${response.statusText}`);
    }

    return await response.json();
}

/**
 * Confirm suggested connections
 * @param {string[]} edgeIds - Edge IDs to confirm
 * @returns {Promise<Object>} Confirmation result
 */
export async function confirmSuggestions(edgeIds) {
    const url = `${API_BASE}/kb/suggestions/confirm`;
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ edge_ids: edgeIds })
    });

    if (!response.ok) {
        throw new Error(`Failed to confirm suggestions: ${response.statusText}`);
    }

    const data = await response.json();
    console.log(`✅ Confirmed ${data.count} suggestions`);
    return data;
}

/**
 * Dismiss suggested connections
 * @param {string[]} edgeIds - Edge IDs to dismiss
 * @returns {Promise<Object>} Dismissal result
 */
export async function dismissSuggestions(edgeIds) {
    const url = `${API_BASE}/kb/suggestions/dismiss`;
    const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ edge_ids: edgeIds })
    });

    if (!response.ok) {
        throw new Error(`Failed to dismiss suggestions: ${response.statusText}`);
    }

    const data = await response.json();
    console.log(`❌ Dismissed ${data.count} suggestions`);
    return data;
}

/**
 * Get suggestion statistics
 * @returns {Promise<Object>} Suggestion stats
 */
export async function getSuggestionStats() {
    const url = `${API_BASE}/kb/suggestions/stats`;
    const response = await fetch(url);

    if (!response.ok) {
        throw new Error(`Failed to get suggestion stats: ${response.statusText}`);
    }

    return await response.json();
}

/**
 * Render suggestion review UI
 * @param {string} containerId - DOM element ID to render into
 * @param {string} messageId - Message to show suggestions for
 */
export async function renderSuggestionReview(containerId, messageId) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`Container ${containerId} not found`);
        return;
    }

    try {
        // Get pending suggestions
        const data = await getPendingSuggestions(messageId);

        if (data.count === 0) {
            container.innerHTML = `
                <div class="suggestion-review">
                    <div class="no-suggestions">
                        <p>No pending suggestions</p>
                        <button class="btn-generate" data-message-id="${messageId}">
                            Generate Suggestions
                        </button>
                    </div>
                </div>
            `;

            // Add click handler for generate button
            container.querySelector('.btn-generate').addEventListener('click', async (e) => {
                const btn = e.target;
                btn.disabled = true;
                btn.textContent = 'Generating...';

                try {
                    await suggestLinks(messageId);
                    await renderSuggestionReview(containerId, messageId); // Refresh
                } catch (error) {
                    console.error('Failed to generate suggestions:', error);
                    btn.textContent = 'Error - Try Again';
                } finally {
                    btn.disabled = false;
                }
            });

            return;
        }

        // Render suggestions
        const suggestionCards = data.pending_suggestions.map(s => `
            <div class="suggestion-card" data-edge-id="${s.edge_id}">
                <div class="suggestion-header">
                    <input type="checkbox" class="suggestion-checkbox" value="${s.edge_id}">
                    <span class="confidence-badge">${(s.confidence * 100).toFixed(0)}%</span>
                </div>
                <div class="suggestion-body">
                    <div class="reason">${s.reason}</div>
                    <div class="target-preview">${s.target_content}</div>
                </div>
                <div class="suggestion-actions">
                    <button class="btn-confirm-single" data-edge-id="${s.edge_id}">
                        ✓ Confirm
                    </button>
                    <button class="btn-dismiss-single" data-edge-id="${s.edge_id}">
                        ✗ Dismiss
                    </button>
                </div>
            </div>
        `).join('');

        container.innerHTML = `
            <div class="suggestion-review">
                <div class="suggestion-header-bar">
                    <h3>Suggested Connections (${data.count})</h3>
                    <div class="batch-actions">
                        <button class="btn-confirm-selected">✓ Confirm Selected</button>
                        <button class="btn-dismiss-selected">✗ Dismiss Selected</button>
                    </div>
                </div>
                <div class="suggestion-list">
                    ${suggestionCards}
                </div>
            </div>
        `;

        // Add event handlers
        setupSuggestionHandlers(container, messageId);

    } catch (error) {
        console.error('Failed to render suggestions:', error);
        container.innerHTML = `<div class="error">Failed to load suggestions</div>`;
    }
}

/**
 * Setup event handlers for suggestion UI
 */
function setupSuggestionHandlers(container, messageId) {
    // Single confirm buttons
    container.querySelectorAll('.btn-confirm-single').forEach(btn => {
        btn.addEventListener('click', async (e) => {
            const edgeId = e.target.dataset.edgeId;
            btn.disabled = true;

            try {
                await confirmSuggestions([edgeId]);
                await renderSuggestionReview(container.id, messageId); // Refresh
            } catch (error) {
                console.error('Failed to confirm:', error);
                btn.disabled = false;
            }
        });
    });

    // Single dismiss buttons
    container.querySelectorAll('.btn-dismiss-single').forEach(btn => {
        btn.addEventListener('click', async (e) => {
            const edgeId = e.target.dataset.edgeId;
            btn.disabled = true;

            try {
                await dismissSuggestions([edgeId]);
                await renderSuggestionReview(container.id, messageId); // Refresh
            } catch (error) {
                console.error('Failed to dismiss:', error);
                btn.disabled = false;
            }
        });
    });

    // Batch confirm
    const confirmSelectedBtn = container.querySelector('.btn-confirm-selected');
    if (confirmSelectedBtn) {
        confirmSelectedBtn.addEventListener('click', async () => {
            const selected = getSelectedEdgeIds(container);
            if (selected.length === 0) {
                alert('No suggestions selected');
                return;
            }

            confirmSelectedBtn.disabled = true;

            try {
                await confirmSuggestions(selected);
                await renderSuggestionReview(container.id, messageId); // Refresh
            } catch (error) {
                console.error('Failed to confirm batch:', error);
            } finally {
                confirmSelectedBtn.disabled = false;
            }
        });
    }

    // Batch dismiss
    const dismissSelectedBtn = container.querySelector('.btn-dismiss-selected');
    if (dismissSelectedBtn) {
        dismissSelectedBtn.addEventListener('click', async () => {
            const selected = getSelectedEdgeIds(container);
            if (selected.length === 0) {
                alert('No suggestions selected');
                return;
            }

            dismissSelectedBtn.disabled = true;

            try {
                await dismissSuggestions(selected);
                await renderSuggestionReview(container.id, messageId); // Refresh
            } catch (error) {
                console.error('Failed to dismiss batch:', error);
            } finally {
                dismissSelectedBtn.disabled = false;
            }
        });
    }
}

/**
 * Get selected edge IDs from checkboxes
 */
function getSelectedEdgeIds(container) {
    const checkboxes = container.querySelectorAll('.suggestion-checkbox:checked');
    return Array.from(checkboxes).map(cb => cb.value);
}

/**
 * Render suggestion stats widget
 */
export async function renderSuggestionStats(containerId) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error(`Container ${containerId} not found`);
        return;
    }

    try {
        const stats = await getSuggestionStats();

        const confirmRate = stats.suggestions.confirmation_rate.toFixed(1);

        container.innerHTML = `
            <div class="suggestion-stats">
                <h3>Suggestion Statistics</h3>
                <div class="stats-grid">
                    <div class="stat-card">
                        <div class="stat-value">${stats.suggestions.total_suggested}</div>
                        <div class="stat-label">Total Suggested</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.suggestions.total_confirmed}</div>
                        <div class="stat-label">Confirmed</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${stats.suggestions.total_pending}</div>
                        <div class="stat-label">Pending</div>
                    </div>
                    <div class="stat-card">
                        <div class="stat-value">${confirmRate}%</div>
                        <div class="stat-label">Confirm Rate</div>
                    </div>
                </div>
                <div class="cache-info">
                    <p>Cache: ${stats.cache.total_cached} entries</p>
                    <p>Tokens: ${stats.cache.total_tokens_used.toLocaleString()} total</p>
                </div>
            </div>
        `;
    } catch (error) {
        console.error('Failed to render stats:', error);
        container.innerHTML = `<div class="error">Failed to load stats</div>`;
    }
}

// CSS Styles
const styles = `
    .suggestion-review {
        border: 1px solid #ddd;
        border-radius: 8px;
        padding: 16px;
        background: #fafafa;
    }

    .suggestion-header-bar {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 16px;
        padding-bottom: 12px;
        border-bottom: 2px solid #e0e0e0;
    }

    .suggestion-header-bar h3 {
        margin: 0;
        color: #333;
    }

    .batch-actions {
        display: flex;
        gap: 8px;
    }

    .btn-confirm-selected,
    .btn-dismiss-selected,
    .btn-confirm-single,
    .btn-dismiss-single,
    .btn-generate {
        padding: 8px 16px;
        border: none;
        border-radius: 4px;
        cursor: pointer;
        font-size: 0.9em;
        transition: all 0.2s;
    }

    .btn-confirm-selected,
    .btn-confirm-single {
        background: #4CAF50;
        color: white;
    }

    .btn-confirm-selected:hover,
    .btn-confirm-single:hover {
        background: #45a049;
    }

    .btn-dismiss-selected,
    .btn-dismiss-single {
        background: #f44336;
        color: white;
    }

    .btn-dismiss-selected:hover,
    .btn-dismiss-single:hover {
        background: #da190b;
    }

    .btn-generate {
        background: #2196F3;
        color: white;
    }

    .btn-generate:hover {
        background: #0b7dda;
    }

    .suggestion-list {
        display: flex;
        flex-direction: column;
        gap: 12px;
    }

    .suggestion-card {
        background: white;
        border: 1px solid #ddd;
        border-radius: 6px;
        padding: 12px;
        transition: all 0.2s;
    }

    .suggestion-card:hover {
        box-shadow: 0 2px 8px rgba(0,0,0,0.1);
    }

    .suggestion-header {
        display: flex;
        align-items: center;
        gap: 8px;
        margin-bottom: 8px;
    }

    .suggestion-checkbox {
        width: 20px;
        height: 20px;
        cursor: pointer;
    }

    .confidence-badge {
        background: #2196F3;
        color: white;
        padding: 4px 8px;
        border-radius: 12px;
        font-size: 0.85em;
        font-weight: bold;
    }

    .suggestion-body {
        margin: 8px 0;
    }

    .reason {
        font-weight: bold;
        color: #333;
        margin-bottom: 6px;
    }

    .target-preview {
        color: #666;
        font-size: 0.9em;
        line-height: 1.4;
    }

    .suggestion-actions {
        display: flex;
        gap: 8px;
        margin-top: 8px;
    }

    .no-suggestions {
        text-align: center;
        padding: 40px 20px;
        color: #999;
    }

    .no-suggestions p {
        margin-bottom: 16px;
    }

    .suggestion-stats {
        background: white;
        border: 1px solid #ddd;
        border-radius: 8px;
        padding: 16px;
    }

    .suggestion-stats h3 {
        margin-top: 0;
        color: #333;
    }

    .stats-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 12px;
        margin: 16px 0;
    }

    .stat-card {
        background: #f5f5f5;
        padding: 16px;
        border-radius: 6px;
        text-align: center;
    }

    .stat-value {
        font-size: 2em;
        font-weight: bold;
        color: #2196F3;
    }

    .stat-label {
        font-size: 0.9em;
        color: #666;
        margin-top: 4px;
    }

    .cache-info {
        margin-top: 16px;
        padding-top: 16px;
        border-top: 1px solid #e0e0e0;
        color: #666;
        font-size: 0.9em;
    }

    .cache-info p {
        margin: 4px 0;
    }
`;

// Inject styles
if (typeof document !== 'undefined') {
    const styleEl = document.createElement('style');
    styleEl.textContent = styles;
    document.head.appendChild(styleEl);
}
