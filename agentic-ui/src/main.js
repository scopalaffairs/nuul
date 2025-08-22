// Enhanced main.js with conversational AI features

import "./styles.css";
import { DashboardModule } from "./dashboard.js";

class EnhancedAgenticInterface {
  constructor() {
    this.sessionId = this.generateSessionId();
    this.conversationArea = document.getElementById("conversationArea");
    this.messageInput = document.getElementById("messageInput");
    this.sendBtn = document.getElementById("sendBtn");

    // New features
    this.conversationMemory = [];
    this.userInsights = [];
    this.isAITyping = false;

    // Initialize Dashboard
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
    document.getElementById("sessionId").textContent =
      this.sessionId.substr(-8);
    this.messageInput.focus();

    // Add system welcome with AI capabilities
    this.addMessage(
      "🧠 Willkommen zu deinem intelligenten Wissenssystem! Ich kann mich an unsere Gespräche erinnern, Verbindungen zwischen Themen erkennen und dich beim Denken unterstützen. Teile deine Gedanken, Träume oder Ideen - ich bin hier um zu helfen! ✨",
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

    // Add insight extraction button
    this.addInsightExtractionButton();

    // Add dashboard button
    this.addDashboardButton();
  }

  addDashboardButton() {
    const dashboardBtn = document.createElement("button");
    dashboardBtn.innerHTML = "📊 Dashboard";
    dashboardBtn.className = "dashboard-btn";
    dashboardBtn.onclick = () => this.showDashboard();

    const inputArea = document.querySelector(".input-area");
    inputArea.insertBefore(dashboardBtn, inputArea.firstChild);
  }

  showDashboard() {
    window.dashboard = this.dashboard;
    window.clusterExplorer = this.dashboard.clusterExplorer;

    this.dashboard.show();
  }

  addInsightExtractionButton() {
    const insightBtn = document.createElement("button");
    insightBtn.innerHTML = "🧠 Erkenntnisse Extrahieren";
    insightBtn.className = "insight-btn";
    insightBtn.onclick = () => this.extractInsights();

    const inputArea = document.querySelector(".input-area");
    inputArea.insertBefore(insightBtn, inputArea.firstChild);
  }

  setupAdvancedFeatures() {
    // Add context indicator
    this.addContextIndicator();

    // Setup insight panel
    this.setupInsightPanel();

    // Add connection visualization
    this.addConnectionVisualization();
  }

  addContextIndicator() {
    const contextDiv = document.createElement("div");
    contextDiv.id = "contextIndicator";
    contextDiv.className = "context-indicator";
    contextDiv.innerHTML = `
      <div class="context-item">💬 <span id="msgCount">0</span> Nachrichten</div>
      <div class="context-item">🧠 <span id="memoryCount">0</span> Erinnerungen</div>
      <div class="context-item">🔗 <span id="connectionCount">0</span> Verbindungen</div>
    `;

    const header = document.querySelector(".header");
    header.appendChild(contextDiv);
  }

  setupInsightPanel() {
    const insightPanel = document.createElement("div");
    insightPanel.id = "insightPanel";
    insightPanel.className = "insight-panel hidden";
    insightPanel.innerHTML = `
      <div class="insight-header">
        <h3>🧠 Extrahierte Erkenntnisse</h3>
        <button class="close-btn" onclick="this.parentElement.parentElement.classList.add('hidden')">×</button>
      </div>
      <div class="insight-content" id="insightContent">
        <p>Noch keine Erkenntnisse extrahiert. Führe erst ein Gespräch!</p>
      </div>
    `;

    document.body.appendChild(insightPanel);
  }

  addConnectionVisualization() {
    // Placeholder for future graph visualization
    console.log("🕸️ Connection visualization ready for implementation");
  }

  async sendMessageWithAI() {
    const text = this.messageInput.value.trim();
    if (!text || this.isAITyping) return;

    // Add user message
    this.addMessage(text, "user");
    this.messageInput.value = "";
    this.autoResize();

    // Show AI typing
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

        // For fallback, just show classification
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
        // Add AI response
        this.addMessage(result.ai_response.content, "assistant", {
          contextUsed: result.ai_response.context_used,
        });

        // Update context indicators
        if (result.ai_response.context_used) {
          this.updateContextIndicators(result.ai_response.context_used);
        }

        console.log(
          "✅ AI Response received:",
          result.ai_response.context_used
        );
      } else {
        this.addMessage(
          result.ai_response?.content || "Fehler beim Generieren der Antwort",
          "system"
        );
      }
    } catch (error) {
      this.hideAITyping();
      this.addMessage(`❌ Fehler: ${error.message}`, "system");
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
    typingDiv.className = "message assistant typing";
    typingDiv.innerHTML = `
      <div class="typing-content">
        <span class="ai-avatar">🤖</span>
        <span>denkt nach</span>
        <div class="typing-dots">
          <div class="dot"></div>
          <div class="dot"></div>
          <div class="dot"></div>
        </div>
      </div>
    `;

    this.conversationArea.appendChild(typingDiv);
    this.scrollToBottom();
  }

  hideAITyping() {
    this.isAITyping = false;
    const typingDiv = document.getElementById("aiTyping");
    if (typingDiv) {
      typingDiv.remove();
    }
  }

  showTypingIndicator() {
    // Could show "User is typing..." to AI (for future features)
  }

  updateContextIndicators(contextUsed) {
    document.getElementById("msgCount").textContent =
      contextUsed.recent_messages || 0;
    document.getElementById("memoryCount").textContent =
      contextUsed.relevant_memories || 0;
    document.getElementById("connectionCount").textContent =
      contextUsed.related_topics || 0;
  }

  addMessage(text, type, metadata = null) {
    const messageDiv = document.createElement("div");
    messageDiv.className = `message ${type}`;

    if (type === "assistant") {
      messageDiv.innerHTML = `
        <div class="message-content">
          <span class="ai-avatar">🤖</span>
          <div class="ai-response">
            ${this.formatAIResponse(text)}
            ${metadata ? this.createContextBadge(metadata) : ""}
          </div>
        </div>
      `;
    } else if (type === "user") {
      messageDiv.innerHTML = `
        <div class="message-content">
          <div class="user-message">${text}</div>
          <span class="user-avatar">👤</span>
        </div>
      `;
    } else {
      messageDiv.textContent = text;
    }

    this.conversationArea.appendChild(messageDiv);
    this.scrollToBottom();
  }

  formatAIResponse(text) {
    // Enhanced formatting for AI responses
    return text
      .replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.*?)\*/g, "<em>$1</em>")
      .replace(/`(.*?)`/g, "<code>$1</code>")
      .replace(/\n/g, "<br>");
  }

  createContextBadge(metadata) {
    if (!metadata.contextUsed) return "";

    const context = metadata.contextUsed;
    const insights = metadata.insightsExtracted || 0;

    return `
      <div class="context-badge">
        <span class="badge-item">💬 ${context.recent_messages || 0}</span>
        <span class="badge-item">🧠 ${context.relevant_memories || 0}</span>
        <span class="badge-item">🔗 ${context.related_topics || 0}</span>
        ${
          insights > 0
            ? `<span class="badge-item insight-badge">✨ ${insights} Erkenntnisse</span>`
            : ""
        }
      </div>
    `;
  }

  async extractInsights() {
    try {
      const response = await fetch(
        `http://localhost:8000/api/messages/insights/${this.sessionId}?limit=20`
      );

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const data = await response.json();
      this.showInsightPanel(data.insights);
    } catch (error) {
      console.error("Insight extraction failed:", error);
      this.addMessage("❌ Konnte Erkenntnisse nicht extrahieren", "system");
    }
  }

  showInsightPanel(insights) {
    const panel = document.getElementById("insightPanel");
    const content = document.getElementById("insightContent");

    if (!insights || insights.length === 0) {
      content.innerHTML =
        "<p>Noch keine Erkenntnisse gefunden. Führe mehr Gespräche!</p>";
    } else {
      content.innerHTML = this.formatInsights(insights);
    }

    panel.classList.remove("hidden");
  }

  formatInsights(insights) {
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
          <div class="insight-item connection">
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
          <div class="insight-item project">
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
          <div class="insight-item other">
            <p>${JSON.stringify(insight, null, 2)}</p>
          </div>
        `;
      });
    }

    // Add knowledge extraction button
    html += `
      <div class="insight-actions">
        <button onclick="agenticInterface.extractKnowledgeDocument()" class="extract-btn">
          📄 Wissens-Dokument erstellen
        </button>
      </div>
    `;

    return html;
  }

  async extractKnowledgeDocument() {
    try {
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
        "system"
      );
    } catch (error) {
      console.error("Knowledge extraction failed:", error);
      this.addMessage("❌ Konnte Wissens-Dokument nicht erstellen", "system");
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
            } else if (message.role === "assistant") {
              const metadata = message.meta || {};
              this.addMessage(message.content, "assistant", metadata);
            }

            // Show classification if available
            if (message.classification && message.role === "user") {
              this.addClassificationResult(message.classification);
            }
          });

          console.log(
            `✅ Loaded conversation with ${data.message_count} messages`
          );

          // Update context indicators
          if (data.messages.length > 0) {
            const lastAIMessage = data.messages
              .filter((m) => m.role === "assistant" && m.meta?.context_used)
              .pop();

            if (lastAIMessage?.meta?.context_used) {
              this.updateContextIndicators(lastAIMessage.meta.context_used);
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
      <div class="classification-content">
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
  agenticInterface = new EnhancedAgenticInterface();
  console.log(
    "🚀 Enhanced Agentic Interface loaded - AI Memory & RAG active! 🧠✨"
  );
});
