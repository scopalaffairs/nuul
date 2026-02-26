/**
 * ContextPanel - Zeigt intelligente Assoziationen nach dem Speichern
 *
 * Zeigt: Related Notes, Images, Tags, Cross-domain Connections
 */

export class ContextPanel {
  constructor(options = {}) {
    this.containerId = options.containerId || "context-panel-container";
    this.onItemClick = options.onItemClick || null;

    this.currentNoteId = null;
    this.contextData = null;
    this.isLoading = false;
    this.isCollapsed = true; // Start collapsed to give note more space

    this.init();
  }

  init() {
    const container = document.getElementById(this.containerId);
    if (!container) {
      console.error(`Container #${this.containerId} not found`);
      return;
    }

    container.innerHTML = `
      <div class="context-panel ${this.isCollapsed ? "collapsed" : ""}">
        <div class="context-header">
          <h3>Context & Assoziationen</h3>
          <div style="display: flex; gap: 0.5rem;">
            <button class="refresh-btn" id="refreshContext" title="Context aktualisieren">
              <i class="fa-solid fa-sync"></i>
            </button>
            <button class="refresh-btn" id="toggleCollapse" title="${
              this.isCollapsed ? "Erweitern" : "Minimieren"
            }">
              <i class="fa-solid fa-chevron-right rotate ${
                this.isCollapsed ? "" : "down"
              }"></i>
            </button>
          </div>
        </div>
        <div class="context-content" id="contextContent">
          <div class="context-empty">
            <p>Speichere eine Notiz, um verwandte Inhalte zu sehen</p>
          </div>
        </div>
      </div>
    `;

    // Setup refresh button
    document.getElementById("refreshContext")?.addEventListener("click", () => {
      if (this.currentNoteId) {
        this.loadContext(this.currentNoteId);
      }
    });

    // Setup collapse/expand button
    document.getElementById("toggleCollapse")?.addEventListener("click", () => {
      this.toggleCollapse();
    });

    // Make entire header clickable to toggle (except refresh button)
    container.querySelector(".context-header")?.addEventListener("click", (e) => {
      if (e.target.closest("#refreshContext")) return;
      if (e.target.closest("#toggleCollapse")) return;
      this.toggleCollapse();
    });

    console.log("ContextPanel initialized");
  }

  async loadContext(noteId) {
    if (!noteId) return;

    this.currentNoteId = noteId;
    this.isLoading = true;
    this.showLoading();

    try {
      // Parallel requests for better performance
      const [relatedNotes, searchResults, kbRelated] = await Promise.all([
        this.fetchRelatedNotes(noteId),
        this.fetchSemanticSearch(noteId),
        this.fetchKBRelated(noteId),
      ]);

      this.contextData = {
        relatedNotes,
        searchResults,
        kbRelated,
      };

      this.render();
    } catch (error) {
      console.error("Failed to load context:", error);
      this.showError(error.message);
    } finally {
      this.isLoading = false;
    }
  }

  async fetchRelatedNotes(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      const response = await fetch(`${API_BASE}/api/kb/${noteId}/related`);
      if (!response.ok) return [];
      return await response.json();
    } catch (error) {
      console.warn("Related notes fetch failed:", error);
      return [];
    }
  }

  async fetchSemanticSearch(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      // Get the note content first to search by it
      const noteResponse = await fetch(`${API_BASE}/api/messages/${noteId}`);
      if (!noteResponse.ok) return { results: [] };

      const note = await noteResponse.json();

      // Use first 200 chars stripped of markdown headings for focused search.
      // Full content drowns out specific terms (e.g. "Berge") in generic vocabulary.
      const query = (note.content || "")
        .replace(/^#+\s+.*/gm, "")  // strip markdown headings
        .replace(/\s+/g, " ")        // collapse whitespace
        .trim()
        .slice(0, 200);

      if (!query.trim()) return { results: [] };

      const response = await fetch(
        `${API_BASE}/api/analytics/search?query=${encodeURIComponent(
          query
        )}&limit=10`
      );
      if (!response.ok) return { results: [] };

      return await response.json();
    } catch (error) {
      console.warn("Semantic search failed:", error);
      return { results: [] };
    }
  }

  async fetchKBRelated(noteId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      const response = await fetch(`${API_BASE}/api/kb/${noteId}/ego-graph`);
      if (!response.ok) return { nodes: [], edges: [] };
      return await response.json();
    } catch (error) {
      console.warn("KB graph fetch failed:", error);
      return { nodes: [], edges: [] };
    }
  }

  showLoading() {
    const content = document.getElementById("contextContent");
    if (!content) return;

    content.innerHTML = `
      <div class="context-loading">
        <div class="loading-spinner"></div>
        <p>Lade Assoziationen...</p>
      </div>
    `;
  }

  showError(message) {
    const content = document.getElementById("contextContent");
    if (!content) return;

    content.innerHTML = `
      <div class="context-error">
        <p>Fehler beim Laden: ${message}</p>
        <button onclick="window.contextPanel?.loadContext('${this.currentNoteId}')">
          Erneut versuchen
        </button>
      </div>
    `;
  }

  render() {
    const content = document.getElementById("contextContent");
    if (!content || !this.contextData) return;

    const { relatedNotes, searchResults, kbRelated } = this.contextData;

    // Filter and deduplicate
    const allItems = this.deduplicateItems([
      ...(relatedNotes?.items || []),
      ...(searchResults?.results || []),
    ]);

    if (
      allItems.length === 0 &&
      (!kbRelated?.nodes || kbRelated.nodes.length === 0)
    ) {
      content.innerHTML = `
        <div class="context-empty">
          <p>Keine Assoziationen gefunden</p>
          <p class="context-hint">Schreib mehr Notizen für bessere Verbindungen.</p>
        </div>
      `;
      return;
    }

    // Group items by type
    const images = allItems.filter((item) => this.isImage(item));
    const notes = allItems.filter((item) => !this.isImage(item));

    // Transform KB edges into note items with content
    const kbNotes = this.transformKBEdgesToNotes(kbRelated);

    content.innerHTML = `
      ${this.renderSection("Verwandte Notizen", notes, "notes")}
      ${this.renderSection("Knowledge Graph", kbNotes, "kb-notes")}
      ${this.renderSection("Bilder & Medien", images, "images")}
      ${this.renderTags()}
    `;

    this.attachEventListeners();
  }

  renderSection(title, items, type) {
    if (!items || items.length === 0) return "";

    return `
      <div class="context-section">
        <h4 class="section-title">${title}</h4>
        <div class="context-items ${type}">
          ${items.map((item) => this.renderItem(item, type)).join("")}
        </div>
      </div>
    `;
  }

  renderItem(item, type) {
    switch (type) {
      case "notes":
        return this.renderNoteItem(item);
      case "kb-notes":
        return this.renderKBNoteItem(item);
      case "images":
        return this.renderImageItem(item);
      case "connections":
        return this.renderConnectionItem(item);
      default:
        return "";
    }
  }

  renderNoteItem(item) {
    const preview = this.truncateText(item.content || "", 150);
    const score = item.score ? `${Math.round(item.score * 100)}%` : "";
    const messageId = item.message_id || item.id;
    const conversationId = item.conversation_id;

    return `
      <div class="context-item note-item" data-id="${messageId}" data-conversation-id="${
      conversationId || ""
    }">
        <div class="item-content">
          <p class="item-preview">${this.escapeHtml(preview)}</p>
          ${
            item.tags && item.tags.length > 0
              ? `
            <div class="item-tags">
              ${item.tags
                .slice(0, 3)
                .map(
                  (tag) => `<span class="tag">${this.escapeHtml(tag)}</span>`
                )
                .join("")}
            </div>
          `
              : ""
          }
          <div class="item-actions">
            <button class="item-action-btn view-conversation-btn" data-message-id="${messageId}" title="View Full Conversation">
              Conversation
            </button>
          </div>
        </div>
        ${score ? `<div class="item-score">${score}</div>` : ""}
      </div>
    `;
  }

  renderKBNoteItem(item) {
    const preview = this.truncateText(item.content || "", 150);
    const score = `${Math.round(item.weight * 100)}%`;
    const messageId = item.id;
    const reasons = item.reasons || [];

    // Layer 2: Deep connection analysis
    const connectionType = item.connection_type;
    const deepExplanation = item.deep_explanation;
    const relationshipAxis = item.relationship_axis || [];

    return `
      <div class="context-item kb-note-item ${connectionType ? 'has-deep-analysis' : ''}" data-id="${messageId}">
        <div class="item-content">
          ${
            connectionType
              ? `
            <div class="connection-type-badge">
              ${this.formatConnectionType(connectionType)}
            </div>
          `
              : ""
          }
          <p class="item-preview">${this.escapeHtml(preview)}</p>
          ${
            deepExplanation
              ? `
            <p class="deep-explanation">${this.escapeHtml(deepExplanation)}</p>
          `
              : ""
          }
          ${
            relationshipAxis.length > 0
              ? `
            <div class="relationship-axis">
              ${relationshipAxis
                .map(
                  (axis) => `<span class="axis-badge">${this.escapeHtml(axis)}</span>`
                )
                .join("")}
            </div>
          `
              : ""
          }
          ${
            reasons.length > 0
              ? `
            <div class="item-reasons">
              ${reasons
                .map(
                  (reason) => `<span class="reason-badge">${this.escapeHtml(reason)}</span>`
                )
                .join("")}
            </div>
          `
              : ""
          }
          <div class="item-actions">
            <button class="item-action-btn view-note-btn" data-message-id="${messageId}" title="View Note">
              View
            </button>
          </div>
        </div>
        <div class="item-score kb-score" title="Connection Strength">${score}</div>
      </div>
    `;
  }

  renderImageItem(item) {
    const imageUrl = item.media_url || `/api/media/render/${item.media_id}`;

    return `
      <div class="context-item image-item" data-id="${
        item.message_id || item.id
      }">
        <img src="${imageUrl}" alt="Related image" loading="lazy">
      </div>
    `;
  }

  renderConnectionItem(edge) {
    return `
      <div class="context-item connection-item">
        <div class="connection-label">${this.escapeHtml(
          edge.relationship || "related"
        )}</div>
        <div class="connection-strength">${Math.round(
          (edge.weight || 0.5) * 100
        )}%</div>
      </div>
    `;
  }

  renderTags() {
    // Extract tags from all items
    const allTags = new Set();

    if (this.contextData?.relatedNotes?.items) {
      this.contextData.relatedNotes.items.forEach((item) => {
        if (item.tags) {
          item.tags.forEach((tag) => allTags.add(tag));
        }
      });
    }

    if (this.contextData?.searchResults?.results) {
      this.contextData.searchResults.results.forEach((item) => {
        if (item.tags) {
          item.tags.forEach((tag) => allTags.add(tag));
        }
      });
    }

    if (allTags.size === 0) return "";

    return `
      <div class="context-section">
        <h4 class="section-title">Tags</h4>
        <div class="context-tags">
          ${Array.from(allTags)
            .map(
              (tag) =>
                `<span class="context-tag" data-tag="${this.escapeHtml(
                  tag
                )}">${this.escapeHtml(tag)}</span>`
            )
            .join("")}
        </div>
      </div>
    `;
  }

  attachEventListeners() {
    // Click on note items (load into editor)
    document.querySelectorAll(".note-item").forEach((item) => {
      item.addEventListener("click", (e) => {
        // Don't trigger if clicking on button
        if (e.target.closest(".view-conversation-btn")) return;

        const id = item.dataset.id;
        if (this.onItemClick) {
          this.onItemClick("note", id);
        }
      });
    });

    // Click on KB note items (load into editor)
    document.querySelectorAll(".kb-note-item").forEach((item) => {
      item.addEventListener("click", (e) => {
        // Don't trigger if clicking on button
        if (e.target.closest(".view-note-btn")) return;

        const id = item.dataset.id;
        if (this.onItemClick) {
          this.onItemClick("note", id);
        }
      });
    });

    // Click on "View Conversation" buttons
    document.querySelectorAll(".view-conversation-btn").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation(); // Prevent note loading
        const messageId = btn.dataset.messageId;
        await this.showFullConversation(messageId);
      });
    });

    // Click on "View Note" buttons for KB items
    document.querySelectorAll(".view-note-btn").forEach((btn) => {
      btn.addEventListener("click", async (e) => {
        e.stopPropagation(); // Prevent note loading
        const messageId = btn.dataset.messageId;
        if (this.onItemClick) {
          this.onItemClick("note", messageId);
        }
      });
    });

    // Click on tags
    document.querySelectorAll(".context-tag").forEach((tag) => {
      tag.addEventListener("click", () => {
        const tagName = tag.dataset.tag;
        if (this.onItemClick) {
          this.onItemClick("tag", tagName);
        }
      });
    });
  }

  async showFullConversation(messageId) {
    try {
      const API_BASE =
        window.location.hostname === "localhost" ? "http://localhost:8000" : "";

      // First, get the message to find its conversation_id
      const messageResponse = await fetch(
        `${API_BASE}/api/messages/${messageId}`
      );
      if (!messageResponse.ok) {
        throw new Error("Failed to load message");
      }

      const message = await messageResponse.json();
      const conversationId = message.conversation_id;

      if (!conversationId) {
        throw new Error("No conversation found for this message");
      }

      // Fetch the full conversation
      const convResponse = await fetch(
        `${API_BASE}/api/conversations/${conversationId}`
      );
      if (!convResponse.ok) {
        throw new Error("Failed to load conversation");
      }

      const conversation = await convResponse.json();

      // Display in modal
      this.renderConversationModal(conversation, messageId);
    } catch (error) {
      console.error("Failed to load conversation:", error);
      alert(`Fehler beim Laden der Conversation: ${error.message}`);
    }
  }

  renderConversationModal(conversation, highlightMessageId) {
    // Create modal if it doesn't exist
    let modal = document.getElementById("conversationModal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "conversationModal";
      modal.className = "conversation-modal";
      document.body.appendChild(modal);
    }

    const messages = conversation.messages || [];
    const sessionId = conversation.session_id || "Unknown Session";

    modal.innerHTML = `
      <div class="modal-overlay" onclick="this.parentElement.remove()"></div>
      <div class="modal-content conversation-modal-content">
        <div class="modal-header">
          <h2>Full Conversation</h2>
          <p class="modal-subtitle">Session: ${this.escapeHtml(sessionId)} • ${
      messages.length
    } messages</p>
          <button class="modal-close" onclick="this.closest('.conversation-modal').remove()">✕</button>
        </div>
        <div class="modal-body">
          <div class="conversation-timeline">
            ${messages
              .map((msg, index) =>
                this.renderConversationMessage(msg, highlightMessageId, index)
              )
              .join("")}
          </div>
        </div>
        <div class="modal-footer">
          <button class="modal-btn secondary" onclick="this.closest('.conversation-modal').remove()">
            Close
          </button>
        </div>
      </div>
    `;

    // Show modal
    modal.style.display = "block";

    // Scroll to highlighted message
    setTimeout(() => {
      const highlighted = modal.querySelector(".message-highlighted");
      if (highlighted) {
        highlighted.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 100);
  }

  renderConversationMessage(msg, highlightMessageId, index) {
    const isHighlighted = msg.id === highlightMessageId;
    const roleIcon = msg.role === "user" ? "user" : "assistant";
    const timestamp = msg.created_at
      ? new Date(msg.created_at).toLocaleString("de-DE")
      : "";

    return `
      <div class="conversation-message ${
        isHighlighted ? "message-highlighted" : ""
      }" data-message-id="${msg.id}">
        <div class="message-header">
          <span class="message-role">${roleIcon} ${msg.role}</span>
          <span class="message-index">#${index + 1}</span>
          <span class="message-timestamp">${timestamp}</span>
        </div>
        <div class="message-content">
          ${this.formatMessageContent(msg.content || "")}
        </div>
        ${
          msg.classification
            ? `
          <div class="message-meta">
            ${
              msg.classification.tags && msg.classification.tags.length > 0
                ? `
              <div class="message-tags">
                ${msg.classification.tags
                  .map(
                    (tag) => `<span class="tag">${this.escapeHtml(tag)}</span>`
                  )
                  .join("")}
              </div>
            `
                : ""
            }
          </div>
        `
            : ""
        }
      </div>
    `;
  }

  formatMessageContent(content) {
    // Simple markdown-like formatting
    let formatted = this.escapeHtml(content);

    // Convert markdown headings
    formatted = formatted.replace(/^### (.+)$/gm, "<h4>$1</h4>");
    formatted = formatted.replace(/^## (.+)$/gm, "<h3>$1</h3>");
    formatted = formatted.replace(/^# (.+)$/gm, "<h2>$1</h2>");

    // Convert bold
    formatted = formatted.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");

    // Convert italic
    formatted = formatted.replace(/\*(.+?)\*/g, "<em>$1</em>");

    // Convert line breaks
    formatted = formatted.replace(/\n/g, "<br>");

    return formatted;
  }

  // Helper methods
  transformKBEdgesToNotes(kbRelated) {
    if (!kbRelated || !kbRelated.edges || !kbRelated.nodes) {
      return [];
    }

    const nodeMap = new Map();
    kbRelated.nodes.forEach(node => {
      nodeMap.set(node.id, node);
    });

    // Transform edges into note-like items with target node content
    return kbRelated.edges
      .filter(edge => edge.target !== this.currentNoteId) // Exclude self-references
      .map(edge => {
        const targetNode = nodeMap.get(edge.target);
        if (!targetNode) return null;

        return {
          id: targetNode.id,
          content: targetNode.content,
          created_at: targetNode.created_at,
          weight: edge.weight,
          reasons: edge.reasons || [],
          // Layer 2: Deep LLM analysis
          connection_type: edge.connection_type,
          deep_explanation: edge.deep_explanation,
          relationship_axis: edge.relationship_axis || [],
          deep_analysis_weight: edge.deep_analysis_weight,
          source: "kb_graph"
        };
      })
      .filter(item => item !== null)
      .sort((a, b) => b.weight - a.weight); // Sort by weight descending
  }

  isImage(item) {
    return (
      item.media_id ||
      item.media_url ||
      (item.content && item.content.includes("<img"))
    );
  }

  deduplicateItems(items) {
    const seen = new Set();
    return items.filter((item) => {
      const id = item.message_id || item.id;
      if (seen.has(id)) return false;
      seen.add(id);
      return true;
    });
  }

  truncateText(text, maxLength) {
    if (text.length <= maxLength) return text;
    return text.substring(0, maxLength) + "...";
  }

  formatConnectionType(connectionType) {
    if (!connectionType) return "";
    // Convert snake_case to Title Case
    return connectionType
      .split("_")
      .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
      .join(" ");
  }

  escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
  }

  // Public API
  clear() {
    this.currentNoteId = null;
    this.contextData = null;

    const content = document.getElementById("contextContent");
    if (content) {
      content.innerHTML = `
        <div class="context-empty">
          <p>Speichere eine Notiz, um verwandte Inhalte zu sehen</p>
        </div>
      `;
    }
  }

  hide() {
    const panel = document.querySelector(".context-panel");
    if (panel) {
      panel.style.display = "none";
    }
  }

  show() {
    const panel = document.querySelector(".context-panel");
    if (panel) {
      panel.style.display = "block";
    }
  }

  toggleCollapse() {
    this.isCollapsed = !this.isCollapsed;

    const panel = document.querySelector(".context-panel");
    const toggleIcon = document.querySelector("#toggleCollapse .rotate");

    if (panel) {
      if (this.isCollapsed) {
        panel.classList.add("collapsed");
      } else {
        panel.classList.remove("collapsed");
      }
    }

    if (toggleIcon) {
      toggleIcon.classList.toggle("down");
    }

    const toggleBtn = document.getElementById("toggleCollapse");
    if (toggleBtn) {
      toggleBtn.title = this.isCollapsed ? "Erweitern" : "Minimieren";
    }
  }
}

export default ContextPanel;
