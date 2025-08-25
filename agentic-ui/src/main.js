// Enhanced main.js mit minimalistischem Design und bestehender Funktionalität

import "./styles/styles.css";
import { DashboardModule } from "./dashboard.js";
import { KnowledgeGraphExplorer } from "./knowledge-graph-explorer.js";

class MinimalistAgenticInterface {
  constructor() {
    this.sessionId = this.generateSessionId();
    this.conversationArea = document.getElementById("conversationArea");
    this.messageInput = document.getElementById("messageInput");
    this.sendBtn = document.getElementById("sendBtn");

    // Enhanced features
    this.conversationMemory = [];
    this.userInsights = [];
    this.isAITyping = false;

    // Status counters
    this.messageCount = 0;
    this.insightCount = 0;
    this.connectionCount = 0;
    this.memoryCount = 0;

    // Initialize Dashboard with existing functionality
    this.dashboard = new DashboardModule();

    this.initializeInterface();
    this.setupEventListeners();
    this.loadExistingConversation();
    this.setupAdvancedFeatures();
  }

  generateSessionId() {
    return (
      "session_" + Date.now() + "_" + Math.random().toString(36).substr(2, 9)
    );
  }

  initializeInterface() {
    // Update session ID display with minimalist styling
    document.getElementById("sessionId").textContent =
      this.sessionId.substr(-8);
    this.messageInput.focus();

    // Enhanced system welcome with minimalist approach
    this.addMessage(
      "🧠 Willkommen in deinem Raum der Erkenntnis. Teile deine Gedanken, Träume oder Fragen – ich bin hier, um zu verstehen und zu unterstützen. ✨",
      "system"
    );
  }

  setupEventListeners() {
    this.sendBtn.addEventListener("click", () => this.sendMessageWithAI());

    this.messageInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        this.sendMessageWithAI();
      }
    });

    this.messageInput.addEventListener("input", () => {
      this.autoResize();
      this.showTypingIndicator();
    });

    // Add minimalist tool buttons with existing functionality
    this.addMinimalistToolButtons();
  }

  addMinimalistToolButtons() {
    // Create minimalist button container
    const buttonContainer = document.createElement("div");
    buttonContainer.className = "minimalist-tools";
    buttonContainer.innerHTML = `
      <button id="extractInsightsBtn" class="tool-btn primary">
        <span>✨</span>
        <span>Erkenntnisse</span>
      </button>
      <button id="openDashboardBtn" class="tool-btn">
        <span>📊</span>
        <span>Dashboard</span>
      </button>
      <button id="exportKnowledgeBtn" class="tool-btn">
        <span>📄</span>
        <span>Export</span>
      </button>
      <button id="openGraphBtn" class="tool-btn">
        <span>🕸️</span>
        <span>Graph</span>
      </button>
    `;

    const inputArea = document.querySelector(".input-area");
    inputArea.insertBefore(buttonContainer, inputArea.firstChild);

    // Add CSS for minimalist tools
    this.addMinimalistToolStyles();

    // Setup event listeners
    document
      .getElementById("extractInsightsBtn")
      .addEventListener("click", () => this.extractInsights());
    document
      .getElementById("openDashboardBtn")
      .addEventListener("click", () => this.showDashboard());
    document
      .getElementById("exportKnowledgeBtn")
      .addEventListener("click", () => this.extractKnowledgeDocument());
    document
      .getElementById("openGraphBtn")
      .addEventListener("click", () => this.showDashboard());
  }

  addMinimalistToolStyles() {
    const style = document.createElement("style");
    style.textContent = `
      .minimalist-tools {
        display: flex;
        gap: 0.75rem;
        margin-bottom: 1rem;
        flex-wrap: wrap;
      }

      .tool-btn {
        background: rgba(255, 255, 255, 0.05);
        backdrop-filter: blur(20px);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 12px;
        padding: 0.5rem 1rem;
        color: #cbd5e1;
        cursor: pointer;
        transition: all 0.3s ease;
        font-size: 0.85rem;
        display: flex;
        align-items: center;
        gap: 0.5rem;
        text-decoration: none;
      }

      .tool-btn:hover {
        background: rgba(255, 255, 255, 0.1);
        border-color: #3b82f6;
        transform: translateY(-1px);
        color: #f8fafc;
      }

      .tool-btn.primary {
        background: linear-gradient(135deg, #3b82f6, #8b5cf6);
        border-color: transparent;
        color: white;
      }

      .tool-btn.primary:hover {
        background: linear-gradient(135deg, #8b5cf6, #06b6d4);
      }

      .tool-btn span:first-child {
        font-size: 1rem;
      }

      @media (max-width: 768px) {
        .minimalist-tools {
          gap: 0.5rem;
        }
        
        .tool-btn {
          padding: 0.4rem 0.8rem;
          font-size: 0.8rem;
        }
        
        .tool-btn span:last-child {
          display: none;
        }
      }
    `;
    document.head.appendChild(style);
  }

  showDashboard() {
    window.dashboard = this.dashboard;
    window.clusterExplorer = this.dashboard.clusterExplorer;
    this.dashboard.show();
  }

  setupAdvancedFeatures() {
    // Add minimalist context indicator
    this.addMinimalistContextIndicator();

    // Setup insight panel with new styling
    this.setupMinimalistInsightPanel();

    // Add connection visualization placeholder
    this.addConnectionVisualization();
  }

  addMinimalistContextIndicator() {
    const contextDiv = document.createElement("div");
    contextDiv.id = "contextIndicator";
    contextDiv.className = "minimalist-context";
    contextDiv.innerHTML = `
      <div class="context-item">
        <span class="context-icon">💬</span>
        <span id="msgCount">0</span>
      </div>
      <div class="context-item">
        <span class="context-icon">🧠</span>
        <span id="memoryCount">0</span>
      </div>
      <div class="context-item">
        <span class="context-icon">🔗</span>
        <span id="connectionCount">0</span>
      </div>
    `;

    const header = document.querySelector(".header");
    header.appendChild(contextDiv);

    // Add minimalist context styles
    const contextStyle = document.createElement("style");
    contextStyle.textContent = `
      .minimalist-context {
        display: flex;
        gap: 1rem;
        margin-top: 1rem;
        justify-content: center;
      }

      .context-item {
        display: flex;
        align-items: center;
        gap: 0.25rem;
        background: rgba(255, 255, 255, 0.1);
        padding: 0.25rem 0.75rem;
        border-radius: 16px;
        backdrop-filter: blur(10px);
        font-size: 0.85rem;
        color: #cbd5e1;
      }

      .context-icon {
        font-size: 1rem;
      }

      @media (max-width: 768px) {
        .minimalist-context {
          gap: 0.5rem;
        }
        
        .context-item {
          padding: 0.2rem 0.5rem;
          font-size: 0.75rem;
        }
      }
    `;
    document.head.appendChild(contextStyle);
  }

  setupMinimalistInsightPanel() {
    const insightPanel = document.createElement("div");
    insightPanel.id = "insightPanel";
    insightPanel.className = "minimalist-insight-panel hidden";
    insightPanel.innerHTML = `
      <div class="insight-header">
        <h3>✨ Extrahierte Erkenntnisse</h3>
        <button class="close-btn" onclick="this.parentElement.parentElement.classList.add('hidden')">×</button>
      </div>
      <div class="insight-content" id="insightContent">
        <p>Noch keine Erkenntnisse extrahiert. Führe erst ein Gespräch!</p>
      </div>
    `;

    document.body.appendChild(insightPanel);

    // Add minimalist insight panel styles
    const panelStyle = document.createElement("style");
    panelStyle.textContent = `
      .minimalist-insight-panel {
        position: fixed;
        top: 0;
        right: 0;
        width: 400px;
        height: 100vh;
        background: linear-gradient(135deg, #0a0b0d 0%, #1a1d21 50%, #2a2f35 100%);
        backdrop-filter: blur(20px);
        border-left: 1px solid rgba(255, 255, 255, 0.1);
        box-shadow: -5px 0 20px rgba(0, 0, 0, 0.3);
        z-index: 1000;
        display: flex;
        flex-direction: column;
        transform: translateX(100%);
        transition: transform 0.3s ease;
        color: #f8fafc;
      }

      .minimalist-insight-panel:not(.hidden) {
        transform: translateX(0);
      }

      .minimalist-insight-panel .insight-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 2rem;
        background: linear-gradient(135deg, #3b82f6, #8b5cf6);
        border-bottom: 1px solid rgba(255, 255, 255, 0.1);
      }

      .minimalist-insight-panel .insight-header h3 {
        margin: 0;
        font-size: 1.1rem;
        font-weight: 500;
      }

      .minimalist-insight-panel .close-btn {
        background: none;
        border: none;
        color: white;
        font-size: 1.5rem;
        cursor: pointer;
        padding: 0.25rem;
        border-radius: 4px;
        transition: background-color 0.2s;
      }

      .minimalist-insight-panel .close-btn:hover {
        background: rgba(255, 255, 255, 0.2);
      }

      .minimalist-insight-panel .insight-content {
        flex: 1;
        padding: 2rem;
        overflow-y: auto;
        line-height: 1.6;
      }

      @media (max-width: 768px) {
        .minimalist-insight-panel {
          width: 100vw;
        }
      }
    `;
    document.head.appendChild(panelStyle);
  }

  addConnectionVisualization() {
    // Placeholder for future graph visualization
    console.log(
      "🕸️ Connection visualization ready for implementation with minimalist design"
    );
  }

  async sendMessageWithAI() {
    const text = this.messageInput.value.trim();
    if (!text || this.isAITyping) return;

    // Add user message with enhanced styling
    this.addMessage(text, "user");
    this.messageInput.value = "";
    this.autoResize();
    this.messageCount++;
    this.updateContextIndicators();

    // Show AI typing with minimalist animation
    this.showAITyping();
    this.sendBtn.disabled = true;

    try {
      // Try enhanced chat endpoint first
      let response = await fetch("http://localhost:8000/api/messages/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          session_id: this.sessionId,
          content: text,
          role: "user",
          message_type: "text",
        }),
      });

      // Fallback to original endpoint if chat fails
      if (!response.ok) {
        console.log("🔄 Chat endpoint failed, falling back to original...");

        response = await fetch("http://localhost:8000/api/messages", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            session_id: this.sessionId,
            content: text,
            role: "user",
            message_type: "text",
          }),
        });

        if (!response.ok) {
          throw new Error(`HTTP ${response.status}: ${response.statusText}`);
        }

        const result = await response.json();
        this.hideAITyping();

        // For fallback, show classification with minimalist styling
        this.addMessage(
          "✅ Nachricht gespeichert! Klassifikation wird verarbeitet...",
          "system"
        );

        // Wait for classification
        setTimeout(async () => {
          try {
            const convResponse = await fetch(
              `http://localhost:8000/api/conversations/${this.sessionId}`
            );
            if (convResponse.ok) {
              const convData = await convResponse.json();
              const lastMessage =
                convData.messages[convData.messages.length - 1];
              if (lastMessage?.classification) {
                this.addClassificationResult(lastMessage.classification);
              }
            }
          } catch (e) {
            console.log("Classification check failed:", e);
          }
        }, 3000);

        return;
      }

      const result = await response.json();
      this.hideAITyping();

      if (result.success) {
        // Add AI response with enhanced formatting
        this.addMessage(result.ai_response.content, "assistant", {
          contextUsed: result.ai_response.context_used,
        });

        // Update context indicators
        if (result.ai_response.context_used) {
          this.updateContextFromAPI(result.ai_response.context_used);
        }

        console.log(
          "✅ AI Response received:",
          result.ai_response.context_used
        );
      } else {
        this.addMessage(
          result.ai_response?.content || "Fehler beim Generieren der Antwort",
          "error"
        );
      }
    } catch (error) {
      this.hideAITyping();
      this.addMessage(`❌ Fehler: ${error.message}`, "error");
      console.error("Send message error:", error);
    } finally {
      this.sendBtn.disabled = false;
      this.messageInput.focus();
    }
  }

  showAITyping() {
    this.isAITyping = true;
    const typingDiv = document.createElement("div");
    typingDiv.id = "aiTyping";
    typingDiv.className = "message assistant typing minimalist-typing";
    typingDiv.innerHTML = `
      <div class="typing-content">
        <span class="ai-avatar">🤖</span>
        <span>denkt nach</span>
        <div class="minimalist-dots">
          <div class="dot"></div>
          <div class="dot"></div>
          <div class="dot"></div>
        </div>
      </div>
    `;

    this.conversationArea.appendChild(typingDiv);
    this.scrollToBottom();

    // Add minimalist typing animation styles
    this.addMinimalistTypingStyles();
  }

  addMinimalistTypingStyles() {
    if (document.getElementById("minimalist-typing-styles")) return;

    const style = document.createElement("style");
    style.id = "minimalist-typing-styles";
    style.textContent = `
      .minimalist-typing {
        background: rgba(255, 255, 255, 0.05) !important;
        border: 1px solid rgba(255, 255, 255, 0.1) !important;
        backdrop-filter: blur(20px);
      }

      .minimalist-dots {
        display: flex;
        gap: 0.25rem;
      }

      .minimalist-dots .dot {
        width: 4px;
        height: 4px;
        background: #3b82f6;
        border-radius: 50%;
        animation: minimalistPulse 1.4s infinite ease-in-out;
      }

      .minimalist-dots .dot:nth-child(1) {
        animation-delay: -0.32s;
      }
      .minimalist-dots .dot:nth-child(2) {
        animation-delay: -0.16s;
      }

      @keyframes minimalistPulse {
        0%, 80%, 100% {
          opacity: 0.3;
          transform: scale(0.8);
        }
        40% {
          opacity: 1;
          transform: scale(1);
        }
      }
    `;
    document.head.appendChild(style);
  }

  hideAITyping() {
    this.isAITyping = false;
    const typingDiv = document.getElementById("aiTyping");
    if (typingDiv) {
      typingDiv.remove();
    }
  }

  showTypingIndicator() {
    // Minimalist typing indicator for future features
  }

  updateContextFromAPI(contextUsed) {
    this.memoryCount = contextUsed.recent_messages || 0;
    this.connectionCount = contextUsed.related_topics || 0;
    if (contextUsed.relevant_memories > 0) {
      this.insightCount += 1;
    }
    this.updateContextIndicators();
  }

  updateContextIndicators() {
    document.getElementById("msgCount").textContent = this.messageCount;
    document.getElementById("memoryCount").textContent = this.memoryCount;
    document.getElementById("connectionCount").textContent =
      this.connectionCount;
  }

  addMessage(text, type, metadata = null) {
    const messageDiv = document.createElement("div");
    messageDiv.className = `message ${type}`;

    if (type === "assistant") {
      messageDiv.innerHTML = `
        <div class="message-content minimalist-assistant">
          <span class="ai-avatar">🤖</span>
          <div class="ai-response">
            ${this.formatAIResponse(text)}
            ${metadata ? this.createMinimalistContextBadge(metadata) : ""}
          </div>
        </div>
      `;
    } else if (type === "user") {
      messageDiv.innerHTML = `
        <div class="message-content minimalist-user">
          <div class="user-message">${text}</div>
          <span class="user-avatar">👤</span>
        </div>
      `;
    } else {
      messageDiv.innerHTML = `
        <div class="message-content minimalist-system">${text}</div>
      `;
    }

    this.conversationArea.appendChild(messageDiv);
    this.scrollToBottom();

    // Add minimalist message styles
    this.addMinimalistMessageStyles();
  }

  addMinimalistMessageStyles() {
    if (document.getElementById("minimalist-message-styles")) return;

    const style = document.createElement("style");
    style.id = "minimalist-message-styles";
    style.textContent = `
      .minimalist-assistant {
        background: rgba(255, 255, 255, 0.05) !important;
        border: 1px solid rgba(255, 255, 255, 0.1) !important;
        backdrop-filter: blur(20px);
        color: #f8fafc !important;
      }

      .minimalist-user {
        background: linear-gradient(135deg, #3b82f6, #8b5cf6) !important;
        color: white !important;
      }

      .minimalist-system {
        background: linear-gradient(135deg, rgba(139, 92, 246, 0.1), rgba(6, 182, 212, 0.1)) !important;
        border: 1px solid rgba(139, 92, 246, 0.3) !important;
        color: #cbd5e1 !important;
        backdrop-filter: blur(20px);
      }

      .message.error .message-content {
        background: linear-gradient(135deg, rgba(239, 68, 68, 0.1), rgba(248, 113, 113, 0.1)) !important;
        border: 1px solid rgba(239, 68, 68, 0.3) !important;
        color: #fecaca !important;
      }

      .message.success .message-content {
        background: linear-gradient(135deg, rgba(16, 185, 129, 0.1), rgba(6, 182, 212, 0.1)) !important;
        border: 1px solid rgba(16, 185, 129, 0.3) !important;
        color: #a7f3d0 !important;
      }

      .minimalist-context-badge {
        display: flex;
        gap: 0.5rem;
        margin-top: 0.5rem;
        flex-wrap: wrap;
      }

      .minimalist-badge-item {
        background: rgba(255, 255, 255, 0.1);
        color: #cbd5e1;
        padding: 2px 8px;
        border-radius: 8px;
        font-size: 0.7rem;
        font-weight: 500;
        backdrop-filter: blur(10px);
      }
    `;
    document.head.appendChild(style);
  }

  formatAIResponse(text) {
    // Enhanced formatting for AI responses with minimalist styling
    return text
      .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.*?)\*/g, "<em>$1</em>")
      .replace(/`(.*?)`/g, "<code>$1</code>")
      .replace(/\n/g, "<br>");
  }

  createMinimalistContextBadge(metadata) {
    if (!metadata.contextUsed) return "";

    const context = metadata.contextUsed;
    const insights = metadata.insightsExtracted || 0;

    return `
      <div class="minimalist-context-badge">
        <span class="minimalist-badge-item">💬 ${
          context.recent_messages || 0
        }</span>
        <span class="minimalist-badge-item">🧠 ${
          context.relevant_memories || 0
        }</span>
        <span class="minimalist-badge-item">🔗 ${
          context.related_topics || 0
        }</span>
        ${
          insights > 0
            ? `<span class="minimalist-badge-item">✨ ${insights} Erkenntnisse</span>`
            : ""
        }
      </div>
    `;
  }

  async extractInsights() {
    try {
      this.addMessage(
        "🧠 Extrahiere Erkenntnisse aus unserem Gespräch...",
        "system"
      );

      const response = await fetch(
        `http://localhost:8000/api/messages/insights/${this.sessionId}?limit=20`
      );

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const data = await response.json();
      this.showMinimalistInsightPanel(data.insights);

      if (data.insights && data.insights.length > 0) {
        this.insightCount += data.insights.length;
        this.updateContextIndicators();
        this.addMessage(
          `✨ ${data.insights.length} neue Erkenntnisse extrahiert und gespeichert!`,
          "success"
        );
      }
    } catch (error) {
      console.error("Insight extraction failed:", error);
      this.addMessage("❌ Konnte Erkenntnisse nicht extrahieren", "error");
    }
  }

  showMinimalistInsightPanel(insights) {
    const panel = document.getElementById("insightPanel");
    const content = document.getElementById("insightContent");

    if (!insights || insights.length === 0) {
      content.innerHTML =
        "<p>Noch keine Erkenntnisse gefunden. Führe mehr Gespräche!</p>";
    } else {
      content.innerHTML = this.formatMinimalistInsights(insights);
    }

    panel.classList.remove("hidden");
  }

  formatMinimalistInsights(insights) {
    let html = "";

    const connectionInsights = insights.filter(
      (i) => i.type === "cross_domain_connection"
    );
    const projectInsights = insights.filter((i) => i.type === "project_idea");
    const otherInsights = insights.filter(
      (i) => !["cross_domain_connection", "project_idea"].includes(i.type)
    );

    if (connectionInsights.length > 0) {
      html += "<h4>🔗 Überraschende Verbindungen</h4>";
      connectionInsights.forEach((insight) => {
        const concepts = insight.concepts || [];
        html += `
          <div class="minimalist-insight-item connection">
            <strong>${concepts[0]} ↔ ${concepts[1]}</strong>
            <p>${insight.connection_type}</p>
            <small>${insight.context?.substring(0, 100)}...</small>
          </div>
        `;
      });
    }

    if (projectInsights.length > 0) {
      html += "<h4>💡 Projekt-Ideen</h4>";
      projectInsights.forEach((insight) => {
        html += `
          <div class="minimalist-insight-item project">
            <p><strong>${insight.description?.substring(0, 100)}...</strong></p>
            <small>Tags: ${insight.tags?.join(", ") || "Keine"}</small>
          </div>
        `;
      });
    }

    if (otherInsights.length > 0) {
      html += "<h4>🧠 Weitere Erkenntnisse</h4>";
      otherInsights.forEach((insight) => {
        html += `
          <div class="minimalist-insight-item other">
            <p>${insight.description || JSON.stringify(insight, null, 2)}</p>
          </div>
        `;
      });
    }

    // Add knowledge extraction button
    html += `
      <div class="minimalist-insight-actions">
        <button onclick="agenticInterface.extractKnowledgeDocument()" class="minimalist-extract-btn">
          📄 Wissens-Dokument erstellen
        </button>
      </div>
    `;

    // Add minimalist insight item styles
    this.addMinimalistInsightStyles();

    return html;
  }

  addMinimalistInsightStyles() {
    if (document.getElementById("minimalist-insight-styles")) return;

    const style = document.createElement("style");
    style.id = "minimalist-insight-styles";
    style.textContent = `
      .minimalist-insight-item {
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.1);
        border-radius: 12px;
        padding: 1rem;
        margin-bottom: 1rem;
        transition: all 0.2s ease;
        backdrop-filter: blur(10px);
      }

      .minimalist-insight-item:hover {
        transform: translateY(-2px);
        border-color: #3b82f6;
        background: rgba(255, 255, 255, 0.08);
      }

      .minimalist-insight-item.connection {
        border-left: 4px solid #10b981;
      }

      .minimalist-insight-item.project {
        border-left: 4px solid #f59e0b;
      }

      .minimalist-insight-item.other {
        border-left: 4px solid #6366f1;
      }

      .minimalist-insight-item h4 {
        margin: 0 0 0.5rem 0;
        color: #f8fafc;
        font-size: 0.9rem;
        font-weight: 500;
      }

      .minimalist-insight-item p {
        margin: 0.5rem 0;
        color: #cbd5e1;
        font-size: 0.85rem;
        line-height: 1.5;
      }

      .minimalist-insight-item small {
        color: #64748b;
        font-size: 0.75rem;
      }

      .minimalist-insight-actions {
        margin-top: 2rem;
        padding-top: 1rem;
        border-top: 1px solid rgba(255, 255, 255, 0.1);
      }

      .minimalist-extract-btn {
        width: 100%;
        background: linear-gradient(135deg, #10b981, #059669);
        border: none;
        color: white;
        padding: 0.75rem 1rem;
        border-radius: 12px;
        font-size: 0.9rem;
        font-weight: 500;
        cursor: pointer;
        transition: all 0.2s ease;
      }

      .minimalist-extract-btn:hover {
        transform: translateY(-1px);
        box-shadow: 0 4px 12px rgba(16, 185, 129, 0.3);
      }
    `;
    document.head.appendChild(style);
  }

  async extractKnowledgeDocument() {
    try {
      this.addMessage(
        "📄 Erstelle strukturiertes Wissens-Dokument...",
        "system"
      );

      const response = await fetch(
        `http://localhost:8000/api/messages/extract-knowledge?session_id=${this.sessionId}&format_type=markdown`,
        { method: "POST" }
      );

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const data = await response.json();
      this.downloadMarkdownFile(
        data.document,
        `knowledge_${this.sessionId.substr(-8)}.md`
      );

      this.addMessage(
        `✅ Wissens-Dokument erstellt! ${data.message_count} Nachrichten und ${data.insight_count} Erkenntnisse wurden extrahiert.`,
        "success"
      );
    } catch (error) {
      console.error("Knowledge extraction failed:", error);
      this.addMessage("❌ Konnte Wissens-Dokument nicht erstellen", "error");
    }
  }

  downloadMarkdownFile(content, filename) {
    const blob = new Blob([content], { type: "text/markdown" });
    const url = URL.createObjectURL(blob);

    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();

    URL.revokeObjectURL(url);
  }

  async loadExistingConversation() {
    try {
      const response = await fetch(
        `http://localhost:8000/api/conversations/${this.sessionId}`
      );

      if (response.ok) {
        const data = await response.json();
        this.conversationId = data.id;

        // Only load messages if conversation actually has messages
        if (data.messages && data.messages.length > 0) {
          // Clear the system welcome message first
          this.conversationArea.innerHTML = "";

          // Load messages with enhanced display
          data.messages.forEach((message) => {
            if (message.role === "user") {
              this.addMessage(message.content, "user");
              this.messageCount++;
            } else if (message.role === "assistant") {
              const metadata = message.meta || {};
              this.addMessage(message.content, "assistant", metadata);
            }

            // Show classification if available
            if (message.classification && message.role === "user") {
              this.addClassificationResult(message.classification);
            }
          });

          this.updateContextIndicators();
          console.log(
            `✅ Loaded conversation with ${data.message_count} messages`
          );

          // Update context indicators
          if (data.messages.length > 0) {
            const lastAIMessage = data.messages
              .filter((m) => m.role === "assistant" && m.meta?.context_used)
              .pop();

            if (lastAIMessage?.meta?.context_used) {
              this.updateContextFromAPI(lastAIMessage.meta.context_used);
            }
          }
        } else {
          console.log("ℹ️ Conversation exists but has no messages yet");
        }
      } else if (response.status === 404) {
        // This is expected for new conversations - not an error
        console.log("ℹ️ New conversation - no history to load");
      } else {
        // Other errors (500, etc.) are actual problems
        console.warn(`⚠️ Error loading conversation: HTTP ${response.status}`);
      }
    } catch (error) {
      // Network errors, etc.
      console.log("ℹ️ Could not load conversation history, starting fresh");
      console.log("Error details:", error.message);
    }
  }

  addClassificationResult(classification) {
    const resultDiv = document.createElement("div");
    resultDiv.className = "message classification";

    let resultText = `🏷️ Klassifiziert als: ${classification.intent}`;
    if (classification.confidence)
      resultText += ` (${classification.confidence}% Sicherheit)`;

    resultDiv.innerHTML = `
      <div class="message-content minimalist-system">
        <strong>${resultText}</strong><br>
        ${classification.summary ? `📝 ${classification.summary}<br>` : ""}
        ${
          classification.tags && classification.tags.length > 0
            ? `🏷️ ${classification.tags.join(", ")}<br>`
            : ""
        }
      </div>
    `;

    this.conversationArea.appendChild(resultDiv);
    this.scrollToBottom();
  }

  autoResize() {
    this.messageInput.style.height = "auto";
    this.messageInput.style.height =
      Math.min(this.messageInput.scrollHeight, 120) + "px";
  }

  scrollToBottom() {
    this.conversationArea.scrollTop = this.conversationArea.scrollHeight;
  }
}

// Global instance
let agenticInterface;

// Initialize the enhanced interface when page loads
document.addEventListener("DOMContentLoaded", () => {
  agenticInterface = new MinimalistAgenticInterface();
  console.log(
    "🚀 Minimalist Agentic Interface loaded - AI Memory & RAG active! 🧠✨"
  );
});
